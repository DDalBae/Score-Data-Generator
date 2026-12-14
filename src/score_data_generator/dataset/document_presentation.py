"""Independent common print-selection joins over actual packaged graphs."""
from .contract import require
from score_data_generator.notation.document_presentation import binding, selected, tempo_projection, curve_selected

def validate_binding(semantic,visual,alignment,engraving):
    expected=binding(semantic,engraving) if engraving is not None else None
    if expected is None:
        require('document_presentation' not in visual and 'document_presentation' not in alignment,
            'DOCUMENT_PRESENTATION_UNREQUESTED_RECEIPT')
        return None
    require(visual.get('document_presentation')==alignment.get('document_presentation')==expected,
        'DOCUMENT_PRESENTATION_RECEIPT_BINDING')
    return expected

def staff_start(staff,staff_id,system_id,*,source=None):
    """Actual five line endpoint x, excluding conservative stroke envelopes."""
    from math import isfinite
    surfaces=[s for s in staff.get('surfaces',()) if s.get('display_staff_id')==staff_id and s.get('system_id')==system_id]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    count=presentation_staff_lines(source,staff_id)
    require(len(surfaces)==1 and surfaces[0].get('line_count')==count,'DOCUMENT_PRESENTATION_ACTUAL_STAFF')
    curves=surfaces[0].get('ordered_line_curves_px')
    require(type(curves) in (list,tuple) and len(curves)==count,'DOCUMENT_PRESENTATION_STAFF_LINES')
    starts=[]
    for curve in curves:
        require(type(curve) in (list,tuple) and len(curve)>=2
            and all(type(p) in (list,tuple) and len(p)==2 and all(type(v) in (int,float) and isfinite(v) for v in p) for p in curve),
            'DOCUMENT_PRESENTATION_STAFF_LINES')
        require(max(p[1] for p in curve)-min(p[1] for p in curve)<=1e-6,'DOCUMENT_PRESENTATION_HORIZONTAL_STAFF')
        starts.append(min(p[0] for p in curve))
    require(max(starts)-min(starts)<=1e-6,'DOCUMENT_PRESENTATION_STAFF_START_MISMATCH')
    return starts[0]

def staff_anchor_id(staff,staff_id,system_id,measure_id):
    surfaces=[s for s in staff.get('surfaces',()) if s.get('display_staff_id')==staff_id and s.get('system_id')==system_id]
    require(len(surfaces)==1,'DOCUMENT_PRESENTATION_ACTUAL_STAFF')
    ids=surfaces[0].get('source_staff_group_ids');measures=surfaces[0].get('source_measure_ids')
    require(type(ids) is list and type(measures) is list and len(ids)==len(measures)>0
        and all(type(v) is str and bool(v) for v in ids+measures) and len(set(ids))==len(ids),
        'DOCUMENT_PRESENTATION_STAFF_INSTANCE_BINDING')
    matches=[identity for identity,measure in zip(ids,measures) if measure==measure_id]
    require(len(matches)==1,'DOCUMENT_PRESENTATION_INITIAL_STAFF_INSTANCE')
    return matches[0]


