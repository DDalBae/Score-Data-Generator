"""Independent source hand ownership and allocation replay from public payloads."""
from fractions import Fraction

from score_data_generator.notation.piano_layout import (
    ALGORITHM, EXTENSION_ALGORITHM, WINDOW_ALGORITHM, WINDOW_POLICY, REGISTERS, normalize_policy, role_candidates,
    HandCandidateSpec, allocate, validate_intervals)
from score_data_generator.notation.phrase_continuity import phrase_target, arpeggio_target
from .contract import require
from .grouped_graph import _ratio

HAND_COUNT_FIELDS = {'voice_id', 'measure_index', 'onset', 'end', 'role', 'required_degrees',
    'pool_count', 'enumerated_count', 'degree_legal_count', 'local_capacity_count',
    'hand_compatible_count', 'retained_count'}


def composable_layout(source):
    value = source.get('composition')
    return (type(value) is dict and value.get('policy_id') == 'composable-music-v1'
        and 'piano_layout' in source)


def _hand_stage(composition, selected, window=False):
    require(type(composition) is dict and composition.get('policy_id') == 'composable-music-v1'
        and type(composition.get('resolved_music')) is dict
        and type(composition['resolved_music'].get('stages')) is list, 'PIANO_LAYOUT_COMPOSITION_BINDING')
    stages = composition['resolved_music']['stages']
    require(all(type(stage) is dict for stage in stages), 'PIANO_LAYOUT_COMPOSITION_BINDING')
    hand = [stage for stage in stages if stage.get('stage_id') == 'hand_allocation']
    require(len(hand) == int(selected), 'PIANO_LAYOUT_HAND_STAGE_SELECTION')
    if selected:
        require(hand[0].get('algorithm') == (WINDOW_ALGORITHM if window else EXTENSION_ALGORITHM)
            and hand[0].get('owner') == 'composition.piano_layout'
            and hand[0].get('produces') == ['selected_pitches', 'hand_assignments',
                'hand_candidate_counts', 'sustained_hand_constraints'] +
                (['realized_register_windows', 'register_search_statistics'] if window else []), 'PIANO_LAYOUT_ALGORITHM_BINDING')


def validate_hand_counts(source, reconstructed):
    """The claimed rows are compared with actual legal pools, never used as input."""
    allocation = source['grammar_plan'].get('hand_allocation')
    window = 'register_window' in source['piano_layout']['policy']
    require(type(allocation) is dict and set(allocation) == {'algorithm_id', 'candidate_rows'} |
        ({'register_window'} if window else set())
        and allocation['algorithm_id'] == (WINDOW_ALGORITHM if window else EXTENSION_ALGORITHM), 'PIANO_LAYOUT_HAND_ALLOCATION_FIELDS')
    counts = allocation['candidate_rows']
    require(type(counts) is list and all(type(row) is dict and set(row) == HAND_COUNT_FIELDS
        and type(row['voice_id']) is str and row['voice_id']
        and type(row['measure_index']) is int and row['measure_index'] >= 1
        and type(row['role']) is str and row['role'] in {'bass', 'accompaniment'}
        and type(row['required_degrees']) is list
        and all(type(degree) is int and degree in {11, 13} for degree in row['required_degrees'])
        and row['required_degrees'] == sorted(set(row['required_degrees']))
        and all(type(row[key]) is int and 0 <= row[key] <= maximum for key, maximum in (
            ('pool_count', 25), ('enumerated_count', 2300), ('degree_legal_count', 2300),
            ('local_capacity_count', 2300), ('hand_compatible_count', 2300), ('retained_count', 12)))
        for row in counts), 'PIANO_LAYOUT_HAND_CANDIDATE_FIELDS')
    from .planned_extensions import _rational
    from score_data_generator.notation.meter_timeline import selected as grouped_meter
    durations = {m['number']: _ratio(m['duration']) for m in source['measures']}
    for row in counts:
        onset, end = _rational(row['onset']), _rational(row['end'])
        require(row['measure_index'] in durations and 0 <= onset < end <=
            (durations[row['measure_index']] if grouped_meter(source) else 1), 'PIANO_LAYOUT_HAND_CANDIDATE_TIME')
    require(counts == reconstructed, 'PIANO_LAYOUT_HAND_COUNTS_RECONSTRUCTED')


