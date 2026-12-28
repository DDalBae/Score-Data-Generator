"""Independent portable checks for optional planned musical grammar."""
from collections import Counter
from fractions import Fraction
import hashlib
from .contract import require
from .grouped_graph import _ratio


def _signature(step, fifths):
    return 1 if fifths > 0 and step in "fcgdaeb"[:fifths] else -1 if fifths < 0 and step in "beadgcf"[:-fifths] else 0


def _active(states, staff, measure, onset):
    return max((s for s in states if s["staff_id"] == staff and (s["measure_index"], _ratio(s["onset"])) <= (measure, onset)),
        key=lambda s: (s["measure_index"], _ratio(s["onset"])))


def _pitch_class(step, alter):
    return ({"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[step] + alter) % 12


def _seed(seed, name):
    return int.from_bytes(hashlib.sha256(f"{seed}:planned-tonal-rhythm-v1:{name}".encode()).digest()[:8], "big")


def _duration(value, nested_ratio=None):
    require(type(value) is dict and set(value) == {"base", "dots", "tuplet_ratio"}
        and type(value["base"]) is int and value["base"] in {1, 2, 4, 8, 16, 32, 64}
        and type(value["dots"]) is int and 0 <= value["dots"] <= 2
        and value["tuplet_ratio"] in (None, [3, 2], [5, 4], [6, 4], [7, 4], [9, 8], nested_ratio), "GRAMMAR_NOTATED_DURATION")
    result = sum((Fraction(1, value["base"] * 2**n) for n in range(value["dots"] + 1)), Fraction(0))
    ratio = value["tuplet_ratio"]
    return result * Fraction(ratio[1], ratio[0]) if ratio else result


def validate_grammar_source(semantic):
    from .piano_display import music_source
    semantic = music_source(semantic)
    plan = semantic.get("grammar_plan")
    if plan is None:
        return
    from .rhythm_slash import selected_event_ids, validate_source as validate_rhythm_slash
    slash_ids = selected_event_ids(semantic)
    if slash_ids:
        validate_rhythm_slash(semantic)
    repeated_targets = set()
    if semantic.get("measure_repeats", {}).get("policy", {}).get("policy_id") == "previous-measure-repeat-v2":
        from .measure_repeats import validate_repeat_source
        validate_repeat_source(semantic)
        repeated_targets = {identity for row in semantic["measure_repeats"]["repeats"]
            for identity in row["target_event_ids"]}
    if semantic.get('beat_repeats',{}).get('policy',{}).get('policy_id') == 'previous-beat-repeat-v2':
        from .beat_repeats import validate_repeat_source
        validate_repeat_source(semantic)
        repeated_targets.update(identity for row in semantic['beat_repeats']['repeats']
            for identity in row['target_event_ids'])
    from .planned_extensions import planned_extensions
    from .piano_layout import composable_layout
    additional = {"extension_algorithm", "extension_reservations", "candidate_counts"} if planned_extensions(semantic) else set()
    if composable_layout(semantic):
        additional.add("hand_allocation")
    require(type(plan) is dict and set(plan) - additional - ({"continuity_phrases"} if type(plan.get("policy")) is dict and "continuity" in plan["policy"] else set()) == {"policy", "phrase_seed", "rhythm_seed", "harmony_seed", "phrases", "cells", "harmonies"}, "GRAMMAR_PLAN_FIELDS")
    policy = plan["policy"]
    require(type(policy) is dict and set(policy) - {"section_form", "metric_rhythm", "tuplet_presentation", "mixed_tuplet", "nested_tuplet", "continuity", "meter_timeline", "part_rhythm_plan", "phrase_variation", "state_context", "tonal_context"} == {"policy_id", "style", "mode", "minor_policy", "beat_groups",
        "meter_display", "rhythm_targets", "pickup_duration", "key_changes", "midbar_clef"}
        and policy["policy_id"] == "planned-tonal-rhythm-v1"
        and all(type(policy[k]) is str for k in ("style", "mode", "minor_policy", "meter_display"))
        and policy["style"] in {"naturalistic", "notation_stress"}
        and policy["mode"] in {"major", "minor"} and policy["minor_policy"] in {"natural", "harmonic", "melodic"}
        and (policy["mode"] == "minor" or policy["minor_policy"] == "natural")
        and policy["meter_display"] in {"numeric", "common", "cut", "additive"}
        and type(policy["midbar_clef"]) is bool, "GRAMMAR_POLICY")
    require(all(type(plan[name + "_seed"]) is int and plan[name + "_seed"] == _seed(semantic["seed"], scope)
        for name, scope in (("phrase", "phrases"), ("rhythm", "rhythm"), ("harmony", "harmony"))), "GRAMMAR_COMPONENT_SEEDS")
    if "phrase_variation" in policy:
        from score_data_generator.notation.phrase_variation import normalize, resolve
        selection = normalize(policy["phrase_variation"])
        from score_data_generator.notation.rule_sampling import selected as rule_selected
        controlled = semantic.get('score_variation', {}).get('policy')
        realized = resolve(semantic["seed"], selection,
            controlled=controlled if rule_selected(controlled) else None)
        require(len(semantic["measures"]) == 8 and semantic.get("composition", {}).get("policy_id") == "composable-music-v1", "PHRASE_VARIATION_SOURCE_SCOPE")
        voices_actual = {v["voice_id"] for v in semantic["voices"]}
        for voice_id in voices_actual:
            actual = [(p["start_measure"], p["end_measure"], p["transform"]) for p in plan["phrases"] if p["voice_id"] == voice_id]
            expected = [(s["start_measure"], s["end_measure"], s["transform"]) for s in realized["sections"]]
            require(actual == expected, "PHRASE_VARIATION_FORM_REPLAY")
    targets = policy["rhythm_targets"]
    from .tonal_context import validate_tonal_source
    validate_tonal_source(semantic)
    if "state_context" in policy:
        from .state_context import validate_state_context_source
        validate_state_context_source(semantic)
    require(type(targets) is list and all(type(t) is str for t in targets)
        and targets == sorted(set(targets)) and set(targets) <= {
        "rhythm:base_32", "rhythm:base_64", "rhythm:dots_2", "rhythm:tuplet_3_2", "rhythm:tuplet_5_4",
        "rhythm:tuplet_6_4", "rhythm:tuplet_9_8", "rhythm:tuplet_7_4", "rhythm:syncopation", "relation:tie"}, "GRAMMAR_TARGETS")
    if "part_rhythm_plan" in policy:
        from .part_rhythm import validate_part_rhythm_source
        validate_part_rhythm_source(semantic)
    from .tuplets import validate_tuplets_source
    validate_tuplets_source(semantic)
    from .nested_tuplets import nested_policy
    nested = nested_policy(policy)
    nested_ratio = [nested["outer_ratio"][i] * nested["inner_ratio"][i] for i in (0, 1)] if nested else None
    events = {e["event_id"]: e for e in semantic["events"]}
    voices = {v["voice_id"]: v for v in semantic["voices"]}
    measures = {m["number"]: m for m in semantic["measures"]}
    projected = semantic.get("view_projection") is not None
    states = semantic["state_timeline"]
    initial = [s for s in states if s["measure_index"] == 1 and not _ratio(s["onset"])]
    groups = policy["beat_groups"]
    if "meter_timeline" in policy:
        from .meter_timeline import validate_meter_timeline_source
        validate_meter_timeline_source(semantic)
    else:
        require(type(groups) is list and groups and all(type(g) is int and g > 0 for g in groups)
            and all(sum(groups) == s["meter_count"] and s["beat_groups"] == groups
                    and s["meter_display"] == policy["meter_display"] for s in states), "GRAMMAR_GROUPED_METER_STATE")
    require(all((s["meter_count"], s["meter_unit"]) in {(2, 4), (3, 4), (4, 4), (2, 2), (3, 8), (6, 8), (9, 8), (12, 8), (5, 8), (7, 8)}
        and -7 <= s["key_fifths"] <= 7 and -7 <= s["concert_key_fifths"] <= 7
        and (s["meter_display"] != "common" or (s["meter_count"], s["meter_unit"]) == (4, 4))
        and (s["meter_display"] != "cut" or (s["meter_count"], s["meter_unit"]) == (2, 2)) for s in states), "GRAMMAR_TONAL_STATE_RANGE")
    require(all(s["clef_shape"] == "perc" or (s["key_mode"], s["minor_policy"]) == (policy["mode"], policy["minor_policy"])
        for s in initial), "GRAMMAR_INITIAL_MODE")
    pickup = policy["pickup_duration"]
    from score_data_generator.notation.metric_segments import selected as segmented
    require((pickup is None and all(m["kind"] in ({'complete','segmented'} if segmented(policy) else {'complete'})
        for m in measures.values())) or
        (pickup is not None and measures[1]["kind"] == "pickup" and _ratio(measures[1]["duration"]) == _ratio(pickup)
            and 0 < _ratio(pickup) < _ratio(measures[1]["nominal_duration"])), "GRAMMAR_PICKUP")
    from score_data_generator.notation.metric_rhythm import pickup_selected, metric_context_from_grammar
    pickup_context = pickup_selected(policy)
    metric_phases = {}
    if pickup_context:
        first = initial[0]
        metrics = metric_context_from_grammar(policy, (first['meter_count'], first['meter_unit']),
            groups, len(measures))
        metric_phases = {m.measure_index: m.metric_phase for m in metrics}
        require(measures[1]['display_number'] == '0'
            and all(measures[n]['kind'] == ('segmented' if segmented(policy)
                and metrics[n-1].duration != metrics[n-1].nominal_duration else 'complete')
                and measures[n]['display_number'] == str(n - 1)
                for n in range(2, len(measures) + 1)),
            'GRAMMAR_PICKUP_CONTAINER_NUMBERING')
    require(type(policy["key_changes"]) is list, "GRAMMAR_KEY_CHANGES_LIST")
    for change in policy["key_changes"]:
        require(type(change) is dict and set(change) == {"measure_index", "concert_fifths", "mode", "minor_policy"}
            and type(change["measure_index"]) is int and change["measure_index"] in measures
            and change["measure_index"] > 1 and -7 <= change["concert_fifths"] <= 7
            and change["mode"] in {"major", "minor"} and change["minor_policy"] in {"natural", "harmonic", "melodic"}, "GRAMMAR_KEY_CHANGE")
        require(all(any(s["staff_id"] == start["staff_id"] and s["measure_index"] == change["measure_index"]
            and not _ratio(s["onset"]) and (s["clef_shape"] == "perc" or
                (s["concert_key_fifths"], s["key_mode"], s["minor_policy"]) ==
                (change["concert_fifths"], change["mode"], change["minor_policy"])) for s in states) for start in initial), "GRAMMAR_KEY_CHANGE_STATE_BINDING")
    if policy["midbar_clef"] and not projected:
        require(any(_ratio(s["onset"]) > 0 for s in states), "GRAMMAR_MIDBAR_STATE_BINDING")
    motive = tuple(semantic["phrase_plan"]["motive_degrees"])
    form_v2 = (type(policy.get('section_form')) is dict
        and policy['section_form'].get('policy_id') == 'sectional-form-plan-v2')
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    rule_phrases = rule_selected(semantic.get('score_variation')) and 'phrase_variation' in policy
    by_voice = {identity: [] for identity in voices}
    for phrase in plan["phrases"]:
        require(set(phrase) == {"voice_id", "start_measure", "end_measure", "transform", "cadence", "motive_degrees"}
            and (phrase["voice_id"] in voices or projected)
            and phrase["transform"] in ({'ordered_operations', 'harmonic_owner'} if form_v2 else
                {"original", "inversion", "retrograde", "sequence"})
            and phrase["cadence"] in {"tonic", "dominant", "continuation"}
            and 1 <= phrase["end_measure"] - phrase["start_measure"] + 1 <= (
                32 if form_v2 else 8 if "continuity" in policy or rule_phrases else 4), "GRAMMAR_PHRASE")
        transform = phrase["transform"]
        if form_v2:
            harmonic_owner = transform == 'harmonic_owner'
            require((phrase['motive_degrees'] == [] if harmonic_owner else
                type(phrase['motive_degrees']) is list and 2 <= len(phrase['motive_degrees']) <= 16
                and all(type(n) is int for n in phrase['motive_degrees']))
                and (phrase['voice_id'] not in voices or
                    harmonic_owner == (voices[phrase['voice_id']]['role'] != 'melody')),
                'GRAMMAR_FORM_MOTIVE_ROLE_AUTHORITY')
        expected = tuple(-n for n in motive) if transform == "inversion" else tuple(reversed(motive)) if transform == "retrograde" else tuple(n + 1 for n in motive) if transform == "sequence" else motive
        if "section_form" not in policy:
            require(tuple(phrase["motive_degrees"]) == expected, "GRAMMAR_MOTIVE_TRANSFORM")
        if phrase["voice_id"] in by_voice:
            by_voice[phrase["voice_id"]].extend(range(phrase["start_measure"], phrase["end_measure"] + 1))
    require(all(numbers == list(measures) for numbers in by_voice.values()), "GRAMMAR_PHRASE_MEASURE_PARTITION")
    if "section_form" in policy:
        from .sectional_form import validate_source
        validate_source(semantic)
    covered = []
    for cell in plan["cells"]:
        require(set(cell) == {"voice_id", "measure_index", "onset", "durations", "event_ids", "accent"}
            and type(cell["event_ids"]) is list and cell["event_ids"] and len(cell["event_ids"]) == len(cell["durations"])
            and cell["accent"] in {"strong", "weak"}, "GRAMMAR_CELL_FIELDS")
        if cell["voice_id"] not in voices:
            require(projected, "GRAMMAR_CELL_VOICE")
            continue
        require(cell["measure_index"] in measures, "GRAMMAR_CELL_MEASURE")
        onset = _ratio(cell["onset"])
        require(cell["accent"] == ("strong" if onset + metric_phases.get(cell['measure_index'], 0) == 0 else "weak"),
            "GRAMMAR_CELL_ACCENT")
        for identity, duration in zip(cell["event_ids"], cell["durations"]):
            require(identity in events, "GRAMMAR_CELL_EVENT_ID")
            event = events[identity]
            # Metric windows have already undergone independent hierarchy,
            # local ratio and effective product verification above.
            effective = _duration(duration, duration["tuplet_ratio"] if "metric_rhythm" in policy else nested_ratio)
            require(event["voice_id"] == cell["voice_id"] and event["measure_index"] == cell["measure_index"]
                and _ratio(event["onset"]) == onset and event["notated_duration"] == duration
                and _ratio(event["duration"]) == effective and event["kind"] != "mrest", "GRAMMAR_CELL_EVENT_TIME")
            onset += effective
            covered.append(identity)
        require(onset <= _ratio(measures[cell["measure_index"]]["duration"]), "GRAMMAR_CELL_END")
    require(Counter(covered) == Counter(e["event_id"] for e in events.values() if e["kind"] != "mrest"), "GRAMMAR_CELL_EVENT_PARTITION")
    from .grammar_joint import validate_planned_joint
    validate_planned_joint(semantic)
    if not projected:
        observed = set()
        for event in events.values():
            if event['event_id'] not in slash_ids and (
                    not event["notes"] or event.get("sound_kind") != "pitched"):
                continue
            duration = event["notated_duration"]
            if duration["base"] in {32, 64}:
                observed.add("rhythm:base_" + str(duration["base"]))
            if duration["dots"] == 2:
                observed.add("rhythm:dots_2")
            state = _active(states, event["semantic_staff_id"], event["measure_index"], _ratio(event["onset"]))
            cursor, boundaries = Fraction(0), []
            for group in state["beat_groups"][:-1]:
                cursor += Fraction(group, state["meter_unit"])
                boundaries.append(cursor)
            onset, end = _ratio(event["onset"]), _ratio(event["onset"]) + _ratio(event["duration"])
            if onset not in {Fraction(0), *boundaries} and any(onset < b < end for b in boundaries):
                observed.add("rhythm:syncopation")
        for relation in semantic["relations"]:
            if relation["kind"] == "tuplet":
                members = [events[i] for i in relation["event_ids"]]
                ratio = relation["ratio"]
                if "parent_tuplet_id" not in relation and "metric_rhythm" not in policy:
                    require(ratio in ([3, 2], [5, 4], [6, 4], [7, 4], [9, 8]) and len(members) == ratio[0]-(1 if policy.get("mixed_tuplet") else 0)
                        and all(e["tuplet_group_id"] == relation["relation_id"] and e["notated_duration"]["tuplet_ratio"] == ratio for e in members), "GRAMMAR_TUPLET_SOURCE_PACKET")
                observed.add("rhythm:tuplet_" + "_".join(map(str, ratio)))
            elif relation["kind"] == "tie":
                first, last = (events[i] for i in relation["event_ids"])
                if (last["measure_index"] == first["measure_index"] + 1 and not _ratio(last["onset"])
                        and _ratio(first["onset"]) + _ratio(first["duration"]) == _ratio(measures[first["measure_index"]]["duration"])):
                    observed.add("relation:tie")
        require(set(targets) <= observed, "GRAMMAR_REQUIRED_RHYTHM_SOURCE_MISSING")
    from .structured_harmony import validate_structured_source
    validate_structured_source(semantic)
    from .harmony_response import response_selection
    response = response_selection(semantic)
    harmonies = {h["harmony_id"]: h for h in semantic["harmonies"]}
    decisions = {h["harmony_id"]: h for h in plan["harmonies"]}
    require(len(decisions) == len(plan["harmonies"]) and (set(harmonies) <= set(decisions) if projected else set(harmonies) == set(decisions)), "GRAMMAR_HARMONY_MEMBERSHIP")
    from score_data_generator.notation.rule_sampling import selected as rule_selected
    sampling = semantic.get('score_variation', {}).get('policy')
    sampled_harmony = None
    if (rule_selected(sampling) and sampling['sampling']['logical_family'] == 'sustained_piano'
            and sampling['sampling']['harmony_mode'] == 'auto'):
        from score_data_generator.notation.rule_music import automatic_harmony
        first = semantic['state_timeline'][0]
        sampled_harmony = automatic_harmony(sampling, len(measures),
            (first['meter_count'], first['meter_unit']))['events']
    for identity, harmony in harmonies.items():
        decision = decisions[identity]
        timed = harmony.get('semantic_policy') == 'structured-harmony-timeline-v1'
        require(set(decision) == {"harmony_id", "degree", "function"} and type(decision["degree"]) is int
            and decision["degree"] in (set(range(7)) if timed or sampled_harmony else {0, 1, 3, 4, 5}) and decision["function"] == (
                "tonic" if decision["degree"] == 0 else "dominant" if decision["degree"] == 4 else "predominant" if decision["degree"] in {1, 3} else "continuation"), "GRAMMAR_HARMONIC_FUNCTION")
        anchor = harmony["anchor"]
        if sampled_harmony:
            number = anchor['measure_index']
            degree = sampled_harmony[number-1]['root_degree'] - 1
            phrase = next(p for p in plan['phrases'] if p['start_measure'] <= number <= p['end_measure'])
            if phrase['end_measure'] == number and phrase['cadence'] != 'continuation':
                degree = 0 if phrase['cadence'] == 'tonic' else 4
            require(decision['degree'] == degree and _ratio(anchor['onset']) == 0
                and _ratio(harmony['duration']) == _ratio(measures[number]['duration']),
                'GRAMMAR_RULE_HARMONY_SCHEDULE')
        state = _active(states, anchor["staff_id"], anchor["measure_index"], _ratio(anchor["onset"]))
        if timed:
            raw = semantic['structured_harmony']['policy']['events'][list(harmonies).index(identity)]
            require(decision['degree'] == raw['root_degree'] - 1, 'GRAMMAR_TIMELINE_DEGREE')
        elif state["clef_shape"] != "perc" and not (response and harmony['harmony_kind'] == 'no_chord'):
            tonic = (4 * state["concert_key_fifths"] + (5 if state["key_mode"] == "minor" else 0)) % 7
            root = "cdefgab"[(tonic + decision["degree"]) % 7]
            require(harmony["root_step"] == root and harmony["root_alter"] == _signature(root, state["concert_key_fifths"]), "GRAMMAR_HARMONIC_ROOT_SPELLING")
    for number, measure in measures.items():
        local = sorted((h for h in harmonies.values() if h["anchor"]["measure_index"] == number), key=lambda h: _ratio(h["anchor"]["onset"]))
        cursor = Fraction(0)
        for harmony in local:
            require(_ratio(harmony["anchor"]["onset"]) == cursor, "GRAMMAR_HARMONIC_RHYTHM_GAP")
            cursor += _ratio(harmony["duration"])
        require(cursor == _ratio(measure["duration"]), "GRAMMAR_HARMONIC_RHYTHM_END")
    intervals = {"major": (0, 4, 7), "minor": (0, 3, 7), "dominant7": (0, 4, 7, 10),
        "major7": (0, 4, 7, 11), "minor7": (0, 3, 7, 10), "diminished": (0, 3, 6), "sus4": (0, 5, 7)}
    from .constrained_voicing import expected_passings
    passings, _ = expected_passings(semantic)
    from .polyphony import sustained_bass_notes
    bass_members = sustained_bass_notes(semantic)
    for event in events.values():
        if event.get("sound_kind") != "pitched" or not event["notes"] or voices[event["voice_id"]]["role"] not in {"bass", "support", "block_chord", "broken_chord", "cross_staff_motion"}:
            continue
        harmony = next(h for h in harmonies.values() if h["anchor"]["measure_index"] == event["measure_index"]
            and _ratio(h["anchor"]["onset"]) <= _ratio(event["onset"]) < _ratio(h["anchor"]["onset"]) + _ratio(h["duration"]))
        require(harmony.get('harmony_kind') != 'no_chord', 'GRAMMAR_NC_PITCHED_ACCOMPANIMENT')
        root = _pitch_class(harmony["root_step"], harmony["root_alter"])
        if harmony.get("semantic_policy") in {"structured-harmony-v1", "structured-harmony-extensions-v1", 'structured-harmony-timeline-v1'}:
            from score_data_generator.notation.structured_harmony import recipe_tones
            tones = recipe_tones({"kind": harmony["harmony_kind"], "quality": harmony["quality"], "degrees": harmony["degrees"]},
                policy_id=harmony["semantic_policy"])
            allowed = {(root + interval) % 12 for _, interval in tones}
        else:
            allowed = {(root + n) % 12 for n in intervals[harmony["quality"]]}
        varied_bass = False
        from score_data_generator.notation.developed_bass import selected as developed
        if developed(semantic.get('score_variation')):
            varied_bass = True
        if 'pitch_motion' in semantic:
            from score_data_generator.notation.pitch_motion import behavior_for
            varied_bass = behavior_for(semantic['pitch_motion'], voices[event['voice_id']]['part_id'],
                event['voice_id']) == 'chordal_bass'
        if voices[event["voice_id"]]["role"] == "bass" and not varied_bass:
            passing = passings.get((event['voice_id'], event['measure_index'], _ratio(event['onset'])))
            if passing is not None:
                require(len(event['notes']) == 1 and event['notes'][0]['sounding_midi'] == passing[0],
                    'GRAMMAR_PASSING_EXACT_PITCH')
                allowed = {passing[0] % 12}
            elif event['event_id'] in bass_members:
                allowed = {bass_members[event['event_id']] % 12}
            else:
                allowed = {_pitch_class(harmony["bass_step"] or harmony["root_step"],
                    harmony["bass_alter"] if harmony["bass_step"] else harmony["root_alter"])}
        require(_ratio(event["onset"]) + _ratio(event["duration"]) <= _ratio(harmony["anchor"]["onset"]) + _ratio(harmony["duration"])
            and all(n["sounding_midi"] % 12 in allowed for n in event["notes"]), "GRAMMAR_ACCOMPANIMENT_HARMONY_TIME")
    for phrase in plan["phrases"]:
        if phrase["voice_id"] not in voices:
            continue
        ending = max((h for h in harmonies.values() if h["anchor"]["measure_index"] == phrase["end_measure"]), key=lambda h: _ratio(h["anchor"]["onset"]))
        if response and ending['harmony_kind'] == 'no_chord':
            require(phrase['cadence'] == 'continuation', 'GRAMMAR_NC_CADENCE_CONTINUATION')
            continue
        if phrase['cadence'] == 'continuation':
            continue
        require(decisions[ending["harmony_id"]]["function"] == phrase["cadence"], "GRAMMAR_CADENCE_HARMONY")
        if voices[phrase["voice_id"]]["role"] in {"melody", "vocal_melody"}:
            if form_v2:
                incoming = {r['event_ids'][-1] for r in semantic['relations'] if r['kind'] == 'tie'}
                attacks = [e for e in events.values() if e['voice_id'] == phrase['voice_id']
                    and phrase['start_measure'] <= e['measure_index'] <= phrase['end_measure']
                    and e['notes'] and e['event_id'] not in incoming]
                require(bool(attacks), 'GRAMMAR_FORM_CADENCE_ATTACK')
                last = max(attacks, key=lambda e: (e['measure_index'], _ratio(e['onset'])))
                require(last['measure_index'] == phrase['end_measure'], 'GRAMMAR_FORM_CADENCE_END_BAR')
            else:
                last = max((e for e in events.values() if e["voice_id"] == phrase["voice_id"] and e["measure_index"] == phrase["end_measure"]), key=lambda e: _ratio(e["onset"]))
            if last["event_id"] in repeated_targets or last['event_id'] in slash_ids:
                # Repeats have explicit source correspondence. Rhythm-only
                # instructions have no original pitch requirement; a separate
                # explicit realization is checked by its range/recipe owner.
                continue
            leaves = last["notes"] if semantic.get("polyphony") and any(v["voice_id"] == phrase["voice_id"]
                for v in semantic["polyphony"]["voice_roles"]) else last["notes"][:1]
            require(leaves and any(n["sounding_midi"] % 12 == _pitch_class(ending["root_step"], ending["root_alter"])
                for n in leaves), "GRAMMAR_CADENCE_MELODY")
    tied_ends = {r["event_ids"][-1] for r in semantic["relations"] if r["kind"] == "tie"}
    tied_leaves = {r["note_ids"][-1] for r in semantic["relations"] if r["kind"] == "tie"}
    previous, directions = {}, {}
    from score_data_generator.notation.tonal_grammar import selected as tonal_selected
    tonal = tonal_selected(semantic.get('score_variation'))
    tonal_checked = set()
    for event in sorted(events.values(), key=lambda e: (e["voice_id"], e["measure_index"], _ratio(e["onset"]))):
        voice = voices[event["voice_id"]]
        if voice["role"] not in {"melody", "vocal_melody"} or not event["notes"] or event['event_id'] in slash_ids:
            continue
        state = _active(states, event["semantic_staff_id"], event["measure_index"], _ratio(event["onset"]))
        for note in event["notes"]:
            pitch = note["written_pitch"]
            diatonic = 7 * pitch["octave"] + "cdefgab".index(pitch["step"])
            degree = (diatonic - 4 * state["key_fifths"] - (5 if state["key_mode"] == "minor" else 0)) % 7
            alter = _signature(pitch["step"], state["key_fifths"])
            prior = previous.get(event["voice_id"])
            if prior is not None and diatonic != prior:
                directions[event["voice_id"]] = diatonic > prior
            ascending = directions.get(event["voice_id"], True)
            if state["key_mode"] == "minor" and (state["minor_policy"] == "harmonic" and degree == 6
                    or state["minor_policy"] == "melodic" and ascending and degree in {5, 6}):
                alter += 1
            tied = note["note_id"] in tied_leaves if semantic.get("polyphony") else event["event_id"] in tied_ends
            if tonal and not tied and pitch['alter'] != alter and voice['voice_id'] not in tonal_checked:
                # Functional harmonic tones may differ from the directional
                # minor scale. The selected grammar must independently replay
                # the complete actual lane, including its surface resolutions.
                from .tonal_grammar import melody as tonal_melody
                tonal_melody(semantic, voice)
                tonal_checked.add(voice['voice_id'])
            require(tied or pitch["alter"] == alter or voice['voice_id'] in tonal_checked,
                "GRAMMAR_MELODY_SCALE_SPELLING")
        previous[event["voice_id"]] = diatonic
    from .accompaniment_patterns import is_accompaniment, validate_accompaniment_source
    if is_accompaniment(semantic.get("polyphony")):
        validate_accompaniment_source(semantic)
    else:
        from .continuity import validate_continuity_source
        validate_continuity_source(semantic)
    if planned_extensions(semantic):
        from .planned_extensions import validate_planned_extensions
        validate_planned_extensions(semantic)
    from .phrase_distribution import validate_phrase_distribution_source
    validate_phrase_distribution_source(semantic)
    if 'pitch_motion' in semantic:
        from .pitch_motion import validate_pitch_motion_source
        validate_pitch_motion_source(semantic)


def validate_grammar_links(semantic, visual, alignment, *, engraving=None):
    validate_grammar_source(semantic)
    from .state_context import validate_state_context_links
    validate_state_context_links(semantic, visual, alignment, engraving=engraving)
    from .meter_timeline_ink import validate_meter_timeline_links
    validate_meter_timeline_links(semantic, visual, alignment, engraving=engraving)
    from .tuplets import validate_tuplet_links
    validate_tuplet_links(semantic, visual, alignment)
    if semantic.get("grammar_plan") is None:
        return
    # Ordinary graph joins independently bind every local event and relation.
    # Additionally retain the policy as source data, rather than accept a
    # producer-side target string as proof of a changed rhythm.
    local = {identity for obj in visual["objects"] for identity in obj.get("semantic_event_ids", ())}
    local.update(identity for token in visual.get("printed_tokens", ()) for identity in token["source_event_ids"])
    require(local <= {e["event_id"] for e in semantic["events"]}, "GRAMMAR_ACTUAL_EVENT_MEMBERSHIP")
