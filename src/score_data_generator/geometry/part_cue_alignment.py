"""Measured cue pitch and ledger ink, separate from performed target tones."""
from dataclasses import replace
from fractions import Fraction
from copy import deepcopy

from .staff import staff_coordinate
from .ledger_alignment import ledger_steps
from .register_domain import check_page_geometry


def _require(condition, code):
    if not condition:
        raise ValueError('CUE_' + code)


def _fraction(value):
    return Fraction(value['numerator'], value['denominator']) if type(value) is dict else Fraction(*value)


def align_cue_ink(source, visual, surfaces, raster_size):
    """Use the same physical surfaces with a cue-only expected-pitch query tube."""
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    plan = (source.get('view_projection') or {}).get('cue_overlay')
    if plan is None:
        _require(not visual.get('cues') and not any(o.get('owner_kind') == 'printed_reference'
            for o in visual['objects']), 'UNREQUESTED_STAFF_REFERENCE')
        return None
    from .pitch_alignment import expected_staff_step, PITCH_TOLERANCE_STAFF_SPACES
    objects = {o['visual_id']: o for o in visual['objects']}
    page_measures = {m for s in surfaces for m in s.source_measure_ids}
    expected_ids = {n['cue_note_id'] for w in plan['windows'] for e in w['events']
        if e['measure_id'] in page_measures for n in e['notes']}
    aligned, domains, seen = [], {}, set()
    for window in visual.get('cues', ()):
        for event in window['events']:
            states = [s for s in source['state_timeline'] if s['staff_id'] == plan['target_staff_id']
                and (s['measure_index'], _fraction(s.get('onset', [0, 1])))
                <= (event['measure_index'], _fraction(event['onset']))]
            _require(bool(states), 'TARGET_NOTATION_STATE')
            state = max(states, key=lambda s: (s['measure_index'], _fraction(s.get('onset', [0, 1]))))
            _require(state['state_id'] == event['target_state_id'], 'TARGET_STATE_BINDING')
            context = {'display_staff_id': plan['target_staff_id'], 'clef_shape': state['clef_shape'],
                'clef_line': state['clef_line'], 'key_fifths': state['key_fifths'],
                'written_pitch_is_display_pitch': True}
            notes = {n['cue_note_id']: n for n in event['notes']}
            for fragment in event['fragments']:
                candidates = [s for s in surfaces if s.display_staff_id == plan['target_staff_id']
                    and s.system_id == fragment['system_id'] and event['measure_id'] in s.source_measure_ids]
                _require(len(candidates) == 1, 'PHYSICAL_STAFF_OWNER')
                surface = candidates[0]
                for actual in fragment['notes']:
                    identity = actual['cue_note_id']
                    _require(identity in notes and identity not in seen, 'ACTUAL_HEAD_MEMBERSHIP')
                    seen.add(identity)
                    expected = expected_staff_step(notes[identity]['written_pitch'], context)
                    bound = max(surface.valid_normal_distance_px,
                        (abs(expected) / 2 + 1) * max(p[1] for p in surface.local_spacing_px))
                    query = replace(surface, valid_normal_distance_px=bound)
                    domains[surface.surface_id] = max(domains.get(surface.surface_id, 0), bound)
                    coordinate = staff_coordinate(query, tuple(actual['center_px']), stationary_endpoints_only=True)
                    _require(coordinate.get('status') == 'VALID', 'HEAD_STAFF_COORDINATE')
                    observed = coordinate['continuous_staff_step_above_center']
                    error = abs(observed - expected) / 2
                    _require(error <= PITCH_TOLERANCE_STAFF_SPACES, 'HEAD_PITCH_GEOMETRY')
                    obj = objects.get(actual['visual_id'])
                    _require(obj is not None and obj.get('owner_kind') == 'printed_reference'
                        and obj.get('cue_note_id') == identity and obj['class_key'].startswith('notehead_')
                        and obj['semantic_event_ids'] == obj['tone_ids'] == [], 'HEAD_OBJECT_LINK')
                    box = obj['geometry']['bbox_xyxy']
                    _require(actual['center_px'] == [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], 'HEAD_ACTUAL_CENTER')
                    check_page_geometry(obj['geometry'], raster_size, identity)
                    aligned.append({**deepcopy(actual), 'cue_event_id': event['cue_event_id'],
                        'page_id': fragment['page_id'], 'system_id': fragment['system_id'],
                        'measure_id': event['measure_id'], 'display_staff_id': plan['target_staff_id'],
                        'staff_coordinate': coordinate, 'query_valid_normal_distance_px': bound,
                        'pitch_geometry': {'status': 'PASSED', 'expected_staff_step': expected,
                            'observed_staff_step': observed, 'error_staff_spaces': error,
                            'tolerance_staff_spaces': PITCH_TOLERANCE_STAFF_SPACES,
                            'written_pitch': deepcopy(notes[identity]['written_pitch']), 'notation_context': context,
                            'basis': 'actual_reference_head_and_target_display_clef'}})
    _require(seen == expected_ids, 'ALL_REFERENCE_HEADS_MEASURED')
    by_note = {n['cue_note_id']: n for n in aligned}
    ink, used = [], set()
    for obj in visual['objects']:
        if obj.get('owner_kind') != 'printed_reference' or obj['class_key'] != 'ledger_line':
            continue
        identity = obj.get('cue_note_id')
        _require(identity in by_note, 'LEDGER_REFERENCE_OWNER')
        note = by_note[identity]
        matches = [s for s in surfaces if s.surface_id == note['staff_coordinate']['staff_surface_id']]
        _require(len(matches) == 1 and all(obj[k] == note[k] for k in ('page_id', 'system_id', 'measure_id', 'display_staff_id')),
            'LEDGER_PHYSICAL_OWNER')
        surface = replace(matches[0], valid_normal_distance_px=domains[matches[0].surface_id])
        geometry = obj['geometry']
        _require(geometry['kind'] in {'polyline', 'centerline'} and len(geometry.get('points', [])) >= 2,
            'LEDGER_LITERAL_CENTERLINE')
        check_page_geometry(geometry, raster_size, obj['visual_id'])
        coordinates = [staff_coordinate(surface, tuple(p), stationary_endpoints_only=True) for p in geometry['points']]
        _require(all(c.get('status') == 'VALID' for c in coordinates), 'LEDGER_STAFF_COORDINATE')
        steps = [c['continuous_staff_step_above_center'] for c in coordinates]
        level = round(sum(steps) / len(steps) / 2) * 2
        _require(abs(level) >= 6 and all(abs(value - level) / 2 <= PITCH_TOLERANCE_STAFF_SPACES for value in steps),
            'LEDGER_ACTUAL_LEVEL')
        xs = [p[0] for p in geometry['points']]
        _require(min(xs) <= note['center_px'][0] <= max(xs) and level in ledger_steps(note['pitch_geometry']['expected_staff_step']),
            'LEDGER_REFERENCE_ATTACHMENT')
        ink.append({'visual_id': obj['visual_id'], 'source_shape_number': obj['source_shape_number'],
            'cue_note_ids': [identity], 'staff_step': level, 'surface_id': surface.surface_id,
            'geometry': deepcopy(geometry), 'page_id': obj['page_id'], 'system_id': obj['system_id'],
            'measure_id': obj['measure_id'], 'display_staff_id': obj['display_staff_id']})
    links = []
    for note in aligned:
        expected = ledger_steps(note['pitch_geometry']['expected_staff_step'])
        ids = []
        for level in expected:
            matches = [r for r in ink if r['cue_note_ids'] == [note['cue_note_id']] and r['staff_step'] == level]
            _require(len(matches) == 1, 'MISSING_OR_AMBIGUOUS_REFERENCE_LEDGER')
            ids.append(matches[0]['visual_id'])
            used.add(matches[0]['visual_id'])
        links.append({'cue_note_id': note['cue_note_id'], 'cue_event_id': note['cue_event_id'],
            'expected_staff_steps': list(expected), 'observed_ink_ids': ids, 'status': 'PASSED'})
    _require(used == {r['visual_id'] for r in ink}, 'UNOWNED_REFERENCE_LEDGER')
    return {'cue_notehead_staff_alignment': aligned, 'cue_ledger_alignment': {'unique_ink': ink,
        'note_links': links, 'status': 'PASSED', 'basis': 'actual_reference_ledgers_and_verified_target_written_pitch'}}
