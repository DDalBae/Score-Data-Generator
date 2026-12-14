"""Actual source-owned carriers for the explicit accompaniment patterns."""
from score_data_generator.notation.accompaniment_patterns import POLICIES, GROUPED_POLICIES


def observe_accompaniment(source, pages):
    plan = source.get('polyphony')
    if plan is None or plan['policy']['policy_id'] not in POLICIES:
        return None
    grouped = plan['policy']['policy_id'] in GROUPED_POLICIES
    from score_data_generator.dataset.accompaniment_patterns import validate_accompaniment_source
    validate_accompaniment_source(source)
    objects = [o for p in pages for o in p['visual_truth']['objects']]
    relations = [r for p in pages for r in p['visual_truth']['relations']]
    alignment = [r for p in pages for r in p['staff_truth']['notehead_staff_alignment']]
    events = {e['event_id']: e for e in source['events']}
    roles = {r['role']: r['voice_id'] for r in plan['voice_roles']}

    def owns(row, event):
        return (row.get('voice_id') == event['voice_id']
            and row.get('semantic_staff_id') == event['semantic_staff_id']
            and row.get('display_staff_id') == event['display_staff_id']
            and row.get('measure_number') == event['measure_index'])

    def pitched(event):
        return all(any(o['class_key'].startswith('notehead_') and owns(o,event)
                and event['event_id'] in o.get('semantic_event_ids', ())
                and note['note_id'] in o.get('tone_ids', ()) for o in objects)
            and any(r.get('tone_id') == note['note_id'] and r.get('event_id') == event['event_id']
                and owns(r,event) and r.get('pitch_geometry', {}).get('status') == 'PASSED'
                for r in alignment) for note in event['notes'])

    support = [e for e in events.values() if e['voice_id'] != roles['accompaniment'] and e['notes']]
    support_ok = bool(support) and all(pitched(e) for e in support)
    witnesses = []
    scheduled = list(dict.fromkeys(phrase['pattern'] for phrase in plan['phrases']))
    for pattern in scheduled:
        ids = [identity for phrase in plan['phrases'] if phrase['pattern'] == pattern for identity in phrase['event_ids']]
        local = [events[identity] for identity in ids]
        rests = [e for e in local if e['kind'] == 'rest']
        notes = [e for e in local if e['notes']]
        beam_ids = {e['beam_group_id'] for e in local if e['beam_group_id'] is not None}
        source_beams = [r for r in source['relations'] if r['relation_id'] in beam_ids]
        rests_ok = all(any(o['class_key'] == ('rest_' + str(e['notated_duration']['base']) if grouped else 'rest_8') and owns(o,e)
            and e['event_id'] in o.get('semantic_event_ids', ()) for o in objects) for e in rests)
        beams_ok = all(any(r.get('relation_id') == expected['relation_id'] and r.get('kind') == 'beam'
            and r.get('event_ids') == expected['event_ids'] and r.get('voice_id') == expected['voice_id']
            and r.get('semantic_staff_id') == expected['staff_id']
            and r.get('source_endpoint_validation') == 'PASSED'
            and r.get('beam_levels') == (expected['beam_levels'] if grouped else [1,1])
            and r.get('fragments') and all(f.get('shape_numbers') for f in r['fragments'])
            for r in relations) for expected in source_beams)
        passed = bool(local) and support_ok and all(pitched(e) for e in notes) and rests_ok and beams_ok
        witnesses.append({'pattern': pattern, 'status': 'PASSED' if passed else 'FAILED',
            'event_ids': ids, 'rest_event_ids': [e['event_id'] for e in rests],
            'note_ids': [n['note_id'] for e in notes for n in e['notes']],
            'beam_ids': sorted(beam_ids), 'support_carriers_passed': support_ok})
    return {'feature_keys': ['texture:piano_accompaniment_' + w['pattern'] for w in witnesses if w['status']=='PASSED'],
        'accompaniment_witnesses': witnesses,
        'accompaniment_unscheduled_patterns': [p for p in plan['policy']['patterns'] if p not in scheduled],
        'accompaniment_observation_basis': 'actual_source_owned_heads_rests_pitch_alignment_and_beat_beam_primitives'}
