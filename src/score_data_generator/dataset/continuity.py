"""Independent replay of the public bounded continuity contract.

Only public source values enter this reader: no composition imports, stored PASS,
producer candidate list, native renderer or prior request transcript is trusted.
The public integer objective is shared; candidate spelling and ownership are not.
"""
from score_data_generator.notation.rule_sampling import POLICIES as RULE_SAMPLING_POLICIES
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio
from .grammar_plan import _active, _signature, _pitch_class
from score_data_generator.notation.phrase_continuity import (METERED_POLICY, GROUPED_POLICY, normalize_continuity, MAX_CANDIDATES,
    phrase_variant, register_center, phrase_target, selection_key, arpeggio_target)

INTERVALS = {"major": (0, 4, 7), "minor": (0, 3, 7), "dominant7": (0, 4, 7, 10),
    "major7": (0, 4, 7, 11), "minor7": (0, 3, 7, 10), "diminished": (0, 3, 6), "sus4": (0, 5, 7)}
NATURALS = (0, 2, 4, 5, 7, 9, 11)


def _source_pitch(note):
    p = note["written_pitch"]
    require(type(p["octave"]) is int and type(p["alter"]) is int, "CONTINUITY_PITCH_TYPE")
    degree = p["octave"] * 7 + "cdefgab".index(p["step"])
    midi = 12 * (p["octave"] + 1) + NATURALS[degree % 7] + p["alter"]
    require(note["sounding_midi"] == midi, "CONTINUITY_WRITTEN_SOUNDING")
    return midi, degree, p["alter"]


