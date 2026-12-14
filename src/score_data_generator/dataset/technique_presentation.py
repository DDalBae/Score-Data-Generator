"""Portable source/selection/actual geometry binding for explicit text motion."""
from statistics import median
from math import isfinite
from .contract import require
from .text_lanes import _box, _union, _close
from score_data_generator.notation.technique_presentation import TechniqueText, POLICY, CORRIDOR_POLICY

def validate_clean(source, policy, visual, alignment, staff, *, engraving=None):
    selected=policy.get('technique_text')
    if selected is None:
        require('technique_text_layout' not in visual and 'technique_text_layout' not in alignment,
            'TECHNIQUE_TEXT_UNSELECTED')
        return
    require(selected==TechniqueText.from_mapping(selected).as_mapping(),'TECHNIQUE_TEXT_POLICY_BINDING')
    from score_data_generator.notation.technique_presentation import direction_controls
    states=direction_controls(source)
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    if local is None and engraving is not None:
        local = {n for s in engraving['systems'] if s['page_number'] == visual.get('page_no')
            for n in s['measure_numbers']}
        require(bool(local), 'TECHNIQUE_TEXT_PAGE_MEASURES')
    require(bool(states) or (local is not None and source.get('view_projection') is not None),'TECHNIQUE_TEXT_SOURCE_REQUIRED')
    if local is not None:
        states={i:s for i,s in states.items() if s['anchor']['measure_index'] in local}
    controls={c['control_id']:c for c in source['time_controls']}
    receipts=visual.get('technique_text_layout', [] if local is not None and not states else None)
    require(type(receipts) is list and receipts==alignment.get('technique_text_layout', [] if local is not None and not states else None)
        and len({r['control_id'] for r in receipts})==len(receipts)
        and {r['control_id'] for r in receipts}==set(states),'TECHNIQUE_TEXT_RECEIPTS')
    for r in receipts:
        require(r.get('policy_id')==selected['policy_id'] and r.get('control_id') in states,'TECHNIQUE_TEXT_RECEIPT_OWNER')
        state=states[r['control_id']];control=controls[r['control_id']];a=state['anchor']
        require(all(r[k]==a[k] for k in ('part_id','staff_id','measure_index'))
            and control['anchor']==a and control['kind']=='expression','TECHNIQUE_TEXT_TIME_STAFF')
        texts=[t for t in visual['text_regions'] if t.get('source_svg_id')==r['control_id']]
        require(len(texts)==1 and texts[0]['text']==control['text']
            and texts[0]['time_anchor']==a,'TECHNIQUE_TEXT_WORD_OWNER')
        actual=_box(texts[0]['geometry']['bbox_xyxy']);before=_box(r['original_bbox_clean_px'])
        require(_close(actual,_box(r['final_bbox_clean_px'])),'TECHNIQUE_TEXT_ACTUAL_BOX')
        surfaces=[s for s in staff['surfaces'] if s['display_staff_id']==a['staff_id']
            and s['system_id']==texts[0]['system_id']]
        require(len(surfaces)==1,'TECHNIQUE_TEXT_OWNED_SURFACE')
        surface=surfaces[0];space=median(v for _,v in surface['local_spacing_px'])
        direction=1 if control['placement']=='above' else -1
        edge=(min if direction==1 else max)(p[1] for line in surface['ordered_line_curves_px'] for p in line)
        amount=r['shift_staff_spaces'];shift=r['shift_px']
        allowed = (type(amount) in (int,float) and isfinite(amount) and 0 <= amount <= 4
            and (selected['policy_id'] == CORRIDOR_POLICY or amount in tuple(n/2 for n in range(9))))
        require(allowed
            and abs(r['staff_space_px']-space)<=1e-6 and abs(r['own_edge_clean_px']-edge)<=1e-6
            and abs(shift-direction*amount*space)<=1e-6
            and _close(actual,[before[0],before[1]+shift,before[2],before[3]+shift]),'TECHNIQUE_TEXT_BOUNDED_RIGID_MOTION')
        margin=policy['margin_mm']*visual['raster_size'][0]/210
        require(abs(margin-r['margin_px'])<=1e-6 and actual[0]>=margin and actual[2]<=visual['raster_size'][0]-margin
            and actual[1]>=margin and actual[3]<=visual['raster_size'][1]-margin
            and (actual[3]<=edge-.5*space if direction==1 else actual[1]>=edge+.5*space),
            'TECHNIQUE_TEXT_OWN_STAFF_PAGE_CLEARANCE')
        # Only moved text gets this additional conservative envelope test.
        # Unchanged native text retains the actual-contour publication gate:
        # a long hairpin's union box is not its occupied ink.
        if amount == 0:
            continue
        # Actual moved text cannot overlap another envelope or staff line.
        obstacles=[o['geometry']['bbox_xyxy'] for o in visual['objects'] if o.get('source_svg_id')!=r['control_id']
            and o.get('geometry',{}).get('bbox_xyxy') is not None]
        obstacles += [t['geometry']['bbox_xyxy'] for t in visual['text_regions'] if t.get('source_svg_id')!=r['control_id']]
        for s in staff['surfaces']:
            for line in s['ordered_line_curves_px']:
                obstacles.append([min(p[0] for p in line),min(p[1] for p in line)-.025*space,
                    max(p[0] for p in line),max(p[1] for p in line)+.025*space])
        require(not any(max(actual[0],b[0])<min(actual[2],b[2]) and max(actual[1],b[1])<min(actual[3],b[3])
            for b in obstacles),'TECHNIQUE_TEXT_ACTUAL_OBSTACLE_CLEARANCE')

def load(dataset,row,render,source,visual,alignment,read_json):
    from .page_policy import selected_page_policy
    policy=selected_page_policy(dataset.parents[row['parent_id']],row.get('view_id')) or {}
    if 'technique_text' not in policy:
        require('technique_text_layout' not in visual and 'technique_text_layout' not in alignment,'TECHNIQUE_TEXT_UNSELECTED')
        return
    engraving=read_json(render['engraving'])
    require(engraving['page_layout']==policy,'TECHNIQUE_TEXT_RENDER_SELECTION')
    clean=dataset.by_id[row['clean_parent_id']]
    cv=read_json(clean['roles']['visual']);cv=cv.get('visual_truth',cv)
    cs=read_json(clean['roles']['staff_truth']);cs=cs.get('staff_truth',cs)
    validate_clean(source,policy,cv,alignment,cs,engraving=engraving)
    require(visual.get('technique_text_layout')==cv.get('technique_text_layout'),'TECHNIQUE_TEXT_CLEAN_RECEIPT')
    # Existing grouped time-control reader verifies every final child fragment
    # with the selected capture map; this additional receipt stays CLEAN_PX.
