"""Portable independent replay of explicitly selected four-note voicings.

The public finite spelling/selection mathematics are shared. Request markers,
actual event ownership, time, domains and receipts are reconstructed here; no
producer, stored PASS or supplied candidate list enters the replay.
"""
from fractions import Fraction

from score_data_generator.notation.voicing import (
    POLICY, REGISTERS, normalize_policy, candidates, bass_candidates, validate_intervals)
from score_data_generator.notation.piano_layout import allocate
from score_data_generator.notation.phrase_continuity import phrase_target, selection_key
from score_data_generator.notation.accompaniment_patterns import VOICED_POLICY, grouped_offbeat_rest
from .contract import canonical_digest, require
from .grouped_graph import _ratio

REALIZATION_FIELDS = {'harmony_id', 'recipe_index', 'voice_id', 'measure_index',
    'onset', 'end', 'event_id', 'note_ids', 'close_precursor', 'final_leaves',
    'moved_degree', 'candidate_count', 'compatible_count', 'retained_count'}
LEAF_FIELDS = {'degree', 'written_pitch', 'sounding_midi'}


def _rational(value):
    result = _ratio(value)
    require(type(value) is dict and set(value) == {'numerator', 'denominator'}
        and all(type(n) is int for n in value.values())
        and value == _wire_ratio(result), 'VOICING_CANONICAL_RATIONAL')
    return result