def validate_window_receipt(source):
    """Reconstruct preferred/realized windows from seed and actual source notes.

    Search visits are bounded, instrumented receipts. This reader checks actual
    spelling/time/domain/capacity; it does not call the adaptive producer DFS.
    """
    policy = normalize_policy(source['piano_layout']['policy'])
    require('register_window' in policy and composable_layout(source), 'PIANO_LAYOUT_WINDOW_SELECTION')
    maximum = policy['register_window']['max_center_shift_semitones']
    allocation = source['grammar_plan'].get('hand_allocation')
    require(type(allocation) is dict and set(allocation) == {'algorithm_id', 'candidate_rows', 'register_window'}
        and allocation['algorithm_id'] == WINDOW_ALGORITHM, 'PIANO_LAYOUT_WINDOW_ALLOCATION')
    receipt = allocation['register_window']
    require(type(receipt) is dict and set(receipt) == {'policy_id', 'max_center_shift_semitones',
        'target_policy', 'phrases', 'search_statistics'} and receipt['policy_id'] == WINDOW_POLICY
        and type(receipt['max_center_shift_semitones']) is int and receipt['max_center_shift_semitones'] == maximum
        and receipt['target_policy'] == ('legacy_strict' if maximum == 0 else 'realized_center'),
        'PIANO_LAYOUT_WINDOW_RECEIPT_FIELDS')
    from score_data_generator.notation.phrase_continuity import phrase_variant
    voices = source['voices'];comp = [v for v in voices if v['role'] == 'broken_chord']
    require(len(comp) == 1, 'PIANO_LAYOUT_WINDOW_ROLE')
    voice = comp[0];ordinal = voices.index(voice)
    part = next(p for p in source['parts'] if p['part_id'] == voice['part_id']);bounds = part['declared_range']
    phases = [p for p in source['grammar_plan']['phrases'] if p['voice_id'] == voice['voice_id']]
    rows = receipt['phrases']
    fields = {'voice_id', 'start_measure', 'end_measure', 'role', 'preferred_center', 'chosen_delta',
        'realized_center', 'lower', 'upper', 'all_rest'}
    require(type(rows) is list and 1 <= len(rows) <= 4 and len(rows) == len(phases), 'PIANO_LAYOUT_WINDOW_PHRASES')
    for row, phrase in zip(rows, phases):
        require(type(row) is dict and set(row) == fields and type(row['voice_id']) is str
            and type(row['role']) is str and row['role'] == 'accompaniment'
            and all(type(row[k]) is int for k in fields - {'voice_id', 'role', 'all_rest'})
            and type(row['all_rest']) is bool, 'PIANO_LAYOUT_WINDOW_PHRASE_FIELDS')
        start, end = phrase['start_measure'], phrase['end_measure']
        gesture, shift = phrase_variant(source['seed'], ordinal, start)
        preferred = max(bounds['written_min'], min(bounds['written_max'], 55 + shift))
        delta = row['chosen_delta'];realized = preferred + delta
        all_rest = not any(e['notes'] for e in source['events'] if e['voice_id'] == voice['voice_id']
            and start <= e['measure_index'] <= end)
        require((row['voice_id'], row['start_measure'], row['end_measure']) == (voice['voice_id'], start, end)
            and row['preferred_center'] == preferred and abs(delta) <= maximum
            and row['realized_center'] == realized and row['all_rest'] is all_rest
            and (not all_rest or delta == 0), 'PIANO_LAYOUT_WINDOW_PHRASE_BINDING')
        low = max(48, bounds['written_min'], bounds['sounding_min'] - part['transposition_semitones'], realized - 12)
        high = min(67, bounds['written_max'], bounds['sounding_max'] - part['transposition_semitones'], realized + 12)
        require((row['lower'], row['upper']) == (low, high) and low <= high, 'PIANO_LAYOUT_WINDOW_INTERSECTION')
        actual = [w for w in source['grammar_plan']['continuity_phrases'] if w['voice_id'] == voice['voice_id']
            and w['start_measure'] == start and w['end_measure'] == end]
        require(len(actual) == 1 and actual[0]['center_midi'] == realized and actual[0]['gesture'] == gesture,
            'PIANO_LAYOUT_WINDOW_CONTINUITY_BINDING')
    stats = receipt['search_statistics']
    keys = {'pitch_candidate_visits', 'center_trials', 'complete_center_vectors', 'domain_builds',
        'compatibility_checks', 'conditional_evaluations', 'domain_cache_hits', 'failed_state_cache_hits', 'search_bound'}
    require(type(stats) is dict and set(stats) == keys and all(type(stats[k]) is int and stats[k] >= 0 for k in keys)
        and stats['search_bound'] == 32768 and stats['pitch_candidate_visits'] <= 32768
        and 1 <= stats['complete_center_vectors'] <= 6561, 'PIANO_LAYOUT_WINDOW_SEARCH_RECEIPT')
    slots = sum(bool(e['notes']) for e in source['events'] if e['voice_id'] in
        {v['voice_id'] for v in voices if v['role'] in {'bass', 'broken_chord'}})
    active_phrases = sum(any(e['notes'] for e in source['events']
        if e['voice_id'] in {v['voice_id'] for v in voices if v['role'] in {'bass', 'broken_chord'}}
        and p['start_measure'] <= e['measure_index'] <= p['end_measure']) for p in phases)
    require(type(allocation['candidate_rows']) is list and all(type(r) is dict
        and type(r.get('local_capacity_count')) is int and r['local_capacity_count'] >= 0
        for r in allocation['candidate_rows']), 'PIANO_LAYOUT_WINDOW_SEARCH_CANDIDATES')
    require(stats['pitch_candidate_visits'] >= slots and stats['conditional_evaluations'] >= slots
        and (slots == 0 or stats['domain_builds'] > 0)
        and stats['domain_builds'] <= max(1, slots * (2 * maximum + 1))
        and stats['domain_builds'] + stats['domain_cache_hits'] ==
            (stats['conditional_evaluations'] if maximum > 0 else stats['domain_builds'])
        and stats['compatibility_checks'] >= sum(r['local_capacity_count'] for r in allocation['candidate_rows']),
        'PIANO_LAYOUT_WINDOW_SEARCH_RECEIPT_CONSISTENCY')
    require((maximum > 0 and stats['center_trials'] >= active_phrases)
        or (maximum == 0 and stats['center_trials'] == 0 and stats['complete_center_vectors'] == 1
            and stats['domain_cache_hits'] == 0 and stats['domain_builds'] == slots),
        'PIANO_LAYOUT_WINDOW_CENTER_RECEIPT_CONSISTENCY')
    return receipt


