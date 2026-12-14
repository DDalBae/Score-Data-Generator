"""Independent actual point/transition geometry and clean-parent transport.

Only source time, actual staff lines and primitive graphs are used. No native,
composer, renderer, producer receipt or persisted PASS establishes acceptance.
"""
from fractions import Fraction
from math import isfinite
import re
from statistics import median
from .contract import require

def _f(value):
    require(type(value) is dict and set(value)=={'numerator','denominator'}
        and all(type(n) is int for n in value.values()) and value['denominator']>0,'TEMPO_CURVE_GEOMETRY_FRACTION')
    return Fraction(value['numerator'],value['denominator'])

def _box(geometry):
    require(type(geometry) is dict and geometry.get('frame')=='CLEAN_PX','TEMPO_CURVE_GEOMETRY_FRAME')
    box=geometry.get('bbox_xyxy')
    require(type(box) is list and len(box)==4 and all(type(v) in (int,float) and isfinite(v) for v in box)
        and box[0]<=box[2] and box[1]<=box[3],'TEMPO_CURVE_GEOMETRY_BOX')
    return box

def _near(a,b):require(abs(a-b)<=1e-6,'TEMPO_CURVE_GEOMETRY_ENDPOINT')

def validate_point_anchor(source,control,observed,fragment):
    """Require the actual native timestamp, with exact rational source onset."""
    actual=observed.get('native_time_anchor')
    fields={'geometry','native_tstamp','source_control_id','source_anchor','expected_tstamp_exact',
        'timestamp_tolerance','anchor_source'}
    require(type(actual) is dict and set(actual)==fields and actual['source_control_id']==control['control_id']
        and actual['source_anchor']==control['anchor'] and actual['anchor_source']=='ACTUAL_NATIVE_TIMESTAMP_CARRIER',
        'TEMPO_CURVE_NATIVE_POINT_OWNER')
    anchor=control['anchor'];key=(anchor['measure_index'],_f(anchor['onset']))
    states=[s for s in source['state_timeline'] if s['staff_id']==anchor['staff_id']
        and (s['measure_index'],_f(s['onset']))<=key]
    require(bool(states),'TEMPO_CURVE_NATIVE_POINT_STATE')
    state=max(states,key=lambda s:(s['measure_index'],_f(s['onset'])))
    expected=1+_f(anchor['onset'])*state['meter_unit']
    require(_f(actual['expected_tstamp_exact'])==expected and actual['timestamp_tolerance']=={'numerator':1,'denominator':10**9}
        and type(actual['native_tstamp']) is str and re.fullmatch(r'\d+(?:\.\d+)?',actual['native_tstamp']) is not None
        and abs(Fraction(actual['native_tstamp'])-expected)<=Fraction(1,10**9),'TEMPO_CURVE_NATIVE_POINT_TIMESTAMP')
    geometry=actual['geometry'];box=_box(geometry);points=geometry.get('points')
    require(geometry.get('kind')=='point' and type(points) is list and len(points)==1
        and type(points[0]) is list and len(points[0])==2 and points[0]==box[:2]==box[2:]
        and fragment['source_svg_id']==control['control_id'] and fragment['measure_number']==anchor['measure_index'],
        'TEMPO_CURVE_NATIVE_POINT_GEOMETRY')
    return points[0]

def _expected(source,engraving):
    prefix=[Fraction(0)]
    for measure in source['measures']:prefix.append(prefix[-1]+_f(measure['duration']))
    controls={r['control_id']:r for r in source['time_controls'] if r['kind']=='tempo'}
    def anchor_at(position,owner):
        for i in range(len(prefix)-1):
            if prefix[i]<=position<prefix[i+1]:
                onset=position-prefix[i]
                return {**owner,'measure_index':i+1,'onset':{'numerator':onset.numerator,'denominator':onset.denominator}}
        require(False,'TEMPO_CURVE_FRAGMENT_TIME_RANGE')
    rows=[]
    for ramp in source['tempo_timeline']['ramps']:
        first,last=controls[ramp['start_control_id']]['anchor'],controls[ramp['end_control_id']]['anchor']
        a=prefix[first['measure_index']-1]+_f(first['onset']);b=prefix[last['measure_index']-1]+_f(last['onset'])
        ordinal=0
        for system in engraving['systems']:
            lo=prefix[min(system['measure_numbers'])-1];hi=prefix[max(system['measure_numbers'])]
            left,right=max(a,lo),min(b,hi)
            endpoint_only=lo==b and last['measure_index'] in system['measure_numbers']
            if left>=right and not endpoint_only:continue
            ordinal+=1
            rows.append((ramp,system,ordinal,left==a and not endpoint_only,
                right==b and last['measure_index'] in system['measure_numbers'],
                dict(last) if endpoint_only else anchor_at(left,first),anchor_at(right,last),endpoint_only))
    return controls,rows

