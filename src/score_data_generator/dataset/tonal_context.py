"""Independent chronological key/mode, meter and clef joins for tonal sections."""
from fractions import Fraction

from .contract import canonical_digest, require
from .grouped_graph import _ratio

POLICY = 'tonal-sections-v1'
STATE_FIELDS = {'state_id', 'measure_index', 'onset', 'staff_id', 'clef_shape', 'clef_line',
    'key_fifths', 'meter_count', 'meter_unit', 'transposition_semitones', 'transposition_diatonic',
    'key_mode', 'minor_policy', 'concert_key_fifths', 'beat_groups', 'meter_display'}


def selected(source):
    return 'tonal_context' in (source.get('grammar_plan') or {}).get('policy', {})


def _stage(source, enabled):
    composition = source.get('composition')
    if composition is None:
        require(not enabled, 'TONAL_CONTEXT_COMPOSITION_REQUIRED')
        return
    stages = composition.get('resolved_music', {}).get('stages', [])
    rows = [r for r in stages if r.get('stage_id') == 'tonal_context']
    require(len(rows) == int(enabled), 'TONAL_CONTEXT_STAGE_SELECTION')
    if not enabled:
        return
    algorithm = source['grammar_plan']['policy']['tonal_context']['policy_id']
    expected = {'stage_id': 'tonal_context', 'algorithm': algorithm, 'owner': 'composition.state_context',
        'requires': ['topology', 'frame'], 'produces': ['pitched_state']}
    require(composition.get('policy_id') == 'composable-music-v1' and rows == [expected]
        and composition['resolved_music'].get('binding_sha256') == canonical_digest(stages)
        and not any(r.get('stage_id') == 'state_context' for r in stages), 'TONAL_CONTEXT_STAGE_BINDING')
    position = stages.index(rows[0])
    require(all(stages.index(r) > position for r in stages if r.get('stage_id') in
        {'rhythm', 'harmony', 'continuity', 'pitch_motion', 'voicing', 'events'}), 'TONAL_CONTEXT_STAGE_ORDER')


def neutral_unpitched_staves(source):
    """Only declared mixed typed percussion has neutral key/mode axes."""
    from score_data_generator.notation.capability_routing import mixed_selected
    from score_data_generator.notation.instrument_registry import INSTRUMENTS
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    if (source.get('family') != 'ensemble_score_bounded'
            or not rule_selected(source.get('score_variation'))
            or not mixed_selected(source.get('score_variation'))):
        return frozenset()
    parts = {p['part_id']: p for p in source['parts']}
    return frozenset(s['staff_id'] for s in source['staves']
        if s.get('sound_kind') == 'unpitched'
        and (part := parts[s['part_id']]).get('sound_kind') == 'unpitched'
        and part['instrument_id'] in INSTRUMENTS
        and INSTRUMENTS[part['instrument_id']][3] is None)


