"""Source hand assignment joined to actual clean pitch geometry and captured carriers."""
from math import dist, isfinite

from .contract import require
from .grouped_graph import _ratio


def validate_clean_layout(semantic, visual, staff):
    """Recompute staff position; serialized producer PASS is never authority."""
    from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    from .grammar_plan import _active
    grouped = grouped_meter_selected(semantic)
    events = {e['event_id']:e for e in semantic['events']}
    tones = {n['note_id']:(e,n) for e in semantic['events'] for n in e['notes']}
    surfaces = [StaffSurface(**s) for s in staff['surfaces']]
    objects = {o['visual_id']:o for o in visual['objects']}
    aligned = staff['notehead_staff_alignment']
    require(visual['coordinate_space'] == 'CLEAN_PX' and staff['coordinate_space'] == 'RASTER_PIXEL'
        and visual['page_no'] == 1 and len(aligned) == len(tones)
        and {r['tone_id'] for r in aligned} == set(tones), 'PIANO_LAYOUT_ACTUAL_HEADS')
    for r in aligned:
        e,n = tones[r['tone_id']]
        obj = objects.get(r['visual_id'])
        require(obj is not None and obj['class_key'].startswith('notehead_')
            and obj['tone_ids'] == [n['note_id']] and obj['semantic_event_ids'] == [e['event_id']],
            'PIANO_LAYOUT_ACTUAL_HEAD_OWNER')
        for key in ('voice_id','semantic_staff_id','display_staff_id'):
            require(r.get(key) == obj.get(key) == e[key], 'PIANO_LAYOUT_ACTUAL_OWNER')
        require(r['event_id'] == e['event_id'], 'PIANO_LAYOUT_ACTUAL_EVENT')
        box = obj['geometry']['bbox_xyxy']
        center = ((box[0]+box[2])/2, (box[1]+box[3])/2)
        require(all(isfinite(x) for x in center) and dist(center,r['center_px']) <= 1e-6,
            'PIANO_LAYOUT_ACTUAL_CENTER')
        matches = [s for s in surfaces if s.display_staff_id == e['display_staff_id']
            and r['measure_id'] in s.source_measure_ids and s.system_id == r['system_id']]
        require(len(matches) == 1 and matches[0].line_count == 5, 'PIANO_LAYOUT_PHYSICAL_STAFF')
        coordinate = staff_coordinate(matches[0],center,stationary_endpoints_only=True)
        require(coordinate['status'] == 'VALID', 'PIANO_LAYOUT_STAFF_COORDINATE')
        state = _active(semantic['state_timeline'],e['display_staff_id'],e['measure_index'],_ratio(e['onset']))
        # Independent diatonic arithmetic: G4/F3/C4 at the declared clef line.
        anchor = {'G':32,'F':24,'C':28}[state['clef_shape']]
        middle = anchor + 4 - 2*(state['clef_line']-1)
        pitch = n['written_pitch']
        expected = pitch['octave']*7 + 'cdefgab'.index(pitch['step']) - middle
        error = abs(coordinate['continuous_staff_step_above_center']-expected)/2
        require(error <= .15, 'PIANO_LAYOUT_ACTUAL_PITCH_GEOMETRY')
    for e in events.values():
        if e['notes']:
            continue
        rest_class = 'rest_' + str(e['notated_duration']['base']) if grouped else 'rest_8'
        rests = [o for o in objects.values() if o['class_key'] == rest_class and o['semantic_event_ids'] == [e['event_id']]
            and all(o.get(k) == e[k] for k in ('voice_id','semantic_staff_id','display_staff_id'))
            ]
        require(len(rests) == 1, 'PIANO_LAYOUT_ACTUAL_REST')
        box = rests[0]['geometry']['bbox_xyxy']
        bass = next(v['voice_id'] for v in semantic['voices'] if v['role'] == 'bass')
        for obj in objects.values():
            if obj.get('voice_id') != bass or not obj['class_key'].startswith(('notehead_', 'stem', 'flag')):
                continue
            other = obj['geometry']['bbox_xyxy']
            require(box[2] <= other[0] or other[2] <= box[0] or box[3] <= other[1] or other[3] <= box[1],
                'PIANO_LAYOUT_REST_BASS_CLEARANCE')
    for beam in (r for r in semantic['relations'] if r['kind'] == 'beam'):
        actual = [r for r in visual['relations'] if r['relation_id'] == beam['relation_id']]
        require(len(actual) == 1 and actual[0]['event_ids'] == beam['event_ids']
            and actual[0]['voice_id'] == beam['voice_id'] and actual[0]['semantic_staff_id'] == beam['staff_id']
            and actual[0]['fragments'] and all(f['shape_numbers'] for f in actual[0]['fragments']),
            'PIANO_LAYOUT_ACTUAL_BEAM')


def validate_layout_sample(dataset, row, semantic, visual, staff, transform, read_json, *, capture_map=None):
    if 'piano_layout' not in semantic:
        return
    clean_row = dataset.by_id[row['clean_parent_id']]
    clean_visual = read_json(clean_row['roles']['visual'])
    clean_visual = clean_visual.get('visual_truth',clean_visual)
    clean_staff = read_json(clean_row['roles']['staff_truth'])
    clean_staff = clean_staff.get('staff_truth',clean_staff)
    validate_clean_layout(semantic,clean_visual,clean_staff)
    if transform is None:
        return
    from .primitive_transport import PrimitiveTransport
    transport = PrimitiveTransport(transform['transform'],page_map=capture_map)
    def carrier(o):
        return o['class_key'].startswith(('notehead_', 'rest_'))
    before = {o['visual_id']:o for o in clean_visual['objects'] if carrier(o)}
    after = {o['visual_id']:o for o in visual['objects'] if carrier(o)}
    require(set(before) == set(after), 'PIANO_LAYOUT_CAPTURE_CARRIERS')
    for identity, original in before.items():
        child = after[identity]
        for key in ('class_key','voice_id','semantic_staff_id','display_staff_id','semantic_event_ids','tone_ids'):
            require(child.get(key) == original.get(key), 'PIANO_LAYOUT_CAPTURE_OWNER')
        transport.validate(original['geometry'],child['geometry'],prefix='PIANO_LAYOUT_CAPTURE')
    expected = {r['tone_id']:r for r in clean_staff['notehead_staff_alignment']}
    actual = staff['notehead_staff_alignment']
    require(len(actual) == len(expected) and {r['tone_id'] for r in actual} == set(expected),
        'PIANO_LAYOUT_CAPTURE_HEADS')
    for r in actual:
        original = expected[r['tone_id']]
        require(r['clean_center_px'] == original['center_px']
            and all(r.get(k) == original.get(k) for k in ('event_id','voice_id','semantic_staff_id','display_staff_id')),
            'PIANO_LAYOUT_CAPTURE_CLEAN_REFERENCE')