def bar_start(visual, staff, staff_id, system_id, measure_id, measure_number,*,source=None):
    """Opening boundary from the five actual native staff-line primitives.

    The surface joins the native staff instance to its semantic measure; the
    independently packaged primitive endpoints supply x, without ink envelopes.
    """
    from math import isfinite
    owner = staff_anchor_id(staff, staff_id, system_id, measure_id)
    lines = [o for o in visual.get('objects', ()) if o.get('class_key') == 'staff_line'
        and o.get('display_staff_id') == staff_id and o.get('system_id') == system_id
        and o.get('measure_id') == measure_id]
    from score_data_generator.notation.text_lanes import presentation_staff_lines
    count=presentation_staff_lines(source,staff_id)
    require(bool(lines) and (count!=5 or len(lines)==5), 'DOCUMENT_PRESENTATION_BAR_STAFF_LINES')
    starts, ys = [], []
    for line in lines:
        # Compact adds an independent obstacle inventory. Ordinary chord-OFF
        # extraction retains the same staff instance without that extra field.
        require(line.get('source_svg_id') == owner
            and line.get('native_obstacle_owner_id', owner) == owner
            and line.get('measure_number') == measure_number
            and line.get('page_id') == visual.get('page_id'), 'DOCUMENT_PRESENTATION_BAR_STAFF_OWNER')
        geometry = line.get('geometry', {})
        points = geometry.get('points')
        require(geometry.get('kind') == 'polyline' and geometry.get('frame') == 'CLEAN_PX'
            and type(points) is list and len(points) >= 2
            and all(type(p) is list and len(p) == 2
                and all(type(v) in (int, float) and isfinite(v) for v in p) for p in points),
            'DOCUMENT_PRESENTATION_BAR_STAFF_GEOMETRY')
        require(max(p[1] for p in points)-min(p[1] for p in points) <= 1e-6
            and max(p[0] for p in points) > min(p[0] for p in points),
            'DOCUMENT_PRESENTATION_BAR_HORIZONTAL_STAFF')
        starts.append(min(p[0] for p in points)); ys.append(points[0][1])
    if count!=5:
        axes={}
        for x,y in zip(starts,ys):axes[y]=min(x,axes.get(y,x))
        starts=list(axes.values())
    require(max(starts)-min(starts) <= 1e-6 and len(set(ys)) == count,
        'DOCUMENT_PRESENTATION_BAR_START_MISMATCH')
    return starts[0], owner