def _staff_edge(visual,staff,source,system_id,numbers,end):
    from .document_presentation import staff_anchor_id
    upper=min(source['staves'],key=lambda s:s['number'])['staff_id']
    number=max(numbers) if end else min(numbers)
    measure=next(m['measure_id'] for m in source['measures'] if m['number']==number)
    owner=staff_anchor_id(staff,upper,system_id,measure)
    lines=[o for o in visual.get('objects',[]) if o.get('class_key')=='staff_line'
        and o.get('display_staff_id')==upper and o.get('system_id')==system_id and o.get('measure_id')==measure]
    require(len(lines)==5,'TEMPO_CURVE_ACTUAL_STAFF_LINES')
    xs=[];ys=[]
    for line in lines:
        require(line.get('source_svg_id')==owner,'TEMPO_CURVE_STAFF_INSTANCE')
        geometry=line['geometry'];_box(geometry);points=geometry.get('points')
        require(geometry.get('kind')=='polyline' and type(points) is list and len(points)>=2
            and all(type(p) is list and len(p)==2 and all(type(v) in (int,float) and isfinite(v) for v in p) for p in points)
            and max(p[1] for p in points)-min(p[1] for p in points)<=1e-6,'TEMPO_CURVE_STAFF_LINEAR_GEOMETRY')
        xs.append((max if end else min)(p[0] for p in points));ys.append(points[0][1])
    require(max(xs)-min(xs)<=1e-6 and len(set(ys))==5,'TEMPO_CURVE_STAFF_EDGE')
    return xs[0],owner