def _scale_pool(state, lo, hi, prior, direction, *, wide=False):
    result = []
    for degree in (range(0, 70) if wide else range(7, 56)):
        step = "cdefgab"[degree % 7]
        alter = _signature(step, state["key_fifths"])
        local = (degree - 4 * state["key_fifths"] - (5 if state["key_mode"] == "minor" else 0)) % 7
        ascending = degree > prior if prior is not None and degree != prior else direction
        if state["key_mode"] == "minor" and (state["minor_policy"] == "harmonic" and local == 6
                or state["minor_policy"] == "melodic" and ascending and local in {5, 6}):
            alter += 1
        midi = 12 * (degree // 7 + 1) + NATURALS[degree % 7] + alter
        if lo <= midi <= hi:
            result.append((midi, degree, alter))
    return result


def _harmony_pool(harmony, lower, upper):
    result = []
    offsets = (0, 3, 4) if harmony["quality"] == "sus4" else (0, 2, 4, 6)
    tones = tuple(zip(offsets, INTERVALS.get(harmony["quality"], ())))
    if harmony.get("semantic_policy") in {"structured-harmony-v1", "structured-harmony-extensions-v1", 'structured-harmony-timeline-v1'}:
        from score_data_generator.notation.structured_harmony import recipe_tones
        recipe = {"kind": harmony["harmony_kind"], "quality": harmony["quality"], "degrees": harmony["degrees"]}
        tones = tuple((degree - 1, interval) for degree, interval in recipe_tones(recipe,
            policy_id=harmony["semantic_policy"]))
    for octave in (range(0, 9) if lower < 24 or upper > 96 else range(1, 8)):
        root_degree = octave * 7 + "cdefgab".index(harmony["root_step"])
        root = 12 * (octave + 1) + NATURALS[root_degree % 7] + harmony["root_alter"]
        for offset, interval in tones:
            degree, midi = root_degree + offset, root + interval
            alter = midi - (12 * (degree // 7 + 1) + NATURALS[degree % 7])
            if lower <= midi <= upper and -2 <= alter <= 2:
                result.append((midi, degree, alter))
    return result


def validate_continuity_source(source):
    plan = source.get('grammar_plan')
    if plan is None or 'continuity' not in plan['policy']:
        require(plan is None or 'continuity_phrases' not in plan, 'CONTINUITY_POLICY_REQUIRED')
        return
    from .rhythm_slash import selected_event_ids, validate_source as validate_rhythm_slash
    slash_ids = selected_event_ids(source)
    if slash_ids:
        validate_rhythm_slash(source)
        roles_by_voice = {voice['voice_id']: voice['role'] for voice in source['voices']}
        require(all((roles_by_voice[event['voice_id']] == 'broken_chord' for event in source['events'] if event['event_id'] in slash_ids)) and (not any((key in source for key in ('piano_layout', 'voicing', 'pitch_motion')))), 'RHYTHM_SLASH_CONTINUITY_SELECTION_SCOPE')
        from .planned_extensions import planned_extensions
        require(not planned_extensions(source), 'RHYTHM_SLASH_CONTINUITY_EXTENSION_SCOPE')
    policy = plan['policy']
    spec = policy['continuity']
    form_v2 = type(policy.get('section_form')) is dict and policy['section_form'].get('policy_id') == 'sectional-form-plan-v2'
    from score_data_generator.notation.metric_rhythm import selected as metric_selected, pickup_selected
    metric_rhythm = metric_selected(source)
    pickup = pickup_selected(source)
    from .tonal_context import selected as tonal_selected, validate_tonal_source
    tonal = tonal_selected(source)
    if tonal:
        validate_tonal_source(source)
    minor = not tonal and policy.get('mode') == 'minor' and (source.get('composition', {}).get('policy_id') == 'composable-music-v1')
    if minor:
        from score_data_generator.notation.composable_minor import check_source
        check_source(source)
    require(spec == normalize_continuity(spec), 'CONTINUITY_CANONICAL_POLICY')
    grouped = spec['policy_id'] == GROUPED_POLICY
    metered = spec['policy_id'] in {METERED_POLICY, GROUPED_POLICY}
    from score_data_generator.notation.meter_timeline import GROUPED_METERS
    require(not any((k in policy for k in (('nested_tuplet', 'mixed_tuplet') if metric_rhythm else ('nested_tuplet', 'mixed_tuplet', 'tuplet_presentation')))) and (policy['pickup_duration'] is None or pickup) and (tonal or metric_rhythm or (not policy['key_changes'])) and (not policy['midbar_clef']) and all((t != 'relation:tie' and (not t.startswith('rhythm:tuplet_')) for t in policy['rhythm_targets'])), 'CONTINUITY_GRAMMAR_SCOPE')
    from .ossia import complete_piano_view
    require(source['family'] in {'lead_sheet', 'piano_grand_staff'} and len(source['parts']) == 1 and (4 <= len(source['measures']) <= (128 if form_v2 else 64)) and (source.get('view_projection') is None or complete_piano_view(source)), 'CONTINUITY_SCORE_SCOPE')
    part = source['parts'][0]
    bounds = part['declared_range']
    require(part['transposition_semitones'] == part['transposition_diatonic'] == 0 and all(((s['meter_count'], s['meter_unit']) in (GROUPED_METERS if grouped else ((3, 4), (4, 4))) if metered else (s['meter_count'], s['meter_unit']) == (4, 4) for s in source['state_timeline'])) and all((e['semantic_staff_id'] == e['display_staff_id'] for e in source['events'])), 'CONTINUITY_FRAME_SCOPE')
    selected_points = bool(source.get('musical_notation')) and source.get('composition', {}).get('policy_id') == 'composable-music-v1'
    if selected_points:
        from score_data_generator.notation.composable_expressions import check_source
        check_source(source)
    from score_data_generator.notation.pedal_policy import metric_axes_context
    metric_pedals = metric_axes_context(source['family'], source.get('composition'), policy, source.get('pedal_timeline'))
    if metric_pedals:
        from .pedal_timeline import validate_pedal_source
        validate_pedal_source(source)
    require(not source.get('tablature') and (not source.get('instrumentation')) and (not source.get('instrument_techniques')) and (not source.get('pedal_timeline') or metric_pedals) and (not source.get('musical_notation') or selected_points), 'CONTINUITY_OPTIONAL_COMPONENT_SCOPE')
    poly = source.get('polyphony')
    from score_data_generator.notation.accompaniment_patterns import supports_planned_piano, normalize_policy
    require(poly is None or (type(poly) is dict and supports_planned_piano(poly.get('policy'))), 'CONTINUITY_POLYPHONY_SCOPE')
    roles = [v['role'] for v in source['voices']]
    if metered:
        from score_data_generator.notation.meter_timeline import normalize_timeline
        require(source['family'] == 'piano_grand_staff' and part['instrument_id'] == 'piano' and (len(source['measures']) <= (128 if form_v2 and metric_rhythm else 32 if metric_rhythm else 8 if grouped else 16)) and (len(source['staves']) == 2) and (sorted(roles) == sorted(['melody', 'broken_chord', 'bass'] + (['support'] if poly and poly.get('policy', {}).get('policy_id') == 'planned-piano-textures-v3' and (poly['policy']['piano_voice_count'] == 4) else []))) and (policy['mode'] == 'major' and all((s['key_mode'] == 'major' for s in source['state_timeline'])) or minor or tonal) and (policy['meter_display'] == 'numeric') and (type(poly) is dict) and (type(poly.get('policy')) is dict) and (poly['policy'].get('policy_id') == (poly['policy']['policy_id'] if 'score_variation' in source and poly['policy'].get('policy_id') in {'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} else ('grouped-piano-accompaniment-v2' if 'voicing' in source else 'grouped-piano-accompaniment-v1') if grouped else 'metered-piano-accompaniment-v1')) and (poly['policy'] == normalize_policy(poly['policy'])) and ('meter_timeline' in policy), 'CONTINUITY_METERED_COMBINATION_REQUIRED')
        first = source['state_timeline'][0]
        require(policy['meter_timeline'] == normalize_timeline(policy['meter_timeline'], initial_meter=(first['meter_count'], first['meter_unit']), measure_count=len(source['measures']), **{'initial_groups': policy['beat_groups']} if grouped else {}, **{'section_form': policy['section_form']} if form_v2 else {}), 'CONTINUITY_METERED_TIMELINE')
    else:
        require('meter_timeline' not in policy and (poly is None or poly['policy'].get('policy_id') != 'metered-piano-accompaniment-v1'), 'CONTINUITY_LEGACY_METERED_COMBINATION')
    if source['family'] == 'lead_sheet':
        require(poly is None and len(source['staves']) == 1 and (roles == ['melody']), 'CONTINUITY_LEAD_TOPOLOGY')
    else:
        require(poly is not None and len(source['staves']) == 2 and (sorted(roles) in [sorted(['melody', 'broken_chord', 'bass']), sorted(['melody', 'broken_chord', 'bass', 'support'])]), 'CONTINUITY_PIANO_TOPOLOGY')
    require(not source['navigation']['repeats'] and (not source['navigation']['endings']) and (not source['navigation']['marks']) and (not source.get('grace_groups')) and (metric_rhythm or not any((r['kind'] == 'tie' for r in source['relations']))), 'CONTINUITY_RELATION_SCOPE')
    expected = []
    form_ends = None
    if 'section_form' in policy:
        from score_data_generator.notation.sectional_form import normalize as normalize_form
        form = normalize_form(policy['section_form'], len(source['measures']))
        require(metric_rhythm, 'CONTINUITY_FORM_METRIC_CONTEXT')
        form_ends = {s['start_measure']: s['start_measure'] + s['measure_count'] - 1 for s in form['sections']}
    for ordinal, voice in enumerate(source['voices']):
        require(voice['role'] in {'melody', 'bass', 'support', 'block_chord', 'broken_chord'}, 'CONTINUITY_ROLE')
        start = 1
        for phrase in (p for p in plan['phrases'] if p['voice_id'] == voice['voice_id']):
            end = form_ends.get(start) if form_ends is not None else min(start + spec['phrase_measures'] - 1, len(source['measures']))
            require((phrase['start_measure'], phrase['end_measure']) == (start, end), 'CONTINUITY_PHRASE_PARTITION')
            gesture_seed = source['seed']
            from score_data_generator.notation.rule_sampling import selected as rule_selected, address, integer
            if rule_selected(source.get('score_variation')) and (not any((k in source for k in ('voicing', 'piano_layout')))):
                gesture_seed = integer(address(source['score_variation'], 'pitch', 'continuity_gestures'), 2 ** 63)
            gesture, shift = phrase_variant(gesture_seed, ordinal, start)
            center = register_center(voice['role'], part['instrument_id'], bounds['written_min'], bounds['written_max'])
            if 'piano_layout' in source and voice['role'] in {'bass', 'broken_chord'}:
                from score_data_generator.notation.piano_layout import REGISTERS
                center = REGISTERS['accompaniment' if voice['role'] == 'broken_chord' else 'bass'][2]
            expected.append({'voice_id': voice['voice_id'], 'start_measure': start, 'end_measure': end, 'role': voice['role'], 'center_midi': max(bounds['written_min'], min(bounds['written_max'], center + shift)), 'gesture': gesture})
            if 'register_plan' in source:
                from score_data_generator.notation.register_plan import window_for
                expected[-1]['center_midi'] = window_for(source['register_plan'], voice['voice_id'], start)['center_midi']
            start = end + 1
    if type(source.get('piano_layout')) is dict and 'register_window' in source['piano_layout'].get('policy', {}):
        from .piano_layout import validate_window_receipt
        receipt = validate_window_receipt(source)
        windows = {(w['voice_id'], w['start_measure'], w['end_measure']): w for w in receipt['phrases']}
        expected = [{**w, 'center_midi': windows[w['voice_id'], w['start_measure'], w['end_measure']]['realized_center']} if w['role'] == 'broken_chord' else w for w in expected]
    actual = plan.get('continuity_phrases')
    require(type(actual) is list and len(actual) == len(expected) and all((type(w) is dict and type(w.get('center_midi')) is int and (type(w.get('start_measure')) is int) and (type(w.get('end_measure')) is int) for w in actual)) and (actual == expected), 'CONTINUITY_PHRASE_DECLARATION')
    reconstructed_counts = []
    for voice in source['voices']:
        if 'piano_layout' not in source and 'voicing' not in source or voice['role'] == 'melody':
            reconstructed_counts.extend(_replay_voice(source, voice, part, expected, spec))
    from .planned_extensions import planned_extensions, validate_candidate_counts
    if planned_extensions(source):
        validate_candidate_counts(source, reconstructed_counts)
    from .piano_layout import validate_layout_source
    validate_layout_source(source)
    from .voicing import validate_voicing_source
    validate_voicing_source(source)


def _replay_voice(source, voice, part, windows, spec):
    if source['grammar_plan']['policy'].get('section_form', {}).get('policy_id') == 'sectional-form-plan-v2' and voice['role'] == 'melody':
        from .sectional_form import validate_v2_melody
        validate_v2_melody(source, voice)
        return []
    previous, previous_end, previous_motion, diatonic, direction = (), None, 0, None, True
    previous_phrase = None
    from .rhythm_slash import selected_event_ids
    slash_ids = selected_event_ids(source)
    # The original pitch of an abstracted event is not chart truth. Only the
    # two subsequent connected choices can depend on its previous-pitch and
    # motion state. Their actual values remain bound to the public preserved
    # projection and are checked against the original legal spelling domain.
    # A rhythmic break ends this dependency; later choices replay exactly.
    unresolved_predecessors = 0
    motion_policy = source.get('pitch_motion')
    varied_melody, history = False, ()
    if motion_policy is not None:
        from score_data_generator.notation.pitch_motion import behavior_for, melody_descriptor, melody_selection_key
        varied_melody = behavior_for(motion_policy, voice['part_id'], voice['voice_id']) == 'motivic_melody'
    from .accompaniment_patterns import is_accompaniment
    from score_data_generator.notation.accompaniment_patterns import pattern_for_measure
    patterned = is_accompaniment(source.get("polyphony")) and voice["role"] == "broken_chord"
    from .planned_extensions import planned_extensions, requirements, constrained_candidates
    extended = planned_extensions(source)
    from .harmony_response import response_selection
    response = response_selection(source)
    exact_slash = 'harmony_bass' in source or extended and source['structured_harmony']['policy']['slash_bass']
    required_by_event = {}
    if extended and patterned:
        for row in requirements(source):
            required_by_event.setdefault(row["event"]["event_id"], []).append(row)
    counts = []
    grouped = spec["policy_id"] == GROUPED_POLICY
    metered = spec["policy_id"] in {METERED_POLICY, GROUPED_POLICY}
    from score_data_generator.notation.meter_timeline import GROUPED_METERS
    starts, durations, metric_phases = {}, {}, {}
    from score_data_generator.notation.metric_rhythm import pickup_selected, metric_context_from_grammar
    pickup = pickup_selected(source)
    if pickup:
        first = source['state_timeline'][0]
        grammar = source['grammar_plan']['policy']
        metrics = metric_context_from_grammar(grammar, (first['meter_count'], first['meter_unit']),
            grammar['beat_groups'], len(source['measures']))
        metric_phases = {m.measure_index: m.metric_phase for m in metrics}
    if metered:
        prefix = Fraction(0)
        for number, measure in enumerate(source["measures"], 1):
            duration = _ratio(measure["duration"])
            require(type(measure["number"]) is int and measure["number"] == number
                and (duration == metrics[0].duration and measure['kind'] == 'pickup' if pickup and number == 1 else
                    duration in ({Fraction(*m) for m in GROUPED_METERS} if grouped else (Fraction(3, 4), Fraction(1)))), "CONTINUITY_METERED_MEASURE_FRAME")
            starts[number], durations[number] = prefix, duration
            prefix += duration
        starts[len(source["measures"]) + 1] = prefix
    ordinal = 0; bounds = part["declared_range"]
    global_groups=[r for r in source['relations'] if 'logical_leaves' in r and r.get('parent_tuplet_id') is None]
    continued=set()
    if global_groups:
        from .rational_tuplets import validate_windows
        validate_windows(source)
        continued={identity for r in global_groups for leaf in r['logical_leaves'] for identity in leaf['fragment_event_ids'][1:]}
    events = sorted((e for e in source["events"] if e["voice_id"] == voice["voice_id"]), key=lambda e: (e["measure_index"], _ratio(e["onset"])))
    for event in events:
        if event["kind"] == "mrest":
            continue
        if event['event_id'] in continued:
            if event['notes']:
                absolute=starts[event['measure_index']]+_ratio(event['onset'])
                require(previous_end==absolute and tuple(_source_pitch(n)[0] for n in event['notes'])==previous,
                    'CONTINUITY_RATIONAL_HELD_LEAF')
                previous_end=absolute+_ratio(event['duration'])
            continue
        # Historical C1 counts rests in its cell ordinal. The explicit metered
        # policy counts actual sounding attacks and leaves pitch state at rests.
        if metered and not grouped and not event["notes"] and event['event_id'] not in slash_ids:
            continue
        note_ordinal = ordinal; ordinal += 1
        if event['event_id'] in slash_ids:
            number, onset, duration = event['measure_index'], _ratio(event['onset']), _ratio(event['duration'])
            window = next(w for w in windows if w['voice_id'] == voice['voice_id']
                and w['start_measure'] <= number <= w['end_measure'])
            absolute = starts[number] + onset if metered else number - 1 + onset
            previous, previous_motion = (), 0
            previous_end, previous_phrase = absolute + duration, window['start_measure']
            unresolved_predecessors = 2
            continue
        if not event["notes"]:
            if response and voice['role'] in {'bass', 'broken_chord'} and any(
                h['harmony_kind'] == 'no_chord' and h['anchor']['measure_index'] == event['measure_index']
                and _ratio(h['anchor']['onset']) <= _ratio(event['onset'])
                    < _ratio(h['anchor']['onset']) + _ratio(h['duration']) for h in source['harmonies']):
                previous, previous_end, previous_motion, diatonic, direction = (), None, 0, None, True
                previous_phrase = None
            continue
        number, onset, duration = event["measure_index"], _ratio(event["onset"]), _ratio(event["duration"])
        metric_onset = onset + metric_phases.get(number, Fraction(0))
        window = next(w for w in windows if w["voice_id"] == voice["voice_id"] and w["start_measure"] <= number <= w["end_measure"])
        phrase = next(p for p in source["grammar_plan"]["phrases"] if p["voice_id"] == voice["voice_id"] and p["start_measure"] == window["start_measure"])
        if metered:
            absolute = starts[number] + onset
            phrase_start = starts[window["start_measure"]]
            phase = (absolute - phrase_start) / (starts[window["end_measure"] + 1] - phrase_start)
        else:
            absolute = number - 1 + onset
            phase = (number - window["start_measure"] + onset) / (window["end_measure"] - window["start_measure"] + 1)
        target = phrase_target(window["gesture"], window["center_midi"], phase,
            0 if phrase['transform'] == 'harmonic_owner' and not phrase['motive_degrees'] else
            phrase["motive_degrees"][note_ordinal % len(phrase["motive_degrees"])])
        offbeat = patterned and pattern_for_measure(source["polyphony"]["policy"]["patterns"],
            spec["phrase_measures"], number, policy_id=source['polyphony']['policy']['policy_id']) == "offbeat_chords"
        rule_chord = (patterned and source['polyphony']['policy']['policy_id'] == 'rule-planned-piano-textures-v1'
            and source['polyphony']['policy']['patterns'][number-1] == 'sustained_chords')
        if varied_melody:
            target = melody_descriptor(source['seed'], motion_policy, voice['voice_id'],
                window['start_measure'], note_ordinal, window['center_midi'])['target_midi']
        continuous = previous_end == absolute or (offbeat and previous_end is not None
            and previous_phrase == window["start_measure"] and 0 <= absolute - previous_end <= Fraction(1, 8))
        if grouped and offbeat:
            from score_data_generator.notation.accompaniment_patterns import grouped_offbeat_rest
            state = _active(source['state_timeline'], event['semantic_staff_id'], number, onset)
            rest = grouped_offbeat_rest((state['meter_count'], state['meter_unit']), state['beat_groups'], onset, duration,
                **({'pickup_phase': metric_phases[number]} if pickup and number == 1 else {}))
            continuous = previous_end == absolute or (rest is not None and previous_end is not None
                and previous_phrase == window['start_measure'] and absolute - previous_end == rest)
        if not continuous:
            unresolved_predecessors = 0
        prior, motion = (previous, previous_motion) if continuous else ((), 0)
        if varied_melody and not continuous:
            history = ()
        lower = max(bounds["written_min"], window["center_midi"] - spec["register_radius"])
        upper = min(bounds["written_max"], window["center_midi"] + spec["register_radius"])
        if 'register_plan' in source:
            from score_data_generator.notation.register_plan import window_for
            register = window_for(source['register_plan'], voice['voice_id'], event['measure_index'])
            lower, upper = max(lower, register['written_min']), min(upper, register['written_max'])
        if extended:
            lower = max(lower, bounds["sounding_min"])
            upper = min(upper, bounds["sounding_max"])
        harmonies = [h for h in source["harmonies"] if h["anchor"]["measure_index"] == number]
        attack_harmony = max((h for h in harmonies if _ratio(h['anchor']['onset']) <= onset),
            key=lambda h: _ratio(h['anchor']['onset']))
        nc = response and attack_harmony['harmony_kind'] == 'no_chord'
        cadence = (voice["role"] == "melody" and phrase["cadence"] != "continuation"
            and not nc and number == phrase["end_measure"] and onset + duration == (durations[number] if metered else 1))
        harmony = max((h for h in harmonies if cadence or _ratio(h["anchor"]["onset"]) <= onset), key=lambda h: _ratio(h["anchor"]["onset"]))
        require(not nc or voice['role'] == 'melody' and not required_by_event.get(event['event_id']),
            'CONTINUITY_NC_MELODY_ONLY')
        harmonic = [] if nc else _harmony_pool(harmony, bounds["written_min"], bounds["written_max"])
        root = None if nc else _pitch_class(harmony["root_step"], harmony["root_alter"])
        chord_pcs = {p[0] % 12 for p in harmonic}
        if voice["role"] == "melody":
            state = _active(source["state_timeline"], event["semantic_staff_id"], number, onset)
            pool = [p for p in _scale_pool(state, lower, upper, diatonic, direction, wide='register_plan' in source) if not cadence or p[0] % 12 == root]
        else:
            pool = [p for p in harmonic if lower <= p[0] <= upper]
            if voice["role"] == "bass":
                bass = _pitch_class(harmony["bass_step"] or harmony["root_step"], harmony["bass_alter"] if harmony["bass_step"] else harmony["root_alter"])
                pool = [p for p in pool if p[0] % 12 == bass]
                if exact_slash:
                    step = harmony['bass_step'] or harmony['root_step']
                    alter = harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter']
                    pool = [p for p in pool if ('cdefgab'[p[1] % 7], p[2]) == (step, alter)]
        pool = sorted(set(pool))
        if voice["role"] == "broken_chord" and not offbeat and not rule_chord:
            target = arpeggio_target([p[0] for p in pool], window["center_midi"], note_ordinal)
        size = 3 if offbeat or rule_chord or voice["role"] == "support" and part["instrument_id"] == "piano" else 1
        if extended:
            choices, enumerated = constrained_candidates(pool, size, offbeat=offbeat,
                required=required_by_event.get(event["event_id"], []), lower=lower, upper=upper)
            counts.append({"voice_id": voice["voice_id"], "measure_index": number,
                "onset": dict(event["onset"]), "pool_count": len(pool), "enumerated_count": enumerated,
                "legal_count": len(choices), "scored_count": min(MAX_CANDIDATES, len(choices))})
        else:
            choices = [tuple(pool[i:i + size]) for i in range(len(pool) - size + 1)]
            choices = [c for c in choices if len({p[0] for p in c}) == size]
            if offbeat or rule_chord:
                choices = [c for c in choices if len({p[0] % 12 for p in c}) == 3]
        if "metric_rhythm" in source["grammar_plan"]["policy"]:
            required = [r for r in source["grammar_plan"]["policy"]["state_context"]["ties"]
                if r["voice_id"] == voice["voice_id"] and r["from_measure"] + 1 == number and not onset]
            for obligation in required:
                before = [e for e in events if e["measure_index"] == number - 1][-1]
                inherited = _source_pitch(before["notes"][obligation["leaf_index"]])
                choices = [c for c in choices if inherited in c]
        legal_choices = tuple(choices) if unresolved_predecessors else ()
        if (source.get('score_variation', {}).get('policy', {}).get('policy_id') in RULE_SAMPLING_POLICIES
                and voice['role'] == 'bass'):
            declaration = next(h for h in source['structured_harmony']['policy']['events']
                if h['measure_index'] == number and Fraction(*h['onset']) <= onset
                    < Fraction(*h['onset']) + Fraction(*h['duration']))
            if declaration['bass'] is not None and 'octave' in declaration['bass']:
                fixed = (12 * (declaration['bass']['octave'] + 1)
                    + NATURALS['cdefgab'.index(harmony['bass_step'] or harmony['root_step'])]
                    + (harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter']))
                choices = [c for c in choices if all(p[0] == fixed for p in c)]
        pivot = sum(prior) // len(prior) if prior else target
        def varied_key(choice):
            return (*melody_selection_key(tuple(p[0] for p in choice), target, prior, motion,
                chord_pcs, metric_onset.denominator <= 4 and not nc, history),
                tuple((p[1], p[2]) for p in choice))
        if varied_melody:
            choices.sort(key=varied_key)
        else:
            choices.sort(key=lambda c: (abs(sum(p[0] for p in c) // len(c) - pivot), abs(sum(p[0] for p in c) // len(c) - target), c))
        choices = choices[:MAX_CANDIDATES]
        require(bool(choices), "CONTINUITY_CANDIDATE_CAPACITY")
        best = min(choices, key=varied_key) if varied_melody else min(choices, key=lambda c: (*selection_key(tuple(p[0] for p in c), target, prior, motion,
            "support" if offbeat else voice["role"], chord_pcs, metric_onset.denominator <= 4 and not nc), tuple((p[1], p[2]) for p in c)))
        from score_data_generator.notation.rule_sampling import selected as rule_selected, address, choose
        if (rule_selected(source.get('score_variation')) and not varied_melody
                and voice['role'] != 'melody' and not any(k in source for k in ('voicing', 'piano_layout'))):
            # Candidate enumeration/spelling above is independent of the
            # composer. Only the public rational draw law is shared.
            best = choose(address(source['score_variation'], 'pitch', voice['part_id'], voice['voice_id'],
                window['start_measure'], number, [onset.numerator, onset.denominator], note_ordinal), choices,
                costs=[selection_key(tuple(p[0] for p in c), target, prior, motion,
                    'support' if offbeat or rule_chord else voice['role'], chord_pcs, metric_onset.denominator <= 4 and not nc)[0]
                    for c in choices])
        actual = tuple(_source_pitch(n) for n in event["notes"])
        if unresolved_predecessors:
            require(actual in legal_choices, 'RHYTHM_SLASH_PRESERVED_CONTINUITY_DOMAIN')
            best = actual
            unresolved_predecessors -= 1
        else:
            require(actual == best, "CONTINUITY_REALIZED_SELECTION")
        current = tuple(p[0] for p in best)
        if varied_melody:
            history = (*history, current)[-4:]
        if diatonic is not None and best[-1][1] != diatonic:
            direction = best[-1][1] > diatonic
        diatonic = best[-1][1]
        previous_motion = sum(current) // len(current) - pivot if prior else 0
        previous, previous_end = current, absolute + duration
        previous_phrase = window["start_measure"]
    return counts
