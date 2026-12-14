"""Source-owned curve ink over actual native time anchors and staff edges.

The adapter adds no music event, sampled timestamp or inferred attack. New line
groups append to the SVG root so existing primitive/node numbers stay stable.
"""
from fractions import Fraction
import json
import math
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.visual.geometry import envelope_for_shapes,geometry_for_shape
from score_data_generator.notation.document_presentation import curve_selected,curve_presentation
from .page_centering import _index,_page

SVG='{http://www.w3.org/2000/svg}'
RECEIPT='data-omr-tempo-curve'
GROUP='omr-tempo-curve-fragment'
LINE='omr-tempo-curve-extender'

def _f(value):return Fraction(value['numerator'],value['denominator'])
def _pair(value):return {'numerator':value.numerator,'denominator':value.denominator}

def _expected_stamp(source,control):
    anchor=control['anchor'];position=(anchor['measure_index'],_f(anchor['onset']))
    states=[s for s in source['state_timeline'] if s['staff_id']==anchor['staff_id']
        and (s['measure_index'],_f(s['onset']))<=position]
    if not states:raise ValueError('TEMPO_CURVE_NATIVE_STATE_REQUIRED')
    state=max(states,key=lambda s:(s['measure_index'],_f(s['onset'])))
    return 1+_f(anchor['onset'])*state['meter_unit']

def prepare_native_anchors(root,score):
    """Save the actual native text anchor before outlining destroys text nodes."""
    source=score.as_mapping() if hasattr(score,'as_mapping') else score
    if not curve_selected(source):return
    controls={r['control_id']:r for r in source['time_controls'] if r['kind']=='tempo'}
    labels={r['transition_id']:controls[r['start_control_id']] for r in source['tempo_timeline']['ramps']}
    for node in root.iter():
        identity=node.get('data-id')
        if identity not in controls and identity not in labels:continue
        if set(node.get('class','').split()).intersection({'bounding-box','content-bounding-box'}):continue
        text=[n for n in node.iter(SVG+'text') if n.get('x') is not None and n.get('y') is not None]
        if len(text)!=1:raise ValueError('TEMPO_CURVE_SINGLE_NATIVE_TEXT_ANCHOR')
        control=controls.get(identity,labels.get(identity));stamp=_expected_stamp(source,control)
        try:actual=Fraction(node.get('data-tstamp',''))
        except (ValueError,ZeroDivisionError) as exc:raise ValueError('TEMPO_CURVE_NATIVE_TIMESTAMP_REQUIRED') from exc
        if abs(actual-stamp)>Fraction(1,10**9):raise ValueError('TEMPO_CURVE_NATIVE_TIMESTAMP_TOLERANCE')
        for key in ('x','y'):
            value=float(text[0].get(key))
            if not math.isfinite(value):raise ValueError('TEMPO_CURVE_NATIVE_ANCHOR_FINITE')
            node.set('data-omr-native-time-'+key,format(value,'.17g'))
        node.set('data-omr-native-time-tstamp',node.get('data-tstamp'))

def native_anchor(index,control,source):
    nodes=[n for n in index.source_instances(control['control_id']) if n.get('class')=='tempo' and not index.hidden[n]]
    if len(nodes)!=1:raise ValueError('TEMPO_CURVE_NATIVE_CONTROL_REQUIRED')
    node=nodes[0];measure=index.ancestor(node,'measure')
    if measure is None or measure.get('data-n')!=str(control['anchor']['measure_index']):
        raise ValueError('TEMPO_CURVE_NATIVE_CONTROL_MEASURE')
    expected=_expected_stamp(source,control)
    try:
        actual=Fraction(node.get('data-omr-native-time-tstamp',''))
        x,y=float(node.get('data-omr-native-time-x')),float(node.get('data-omr-native-time-y'))
    except (ValueError,TypeError,ZeroDivisionError) as exc:raise ValueError('TEMPO_CURVE_NATIVE_ANCHOR_REQUIRED') from exc
    if abs(actual-expected)>Fraction(1,10**9):raise ValueError('TEMPO_CURVE_NATIVE_TIMESTAMP_TOLERANCE')
    frame=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster@index.matrices[node]
    point=frame.apply(x,y)
    return {'control_id':control['control_id'],'source_anchor':control['anchor'],
        'native_tstamp':str(actual),'expected_tstamp':_pair(expected),
        'tolerance':_pair(Fraction(1,10**9)),'point_px':list(point),'native_svg_id':node.get('data-id')}

