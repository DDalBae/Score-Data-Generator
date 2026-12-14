"""Explicit nonmetrical groups sharing occurrence anchors and the GraceGroup type."""
from .occurrences import resolve_anchor, _fraction, _require


def resolve(source, plan):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    result = []
    parts = {p['part_id'] for p in source['parts']}
    occupied = set()
    for row in plan['occurrences']:
        if not row['target'].startswith('grace:'):
            continue
        anchor = row['anchors'][0]
        if anchor['part_id'] not in parts:
            _require(source.get('view_projection') is not None, 'GRACE_PART_ABSENT')
            continue
        event = resolve_anchor(source, anchor)
        _require(event['notes'] and event.get('sound_kind', 'pitched') == 'pitched'
            and event['event_id'] not in occupied, 'GRACE_PITCHED_UNIQUE_ANCHOR')
        occupied.add(event['event_id'])
        position = event['measure_index'], _fraction(event['onset'])
        state = max((s for s in source['state_timeline'] if s['staff_id'] == event['semantic_staff_id']
            and (s['measure_index'], _fraction(s['onset'])) <= position),
            key=lambda s: (s['measure_index'], _fraction(s['onset'])))
        # Existing ottava owner, inclusive metrical endpoint, never an added rest.
        events = {e['event_id']: e for e in source['events']}
        point = lambda identity: (events[identity]['measure_index'], _fraction(events[identity]['onset']))
        octave = sum(int(r['value']) for r in source['relations'] if r['kind'] == 'ottava'
            and r['staff_id'] == event['display_staff_id']
            and point(r['event_ids'][0]) <= position <= point(r['event_ids'][-1]))
        identity = 'occurrence_' + source.get('composition', {}).get('principal_source_id', source['score_id']) + '_' + row['id']
        notes = []
        for order, pitch in enumerate(row['grace']['pitches']):
            midi = 12 * (pitch['octave'] + 1) + dict(zip('cdefgab', (0, 2, 4, 5, 7, 9, 11)))[pitch['step']] + pitch['alter']
            notes.append({'note_id': identity + '_note_' + str(order + 1), 'written_pitch': pitch,
                'sounding_midi': midi + state['transposition_semitones'] + 12 * octave,
                'notated_duration': {'base': row['grace']['duration_base'], 'dots': 0, 'tuplet_ratio': None}})
        result.append({'group_id': identity, 'anchor_event_id': event['event_id'], 'notes': notes,
            'placement': row['target'].split(':')[1], 'slashed': row['grace']['slashed'],
            'performance_policy': 'NOT_COMPUTED_PERFORMANCE'})
    return result


def validate_source(source, plan):
    expected = resolve(source, plan)
    prefix = 'occurrence_' + source.get('composition', {}).get('principal_source_id', source['score_id']) + '_'
    automatic = set()
    if (source.get('musical_notation') or {}).get('symbol_plan') is not None:
        from .context_symbols import resolve as resolve_symbols
        automatic = {g['group_id'] for g in resolve_symbols(source)['graces']}
    actual = [g for g in source.get('grace_groups', ())
        if g['group_id'].startswith(prefix) and g['group_id'] not in automatic]
    _require(actual == expected, 'GRACE_SOURCE_REPLAY')
    anchors = [g['anchor_event_id'] for g in source.get('grace_groups', ())]
    _require(len(anchors) == len(set(anchors)), 'GRACE_DUAL_AUTHORITY')
    return expected