def validate_tonal_source(source):
    """Replay each axis from its single declaration, retaining unmodified axes."""
    from .piano_display import music_source
    source = music_source(source)
    grammar = (source.get('grammar_plan') or {}).get('policy', {})
    enabled = selected(source)
    _stage(source, enabled)
    if not enabled:
        return None
    wide = grammar['tonal_context'].get('policy_id') in ('tonal-sections-v2','tonal-sections-v3')
    limit, count = (7 if wide else 4), len(source.get('measures', []))
    from score_data_generator.notation.sectional_form import selected_v2, normalize as normalize_form
    long_form = selected_v2(grammar)
    from score_data_generator.notation.metric_rhythm import pickup_selected, validate_canonical_grammar
    pickup = pickup_selected(grammar)
    if long_form:
        from score_data_generator.notation.metric_rhythm import selected as metric_selected
        require(wide and metric_selected(grammar) and grammar['section_form'] ==
            normalize_form(grammar['section_form'], count), 'TONAL_CONTEXT_SECTION_FORM_SCOPE')
    if wide:
        from score_data_generator.notation.modulation import normalize
        require(normalize(grammar['tonal_context']) == grammar['tonal_context'], 'TONAL_CONTEXT_SELECTION')
    else:
        require(grammar['tonal_context'] == {'policy_id': POLICY}, 'TONAL_CONTEXT_SELECTION')
    require(source.get('family') in {'piano_grand_staff', 'ensemble_score_bounded'}
        and (4 <= count <= 128 if long_form else count == 8)
        and grammar.get('mode') in {'major', 'minor'}
        and grammar.get('minor_policy') in {'natural', 'harmonic', 'melodic'}
        and (grammar['mode'] == 'minor' or grammar['minor_policy'] == 'natural')
        and (grammar.get('pickup_duration') is None or pickup) and grammar.get('midbar_clef') is False,
        'TONAL_CONTEXT_SCOPE')
    keys = grammar.get('key_changes')
    require(type(keys) is list and len(keys) <= (16 if wide else 3) and all(type(k) is dict
        and set(k) == {'measure_index', 'concert_fifths', 'mode', 'minor_policy'}
        and type(k['measure_index']) is int and 2 <= k['measure_index'] <= count
        and type(k['concert_fifths']) is int and -limit <= k['concert_fifths'] <= limit
        and k['mode'] in {'major', 'minor'} and k['minor_policy'] in {'natural', 'harmonic', 'melodic'}
        and (k['mode'] == 'minor' or k['minor_policy'] == 'natural') for k in keys)
        and [k['measure_index'] for k in keys] == sorted({k['measure_index'] for k in keys}),
        'TONAL_CONTEXT_KEY_CHANGES')
    key_at = {k['measure_index']: k for k in keys}
    states = source['state_timeline']
    require(type(states) is list and states and len({s['state_id'] for s in states}) == len(states)
        and all(set(s) == STATE_FIELDS for s in states), 'TONAL_CONTEXT_STATE_FIELDS')
    parts = {p['part_id']: p for p in source['parts']}
    staves = {s['staff_id']: s for s in source['staves']}
    require(set(s['staff_id'] for s in states) == set(staves), 'TONAL_CONTEXT_STAFF_MEMBERSHIP')
    initial = [s for s in states if s['measure_index'] == 1 and _ratio(s['onset']) == 0]
    require(len(initial) == len(staves) and len({s['staff_id'] for s in initial}) == len(staves),
        'TONAL_CONTEXT_INITIAL_MEMBERSHIP')
    neutral = neutral_unpitched_staves(source)
    # A percussion-only part projection has no pitched initial key to infer.
    # Its neutral state is still checked; the requested route is bound below.
    pitched_initial = [s for s in initial if s['staff_id'] not in neutral]
    fifths = (pitched_initial or initial)[0]['concert_key_fifths']
    if pickup:
        validate_canonical_grammar(grammar,
            meter=(initial[0]['meter_count'], initial[0]['meter_unit']),
            measure_count=count, family=source['family'])
    require(type(fifths) is int and -limit <= fifths <= limit, 'TONAL_CONTEXT_INITIAL_FIFTHS')
    timeline = grammar.get('meter_timeline')
    metric = {}
    if timeline is not None:
        from score_data_generator.notation.meter_timeline import normalize_timeline
        require(timeline == normalize_timeline(timeline,
            initial_meter=(initial[0]['meter_count'], initial[0]['meter_unit']),
            measure_count=count, initial_groups=grammar['beat_groups'],
            **({'section_form': grammar['section_form']} if long_form else {})), 'TONAL_CONTEXT_METER_SELECTION')
        metric = {r['measure_index']: r for r in timeline['changes']}
    context = grammar.get('state_context')
    clefs = []
    if context is not None:
        from score_data_generator.notation.state_context import normalize
        require(context == normalize(context, **({'measure_count': count} if long_form else {})),
            'TONAL_CONTEXT_STATE_SELECTION')
        clefs = context['clef_changes']
        require(source.get('view_projection') is not None or all(c['staff_id'] in staves for c in clefs),
            'TONAL_CONTEXT_CLEF_OWNER')
        route = [(1, fifths, grammar['mode'], grammar['minor_policy']),
            *((r['measure_index'], r['concert_fifths'], r['mode'], r['minor_policy']) for r in keys)]
        changed = {b[0] for a, b in zip(route, route[1:]) if a[1:] != b[1:]}
        require(long_form or all(t['from_measure'] + 1 in changed for t in context['ties']),
            'TONAL_CONTEXT_TIE_CHANGED_BOUNDARY')
    else:
        require(not any(r.get('kind') == 'tie' for r in source.get('relations', [])),
            'TONAL_CONTEXT_TIE_SELECTION_REQUIRED')
    durations = {m['number']: _ratio(m['duration']) for m in source['measures']}
    from score_data_generator.notation.register_reading import check_readings
    readings = check_readings(source)
    for staff, declaration in staves.items():
        actual = sorted((s for s in states if s['staff_id'] == staff),
            key=lambda s: (s['measure_index'], _ratio(s['onset'])))
        part = parts[declaration['part_id']]
        first = actual[0]
        expected_clef = ('F', 4) if part['instrument_id'] == 'piano' and declaration['number'] == 2 else {
            'piano': ('G', 2), 'flute': ('G', 2), 'clarinet_bb': ('G', 2), 'cello': ('F', 4)
        }.get(part['instrument_id'])
        from score_data_generator.notation.rule_sampling import selected as rule_selected
        if rule_selected(source.get('score_variation')) and source['family'] == 'ensemble_score_bounded':
            from score_data_generator.notation.instrument_registry import initial_clef
            from score_data_generator.notation.capability_routing import mixed_selected
            expected_clef = initial_clef(part['instrument_id'], one_line_unpitched=(
                mixed_selected(source.get('score_variation')) and part['instrument_id'] == 'snare'))
            if staff in readings:
                expected_clef = (readings[staff][0], int(readings[staff][1]))
        shift = 7 * part['transposition_semitones'] - 12 * part['transposition_diatonic']
        unpitched = staff in neutral
        expected_fifths = 0 if unpitched else fifths
        expected_mode = ('major', 'natural') if unpitched else (grammar['mode'], grammar['minor_policy'])
        require(expected_clef is not None and (first['measure_index'], _ratio(first['onset'])) == (1, 0)
            and (first['clef_shape'], first['clef_line']) == expected_clef
            and first['concert_key_fifths'] == expected_fifths
            and first['key_fifths'] == (0 if unpitched else fifths - shift)
            and (first['key_mode'], first['minor_policy']) == expected_mode
            and first['transposition_semitones'] == part['transposition_semitones']
            and first['transposition_diatonic'] == part['transposition_diatonic']
            and first['beat_groups'] == grammar['beat_groups']
            and first['meter_display'] == grammar['meter_display'], 'TONAL_CONTEXT_INITIAL_AXES')
        clef_at = {(r['measure_index'], Fraction(*r['onset'])): r for r in clefs if r['staff_id'] == staff}
        positions = sorted({(n, Fraction(0)) for n in set(key_at) | set(metric)} | set(clef_at))
        require([(s['measure_index'], _ratio(s['onset'])) for s in actual[1:]] == positions,
            'TONAL_CONTEXT_EXACT_STATE_POSITIONS')
        current = {k: v for k, v in first.items() if k != 'state_id'}
        for row, (number, onset) in zip(actual[1:], positions, strict=True):
            require(onset < durations[number], 'TONAL_CONTEXT_STATE_TIME')
            current.update(measure_index=number, onset={'numerator': onset.numerator, 'denominator': onset.denominator})
            if not onset and number in key_at:
                change = key_at[number]
                current.update(concert_key_fifths=0 if unpitched else change['concert_fifths'],
                    key_fifths=0 if unpitched else change['concert_fifths'] - shift,
                    key_mode='major' if unpitched else change['mode'],
                    minor_policy='natural' if unpitched else change['minor_policy'])
            if not onset and number in metric:
                change = metric[number]
                current.update(meter_count=change['meter'][0], meter_unit=change['meter'][1],
                    beat_groups=change.get('beat_groups', [1] * change['meter'][0]))
            if (number, onset) in clef_at:
                change = clef_at[number, onset]
                current.update(clef_shape=change['shape'], clef_line=change['line'])
                if onset:
                    require(all(any(e['voice_id'] == v['voice_id'] and e['measure_index'] == number
                        and _ratio(e['onset']) == onset and e['notes'] for e in source['events'])
                        for v in source['voices'] if v['semantic_staff_id'] == staff),
                        'TONAL_CONTEXT_CLEF_ATTACK_BOUNDARY')
            require({k: v for k, v in row.items() if k != 'state_id'} == current,
                'TONAL_CONTEXT_CHRONOLOGICAL_AXES')
        require(all(type(s[k]) is int for s in actual for k in ('key_fifths', 'concert_key_fifths',
            'clef_line', 'transposition_semitones', 'transposition_diatonic', 'meter_count', 'meter_unit'))
            and all(-7 <= s['key_fifths'] <= 7 and -limit <= s['concert_key_fifths'] <= limit for s in actual),
            'TONAL_CONTEXT_WRITTEN_KEY_BOUNDS')
    return {'policy_id': grammar['tonal_context']['policy_id'], 'key_changes': len(keys), 'mode_display': 'SOURCE_ONLY_NOT_PRINTED'}