def fragment_spans(source,engraving):
    """Clip exact source intervals to the declared complete system partition."""
    prefix=[Fraction(0)]
    for measure in source['measures']:prefix.append(prefix[-1]+_f(measure['duration']))
    controls={r['control_id']:r for r in source['time_controls'] if r['kind']=='tempo'}
    result=[]
    def at(value,base):
        for i in range(len(prefix)-1):
            if prefix[i]<=value<prefix[i+1]:return {**base,'measure_index':i+1,'onset':_pair(value-prefix[i])}
        raise ValueError('TEMPO_CURVE_FRAGMENT_TIME')
    for ramp in source['tempo_timeline']['ramps']:
        start,end=controls[ramp['start_control_id']]['anchor'],controls[ramp['end_control_id']]['anchor']
        a=prefix[start['measure_index']-1]+_f(start['onset']);b=prefix[end['measure_index']-1]+_f(end['onset'])
        count=0
        for layout in engraving['systems']:
            lo=prefix[min(layout['measure_numbers'])-1];hi=prefix[max(layout['measure_numbers'])]
            left,right=max(lo,a),min(hi,b)
            endpoint_only=lo==b and end['measure_index'] in layout['measure_numbers']
            if left>=right and not endpoint_only:continue
            count+=1
            result.append({'transition_id':ramp['transition_id'],'layout':layout,'fragment_index':count,
                'begins':left==a and not endpoint_only,
                'ends':right==b and end['measure_index'] in layout['measure_numbers'],
                'endpoint_only':endpoint_only,
                'source_start':dict(end) if endpoint_only else at(left,start),'source_end':at(right,end)})
    return result

def _staff(index,system,number):
    measures=[n for n in system.iter() if n.get('class')=='measure' and n.get('data-n')==str(number)]
    if len(measures)!=1:raise ValueError('TEMPO_CURVE_STAFF_MEASURE')
    staves=[n for n in measures[0] if n.get('class')=='staff' and n.get('data-n')=='1']
    if len(staves)!=1:raise ValueError('TEMPO_CURVE_UPPER_STAFF')
    return staves[0]

def _edge(index,staff,end,expected_lines=5):
    frame=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster
    lines=[s for s in index.descendant_shapes(staff) if index.parents[s.element] is staff]
    if len(lines)!=expected_lines or any(len(s.points)<2 for s in lines):raise ValueError('TEMPO_CURVE_DECLARED_STAFF_LINES')
    points=[[frame.apply(*p) for p in s.points] for s in lines]
    if any(max(p[1] for p in row)-min(p[1] for p in row)>1e-6 for row in points):raise ValueError('TEMPO_CURVE_HORIZONTAL_STAFF')
    xs=[(max if end else min)(p[0] for p in row) for row in points]
    if max(xs)-min(xs)>1e-6:raise ValueError('TEMPO_CURVE_STAFF_EDGE')
    return xs[0]

def _box(index,node):return envelope_for_shapes(index,index.descendant_shapes(node))['bbox_xyxy']