def _wire_ratio(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def _pitch(note):
    from .continuity import _source_pitch
    require(type(note) is dict and type(note.get('written_pitch')) is dict
        and set(note['written_pitch']) == {'step', 'octave', 'alter'}
        and type(note['written_pitch']['step']) is str and note['written_pitch']['step'] in 'cdefgab'
        and len(note['written_pitch']['step']) == 1 and type(note.get('sounding_midi')) is int,
        'VOICING_NOTE_FIELDS')
    return _source_pitch(note)


def _leaf(degree, value):
    return {'degree': degree, 'written_pitch': {'step': 'cdefgab'[value[1] % 7],
        'octave': value[1] // 7, 'alter': value[2]}, 'sounding_midi': value[0]}


def _stage(source, selected):
    composition = source.get('composition')
    if composition is None:
        require(not selected, 'VOICING_COMPOSITION_REQUIRED')
        return
    if not selected and (type(composition) is not dict or type(composition.get('resolved_music')) is not dict):
        return
    require(type(composition) is dict and type(composition.get('resolved_music')) is dict,
        'VOICING_COMPOSITION_FIELDS')
    resolved = composition['resolved_music']
    stages = resolved.get('stages')
    if not selected and type(stages) is not list:
        return
    require(type(stages) is list and all(type(s) is dict for s in stages), 'VOICING_STAGE_FIELDS')
    voiced = [s for s in stages if s.get('stage_id') == 'voicing']
    require(len(voiced) == int(selected), 'VOICING_STAGE_SELECTION_REQUIRED')
    if not selected:
        return
    require(composition.get('policy_id') == 'composable-music-v1'
        and resolved.get('binding_sha256') == canonical_digest(stages), 'VOICING_STAGE_CONTENT_BINDING')
    dependencies = ['harmony_intervals', 'accompaniment_cells', 'right_hand_pitches',
        'phrase_targets', 'metric_context']
    if 'harmony_response' in source:
        dependencies.append('harmonic_activity')
    if 'harmony_bass' in source:
        dependencies.append('bass_targets')
    if 'pitch_motion' in source:
        dependencies.append('pitch_motion_targets')
    if source.get('structured_harmony', {}).get('policy', {}).get('policy_id') == 'structured-harmony-extensions-v1':
        dependencies.append('extension_obligations')
    require(voiced[0] == {'stage_id': 'voicing', 'algorithm': POLICY,
        'owner': 'composition.voicing', 'requires': dependencies,
        'produces': ['selected_pitches', 'voicing_realizations']}, 'VOICING_STAGE_BINDING')
    continuity = [s for s in stages if s.get('stage_id') == 'continuity']
    require(len(continuity) == 1 and continuity[0].get('algorithm') == 'role-aware-phrase-continuity-v3'
        and continuity[0].get('owner') == 'composition.continuity'
        and continuity[0].get('produces') == ['right_hand_pitches', 'phrase_targets'],
        'VOICING_CONTINUITY_STAGE_BINDING')
    events = [s for s in stages if s.get('stage_id') == 'events']
    require(len(events) == 1 and 'selected_pitches' in events[0].get('requires', [])
        and not any(s.get('stage_id') == 'hand_allocation' for s in stages), 'VOICING_EVENTS_STAGE_BINDING')


def _context(source, policy):
    structured = source.get('structured_harmony')
    require(type(structured) is dict and type(structured.get('policy')) is dict,
        'VOICING_STRUCTURED_HARMONY_REQUIRED')
    harmony_policy = structured['policy']
    require(policy == normalize_policy(policy, harmony_policy), 'VOICING_POLICY_CANONICAL')
    poly = source.get('polyphony')
    from score_data_generator.notation.accompaniment_patterns import normalize_policy as normalize_accompaniment
    require(type(poly) is dict and type(poly.get('policy')) is dict
        and poly['policy'] == normalize_accompaniment(poly['policy'])
        and poly['policy']['policy_id'] == VOICED_POLICY and 'piano_layout' not in source,
        'VOICING_ACCOMPANIMENT_BINDING')
    grammar = source.get('grammar_plan')
    require(type(grammar) is dict and type(grammar.get('policy')) is dict
        and grammar['policy'].get('continuity', {}).get('policy_id') == 'role-aware-phrase-continuity-v3'
        and type(grammar['policy']['continuity'].get('register_radius')) is int
        and grammar['policy']['continuity']['register_radius'] == 12
        and grammar['policy'].get('meter_timeline', {}).get('policy_id') == 'bar-meter-timeline-v2',
        'VOICING_CONTINUITY_BINDING')
    require(source.get('family') == 'piano_grand_staff' and source.get('view_projection') is None
        and len(source['parts']) == 1 and len(source['staves']) == 2 and len(source['voices']) == 3
        and 4 <= len(source['measures']) <= 8, 'VOICING_SCORE_SCOPE')
    part = source['parts'][0]
    require(part['instrument_id'] == 'piano' and part['transposition_semitones'] == part['transposition_diatonic'] == 0,
        'VOICING_PIANO_PART')
    roles = {v['role']: v for v in source['voices']}
    require(set(roles) == {'melody', 'broken_chord', 'bass'}
        and all(v['part_id'] == part['part_id'] for v in roles.values()), 'VOICING_ROLE_TOPOLOGY')
    upper, lower = sorted(source['staves'], key=lambda s: s['number'])
    require([upper['number'], lower['number']] == [1, 2]
        and roles['melody']['semantic_staff_id'] == roles['broken_chord']['semantic_staff_id'] == upper['staff_id']
        and roles['bass']['semantic_staff_id'] == lower['staff_id'], 'VOICING_STAFF_TOPOLOGY')
    from score_data_generator.notation.phrase_continuity import phrase_variant, register_center, normalize_continuity
    spec = grammar['policy']['continuity']
    require(spec == normalize_continuity(spec), 'VOICING_CONTINUITY_CANONICAL')
    bounds = part['declared_range']
    windows = []
    for ordinal, voice in enumerate(source['voices']):
        start = 1
        for phrase in (p for p in grammar['phrases'] if p['voice_id'] == voice['voice_id']):
            end = min(start + spec['phrase_measures'] - 1, len(source['measures']))
            require((phrase['start_measure'], phrase['end_measure']) == (start, end), 'VOICING_PHRASE_PARTITION')
            gesture, shift = phrase_variant(source['seed'], ordinal, start)
            center = register_center(voice['role'], part['instrument_id'], bounds['written_min'], bounds['written_max'])
            windows.append({'voice_id': voice['voice_id'], 'start_measure': start, 'end_measure': end,
                'role': voice['role'], 'center_midi': max(bounds['written_min'], min(bounds['written_max'], center + shift)),
                'gesture': gesture})
            start = end + 1
        require(start == len(source['measures']) + 1, 'VOICING_PHRASE_CLOSURE')
    require(grammar['continuity_phrases'] == windows, 'VOICING_PHRASE_WINDOWS_RECONSTRUCTED')
    harmonies = source['harmonies']
    require(type(harmonies) is list and harmonies and structured['harmony_ids'] == [h['harmony_id'] for h in harmonies]
        and len(set(structured['harmony_ids'])) == len(harmonies), 'VOICING_HARMONY_MEMBERSHIP')
    symbols = harmony_policy['symbols']
    for index, h in enumerate(harmonies):
        recipe = {'kind': h['harmony_kind'], 'quality': h['quality'], 'degrees': h['degrees']}
        from score_data_generator.notation.harmony_timeline import recipe_index as recipe_at
        require(recipe == symbols[recipe_at(harmony_policy, index)] and h['semantic_policy'] == harmony_policy['policy_id'],
            'VOICING_HARMONY_RECIPE_BINDING')
    if 'harmony_bass' in source:
        from .harmony_bass import validate_bass_plan
        validate_bass_plan(source)
    return part, roles, harmony_policy


def _replay(source, policy, part, roles, harmony_policy):
    """Build finite domains from actual rhythmic events, then replay the DFS."""
    grammar = source['grammar_plan']
    starts, cursor = {}, Fraction(0)
    for number, measure in enumerate(source['measures'], 1):
        require(type(measure['number']) is int and measure['number'] == number, 'VOICING_MEASURE_ORDER')
        starts[number] = cursor
        duration = _rational(measure['duration'])
        require(duration > 0, 'VOICING_MEASURE_DURATION')
        cursor += duration
    starts[len(source['measures']) + 1] = cursor
    events_by_voice = {v['voice_id']: sorted((e for e in source['events'] if e['voice_id'] == v['voice_id']),
        key=lambda e: (e['measure_index'], _rational(e['onset']))) for v in roles.values()}
    melody, rows, slots, specs, actual = [], [], [], {}, {}
    for semantic_role, voice in roles.items():
        role = 'accompaniment' if semantic_role == 'broken_chord' else semantic_role
        for ordinal, event in enumerate(events_by_voice[voice['voice_id']]):
            number, onset = event['measure_index'], _rational(event['onset'])
            duration = _rational(event['duration'])
            require(type(number) is int and number in starts and number <= len(source['measures'])
                and duration > 0 and onset >= 0 and starts[number] + onset + duration <= starts[number + 1]
                and event['semantic_staff_id'] == event['display_staff_id'] == voice['semantic_staff_id'],
                'VOICING_EVENT_TIME_OWNER')
            start, end = starts[number] + onset, starts[number] + onset + duration
            if role == 'melody':
                if event['notes']:
                    pitches = tuple(_pitch(n) for n in event['notes'])
                    melody.append((start, end, role, pitches)); rows.append(melody[-1])
                continue
            matches = [(i, h) for i, h in enumerate(source['harmonies'])
                if h['anchor']['measure_index'] == number and _rational(h['anchor']['onset']) <= onset
                and onset + duration <= _rational(h['anchor']['onset']) + _rational(h['duration'])]
            require(len(matches) == 1, 'VOICING_HARMONY_EVENT_INTERVAL')
            index, harmony = matches[0]
            from score_data_generator.notation.harmony_timeline import recipe_index as recipe_at, selected as timed
            recipe_index = recipe_at(harmony_policy, index)
            nc = harmony['harmony_kind'] == 'no_chord'
            if nc:
                require(policy['degree_sets'][recipe_index] is None and event['kind'] == 'rest' and not event['notes'],
                    'VOICING_NC_ACTUAL_REST')
            if not event['notes']:
                continue
            require(not nc and event['kind'] == ('chord' if role == 'accompaniment' else 'note')
                and len(event['notes']) == (4 if role == 'accompaniment' else 1), 'VOICING_ACTUAL_LEAF_COUNT')
            pitches = tuple(_pitch(n) for n in event['notes'])
            rows.append((start, end, role, pitches))
            windows = [w for w in grammar['continuity_phrases'] if w['voice_id'] == voice['voice_id']
                and w['start_measure'] <= number <= w['end_measure']]
            require(len(windows) == 1, 'VOICING_PHRASE_WINDOW')
            window = windows[0]
            phases = [p for p in grammar['phrases'] if p['voice_id'] == voice['voice_id']
                and p['start_measure'] == window['start_measure']]
            require(len(phases) == 1, 'VOICING_PHRASE_BINDING')
            phase = (start - starts[window['start_measure']]) / (starts[window['end_measure'] + 1] - starts[window['start_measure']])
            target = phrase_target(window['gesture'], window['center_midi'], phase,
                phases[0]['motive_degrees'][ordinal % len(phases[0]['motive_degrees'])])
            low, high = REGISTERS[role]
            bounds = part['declared_range']
            low = max(low, bounds['written_min'], bounds['sounding_min'], window['center_midi'] - 12)
            high = min(high, bounds['written_max'], bounds['sounding_max'], window['center_midi'] + 12)
            if role == 'accompaniment':
                recipe = harmony_policy['symbols'][recipe_index]
                domain = candidates(harmony['root_step'], harmony['root_alter'], recipe, harmony_policy['policy_id'],
                    tuple(policy['degree_sets'][recipe_index]), policy['placement'], low, high)
                domain_pitches = tuple(c.pitches for c in domain)
            else:
                domain = ()
                step = harmony['bass_step'] or harmony['root_step']
                alter = harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter']
                domain_pitches = bass_candidates(step, alter, low, high)
                if timed(harmony_policy):
                    anchor = harmony_policy['events'][index]['bass']
                    from score_data_generator.notation.voicing import pitch
                    domain_pitches = tuple(p for p in domain_pitches
                        if p == (pitch(step, anchor['octave'], alter),))
            key = (voice['voice_id'], number, onset)
            specs[key] = dict(event=event, ordinal=ordinal, window=window, harmony=harmony,
                recipe_index=recipe_index, target=target, domain=domain,
                domain_pitches=domain_pitches, role=role, start=start, end=end)
            slots.append((key, start, end, role, None)); actual[key] = pitches
    validate_intervals(rows)
    counts = {}

    def state_for(key, selected):
        item = specs[key]
        prior, motion, previous_end, previous_phrase = (), 0, None, None
        for e in events_by_voice[key[0]]:
            e_start = starts[e['measure_index']] + _rational(e['onset'])
            if e_start >= item['start']:
                break
            if not e['notes']:
                if any(h['harmony_kind'] == 'no_chord' and h['anchor']['measure_index'] == e['measure_index']
                    and _rational(h['anchor']['onset']) <= _rational(e['onset'])
                    < _rational(h['anchor']['onset']) + _rational(h['duration']) for h in source['harmonies']):
                    prior, motion, previous_end, previous_phrase = (), 0, None, None
                continue
            old_key = (key[0], e['measure_index'], _rational(e['onset']))
            if old_key not in selected:
                continue
            old = specs[old_key]
            current = tuple(p[0] for p in selected[old_key])
            continuous = _continuous(source, old, previous_end, previous_phrase)
            old_prior = prior if continuous else ()
            pivot = sum(old_prior) // len(old_prior) if old_prior else old['target']
            motion = sum(current) // len(current) - pivot if old_prior else 0
            prior, previous_end, previous_phrase = current, old['end'], old['window']['start_measure']
        return (prior, motion) if _continuous(source, item, previous_end, previous_phrase) else ((), 0)

    def provider(slot, overlaps, selected):
        key, start, end, role, _ = slot
        item = specs[key]
        compatible = []
        for candidate in item['domain_pitches']:
            try:
                validate_intervals([*overlaps, (start, end, role, candidate)])
            except ValueError:
                continue
            compatible.append(candidate)
        prior, motion = state_for(key, selected)
        target = item['target']; pivot = sum(prior) // len(prior) if prior else target
        varied = False
        if 'pitch_motion' in source and role == 'accompaniment':
            from score_data_generator.notation.pitch_motion import behavior_for, voicing_descriptor, voicing_selection_key
            varied = behavior_for(source['pitch_motion'], part['part_id'], key[0]) == 'phrase_voicing'
        motion_keys = {}
        if varied:
            descriptor = voicing_descriptor(source['seed'], source['pitch_motion'], key[0],
                item['window']['start_measure'], source['harmonies'].index(item['harmony']),
                tuple(policy['degree_sets'][item['recipe_index']]))
            region = sorted((old for old in specs.values() if old['event']['voice_id'] == key[0]
                and old['harmony']['harmony_id'] == item['harmony']['harmony_id']
                and old['window']['start_measure'] == item['window']['start_measure']
                and old['start'] < start and (key[0], old['event']['measure_index'],
                    _rational(old['event']['onset'])) in selected), key=lambda old: old['start'])
            first = region[0]['event'] if region else None
            stable = selected[(key[0], first['measure_index'], _rational(first['onset']))] if first else None
            lookup = {candidate.pitches: candidate for candidate in item['domain']}
            motion_keys = {choice: voicing_selection_key(choice, lookup[choice].close_precursor[0][0],
                descriptor['preferred_degree'], stable) for choice in compatible}
        compatible.sort(key=lambda c: (*motion_keys.get(c, ()),
            abs(sum(p[0] for p in c) // len(c) - pivot),
            abs(sum(p[0] for p in c) // len(c) - target), c))
        retained = compatible[:12]
        harmony = item['harmony']
        from score_data_generator.notation.structured_harmony import recipe_tones
        root = (12 + {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}[harmony['root_step']] + harmony['root_alter']) % 12
        chord_pcs = {(root + interval) % 12 for _, interval in recipe_tones(
            harmony_policy['symbols'][item['recipe_index']], policy_id=harmony_policy['policy_id'])}
        retained.sort(key=lambda c: (*motion_keys.get(c, ()), *selection_key(tuple(p[0] for p in c), target, prior, motion,
            'support' if role == 'accompaniment' else 'bass', chord_pcs, key[2].denominator <= 4),
            tuple((p[1], p[2]) for p in c)))
        counts[key] = (len(item['domain_pitches']), len(compatible), len(retained))
        return tuple(retained)

    selected = allocate(slots, melody, candidate_provider=provider, interval_validator=validate_intervals)
    require(selected == actual, 'VOICING_REALIZED_SELECTION')
    reconstructed = []
    for event in source['events']:
        key = (event['voice_id'], event['measure_index'], _rational(event['onset']))
        if key not in specs or specs[key]['role'] != 'accompaniment':
            continue
        item = specs[key]
        matching = [c for c in item['domain'] if c.pitches == selected[key]]
        require(len(matching) == 1, 'VOICING_PRECURSOR_DOMAIN')
        candidate = matching[0]
        candidate_count, compatible_count, retained_count = counts[key]
        reconstructed.append({'harmony_id': item['harmony']['harmony_id'], 'recipe_index': item['recipe_index'],
            'voice_id': key[0], 'measure_index': key[1], 'onset': _wire_ratio(key[2]),
            'end': _wire_ratio(key[2] + _rational(event['duration'])), 'event_id': event['event_id'],
            'note_ids': [n['note_id'] for n in event['notes']],
            'close_precursor': [_leaf(d, p) for d, p in candidate.close_precursor],
            'final_leaves': [_leaf(d, p) for d, p in candidate.final_leaves],
            'moved_degree': candidate.moved_degree, 'candidate_count': candidate_count,
            'compatible_count': compatible_count, 'retained_count': retained_count})
    return reconstructed


def _continuous(source, item, previous_end, previous_phrase):
    if previous_end == item['start']:
        return True
    if item['role'] != 'accompaniment' or previous_end is None or previous_phrase != item['window']['start_measure']:
        return False
    event = item['event']
    states = [s for s in source['state_timeline'] if s['staff_id'] == event['semantic_staff_id']
        and s['measure_index'] <= event['measure_index']]
    require(states, 'VOICING_METRIC_STATE_REQUIRED')
    state = max(states, key=lambda s: s['measure_index'])
    rest = grouped_offbeat_rest((state['meter_count'], state['meter_unit']), state['beat_groups'],
        _rational(event['onset']), _rational(event['duration']))
    return rest is not None and item['start'] - previous_end == rest


def validate_voicing_source(source):
    from .piano_display import music_source
    source = music_source(source)
    """Reject missing/extra selections and independently reconstruct actual music."""
    require(type(source) is dict, 'VOICING_SOURCE_FIELDS')
    from .constrained_voicing import selected as constrained_selected, validate as validate_constrained
    if constrained_selected(source):
        return validate_constrained(source)
    selected = 'voicing' in source
    _stage(source, selected)
    if not selected:
        poly = source.get('polyphony')
        require(not (type(poly) is dict and type(poly.get('policy')) is dict
            and poly['policy'].get('policy_id') == VOICED_POLICY),
            'VOICING_SELECTION_REQUIRED')
        return None
    plan = source['voicing']
    require(type(plan) is dict and set(plan) == {'policy', 'realizations'}, 'VOICING_PLAN_FIELDS')
    policy = plan['policy']
    part, roles, harmony_policy = _context(source, policy)
    claims = plan['realizations']
    require(type(claims) is list and len(claims) <= 256, 'VOICING_REALIZATION_BOUND')
    for row in claims:
        require(type(row) is dict and set(row) == REALIZATION_FIELDS
            and all(type(row[k]) is str and row[k] for k in ('harmony_id', 'voice_id', 'event_id'))
            and all(type(row[k]) is int for k in ('recipe_index', 'measure_index', 'candidate_count', 'compatible_count', 'retained_count'))
            and type(row['note_ids']) is list and len(row['note_ids']) == 4
            and all(type(n) is str and n for n in row['note_ids']) and len(set(row['note_ids'])) == 4
            and (row['moved_degree'] is None or type(row['moved_degree']) is int), 'VOICING_REALIZATION_FIELDS')
        _rational(row['onset']); _rational(row['end'])
        for key in ('close_precursor', 'final_leaves'):
            require(type(row[key]) is list and len(row[key]) == 4
                and all(type(leaf) is dict and set(leaf) == LEAF_FIELDS and type(leaf['degree']) is int for leaf in row[key]),
                'VOICING_LEAF_FIELDS')
            for leaf in row[key]:
                _pitch(leaf)
    reconstructed = _replay(source, policy, part, roles, harmony_policy)
    require(claims == reconstructed, 'VOICING_REALIZATIONS_RECONSTRUCTED')
    return {'status': 'PASSED', 'policy_id': POLICY, 'placement': policy['placement'],
        'register_profile': policy['register_profile'], 'actual_attacks': len(reconstructed),
        'rootless_recipe_indices': [i for i, d in enumerate(policy['degree_sets']) if d is not None and 1 not in d]}


def validate_requested_voicing(source, selected, request):
    require(('voicing' in source) == (request is not None) and ('voicing' in selected) == (request is not None),
        'VOICING_REQUEST_REQUIRED')
    for actual in (source,) if selected is source else (source, selected):
        if request is not None:
            require(actual['voicing'].get('policy') == request, 'VOICING_REQUEST_POLICY_BINDING')
        validate_voicing_source(actual)


def expected_passing_rhythm(source):
    """Rebuild only explicit passing windows, never infer them from event cells.

    The bridge reader first checks actual owners, times, anchors, pitches and
    forbidden boundaries. This companion join gives existing rhythm readers
    the exact declared replacement cells while retaining their other checks.
    """
    from .constrained_voicing import selected, expected_passings
    if not selected(source):
        return {}
    from score_data_generator.notation.constrained_voicing import normalize
    policy = source['voicing']['policy']
    harmony = source['structured_harmony']['policy']
    require(normalize(policy, harmony) == policy, 'PASSING_RHYTHM_CANONICAL')
    expected_passings(source)
    declarations = {r['event_id']: r for r in harmony['events']}
    voices = {v['voice_id'] for v in source['voices']}
    result = {}
    for window in policy['passing']['windows']:
        if window['voice_id'] not in voices:
            require(source.get('view_projection') is not None, 'PASSING_RHYTHM_VOICE_OWNER')
            continue
        declaration = declarations[window['from_harmony']]
        times = [Fraction(*declaration['onset']),
            *(Fraction(*value) for value in window['interior_onsets']),
            Fraction(*declaration['onset']) + Fraction(*declaration['duration'])]
        key = window['voice_id'], declaration['measure_index']
        require(key not in result, 'PASSING_RHYTHM_OVERLAP')
        spans = []
        for start, end in zip(times, times[1:]):
            duration = end - start
            spellings = [(base, dots) for base in (1, 2, 4, 8, 16, 32, 64)
                for dots in (0, 1, 2)
                if Fraction(2 ** (dots + 1) - 1, base * 2 ** dots) == duration]
            require(len(spellings) == 1, 'PASSING_RHYTHM_SINGLE_NOTATED_DURATION')
            base, dots = spellings[0]
            spans.append((start, duration, {'base': base, 'dots': dots, 'tuplet_ratio': None}))
        result[key] = spans
    return result