def validate_requested_tonal(source, intent):
    declared = intent.get('grammar', {})
    actual = (source.get('grammar_plan') or {}).get('policy', {})
    require(('tonal_context' in actual) == ('tonal_context' in declared)
        and actual.get('tonal_context') == declared.get('tonal_context'), 'TONAL_CONTEXT_REQUEST_SELECTOR')
    result = validate_tonal_source(source)
    if result is not None:
        neutral = neutral_unpitched_staves(source)
        require(actual['key_changes'] == declared['key_changes']
            and all((s['concert_key_fifths'], s['key_mode'], s['minor_policy']) ==
                ((0, 'major', 'natural') if s['staff_id'] in neutral else
                    (intent['concert_fifths'], declared['mode'], declared['minor_policy']))
                for s in source['state_timeline'] if s['measure_index'] == 1 and not _ratio(s['onset'])),
            'TONAL_CONTEXT_REQUEST_VALUES')
    return result


def validate_tie_domain(source, local, before, after, leaf):
    """A continuation carries an exact leaf; it is not a fresh scale attack."""
    from .grammar_plan import _active, _signature
    incoming = {r['note_ids'][-1] for r in source['relations'] if r['kind'] == 'tie'}
    previous, direction = None, True
    for event in local:
        if event['event_id'] == before['event_id']:
            break
        attacks = [n for n in event['notes'] if n['note_id'] not in incoming]
        if attacks:
            pitch = attacks[-1]['written_pitch']
            degree = 7 * pitch['octave'] + 'cdefgab'.index(pitch['step'])
            if previous is not None and previous != degree:
                direction = degree > previous
            previous = degree
    pitch = leaf['written_pitch']
    degree = 7 * pitch['octave'] + 'cdefgab'.index(pitch['step'])
    if previous is not None and degree != previous:
        direction = degree > previous
    staff = next(s for s in source['staves'] if s['staff_id'] == before['semantic_staff_id'])
    part = next(p for p in source['parts'] if p['part_id'] == staff['part_id'])
    midi = 12 * (pitch['octave'] + 1) + (0, 2, 4, 5, 7, 9, 11)[degree % 7] + pitch['alter']
    bounds = part['declared_range']
    require(bounds['written_min'] <= midi <= bounds['written_max']
        and leaf['sounding_midi'] == midi + part['transposition_semitones']
        and bounds['sounding_min'] <= leaf['sounding_midi'] <= bounds['sounding_max'],
        'TONAL_CONTEXT_TIE_RANGE')
    for event in (before, after):
        state = _active(source['state_timeline'], event['semantic_staff_id'], event['measure_index'], _ratio(event['onset']))
        local_degree = (degree - 4 * state['key_fifths'] - (5 if state['key_mode'] == 'minor' else 0)) % 7
        alter = _signature(pitch['step'], state['key_fifths'])
        if state['key_mode'] == 'minor' and (state['minor_policy'] == 'harmonic' and local_degree == 6
                or state['minor_policy'] == 'melodic' and direction and local_degree in {5, 6}):
            alter += 1
        require(pitch['alter'] == alter, 'TONAL_CONTEXT_TIE_SPELLED_SCALE_INTERSECTION')