def validate_layout_source(source):
    from .piano_display import music_source
    source = music_source(source)
    grammar = source.get('grammar_plan')
    has_counts = type(grammar) is dict and 'hand_allocation' in grammar
    if 'piano_layout' not in source:
        require(not has_counts, 'PIANO_LAYOUT_HAND_ALLOCATION_SELECTION_REQUIRED')
        if 'composition' in source:
            _hand_stage(source['composition'], False)
        return
    from .continuity import _source_pitch, _harmony_pool
    from score_data_generator.notation.accompaniment_patterns import POLICIES, METERED_POLICY, pattern_for_measure
    layout = source['piano_layout']
    require(type(layout) is dict and set(layout) == {'policy', 'part_id', 'roles'}, 'PIANO_LAYOUT_PLAN_FIELDS')
    normalize_policy(layout['policy'])
    window_selected = 'register_window' in layout['policy']
    window_receipt = validate_window_receipt(source) if window_selected else None
    new = composable_layout(source)
    if 'composition' in source:
        _hand_stage(source['composition'], True, window_selected)
        require(new, 'PIANO_LAYOUT_COMPOSITION_BINDING')
    require(has_counts is new, 'PIANO_LAYOUT_HAND_ALLOCATION_SELECTION_REQUIRED')
    poly = source.get('polyphony')
    require(type(poly) is dict and type(poly.get('policy')) is dict and (poly['policy'].get('policy_id') in POLICIES), 'PIANO_LAYOUT_ACCOMPANIMENT_REQUIRED')
    require(source['family'] == 'piano_grand_staff' and len(source['parts']) == 1 and (source['parts'][0]['instrument_id'] == 'piano') and (len(source['staves']) == 2) and (len(source['voices']) == 3) and (4 <= len(source['measures']) <= 8) and (source.get('view_projection') is None), 'PIANO_LAYOUT_SCORE_SCOPE')
    minor = grammar['policy'].get('mode') == 'minor' and source.get('composition', {}).get('policy_id') == 'composable-music-v1'
    if minor:
        from score_data_generator.notation.composable_minor import check_source
        check_source(source)
    selected_points = new and bool(source.get('musical_notation'))
    if selected_points:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
    require((all((s['key_mode'] == 'major' for s in source['state_timeline'])) or minor) and (not source.get('measure_repeats')) and (not source.get('grace_groups')) and (not source.get('notation_controls') or selected_points) and (not source.get('pedal_timeline')) and (not source.get('tablature')) and all((r['kind'] == 'beam' for r in source['relations'])), 'PIANO_LAYOUT_NOTATION_SCOPE')
    expected = []
    upper, lower = sorted(source['staves'], key=lambda s: s['number'])
    for v in source['voices']:
        role = 'accompaniment' if v['role'] == 'broken_chord' else v['role']
        require(role in {'melody', 'accompaniment', 'bass'}, 'PIANO_LAYOUT_ROLE')
        staff = upper['staff_id'] if role == 'melody' else lower['staff_id']
        require(v['semantic_staff_id'] == staff, 'PIANO_LAYOUT_VOICE_STAFF')
        expected.append(dict(role=role, hand='right' if role == 'melody' else 'left', voice_id=v['voice_id'], semantic_staff_id=staff, display_staff_id=staff))
    require(layout['part_id'] == source['parts'][0]['part_id'] and layout['roles'] == expected, 'PIANO_LAYOUT_HAND_ROLE_BINDING')
    starts, prefix = ({}, Fraction(0))
    for m in source['measures']:
        starts[m['number']] = prefix
        prefix += _ratio(m['duration'])
    starts[len(source['measures']) + 1] = prefix
    grammar = source['grammar_plan']
    spec = grammar['policy']['continuity']
    from score_data_generator.notation.meter_timeline import selected as grouped_meter
    grouped = grouped_meter(source)
    if new:
        require(poly['policy']['policy_id'] == ('grouped-piano-accompaniment-v1' if grouped else 'piano-accompaniment-patterns-v1') and poly['policy']['piano_voice_count'] == 3 and (poly['policy']['chord_size'] == 3) and (spec['policy_id'] == ('role-aware-phrase-continuity-v3' if grouped else 'role-aware-phrase-continuity-v1')) and (type(spec['register_radius']) is int) and (spec['register_radius'] == 12) and (spec['phrase_measures'] in {2, 4}), 'PIANO_LAYOUT_COMPOSABLE_COMPONENT_BINDING')
    from .planned_extensions import planned_extensions, requirements, degree_spellings, _wire_ratio
    required_by_event = {}
    if new and planned_extensions(source):
        for row in requirements(source):
            required_by_event.setdefault(row['event']['event_id'], []).append(row)
    metered = poly['policy']['policy_id'] == METERED_POLICY
    slots, melody, actual, rows, candidate_rows = ([], [], {}, [], [])
    for binding in expected:
        role = binding['role']
        ordinal = 0
        for e in sorted((e for e in source['events'] if e['voice_id'] == binding['voice_id']), key=lambda e: (e['measure_index'], _ratio(e['onset']))):
            require(e['semantic_staff_id'] == e['display_staff_id'] == binding['semantic_staff_id'], 'PIANO_LAYOUT_EVENT_STAFF')
            note_ordinal = ordinal
            if not metered or e['notes']:
                ordinal += 1
            if not e['notes']:
                continue
            number, onset = (e['measure_index'], _ratio(e['onset']))
            start, end = (starts[number] + onset, starts[number] + onset + _ratio(e['duration']))
            pitches = tuple((_source_pitch(n) for n in e['notes']))
            rows.append((start, end, role, pitches))
            if role == 'melody':
                melody.append(rows[-1])
                continue
            h = max((h for h in source['harmonies'] if h['anchor']['measure_index'] == number and _ratio(h['anchor']['onset']) <= onset), key=lambda h: _ratio(h['anchor']['onset']))
            pool = _harmony_pool(h, 28, 96)
            if role == 'bass':
                step = h['bass_step'] or h['root_step']
                alter = h['bass_alter'] if h['bass_step'] else h['root_alter']
                pool = [p for p in pool if ('cdefgab'[p[1] % 7], p[2]) == (step, alter)]
            window = next((w for w in grammar['continuity_phrases'] if w['voice_id'] == binding['voice_id'] and w['start_measure'] <= number <= w['end_measure']))
            phrase = next((p for p in grammar['phrases'] if p['voice_id'] == binding['voice_id'] and p['start_measure'] == window['start_measure']))
            phase = (start - starts[window['start_measure']]) / (starts[window['end_measure'] + 1] - starts[window['start_measure']])
            target = phrase_target(window['gesture'], window['center_midi'], phase, phrase['motive_degrees'][note_ordinal % len(phrase['motive_degrees'])])
            size = 3 if role == 'accompaniment' and pattern_for_measure(poly['policy']['patterns'], spec['phrase_measures'], number) == 'offbeat_chords' else 1
            low, high, center = REGISTERS[role]
            if new:
                voice = next((v for v in source['voices'] if v['voice_id'] == binding['voice_id']))
                part = next((p for p in source['parts'] if p['part_id'] == voice['part_id']))
                bounds = part['declared_range']
                low = max(low, bounds['written_min'], bounds['sounding_min'], window['center_midi'] - 12)
                high = min(high, bounds['written_max'], bounds['sounding_max'], window['center_midi'] + 12)
                pool = sorted(set((p for p in pool if low <= p[0] <= high)))
            if role == 'accompaniment' and size == 1:
                if window_selected and layout['policy']['register_window']['max_center_shift_semitones'] > 0:
                    center = window['center_midi']
                target = arpeggio_target(sorted({p[0] for p in pool if low <= p[0] <= high}), center, note_ordinal)
            key = (binding['voice_id'], number, onset)
            if new:
                required = tuple(((row['degree'], frozenset(degree_spellings(h, row['degree'], row['interval'], low, high))) for row in required_by_event.get(e['event_id'], ())))
                choices = HandCandidateSpec(tuple(pool), size, target, required)
                candidate_rows.append((key, {'voice_id': binding['voice_id'], 'measure_index': number, 'onset': _wire_ratio(onset), 'end': _wire_ratio(onset + _ratio(e['duration'])), 'role': role, 'required_degrees': [degree for degree, _ in required]}))
            else:
                choices = role_candidates(pool, role, size, target)
            slots.append((key, start, end, role, choices))
            actual[key] = pitches
    validate_intervals(rows)
    final_counts = {}
    if window_selected:
        from score_data_generator.notation.piano_layout import constrained_role_candidates
        context = list(melody)
        selected = {}
        for key, start, end, role, choice in sorted(slots, key=lambda s: (s[1], 0 if s[3] == 'bass' else 1, s[2], s[0])):
            retained, final_counts[key] = constrained_role_candidates(choice.pool, role, choice.size, choice.target, required=choice.required, hand_context=(start, end, tuple((r for r in context if r[0] < end and start < r[1]))))
            require(actual[key] in retained, 'PIANO_LAYOUT_WINDOW_RETAINED_SELECTION')
            selected[key] = actual[key]
            context.append((start, end, role, actual[key]))
    else:
        selected = allocate(slots, melody, conditional=True, candidate_counts=final_counts) if new else allocate(slots, melody)
    require(selected == actual, 'PIANO_LAYOUT_REALIZED_SELECTION')
    if new:
        candidate_rows = [{**row, **final_counts[key]} for key, row in candidate_rows]
        validate_hand_counts(source, candidate_rows)
        return {'algorithm_id': WINDOW_ALGORITHM if window_selected else EXTENSION_ALGORITHM, 'candidate_rows': candidate_rows, **({'register_window': window_receipt, 'first_feasible_global_replay': 'NOT_COMPUTED_BY_READER', 'search_statistics': 'INSTRUMENTED_SOURCE_RECEIPT_VALIDATED'} if window_selected else {}), 'right_hand_objective': 'C1_SEQUENTIAL_OBJECTIVE_REPLAYED_SEPARATELY', 'left_hand_objective': 'TARGET_RANKED_BOUNDED_JOINT_FEASIBILITY', 'global_optimum': 'NOT_COMPUTED', 'fingering': 'NOT_COMPUTED'}