def validate_clean(source,engraving,visual,alignment,staff=None):
    from .tempo_curve import selected,validate_curve_source
    if not selected(source):
        require('tempo_curves' not in visual and 'tempo_curves' not in alignment,'TEMPO_CURVE_UNREQUESTED_GRAPH')
        return None
    validate_curve_source(source)
    policy=source['tempo_timeline']
    require(type(engraving) is dict and type(staff) is dict and visual.get('coordinate_space')=='CLEAN_PX'
        and staff.get('page_id')==visual.get('page_id'),'TEMPO_CURVE_CLEAN_PAGE')
    from score_data_generator.notation.document_presentation import curve_presentation
    presentation=curve_presentation(source,engraving['page_layout'])
    rows=visual.get('tempo_curves')
    require(type(rows) is list and rows==alignment.get('tempo_curves'),'TEMPO_CURVE_ALIGNMENT_GRAPH')
    controls,expected=_expected(source,engraving)
    local=[r for r in expected if r[1]['page_number']==visual['page_no']]
    wanted=[]
    for ramp,*_ in local:
        if ramp['transition_id'] not in wanted:wanted.append(ramp['transition_id'])
    require([row.get('transition_id') for row in rows]==wanted,'TEMPO_CURVE_PAGE_MEMBERSHIP')
    observed={row['transition_id']:row for row in rows};seen_shapes=set();seen_nodes=set()
    all_labels={r['region_id']:r for r in visual.get('text_regions',[]) if r.get('source_svg_id') in {r['transition_id'] for r in policy['ramps']}}
    require(len(all_labels)==sum(r.get('source_svg_id') in {p['transition_id'] for p in policy['ramps']} for r in visual.get('text_regions',[])),
        'TEMPO_CURVE_LABEL_REGION_UNIQUE')
    used_labels=set()
    local_systems=[s for s in engraving['systems'] if s['page_number']==visual['page_no']]
    for ramp in policy['ramps']:
        spans=[r for r in local if r[0]['transition_id']==ramp['transition_id']]
        if not spans:continue
        actual=observed[ramp['transition_id']]
        require(all(actual.get(k)==v for k,v in ramp.items()) and actual.get('law')==ramp.get('law',policy.get('law'))
            and type(actual.get('fragments')) is list and len(actual['fragments'])==len(spans),'TEMPO_CURVE_SOURCE_TRANSITION')
        for fragment,(_,layout,index,begins,ends,start,end,endpoint_only) in zip(actual['fragments'],spans,strict=True):
            ordinal=local_systems.index(layout)+1;system_id=f"{visual['page_id']}.system_{ordinal:03d}"
            require(type(fragment.get('fragment_index')) is int and fragment['fragment_index']==index
                and type(fragment.get('semantic_start_present')) is bool and fragment['semantic_start_present']==begins
                and type(fragment.get('semantic_end_present')) is bool and fragment['semantic_end_present']==ends
                and type(fragment.get('endpoint_only')) is bool and fragment['endpoint_only']==endpoint_only
                and fragment.get('transition_id')==ramp['transition_id'] and fragment.get('page_id')==visual['page_id']
                and type(fragment.get('page_no')) is int and fragment['page_no']==visual['page_no']
                and fragment.get('system_id')==system_id and fragment.get('engraving_system_id')==layout['system_id']
                and type(fragment.get('native_system_number')) is int and fragment['native_system_number']==ordinal
                and fragment.get('measure_numbers')==layout['measure_numbers']
                and fragment.get('source_start')==start and fragment.get('source_end')==end
                and fragment.get('content')==presentation['content'],'TEMPO_CURVE_FRAGMENT_SOURCE_COVERAGE')
            require(fragment.get('start_anchor_kind')==('native_control' if begins else 'staff_start')
                and fragment.get('end_anchor_kind')==('native_control' if ends else 'staff_end'),'TEMPO_CURVE_ENDPOINT_KIND')
            def point(identity):
                values=[c for c in visual.get('time_controls',[]) if c['control_id']==identity]
                require(len(values)==1 and len(values[0].get('fragments',[]))==1,'TEMPO_CURVE_ACTUAL_ENDPOINT_POINT')
                require(values[0]['fragments'][0]['system_id']==system_id,'TEMPO_CURVE_ENDPOINT_SYSTEM')
                return validate_point_anchor(source,controls[identity],values[0],values[0]['fragments'][0])[0]
            if begins:x0=point(ramp['start_control_id']);start_id=ramp['start_control_id']
            else:x0,start_id=_staff_edge(visual,staff,source,system_id,layout['measure_numbers'],False)
            if ends:x1=point(ramp['end_control_id']);end_id=ramp['end_control_id']
            else:x1,end_id=_staff_edge(visual,staff,source,system_id,layout['measure_numbers'],True)
            require(fragment.get('start_anchor_id')==start_id and fragment.get('end_anchor_id')==end_id,'TEMPO_CURVE_ACTUAL_ANCHOR_ID')
            from .harmony_display import _presentation_staff
            upper=min(source['staves'],key=lambda s:s['number'])['staff_id'];top,space=_presentation_staff(staff,upper,system_id)
            boxes=[_box(f['geometry']) for c in visual.get('time_controls',[]) if c['kind']=='tempo'
                for f in c['fragments'] if f['system_id']==system_id]
            boxes += [_box(f['geometry']) for h in visual.get('harmonies',[]) for f in h['fragments'] if f['system_id']==system_id]
            limit=min([top,*[b[1] for b in boxes]])-.75*space
            labels=fragment.get('labels');require(type(labels) is list and len(labels)==int(begins),'TEMPO_CURVE_LABEL_ONCE')
            line_start=x0;y=limit-.25*space
            for label in labels:
                require(label.get('region_id') in all_labels and label['region_id'] not in used_labels,'TEMPO_CURVE_LABEL_OWNER')
                used_labels.add(label['region_id']);region=all_labels[label['region_id']]
                require(region.get('source_svg_id')==ramp['transition_id'] and region.get('tempo_transition_id')==ramp['transition_id']
                    and region.get('owner_kind')=='tempo_transition' and region.get('system_id')==system_id
                    and region.get('font_source')=='verified_bundle_Liberation_css'
                    and label=={'region_id':region['region_id'],'geometry':region['geometry'],'baseline':region['baseline'],
                        'text':region['text'],'shape_numbers':region['source_shape_numbers']}
                    and label['text']==ramp['marking'],'TEMPO_CURVE_LABEL_PROVIDER')
                box=_box(label['geometry']);require(box[3]<=limit+1e-6,'TEMPO_CURVE_LABEL_CLEARANCE')
                line_start=max(x0,box[2]+.5*space);y=min(_box(label['baseline'])[1],limit-.25*space)
            primitives=fragment.get('primitives');numbers=fragment.get('shape_numbers')
            require(type(primitives) is list and type(numbers) is list,'TEMPO_CURVE_PRIMITIVE_FIELDS')
            if presentation['content']=='text_only':
                require(primitives==[] and numbers==[] and fragment['geometry']=={
                    'kind':'NOT_COMPUTED','frame':'CLEAN_PX','reason':'explicit_text_only_no_extender'},'TEMPO_CURVE_TEXT_ONLY_ZERO_LINE')
                continue
            require(len(primitives)==len(numbers)==1,'TEMPO_CURVE_EXTENDER_CARDINALITY')
            primitive=primitives[0];number=primitive.get('source_shape_number');node=primitive.get('source_node_number')
            require(type(number) is int and number>0 and number not in seen_shapes and numbers==[number]
                and type(node) is int and node>0 and node not in seen_nodes
                and type(primitive.get('primitive_sha256')) is str and re.fullmatch('[a-f0-9]{64}',primitive['primitive_sha256']) is not None,
                'TEMPO_CURVE_PRIMITIVE_IDENTITY')
            seen_shapes.add(number);seen_nodes.add(node)
            geometry=primitive['geometry'];box=_box(geometry);points=geometry.get('points')
            require(geometry.get('kind')=='polyline' and type(points) is list and len(points)==2
                and all(type(p) is list and len(p)==2 and all(type(v) in (int,float) and isfinite(v) for v in p) for p in points)
                and line_start<x1,'TEMPO_CURVE_ACTUAL_LINEAR_EXTENDER')
            for actual_point,target in zip(points,((line_start,y),(x1,y)),strict=True):
                _near(actual_point[0],target[0]);_near(actual_point[1],target[1])
            require(fragment['geometry'].get('kind')=='conservative_envelope' and _box(fragment['geometry'])==box,
                'TEMPO_CURVE_EXTENDER_ENVELOPE')
            require(box[3]<=limit+1e-6,'TEMPO_CURVE_EXTENDER_CLEARANCE')
            width,height=visual['raster_size'];margin=engraving['page_layout']['margin_mm']*height/297
            require(0<=box[0]<box[2]<=width and margin-1e-6<=box[1]<=box[3]<=height-margin+1e-6,'TEMPO_CURVE_PAGE_CAPACITY')
    require(used_labels==set(all_labels),'TEMPO_CURVE_UNBOUND_LABEL')
    return {'status':'ACTUAL_SOURCE_TEMPO_CURVE_GEOMETRY_RECOMPUTED','transition_ids':wanted,
        'fragment_count':len(local),'extender_count':len(seen_shapes),'label_count':len(used_labels),
        'hidden_curve_parameters':'SOURCE_ONLY_NOT_PRINTED','performance':'NOT_COMPUTED','exact_visible_ink':'NOT_COMPUTED'}