def load_document_presentation(dataset,row,render,semantic,visual,alignment,transform,read_json,*,capture_map=None):
    from .page_policy import selected_page_policy,validate_page_engraving
    policy=selected_page_policy(dataset.parents[row['parent_id']],row.get('view_id')) or {}
    if not selected({'page_layout':policy}) and not curve_selected(semantic):
        validate_binding(semantic,visual,alignment,None);return None
    require('engraving' in render,'DOCUMENT_PRESENTATION_ENGRAVING_REQUIRED')
    engraving=read_json(render['engraving'])
    require(engraving.get('page_layout')==policy,'DOCUMENT_PRESENTATION_PARENT_VIEW_POLICY')
    validate_page_engraving(policy,engraving,semantic,render)
    receipt=validate_binding(semantic,visual,alignment,engraving)
    clean=dataset.by_id[row['clean_parent_id']]
    require(clean['clean_parent_id']==clean['sample_id'] and clean['coordinate_frame']=='CLEAN_PX'
        and all(clean.get(key)==row.get(key) for key in ('parent_id','font_id','page_id','page_no','view_id','split','split_family')),
        'DOCUMENT_PRESENTATION_CLEAN_LINEAGE')
    cv=read_json(clean['roles']['visual']);cv=cv.get('visual_truth',cv)
    ca=read_json(clean['roles']['alignment'])
    require(validate_binding(semantic,cv,ca,engraving)==receipt,'DOCUMENT_PRESENTATION_CLEAN_BINDING')
    observations=[]
    if 'part_label_display' in policy:
        from .part_labels import validate_label_membership, single_line_staff_required
        unit_context={}
        if single_line_staff_required(semantic):
            unit_context["staff"]=read_json(clean["roles"]["staff_truth"])
        observations=validate_label_membership(semantic,engraving,cv,ca,**unit_context)
        if (semantic.get('view_projection') or {}).get('kind') == 'compact_satb':
            from .compact_satb import validate_compact_label_mei
            validate_compact_label_mei(semantic, dataset.payload(render['mei']), policy['part_label_display'])
        # The existing label consumer replays the same real regions/fragments.
        if transform is not None:
            from .primitive_transport import PrimitiveTransport
            replay=PrimitiveTransport(transform['transform'],page_map=capture_map)
            for key,identity in (('text_regions','region_id'),):
                before_rows=[r for r in cv[key] if r.get('role')=='instrument_label']
                after_rows=[r for r in visual[key] if r.get('role')=='instrument_label']
                before={r[identity]:r for r in before_rows}
                after={r[identity]:r for r in after_rows}
                require(len(before)==len(before_rows) and len(after)==len(after_rows),'DOCUMENT_PRESENTATION_CAPTURE_DUPLICATE_REGION')
                require(before.keys()==after.keys(),'DOCUMENT_PRESENTATION_CAPTURE_LABEL_MEMBERSHIP')
                for name,original in before.items():
                    child=after[name]
                    require({k:v for k,v in child.items() if k not in {'geometry','baseline'}}
                        =={k:v for k,v in original.items() if k not in {'geometry','baseline'}},'DOCUMENT_PRESENTATION_CAPTURE_LABEL_OWNER')
                    replay.validate(original['geometry'],child['geometry'],prefix='DOCUMENT_PRESENTATION_LABEL')
                    replay.validate(original['baseline'],child['baseline'],prefix='DOCUMENT_PRESENTATION_LABEL_BASELINE')
            before=[r['labels'] for g in cv['staff_groups'] for r in g['fragments']]
            after=[r['labels'] for g in visual['staff_groups'] for r in g['fragments']]
            require(len(before)==len(after) and all(len(a)==len(b) for a,b in zip(before,after)),
                'DOCUMENT_PRESENTATION_CAPTURE_LABEL_COUNT')
            for a,b in zip(before,after):
                for original,child in zip(a,b):
                    require({k:v for k,v in original.items() if k not in {'geometry','baseline'}}
                        =={k:v for k,v in child.items() if k not in {'geometry','baseline'}},'DOCUMENT_PRESENTATION_CAPTURE_LABEL_OWNER')
                    replay.validate(original['geometry'],child['geometry'],prefix='DOCUMENT_PRESENTATION_FRAGMENT')
                    if 'baseline' in original:
                        require('baseline' in child,'DOCUMENT_PRESENTATION_FRAGMENT_BASELINE_REQUIRED')
                        replay.validate(original['baseline'],child['baseline'],prefix='DOCUMENT_PRESENTATION_FRAGMENT_BASELINE')
                    else:
                        require('baseline' not in child,'DOCUMENT_PRESENTATION_FRAGMENT_BASELINE_UNREQUESTED')
    tempo=None
    tempos=None
    if 'tempo_presentation' in policy:
        controls=semantic.get('time_controls',())
        from score_data_generator.notation.role_motion import selected as role_selected
        if role_selected(semantic.get('score_variation')):
            controls=[c for c in controls if c['kind']=='tempo']
        if policy['tempo_presentation']['policy_id'] == 'anchored-tempo-presentation-v1':
            from .tempo_curve import validate_curve_source, timing_projection
            validate_curve_source(semantic)
            controls=[c for c in controls if c['kind']=='tempo']
            tempos=[tempo_projection(control,policy) for control in controls]
        elif policy['tempo_presentation']['policy_id'] in {'system-start-tempo-presentation-v1', 'bar-anchored-tempo-presentation-v1'}:
            from score_data_generator.notation.tempo_timeline import validate_source,timing_projection
            validate_source(semantic)
            bar = policy['tempo_presentation']['policy_id'] == 'bar-anchored-tempo-presentation-v1'
            require(2 <= len(controls) <= 3 if bar else len(controls)==2,'DOCUMENT_PRESENTATION_TWO_TEMPOS')
            starts={m for s in engraving['systems'] for m in (s['measure_numbers'] if bar else s['measure_numbers'][:1])}
            require(all(c['anchor']['measure_index'] in starts for c in controls),
                'DOCUMENT_PRESENTATION_TEMPO_SYSTEM_START')
            tempos=[tempo_projection(control,policy) for control in controls]
        else:
            require(len(controls)==1,'DOCUMENT_PRESENTATION_SINGLE_TEMPO')
        tempo=tempo_projection(controls[0],policy)
    return {**receipt,'status':'ACTUAL_SELECTED_PRINT_PROJECTION_VERIFIED','clean_parent_id':row['clean_parent_id'],
        'label_observations':observations,
        'actual_printed_label_count':sum(r.get('role')=='instrument_label' for r in visual.get('text_regions',())),
        'actual_printed_leaf_label_count':sum('shape_count' in r for r in observations),
        'tempo_projection':tempo,'capture_replayed':transform is not None,
        **({'tempo_projections':tempos,'tempo_timing':timing_projection(semantic)} if tempos is not None else {}),
        'exact_visible_ink':'NOT_COMPUTED','recognition':'NOT_COMPUTED'}