def _proposal(index,source,engraving):
    from .compact_text_lanes import _layouts,_systems,_staff_metrics,_translate,_transform,_baselines
    from score_data_generator.notation.tempo_timeline import validate_source
    validate_source(source);presentation=curve_presentation(source,engraving['page_layout'])
    page=_page(index,engraving,source=source)
    layouts=_layouts(index,engraving,source=source);systems=_systems(index,engraving,source=source)
    local={layout['system_id']:(node,layout) for node,layout in zip(systems,layouts,strict=True)}
    controls={r['control_id']:r for r in source['time_controls'] if r['kind']=='tempo'}
    ramps={r['transition_id']:r for r in source['tempo_timeline']['ramps']}
    inverse=PageFrames(index.root_viewbox,index.raster_size).svg_to_raster.inverse()
    fragments=[];labels=[]
    for row in fragment_spans(source,engraving):
        layout=row['layout']
        if layout['page_number']!=page:continue
        system,layout=local[layout['system_id']];ramp=ramps[row['transition_id']]
        first=_staff(index,system,min(layout['measure_numbers']));last=_staff(index,system,max(layout['measure_numbers']))
        _,top,space=_staff_metrics(index,system,min(layout['measure_numbers']),
            source=source,measure_numbers=layout['measure_numbers'])
        from score_data_generator.notation.text_lanes import presentation_staff_lines
        staff_id=next(s['staff_id'] for s in source['staves'] if str(s['number'])==first.get('data-n'))
        line_count=presentation_staff_lines(source,staff_id)
        start=native_anchor(index,controls[ramp['start_control_id']],source) if row['begins'] else None
        end=native_anchor(index,controls[ramp['end_control_id']],source) if row['ends'] else None
        x0=start['point_px'][0] if start else _edge(index,first,False,line_count)
        x1=end['point_px'][0] if end else _edge(index,last,True,line_count)
        boxes=[_box(index,n) for n in system.iter() if n.get('class') in {'tempo','harm'} and not index.hidden[n]]
        limit=min([top,*[box[1] for box in boxes]])-.75*space
        label=None;line_start=x0;y=limit-.25*space
        if row['begins']:
            nodes=[n for n in index.source_instances(row['transition_id']) if 'dir' in n.get('class','').split() and not index.hidden[n]]
            if len(nodes)!=1 or index.ancestor(nodes[0],'system') is not system:raise ValueError('TEMPO_CURVE_NATIVE_LABEL_OWNER')
            node=nodes[0];box=_box(index,node);dy=limit-box[3]
            if abs(dy)>12*space:raise ValueError('TEMPO_CURVE_LABEL_SHIFT_CAPACITY')
            transform=_translate(index,node,0.,dy)
            label={'transition_id':row['transition_id'],'original_bbox_px':box,'transform':transform,
                'applied_transform':_transform(transform),'source_shape_numbers':[s.shape_number for s in index.descendant_shapes(node)]}
            labels.append(label);line_start=max(x0,box[2]+.5*space)
            y=min(_baselines(index,node)[0]['line_px'][1]+dy,limit-.25*space)
        if presentation['content']=='text_and_extender' and x1<=line_start:raise ValueError('TEMPO_CURVE_EXTENDER_WIDTH_CAPACITY')
        attrs={'class':GROUP,'data-id':f"{source['score_id']}.p{page:03d}.{row['transition_id']}.f{row['fragment_index']:02d}",
            'data-transition-id':row['transition_id'],'data-start-control-id':ramp['start_control_id'],
            'data-end-control-id':ramp['end_control_id'],'data-fragment-index':str(row['fragment_index']),
            'data-begins':str(row['begins']).lower(),'data-ends':str(row['ends']).lower(),
            'data-endpoint-only':str(row['endpoint_only']).lower(),
            'data-page-number':str(page),'data-system-id':system.get('data-id'),'data-content':presentation['content'],
            'data-source-start':json.dumps(row['source_start'],sort_keys=True,separators=(',',':')),
            'data-source-end':json.dumps(row['source_end'],sort_keys=True,separators=(',',':')),
            'data-start-anchor-kind':'native_control' if start else 'staff_start',
            'data-end-anchor-kind':'native_control' if end else 'staff_end',
            'data-start-anchor-id':ramp['start_control_id'] if start else first.get('data-id'),
            'data-end-anchor-id':ramp['end_control_id'] if end else last.get('data-id')}
        line=None
        if presentation['content']=='text_and_extender':
            a,b=inverse.apply(line_start,y),inverse.apply(x1,y)
            line={'class':LINE,'x1':format(a[0],'.17g'),'y1':format(a[1],'.17g'),
                'x2':format(b[0],'.17g'),'y2':format(b[1],'.17g'),'stroke':'#000000','fill':'none',
                'stroke-width':format(.12*space*abs(inverse.a),'.17g'),'stroke-linecap':'butt','stroke-linejoin':'bevel'}
        fragments.append({'attrs':attrs,'line':line,'start_anchor':start,'end_anchor':end,
            'staff_space_px':space,'line_points_px':[[line_start,y],[x1,y]] if line is not None else None})
    return {'policy':presentation,'source_sha256':canonical_sha256(source),'engraving_sha256':canonical_sha256(engraving),
        'page_no':page,'labels':labels,'fragments':fragments,'scope':'ACTUAL_NATIVE_TIME_ANCHORS_AND_STAFF_EDGES_NOT_INFERRED_ATTACKS'}

def _apply(index,receipt):
    for label in receipt['labels']:
        nodes=[n for n in index.source_instances(label['transition_id']) if 'dir' in n.get('class','').split() and not index.hidden[n]]
        if len(nodes)!=1:raise ValueError('TEMPO_CURVE_LABEL_APPLY')
        nodes[0].set('transform',label['applied_transform'])
    for fragment in receipt['fragments']:
        group=ET.SubElement(index.root,SVG+'g',fragment['attrs'])
        if fragment['line'] is not None:ET.SubElement(group,SVG+'line',fragment['line'])
    index.root.set(RECEIPT,json.dumps(receipt,sort_keys=True,separators=(',',':')))