def _transport(before,after,replay):
    if type(before) is dict:
        if 'kind' in before and 'frame' in before:
            if before['kind']=='NOT_COMPUTED':
                require(after=={**before,'frame':'DEGRADED_PX'},'TEMPO_CURVE_CAPTURE_UNPRINTED')
            else:replay.validate(before,after,prefix='TEMPO_CURVE_CAPTURE_GEOMETRY')
            return
        require(type(after) is dict and before.keys()==after.keys(),'TEMPO_CURVE_CAPTURE_FIELDS')
        for key in before:_transport(before[key],after[key],replay)
    elif type(before) is list:
        require(type(after) is list and len(before)==len(after),'TEMPO_CURVE_CAPTURE_CARDINALITY')
        for a,b in zip(before,after,strict=True):_transport(a,b,replay)
    else:require(type(before) is type(after) and before==after,'TEMPO_CURVE_CAPTURE_SOURCE_OWNER')

def load_tempo_curves(dataset,row,source,visual,alignment,transform,read_json,*,capture_map=None,engraving=None,staff=None,document=None):
    from .tempo_curve import selected
    if not selected(source):
        require('tempo_curves' not in visual and 'tempo_curves' not in alignment,'TEMPO_CURVE_UNREQUESTED_GRAPH')
        return None
    clean=dataset.by_id[row['clean_parent_id']]
    require(clean['sample_id']==clean['clean_parent_id'] and clean['coordinate_frame']=='CLEAN_PX'
        and all(clean.get(k)==row.get(k) for k in ('parent_id','font_id','page_id','page_no','view_id','split','split_family')),
        'TEMPO_CURVE_CLEAN_LINEAGE')
    cv=read_json(clean['roles']['visual']);cv=cv.get('visual_truth',cv)
    ca=read_json(clean['roles']['alignment']);cs=read_json(clean['roles']['staff_truth']);cs=cs.get('staff_truth',cs)
    result=validate_clean(source,engraving,cv,ca,cs)
    require(type(document) is dict,'TEMPO_CURVE_DOCUMENT_REQUIRED')
    from .document_context import validate_document_context
    validate_document_context(source,engraving,document,cv,ca)
    require(alignment.get('tempo_curves')==ca.get('tempo_curves'),'TEMPO_CURVE_CAPTURE_ALIGNMENT')
    if transform is None:require(visual==cv and alignment==ca,'TEMPO_CURVE_CLEAN_PARENT_BINDING')
    else:
        from .primitive_transport import PrimitiveTransport
        replay=PrimitiveTransport(transform['transform'],page_map=capture_map,conservative_clean_bbox=True)
        _transport(cv['tempo_curves'],visual['tempo_curves'],replay)
        ids={c['control_id'] for c in source['time_controls'] if c['kind']=='tempo'}
        before=[c['native_time_anchor'] for c in cv['time_controls'] if c['control_id'] in ids]
        after=[c['native_time_anchor'] for c in visual['time_controls'] if c['control_id'] in ids]
        _transport(before,after,replay)
    return {**result,'clean_parent_id':clean['sample_id'],'capture_replay':transform is not None}