def validate_requested_layout(source, selected, request):
    require(('piano_layout' in source) == (request is not None)
        and ('piano_layout' in selected) == (request is not None), 'PIANO_LAYOUT_REQUEST_REQUIRED')
    if request is not None:
        normalize_policy(request)
        validate_layout_source(source)
        if selected is not source and composable_layout(source):
            validate_layout_source(selected)
        require(source['piano_layout']['policy'] == request
            and selected['piano_layout'] == source['piano_layout'], 'PIANO_LAYOUT_REQUEST_BINDING')


def validate_origin_layout(identity, parents):
    new_dispatch = (type(identity.get('algorithms')) is dict
        and identity['algorithms'].get('dispatch') == 'composable-music-v1')
    legacy = []
    for parent in parents:
        selected = 'source_piano_layout' in parent
        if new_dispatch or 'source_composition' in parent:
            require(new_dispatch and 'source_composition' in parent, 'PIANO_LAYOUT_COMPOSITION_BINDING')
            _hand_stage(parent['source_composition'], selected, selected and
                'register_window' in parent['source_piano_layout'])
        elif selected:
            legacy.append(parent['source_piano_layout'])
    active = [p['source_piano_layout'] for p in parents if 'source_piano_layout' in p]
    for request in active:
        normalize_policy(request)
    if legacy:
        require(type(identity.get('algorithms')) is dict
            and identity['algorithms'].get('piano_layout') == ALGORITHM, 'PIANO_LAYOUT_ALGORITHM_BINDING')