def capacity_bounds(index,source,engraving,rows,tempos):
    """Reserve actual proposed curve ink before the common system translation.

    This temporary tree uses the same primitive envelopes as final validation;
    no page bound, line clearance or native musical anchor is approximated.
    """
    if not curve_selected(source):return {}
    from .compact_text_lanes import _systems,_translate,_transform
    staged=_index(ET.tostring(index.root),index.raster_size)
    systems=_systems(staged,engraving,source=source)
    for system,row in zip(systems,rows,strict=True):
        for harmony in row['harmonies']:
            nodes=[n for n in staged.source_instances(harmony['harmony_id'])
                if 'harm' in n.get('class','').split() and not staged.hidden[n]]
            if len(nodes)!=1:raise ValueError('TEMPO_CURVE_CAPACITY_HARMONY_OWNER')
            nodes[0].set('transform',_transform(_translate(staged,nodes[0],0.,row['dy_px'])))
    for placement in tempos:
        nodes=[n for n in staged.source_instances(placement['control_id'])
            if 'tempo' in n.get('class','').split() and not staged.hidden[n]]
        if len(nodes)!=1:raise ValueError('TEMPO_CURVE_CAPACITY_POINT_OWNER')
        nodes[0].set('transform',_transform(_translate(staged,nodes[0],placement['dx_px'],placement['dy_px'])))
    staged=_index(ET.tostring(staged.root),index.raster_size)
    receipt=_proposal(staged,source,engraving)
    _apply(staged,receipt)
    staged=_index(ET.tostring(staged.root),index.raster_size)
    result={}
    for node in staged.elements:
        if GROUP not in node.get('class','').split():continue
        owner=node.get('data-system-id');boxes=result.setdefault(owner,[])
        if staged.descendant_shapes(node):boxes.append(_box(staged,node))
        if node.get('data-begins')=='true':
            labels=[n for n in staged.source_instances(node.get('data-transition-id'))
                if 'dir' in n.get('class','').split() and not staged.hidden[n]]
            if len(labels)!=1:raise ValueError('TEMPO_CURVE_CAPACITY_LABEL_OWNER')
            boxes.append(_box(staged,labels[0]))
    return result

def stripped_curve_index(index):
    """Restore only this adapter for independent earlier-stage replay."""
    raw=index.root.get(RECEIPT)
    if raw is None:return index
    receipt=json.loads(raw);restored=_index(ET.tostring(index.root),index.raster_size)
    for label in receipt['labels']:
        nodes=[n for n in restored.source_instances(label['transition_id']) if 'dir' in n.get('class','').split() and not restored.hidden[n]]
        if len(nodes)!=1 or nodes[0].get('transform')!=label['applied_transform']:raise ValueError('TEMPO_CURVE_LABEL_TRANSFORM')
        original=label['transform']['original_transform']
        if original is None:nodes[0].attrib.pop('transform',None)
        else:nodes[0].set('transform',original)
    for node in tuple(restored.root):
        if GROUP in node.get('class','').split():restored.root.remove(node)
    restored.root.attrib.pop(RECEIPT)
    return _index(ET.tostring(restored.root),index.raster_size)

def validate_tempo_curves(index,score,engraving):
    source=score.as_mapping() if hasattr(score,'as_mapping') else score
    mapping=engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    if not curve_selected(source):
        if index.root.get(RECEIPT) is not None or any(GROUP in n.get('class','').split() for n in index.elements):raise ValueError('TEMPO_CURVE_UNREQUESTED_INK')
        return None
    raw=index.root.get(RECEIPT)
    if raw is None:raise ValueError('TEMPO_CURVE_RECEIPT_REQUIRED')
    receipt=json.loads(raw);restored=stripped_curve_index(index)
    actual=_proposal(restored,source,mapping)
    if receipt!=actual:raise ValueError('TEMPO_CURVE_RECEIPT_RECOMPUTATION')
    groups=[n for n in index.elements if GROUP in n.get('class','').split()]
    if len(groups)!=len(actual['fragments']):raise ValueError('TEMPO_CURVE_FRAGMENT_COUNT')
    for node,row in zip(groups,actual['fragments'],strict=True):
        if node.attrib!=row['attrs'] or len(node)!=(row['line'] is not None):raise ValueError('TEMPO_CURVE_FRAGMENT_BYTES')
        if row['line'] is not None and (node[0].tag!=SVG+'line' or node[0].attrib!=row['line']):raise ValueError('TEMPO_CURVE_EXTENDER_BYTES')
    margin=mapping['page_layout']['margin_mm']*index.raster_size[1]/297
    for node in [*groups,*[n for label in actual['labels'] for n in index.source_instances(label['transition_id']) if 'dir' in n.get('class','').split() and not index.hidden[n]]]:
        shapes=index.descendant_shapes(node)
        if not shapes:continue
        box=_box(index,node)
        if box[0]<0 or box[2]>index.raster_size[0] or box[1]<margin-1e-6 or box[3]>index.raster_size[1]-margin+1e-6:
            raise ValueError('TEMPO_CURVE_PAGE_CAPACITY')
    return receipt

def finalize_tempo_curves(payload,score,engraving,raster_size=None):
    source=score.as_mapping() if hasattr(score,'as_mapping') else score
    if not curve_selected(source):return payload
    mapping=engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    index=_index(payload,raster_size)
    if index.root.get(RECEIPT) is not None:
        validate_tempo_curves(index,score,engraving);return payload
    _apply(index,_proposal(index,source,mapping))
    result=ET.tostring(index.root,encoding='utf-8',xml_declaration=True)
    validate_tempo_curves(_index(result,index.raster_size),score,engraving)
    return result
