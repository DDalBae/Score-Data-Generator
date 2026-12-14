"""Alternative pitch and ledger alignment against actual auxiliary surfaces."""
from dataclasses import asdict, replace

from .staff import staff_coordinate
from .pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES
from .register_domain import check_page_geometry, check_neighbor_staff_core


def check_body_brace_ownership(visual, surfaces):
    """A body brace cannot acquire an auxiliary staff as another body member."""
    for group in visual.get('staff_groups',[]):
        if group['symbol']!='brace':continue
        for fragment in group['fragments']:
            owned=[s for s in surfaces if s.system_id==fragment['system_id']
                and s.display_staff_id in group['descendant_staff_ids']]
            if not owned:raise ValueError('OSSIA_BODY_BRACE_STAFF_MISSING')
            space=max(v for s in owned for _,v in s.local_spacing_px)
            ys=[y for s in owned for curve in s.ordered_line_curves_px for _,y in curve]
            box=fragment['geometry']['bbox_xyxy']
            if abs(box[1]-min(ys))>space or abs(box[3]-max(ys))>space:
                raise ValueError('OSSIA_BODY_BRACE_AUXILIARY_MEMBERSHIP')
    for obj in visual['objects']:
        if obj['class_key']!='system_connector':continue
        owned=[s for s in surfaces if s.system_id==obj['system_id']
            and not s.display_staff_id.startswith('ossia_')]
        ys=[y for s in owned for curve in s.ordered_line_curves_px for _,y in curve]
        actual=[y for _,y in obj['geometry']['points']]
        if not ys or abs(min(actual)-min(ys))>1e-5 or abs(max(actual)-max(ys))>1e-5:
            raise ValueError('OSSIA_BODY_CONNECTOR_AUXILIARY_MEMBERSHIP')


def align_ossia_ink(score, visual, surfaces, raster_size):
    from score_data_generator.core.notation import notation_context
    from .ledger_alignment import align_ledger_ink
    from score_data_generator.visual.ossia import require
    check_body_brace_ownership(visual,surfaces)
    objects={o['visual_id']:o for o in visual['objects']}
    aligned=[]
    for row in visual['ossias']:
        window=next(w for w in score.ossia_plan.windows if w.window_id==row['window_id'])
        alt=next(a for a in window.alternatives if a.alternative_id==row['alternative_id'])
        by_event={e.event_id:e for e in alt.events}
        excerpt=replace(score,events=alt.events,relations=alt.relations,ossia_plan=None)
        for fragment in row['events']:
            event=by_event[fragment['event_id']]
            physical=[s for s in surfaces if s.display_staff_id==fragment['display_staff_id']
                and s.system_id==fragment['system_id'] and fragment['measure_id'] in s.source_measure_ids]
            require(len(physical)==1,'ALTERNATIVE_SURFACE_OWNER')
            surface=physical[0]
            for note,head in zip(event.notes,fragment['notes'],strict=True):
                obj=objects[head['visual_id']];center=tuple(head['center_px'])
                coordinate=staff_coordinate(surface,center,stationary_endpoints_only=True)
                context=notation_context(excerpt,event)
                expected=expected_staff_step(asdict(note.written_pitch),context)
                require(coordinate['status']=='VALID','ALTERNATIVE_STAFF_COORDINATE')
                observed=coordinate['continuous_staff_step_above_center'];error=abs(observed-expected)/2
                require(error<=PITCH_TOLERANCE_STAFF_SPACES,'ALTERNATIVE_PITCH_GEOMETRY')
                check_page_geometry(obj['geometry'],raster_size,note.note_id)
                ownership=check_neighbor_staff_core(center,surface,surfaces,identity=note.note_id)
                aligned.append({'tone_id':note.note_id,'note_id':note.note_id,'event_id':event.event_id,
                    'source_event_id':event.source_event_id,'visual_id':head['visual_id'],'center_px':list(center),
                    'voice_id':event.voice_id,'semantic_staff_id':event.semantic_staff_id,
                    'display_staff_id':fragment['display_staff_id'],'measure_id':fragment['measure_id'],
                    'page_id':fragment['page_id'],'system_id':fragment['system_id'],
                    'physical_system_id':surface.system_id,'staff_coordinate':coordinate,
                    'owner_kind':'ossia_alternative','ossia_window_id':window.window_id,
                    'ossia_alternative_id':alt.alternative_id,'ownership_geometry':ownership,
                    'pitch_geometry':{'status':'PASSED','expected_staff_step':expected,
                        'observed_staff_step':observed,'error_staff_spaces':error,
                        'tolerance_staff_spaces':PITCH_TOLERANCE_STAFF_SPACES,
                        'written_pitch':asdict(note.written_pitch),'notation_context':context,
                        'basis':'actual_auxiliary_notehead_and_staff_lines'}})
    # The ordinary ledger proof needs explicit note IDs, which remain in the
    # alternative namespace in the persisted visual graph.
    ledger_objects=[]
    for obj in objects.values():
        if obj.get('owner_kind')=='ossia_alternative':
            ledger_objects.append({**obj,'tone_ids':[obj['alternative_note_id']] if obj.get('alternative_note_id') else [],
                'semantic_event_ids':[obj['alternative_event_id']] if obj.get('alternative_event_id') else []})
    ledger=align_ledger_ink({**visual,'objects':ledger_objects},aligned,surfaces,raster_size,
        tolerance_staff_spaces=PITCH_TOLERANCE_STAFF_SPACES)
    return {'ossia_notehead_staff_alignment':aligned,'ossia_ledger_alignment':ledger}
