"""Independent source rhythm, phrase and provenance checks for piano patterns."""
from fractions import Fraction

from score_data_generator.notation.accompaniment_patterns import (
    POLICY, ALGORITHM, METERED_POLICY, METERED_ALGORITHM, GROUPED_POLICY, VOICED_POLICY, GROUPED_POLICIES, POLICIES,
    normalize_policy, pattern_for_measure, PHRASE_TEXTURE_POLICY, TEXTURE_POLICIES)
from .contract import require
from .grouped_graph import _index, _ratio as _source_ratio


def _ratio(value):
    result = _source_ratio(value)
    require(value == {"numerator": result.numerator, "denominator": result.denominator},
        "ACCOMPANIMENT_CANONICAL_RATIONAL")
    return result


def is_accompaniment(plan):
    return (type(plan) is dict and type(plan.get("policy")) is dict
            and plan["policy"].get("policy_id") in POLICIES)


def _metered_source(source):
    plan = source.get('polyphony')
    return is_accompaniment(plan) and plan['policy']['policy_id'] == METERED_POLICY


def _metered_continuity_request(request):
    from score_data_generator.notation.phrase_continuity import METERED_POLICY as CONTINUITY_V2, normalize_continuity
    require(type(request) is dict and request.get('policy_id') == CONTINUITY_V2
        and request == normalize_continuity(request), 'METERED_CONTINUITY_REQUEST_CANONICAL')
    return request


def validate_requested_metered_continuity(source, selected, request):
    """Bind selected phrase length/register settings, beyond self-consistency."""
    require(_metered_source(source) == (request is not None)
        and _metered_source(selected) == (request is not None), 'METERED_CONTINUITY_REQUEST_REQUIRED')
    if request is None:
        return
    _metered_continuity_request(request)
    for score in (source,) if selected is source else (source, selected):
        grammar = score.get('grammar_plan')
        require(type(grammar) is dict and type(grammar.get('policy')) is dict
            and grammar['policy'].get('continuity') == request, 'METERED_CONTINUITY_REQUEST_BINDING')


def validate_origin_accompaniment(identity, parents):
    """Bind normalized requested policies to the actual run algorithm identity."""
    requested = [p.get("source_polyphony_policy") for p in parents]
    active = [p for p in requested if type(p) is dict and p.get("policy_id") in POLICIES]
    algorithms = identity.get("algorithms", {})
    if type(algorithms) is dict and algorithms.get("dispatch") == "composable-music-v1":
        from score_data_generator.notation.music_features import POLICY as COMPOSITION
        for parent, policy in zip(parents, requested, strict=True):
            receipt = parent.get("source_composition")
            require(type(receipt) is dict and receipt.get("policy_id") == COMPOSITION
                and "source_metered_continuity" not in parent, "COMPOSITION_ACCOMPANIMENT_PARENT_RECEIPT")
            stages = receipt.get("resolved_music", {}).get("stages", [])
            # The automatic plan is an input to accompaniment allocation, just
            # as it is to rhythm; retain the historical dependency on omission.
            controlled = ["controlled_component_plan"] if "source_score_variation" in parent else []
            selected = [s for s in stages if s.get("stage_id") == "accompaniment"]
            require((policy is not None) == bool(selected), "COMPOSITION_ACCOMPANIMENT_SELECTION")
            if policy is not None:
                from score_data_generator.notation.phrase_piano import POLICY as PHRASE_PIANO, normalize_polyphony
                varied = type(policy) is dict and policy.get("policy_id") == PHRASE_PIANO
                canonical = normalize_polyphony(policy) if varied else normalize_policy(policy)
                require(policy == canonical and policy["policy_id"] in {POLICY, *GROUPED_POLICIES, PHRASE_PIANO}
                    and len(selected) == 1 and selected[0] == {"stage_id": "accompaniment",
                        "algorithm": policy["policy_id"], "owner": "composition.polyphony", "requires": ["rhythm_cells"] + controlled,
                        "produces": ["accompaniment_cells"]}, "COMPOSITION_ACCOMPANIMENT_STAGE")
                require((policy["policy_id"] in {VOICED_POLICY, 'planned-piano-textures-v1', 'planned-piano-textures-v2', PHRASE_TEXTURE_POLICY, 'difficulty-planned-piano-textures-v1'}) == ("source_voicing" in parent),
                    "COMPOSITION_ACCOMPANIMENT_VOICING_SELECTION")
        return
    metered_origin = type(algorithms) is dict and 'metered_accompaniment' in algorithms
    if metered_origin:
        require(algorithms['metered_accompaniment'] == METERED_ALGORITHM
            and algorithms.get('phrase_continuity') == 'role-aware-phrase-continuity-v2'
            and algorithms.get('composition') == METERED_ALGORITHM
            and algorithms.get('polyphony') == METERED_POLICY,
            'ACCOMPANIMENT_SOURCE_ALGORITHM_BINDING')
    for parent, policy in zip(parents, requested):
        selected_metered = type(policy) is dict and policy.get('policy_id') == METERED_POLICY
        require(selected_metered == ('source_metered_continuity' in parent),
            'METERED_CONTINUITY_PARENT_REQUIRED')
        if selected_metered:
            _metered_continuity_request(parent['source_metered_continuity'])
    # An export may select only other families from a mixed production run.
    # Actual sample loading separately rejects omission of its source policy.
    if not active:
        return
    metered = any(p['policy_id'] == METERED_POLICY for p in active)
    require(type(algorithms) is dict and (not metered or metered_origin)
        and (not metered_origin or algorithms['metered_accompaniment'] == METERED_ALGORITHM)
        and algorithms.get("composition") == (METERED_ALGORITHM if metered_origin else ALGORITHM)
        and algorithms.get("polyphony") == (METERED_POLICY if metered_origin else POLICY),
        "ACCOMPANIMENT_SOURCE_ALGORITHM_BINDING")
    require(all(p == normalize_policy(p) for p in active), "ACCOMPANIMENT_REQUEST_CANONICAL")


def validate_accompaniment_source(source):
    """Reconstruct slots from bars and C1 windows, never from producer cells."""
    from .piano_display import music_source
    source = music_source(source)
    from .rhythm_slash import selected_event_ids, validate_source as validate_rhythm_slash
    slash_ids = selected_event_ids(source)
    if slash_ids:
        validate_rhythm_slash(source)
    plan = source.get("polyphony")
    from .harmony_response import response_selection
    response = response_selection(source)
    from score_data_generator.notation.accompaniment_patterns import local_texture_selected
    local_textures = local_texture_selected(source.get('score_variation'))
    require(type(plan) is dict and set(plan) == {"policy", "part_id", "voice_roles", "phrases"}
        | ({'interval_patterns'} if local_textures else set()),
        "ACCOMPANIMENT_PLAN_FIELDS")
    policy = normalize_policy(plan["policy"])
    require(policy == plan["policy"], "ACCOMPANIMENT_POLICY_CANONICAL")
    metered = policy['policy_id'] == METERED_POLICY
    grouped = policy['policy_id'] in GROUPED_POLICIES
    require((policy['policy_id'] in {VOICED_POLICY, 'planned-piano-textures-v1', 'planned-piano-textures-v2', PHRASE_TEXTURE_POLICY, 'difficulty-planned-piano-textures-v1'}) == ('voicing' in source),
        'ACCOMPANIMENT_VOICING_SELECTION_REQUIRED')
    grammar = source.get("grammar_plan")
    from score_data_generator.notation.metric_rhythm import (selected as metric_selected,
        pickup_selected, metric_context_from_grammar)
    from score_data_generator.notation.sectional_form import selected_v2, normalize as normalize_form
    metric_rhythm = metric_selected(source)
    pickup = pickup_selected(source)
    long_form = selected_v2(source)
    require(type(grammar) is dict and type(grammar.get("policy")) is dict
        and grammar["policy"].get("policy_id") == "planned-tonal-rhythm-v1"
        and type(grammar["policy"].get("continuity")) is dict,
        "ACCOMPANIMENT_CONTINUITY_REQUIRED")
    if long_form:
        require(metric_rhythm and grammar['policy']['section_form'] ==
            normalize_form(grammar['policy']['section_form'], len(source['measures'])),
            'ACCOMPANIMENT_SECTION_FORM_CONTEXT')
    if 'tonal_context' not in grammar['policy'] and grammar["policy"].get("mode") == "minor" and source.get("composition", {}).get("policy_id") == "composable-music-v1":
        from score_data_generator.notation.composable_minor import check_source
        check_source(source)
    phrase_measures = grammar["policy"]["continuity"].get("phrase_measures")
    require(type(phrase_measures) is int and phrase_measures in {2, 4}, "ACCOMPANIMENT_PHRASE_LENGTH")
    if metered:
        require(grammar['policy']['continuity'].get('policy_id') == 'role-aware-phrase-continuity-v2'
            and type(grammar['policy'].get('meter_timeline')) is dict
            and grammar['policy']['meter_timeline'].get('policy_id') == 'bar-meter-timeline-v1',
            'METERED_ACCOMPANIMENT_COMBINATION_REQUIRED')
    if grouped:
        require(grammar['policy']['continuity'].get('policy_id') == 'role-aware-phrase-continuity-v3'
            and grammar['policy'].get('meter_timeline', {}).get('policy_id') == ('bar-meter-timeline-v3' if metric_rhythm else 'bar-meter-timeline-v2')
            and source.get('composition', {}).get('policy_id') == 'composable-music-v1',
            'GROUPED_ACCOMPANIMENT_COMBINATION_REQUIRED')
    from .ossia import complete_piano_view
    require(source["family"] == "piano_grand_staff" and (source.get("view_projection") is None or complete_piano_view(source))
        and len(source["parts"]) == 1, "ACCOMPANIMENT_SCORE_SCOPE")
    part = source["parts"][0]
    require(part["part_id"] == plan["part_id"] and part["instrument_id"] == "piano"
        and part["transposition_semitones"] == part["transposition_diatonic"] == 0,
        "ACCOMPANIMENT_PIANO_PART")
    staves = _index(source["staves"], "staff_id", "ACCOMPANIMENT_STAFF_IDS")
    voices = _index(source["voices"], "voice_id", "ACCOMPANIMENT_VOICE_IDS")
    inner = policy['policy_id'] == PHRASE_TEXTURE_POLICY and policy['piano_voice_count'] == 4
    if policy['policy_id'] == PHRASE_TEXTURE_POLICY:
        from score_data_generator.notation.phrase_texture import selected
        require(selected(source.get('score_variation')) and
            source['score_variation']['policy']['sampling']['variety']['piano_inner_voice'] == inner,
            'PHRASE_TEXTURE_INNER_AUTHORITY')
    require(len(staves) == 2 and len(voices) == (4 if inner else 3)
        and all(s["part_id"] == part["part_id"] for s in staves.values())
        and all(v["part_id"] == part["part_id"] and v["semantic_staff_id"] in staves for v in voices.values()),
        "ACCOMPANIMENT_THREE_VOICE_TOPOLOGY")
    bindings = plan["voice_roles"]
    require(type(bindings) is list and len(bindings) == (4 if inner else 3)
        and all(type(r) is dict and set(r) == {"voice_id", "role"}
            and type(r["voice_id"]) is str and type(r["role"]) is str for r in bindings)
        and {r["voice_id"] for r in bindings} == set(voices)
        and {r["role"] for r in bindings} == ({"melody", "accompaniment", "bass", "support"} if inner else {"melody", "accompaniment", "bass"}),
        "ACCOMPANIMENT_VOICE_ROLES")
    roles = {r["role"]: r["voice_id"] for r in bindings}
    if local_textures:
        _validate_interval_patterns(source, policy, voices[roles['accompaniment']]['semantic_staff_id'])
    expected_roles = {"melody": "melody", "accompaniment": "broken_chord", "bass": "bass"}
    if inner: expected_roles['support'] = 'support'
    require(all(voices[roles[role]]["role"] == expected for role, expected in expected_roles.items()),
        "ACCOMPANIMENT_SEMANTIC_ROLES")
    require(all(type(s["number"]) is int for s in staves.values())
        and sorted(s["number"] for s in staves.values()) == [1, 2], "ACCOMPANIMENT_STAFF_NUMBERS")
    upper, lower = sorted(staves, key=lambda identity: staves[identity]["number"])
    topology = {"melody": (upper, 1, "up"), "accompaniment": (upper, 2, "down"), "bass": (lower, 1, "down")}
    if inner: topology['support'] = (lower, 2, 'up')
    if "piano_layout" in source:
        topology["accompaniment"] = (lower, 2, "up")
    require(all(type(voices[roles[role]]["number"]) is int
        and (voices[roles[role]]["semantic_staff_id"], voices[roles[role]]["number"],
             voices[roles[role]]["stem_direction"]) == expected for role, expected in topology.items()),
        "ACCOMPANIMENT_STAFF_VOICE_TOPOLOGY")
    from score_data_generator.notation.meter_timeline import GROUPED_METERS
    require(all((s["meter_count"], s["meter_unit"]) in (GROUPED_METERS if grouped else {(3, 4), (4, 4)} if metered else {(4, 4)})
            and (not metered or s['key_mode'] == 'major') for s in source["state_timeline"])
        and all(v["register_direction"] == "none" for v in source["phrase_plan"]["voices"]),
        "ACCOMPANIMENT_COMMON_TIME_NORMAL_REGISTER")
    measures = source["measures"]
    pickup_metric = None
    if pickup:
        first = source['state_timeline'][0]
        pickup_metric = metric_context_from_grammar(grammar['policy'],
            (first['meter_count'], first['meter_unit']), grammar['policy']['beat_groups'], len(measures))[0]
    require(4 <= len(measures) <= (128 if long_form else 32 if metric_rhythm else 8 if grouped else 16 if metered else 64) and all(type(m["number"]) is int for m in measures)
        and [m["number"] for m in measures] == list(range(1, len(measures) + 1))
        and all((m['kind'] == 'pickup' and m['display_number'] == '0'
            and _ratio(m['duration']) == pickup_metric.duration
            and _ratio(m['nominal_duration']) == pickup_metric.nominal_duration)
            if pickup and m['number'] == 1 else m["kind"] == "complete" and _ratio(m["duration"]) == _ratio(m["nominal_duration"])
            and _ratio(m['duration']) in ({Fraction(*m) for m in GROUPED_METERS} if grouped else {Fraction(3, 4), Fraction(1)} if metered else {Fraction(1)})
            for m in measures), "ACCOMPANIMENT_COMPLETE_BARS")
    events = _index(source["events"], "event_id", "ACCOMPANIMENT_EVENT_IDS")
    require(all(type(e["measure_index"]) is int and 1 <= e["measure_index"] <= len(measures)
        and type(e["notes"]) is list and (e["sound_kind"] == "pitched" or
            e["event_id"] in slash_ids and e["kind"] == "rhythm" and e["sound_kind"] == "unspecified")
        and type(e["notated_duration"]["base"]) is int and type(e["notated_duration"]["dots"]) is int
        for e in events.values()), "ACCOMPANIMENT_EVENT_PRIMITIVES")
    require(all(type(n) is dict and type(n["sounding_midi"]) is int
        and type(n["written_pitch"]) is dict and type(n["written_pitch"]["step"]) is str
        and len(n["written_pitch"]["step"]) == 1 and n["written_pitch"]["step"] in "cdefgab"
        and type(n["written_pitch"]["octave"]) is int and type(n["written_pitch"]["alter"]) is int
        for e in events.values() for n in e["notes"]), "ACCOMPANIMENT_NOTE_PRIMITIVES")
    ordered = sorted(events.values(), key=lambda e: (e["measure_index"], _ratio(e["onset"])))
    require(all(e["voice_id"] in voices and e["semantic_staff_id"] == e["display_staff_id"]
        == voices[e["voice_id"]]["semantic_staff_id"] for e in ordered), "ACCOMPANIMENT_EVENT_OWNER")
    for voice in voices:
        for measure in measures:
            cursor = Fraction(0)
            rows = [e for e in ordered if e["voice_id"] == voice and e["measure_index"] == measure["number"]]
            for event in rows:
                require(_ratio(event["onset"]) == cursor and _ratio(event["duration"]) > 0,
                    "ACCOMPANIMENT_VOICE_PARTITION")
                cursor += _ratio(event["duration"])
            require(cursor == _ratio(measure['duration']), "ACCOMPANIMENT_VOICE_PARTITION")
    ordinary_beams = ordinary_beam_ids(source)
    if metered:
        _validate_metered_melody_and_bass(ordered, measures, roles, source['harmonies'])
    if grouped:
        _validate_grouped_melody_and_bass(source, ordered, measures, roles, ordinary_beams)
    if inner:
        _validate_inner(source, ordered, measures, roles['support'], ordinary_beams)
    harmonic_grid = 4 if metered else 8
    require(all((response or h.get("harmony_kind") != "no_chord")
        and (_ratio(h["anchor"]["onset"]) * harmonic_grid).denominator == 1
        and (_ratio(h["duration"]) * harmonic_grid).denominator == 1 for h in source["harmonies"]),
        "METERED_ACCOMPANIMENT_HARMONY_QUARTER_GRID" if metered else "ACCOMPANIMENT_HARMONY_EIGHTH_GRID")
    accompaniment = [e for e in ordered if e["voice_id"] == roles["accompaniment"]]
    expected = []
    for start in range(1, len(measures) + 1, phrase_measures):
        end = min(start + phrase_measures - 1, len(measures))
        expected.append({"start_measure": start, "end_measure": end,
            "pattern": pattern_for_measure(policy["patterns"], phrase_measures, start, policy_id=policy['policy_id']),
            "event_ids": [e["event_id"] for e in accompaniment if start <= e["measure_index"] <= end]})
    require(type(plan["phrases"]) is list and all(type(p) is dict
        and set(p) == {"start_measure", "end_measure", "pattern", "event_ids"}
        and type(p["start_measure"]) is int and type(p["end_measure"]) is int for p in plan["phrases"])
        and plan["phrases"] == expected, "ACCOMPANIMENT_PHRASE_EVENT_BINDING")
    beams = [r for r in source["relations"] if r["kind"] == "beam" and r["voice_id"] == roles["accompaniment"]
        and r['relation_id'] not in ordinary_beams]
    expected_beams = []
    for measure in measures:
        number = measure["number"]
        pattern = pattern_for_measure(policy["patterns"], phrase_measures, number, policy_id=policy['policy_id'])
        local = [e for e in accompaniment if e["measure_index"] == number]
        if grouped:
            expected_beams.extend(_validate_grouped_voice(source, local, number,
                roles['accompaniment'], topology['accompaniment'][0], 'accompaniment', pattern, ordinary_beams))
            continue
        slots = int(_ratio(measure['duration']) * 8)
        require(len(local) == slots, "ACCOMPANIMENT_EIGHTH_SLOT_COUNT")
        for slot, event in enumerate(local):
            silent = response and any(h['harmony_kind'] == 'no_chord'
                and h['anchor']['measure_index'] == number
                and _ratio(h['anchor']['onset']) <= Fraction(slot, 8)
                    < _ratio(h['anchor']['onset']) + _ratio(h['duration']) for h in source['harmonies'])
            rest = silent or pattern == "offbeat_chords" and slot % 2 == 0
            size = 0 if rest else 3 if pattern == "offbeat_chords" else 1
            require(_ratio(event["onset"]) == Fraction(slot, 8) and _ratio(event["duration"]) == Fraction(1, 8)
                and event["notated_duration"] == {"base": 8, "dots": 0, "tuplet_ratio": None}
                and _slot_shape(source, event, rest, size) and event["tuplet_group_id"] is None,
                "ACCOMPANIMENT_SLOT_REALIZATION")
            require(event["event_id"] in slash_ids or
                len({n["sounding_midi"] % 12 for n in event["notes"]}) == size,
                "ACCOMPANIMENT_DISTINCT_CHORD_PITCH_CLASSES")
            if pattern == "offbeat_chords" or silent:
                require(event["beam_group_id"] is None, "ACCOMPANIMENT_OFFBEAT_UNBEAMED")
        if pattern == "broken_eighths":
            for beat in range(slots // 2):
                pair = local[2 * beat:2 * beat + 2]
                # A source harmonic boundary can split a beat into singleton
                # cells; no beam may cross it or restart on the next slot.
                boundary = Fraction(2 * beat + 1, 8)
                split = any(h["anchor"]["measure_index"] == number
                    and _ratio(h["anchor"]["onset"]) == boundary for h in source["harmonies"])
                if split or response and any(e['kind'] == 'rest' for e in pair):
                    require(all(e["beam_group_id"] is None for e in pair), "ACCOMPANIMENT_SPLIT_BEAT_UNBEAMED")
                else:
                    ids = [e["event_id"] for e in pair]
                    matching = [r for r in beams if r["event_ids"] == ids]
                    require(len(matching) == 1 and matching[0]["staff_id"] == topology['accompaniment'][0]
                        and matching[0]["voice_id"] == roles["accompaniment"]
                        and matching[0]["beam_levels"] == [1, 1]
                        and all(type(level) is int for level in matching[0]["beam_levels"])
                        and matching[0]["note_ids"] == []
                        and all(e["beam_group_id"] == matching[0]["relation_id"] for e in pair),
                        "ACCOMPANIMENT_BEAT_BEAM")
                    expected_beams.append(matching[0]["relation_id"])
    require(len(beams) == len(expected_beams) and {r["relation_id"] for r in beams} == set(expected_beams),
        "ACCOMPANIMENT_UNEXPECTED_BEAM")
    from .continuity import validate_continuity_source
    validate_continuity_source(source)
    from .music_density import measure_source_density
    measured = measure_source_density(source)
    return {"status": "PASSED", "policy_id": policy['policy_id'],
        "algorithm_id": policy['policy_id'] if grouped else METERED_ALGORITHM if metered else ALGORITHM,
        "part_id": plan["part_id"], "phrases": expected,
        "accompaniment_attacks": sum(bool(e["notes"]) for e in accompaniment),
        "accompaniment_rests": sum(e["kind"] == "rest" for e in accompaniment),
        **({"accompaniment_rhythm_instructions": sum(e["kind"] == "rhythm" for e in accompaniment)}
            if slash_ids else {}),
        "source_time": measured,
        "fast_window_requirement": "NOT_APPLICABLE_PATTERN_POLICY",
        "performance_quality": "NOT_COMPUTED"}


def ordinary_beam_ids(source):
    from score_data_generator.notation.accompaniment_patterns import metric_beaming_selected
    if not metric_beaming_selected(source.get('score_variation')):
        return frozenset()
    from .validation_session import source_validation_result
    return frozenset(source_validation_result('phrase_ordinary_beams', 'actual_events_and_metric_state',
        source, lambda s: sorted(_validate_ordinary_beams(s, s['events']))))


def _validate_ordinary_beams(source, events):
    """Reconstruct required ordinary runs from wire events, metric state and reserved groups."""
    from itertools import groupby
    from score_data_generator.notation.metric_rhythm import secondary_partitions
    grammar = source['grammar_plan']['policy']
    from score_data_generator.notation.accompaniment_patterns import beam_intervals, syncopated_tails
    tails = syncopated_tails(source.get('score_variation'),grammar)
    initial = source['state_timeline'][0]
    bars = beam_intervals(source.get('score_variation'), grammar,
        (initial['meter_count'], initial['meter_unit']), initial['beat_groups'], len(source['measures']))
    by_id = {e['event_id']: e for e in events}
    reserved = {eid for control in source['notation_controls'] if control['kind'].startswith('tremolo_')
        for eid in control['event_ids']}
    def partitions(members):
        return [dict(after_event_id=members[j]['event_id'], remaining_levels=1)
            for j in secondary_partitions(bars[members[0]['measure_index']],
                [_ratio(e['onset']) for e in members],
                [e['notated_duration']['base'].bit_length()-3 for e in members])]
    ordinary = {}
    for relation in source['relations']:
        if relation['kind'] != 'beam':
            continue
        identity = relation['relation_id']
        require(all(type(row['remaining_levels']) is int for row in relation['breaks']),
            'METRIC_BEAM_PARTITION_TYPE')
        if identity.startswith('metric_beam_'):
            require(identity not in ordinary, 'METRIC_BEAM_DUPLICATE')
            ordinary[identity] = relation
            continue
        # An ordinary group cannot silently turn into an explicit cell group.
        # Planned Cell membership is encoded in the actual event identities.
        members = [by_id[eid] for eid in relation['event_ids']]
        if not any(e['tuplet_group_id'] for e in members):
            if (not relation['value'] and all(e['notes'] and e['event_id'] not in reserved
                    and e['display_staff_id']==e['semantic_staff_id'] for e in members)):
                require(relation['breaks'] == partitions(members), 'METRIC_BEAM_PULSE_CUTS')
            first, cell = members[0]['event_id'].rsplit('_n', 1)[0].rsplit('_c', 1)
            require(identity == f'beam_{first}_{cell}'
                and [e['event_id'] for e in members] == [
                    f'{first}_c{cell}_n{i:02d}' for i in range(len(members))],
                'METRIC_BEAM_EXPLICIT_CELL')
        reserved.update(relation['event_ids'])

    expected = {}
    bound_events = {}
    for (voice, number), rows in groupby(sorted(events, key=lambda e:
            (e['voice_id'], e['measure_index'], _ratio(e['onset']))),
            key=lambda e: (e['voice_id'], e['measure_index'])):
        intervals = bars[number]
        def bucket(event):
            if (not event['notes'] or event['notated_duration']['base'] < 8
                    or event['event_id'] in reserved or event['tuplet_group_id'] is not None
                    or event['display_staff_id'] != event['semantic_staff_id']):
                return None
            start = _ratio(event['onset'])
            return next(((event['display_staff_id'], left, right) for left, right in intervals
                if left <= start < right), None)
        for key, group in groupby(rows, key=bucket):
            run = list(group)
            if key is None or len(run) < 2:
                continue
            _, left, right = key
            onset = _ratio(run[0]['onset'])
            release = _ratio(run[-1]['onset']) + _ratio(run[-1]['duration'])
            width = right-left
            if release > right and not (tails and left < onset and release-onset <= width
                                        and release-right <= width/2):
                run.pop()
                if len(run) < 2:
                    continue
            ids = [e['event_id'] for e in run]
            identity = 'metric_beam_' + ids[0]
            require(all(_ratio(a['onset']) + _ratio(a['duration']) == _ratio(b['onset'])
                for a, b in zip(run, run[1:])), 'METRIC_BEAM_TIME')
            expected[identity] = dict(relation_id=identity, kind='beam', event_ids=ids,
                note_ids=[], staff_id=key[0], voice_id=voice, value=None, ratio=None,
                beam_levels=[e['notated_duration']['base'].bit_length() - 3 for e in run], breaks=partitions(run))
            bound_events.update((eid, identity) for eid in ids)
    require(ordinary == expected and all(type(level) is int for r in ordinary.values()
        for level in r['beam_levels']), 'METRIC_BEAM_GROUPS')
    require(all(e['beam_group_id'] == bound_events.get(e['event_id']) for e in events
        if e['event_id'] not in reserved), 'METRIC_BEAM_EVENT_OWNER')
    return frozenset(ordinary)


def _validate_inner(source, events, measures, voice, ordinary_beams):
    """Reconstruct exact inner partitions independently of producer Cell objects."""
    from score_data_generator.notation.phrase_texture import inner_cells
    from score_data_generator.notation.sectional_form import descriptor
    for measure in measures:
        number=measure['number']; cursor=Fraction(0); expected=[]
        silent=descriptor(source['seed'], source['grammar_plan']['policy']['section_form'], voice, number)['silent']
        for h in source['harmonies']:
            if h['anchor']['measure_index'] != number: continue
            require(_ratio(h['anchor']['onset']) == cursor, 'PHRASE_INNER_HARMONY_PARTITION')
            for base,dots,rest in inner_cells(source['score_variation'],voice,number,_ratio(h['duration']),start=cursor):
                duration=Fraction(2**(dots+1)-1,base*2**dots)
                expected.append((cursor,duration,base,dots,rest or silent or h.get('harmony_kind')=='no_chord'))
                cursor+=duration
        local=[e for e in events if e['voice_id']==voice and e['measure_index']==number]
        require(cursor==_ratio(measure['duration']) and len(local)==len(expected),'PHRASE_INNER_PARTITION')
        for e,(onset,duration,base,dots,rest) in zip(local,expected,strict=True):
            require(_ratio(e['onset'])==onset and _ratio(e['duration'])==duration
                and e['notated_duration']=={'base':base,'dots':dots,'tuplet_ratio':None}
                and e['kind']==('rest' if rest else 'note') and len(e['notes'])==(0 if rest else 1)
                and (e['beam_group_id'] is None or e['beam_group_id'] in ordinary_beams)
                and e['tuplet_group_id'] is None,'PHRASE_INNER_REALIZATION')


def _validate_interval_patterns(source, policy, staff):
    """Bind the exact feasible interval choices before checking actual cells."""
    from score_data_generator.notation.accompaniment_patterns import interval_texture_choice
    rows = source['polyphony']['interval_patterns']
    require(type(rows) is list, 'LOCAL_TEXTURE_INTERVAL_PLAN')
    expected = []
    for harmony in sorted(source['harmonies'], key=lambda h:
            (h['anchor']['measure_index'], _ratio(h['anchor']['onset']))):
        bar = harmony['anchor']['measure_index']
        state = max((s for s in source['state_timeline'] if s['staff_id'] == staff
            and s['measure_index'] <= bar), key=lambda s:s['measure_index'])
        start, duration = _ratio(harmony['anchor']['onset']), _ratio(harmony['duration'])
        row = interval_texture_choice(source['score_variation'],
            (state['meter_count'],state['meter_unit']),state['beat_groups'],bar,start,duration,
            policy['patterns'][bar-1])
        expected.append({**row,'onset':dict(numerator=start.numerator,denominator=start.denominator),
            'duration':dict(numerator=duration.numerator,denominator=duration.denominator),
            'candidate_patterns':list(row['candidate_patterns'])})
    require(rows == expected, 'LOCAL_TEXTURE_INTERVAL_SELECTION')


def _validate_grouped_voice(source, events, number, voice, staff, role, pattern=None, ordinary_beams=frozenset()):
    """Rebuild the closed rhythmic vocabulary from actual metric states."""
    from score_data_generator.notation.accompaniment_patterns import grouped_cells, interval_pattern_at
    from .harmony_response import response_selection
    from .constrained_voicing import selected as constrained_selected
    constrained = constrained_selected(source)
    from .rhythm_slash import selected_event_ids
    slash_ids = selected_event_ids(source)
    response = response_selection(source)
    state = max((s for s in source['state_timeline'] if s['staff_id'] == staff
        and s['measure_index'] <= number), key=lambda s:s['measure_index'])
    meter = (state['meter_count'], state['meter_unit'])
    from score_data_generator.notation.metric_rhythm import pickup_selected, metric_context_from_grammar
    pickup = pickup_selected(source) and number == 1
    measure_duration = _ratio(source['measures'][number - 1]['duration']) if pickup else Fraction(*meter)
    extra = {}
    if pickup:
        grammar = source['grammar_plan']['policy']
        first = source['state_timeline'][0]
        metric = metric_context_from_grammar(grammar, (first['meter_count'], first['meter_unit']),
            grammar['beat_groups'], len(source['measures']))[0]
        extra['pickup_phase'] = metric.metric_phase
    spans = [(_ratio(h['anchor']['onset']), _ratio(h['duration']))
        for h in source['harmonies'] if h['anchor']['measure_index'] == number] if role == 'accompaniment' else [(Fraction(0), measure_duration)]
    cells = []
    for start, duration in spans:
        local_pattern = (interval_pattern_at(pattern, source['polyphony'].get('interval_patterns', ()),
            number, start) if role == 'accompaniment' else pattern)
        if local_pattern == 'motivic_chords':
            from .functional_dialogue import binding, expected
            from score_data_generator.notation.accompaniment_patterns import GroupedCell
            owned = binding(source, voice, number)
            require(owned is not None and start == 0 and duration == measure_duration,
                'FUNCTIONAL_DIALOGUE_TEXTURE_SPAN')
            group = tuple(GroupedCell(((base, dots),), False, (0,) if rest else ())
                for base, dots, rest in expected(owned, voice, duration))
        else:
            from score_data_generator.notation.phrase_figures import figure
            carry = (figure(source.get('score_variation'), voice, number, start,
                            duration, local_pattern, state['beat_groups']) if role=='accompaniment' else None)
            group = carry or grouped_cells(meter, state['beat_groups'], role=role, measure=number,
                start=start, duration=duration, pattern=local_pattern,
                texture_selected=source['polyphony']['policy']['policy_id'] in TEXTURE_POLICIES, **extra)
        cells.extend((cell, local_pattern) for cell in group)
    offset, cursor, expected_beams = 0, Fraction(0), []
    beams = [r for r in source['relations'] if r['kind'] == 'beam' and r['voice_id'] == voice
        and r['relation_id'] not in ordinary_beams
        and any(e['event_id'] in r['event_ids'] for e in events)]
    for cell, pattern in cells:
        silent = response and role == 'accompaniment' and any(h['harmony_kind'] == 'no_chord'
            and h['anchor']['measure_index'] == number
            and _ratio(h['anchor']['onset']) <= cursor
                < _ratio(h['anchor']['onset']) + _ratio(h['duration']) for h in source['harmonies'])
        if source['polyphony']['policy']['policy_id'] in TEXTURE_POLICIES:
            from score_data_generator.notation.sectional_form import descriptor
            silent = silent or descriptor(source['seed'], source['grammar_plan']['policy']['section_form'], voice, number)['silent']
        members = events[offset:offset + len(cell.durations)]
        require(len(members) == len(cell.durations), 'GROUPED_RHYTHM_EVENT_COUNT')
        for index, (event, (base, dots)) in enumerate(zip(members, cell.durations)):
            rest = silent or index in cell.rest_indices
            chord_size = 4 if 'voicing' in source else 3
            if constrained and role == 'accompaniment' and not rest:
                from score_data_generator.notation.constrained_voicing import slot_for
                harmonies = source['structured_harmony']['policy']['events']
                matching = [h for h in harmonies if h['measure_index'] == number
                    and Fraction(*h['onset']) <= cursor < Fraction(*h['onset']) + Fraction(*h['duration'])]
                require(len(matching) == 1, 'GROUPED_CONSTRAINED_HARMONY_SLOT')
                slot = slot_for(source['voicing']['policy'], voice, matching[0]['event_id'])
                chord_size = len(slot['occurrences'])
            size = 0 if rest else chord_size if role == 'accompaniment' and pattern in {'offbeat_chords','sustained_chords','motivic_chords'} else 1
            duration = Fraction(2 ** (dots+1)-1, base * 2**dots)
            require(_ratio(event['onset']) == cursor and _ratio(event['duration']) == duration
                and event['notated_duration'] == {'base':base,'dots':dots,'tuplet_ratio':None}
                and _slot_shape(source, event, rest, size) and event['tuplet_group_id'] is None
                and (event['event_id'] in slash_ids or
                    len({n['sounding_midi'] if constrained else n['sounding_midi'] % 12
                        for n in event['notes']}) == size),
                'GROUPED_RHYTHM_REALIZATION')
            cursor += duration
        if cell.beam and not silent:
            ids = [e['event_id'] for e in members]
            matching = [r for r in beams if r['event_ids'] == ids]
            require(len(matching) == 1 and matching[0]['staff_id'] == staff
                and matching[0]['note_ids'] == []
                and matching[0]['beam_levels'] == [base.bit_length() - 3 for base, _ in cell.durations]
                and all(type(level) is int for level in matching[0]['beam_levels'])
                and all(e['beam_group_id'] == matching[0]['relation_id'] for e in members),
                'GROUPED_RHYTHM_BEAM')
            expected_beams.append(matching[0]['relation_id'])
        else:
            require(all(e['beam_group_id'] is None or e['beam_group_id'] in ordinary_beams
                for e in members), 'GROUPED_RHYTHM_UNBEAMED')
        offset += len(members)
    require(offset == len(events) and cursor == measure_duration
        and {r['relation_id'] for r in beams} == set(expected_beams), 'GROUPED_RHYTHM_CLOSURE')
    return expected_beams


def _slot_shape(source, event, rest, size):
    """Keep the original rhythmic slot without inventing a chart pitch.

    A selected slot keeps its declared original cardinality as lineage only.
    The rhythm-slash owner validates its actual pitchless kind or the separate
    explicit realization. All unselected slots retain the historical check.
    """
    plan = source.get('rhythm_slash')
    binding = next((row for row in plan['bindings'] if row['event_id'] == event['event_id']), None) if plan else None
    if binding is None:
        return event['kind'] == ('rest' if rest else 'chord' if size > 1 else 'note') and len(event['notes']) == size
    require(not rest and size > 0 and binding['original_kind'] == ('chord' if size > 1 else 'note')
        and len(binding['original_note_ids']) == size, 'RHYTHM_SLASH_ORIGINAL_PATTERN_SLOT')
    if plan['status'] == 'UNSPECIFIED_BY_NOTATION':
        return event['kind'] == 'rhythm' and event['notes'] == []
    require(plan['status'] == 'EXPLICITLY_REALIZED', 'RHYTHM_SLASH_STATUS')
    return bool(event['notes']) and event['kind'] == ('chord' if len(event['notes']) > 1 else 'note')


def _expected_bass_rhythm(plan, voice, measure, duration, *, fixed=False, onset=Fraction(0)):
    """Reuse this reader's exact rhythm calculation; compare current events below."""
    from score_data_generator.notation.developed_bass import rhythm
    def calculate():
        return rhythm(plan, voice, measure, duration, fixed=fixed, onset=onset)
    if type(duration) is not Fraction or type(onset) is not Fraction:
        return calculate()
    from .validation_session import operation_computation_result
    inputs = dict(plan=plan, voice=voice, measure=measure, fixed=fixed,
        duration=dict(numerator=duration.numerator, denominator=duration.denominator),
        onset=dict(numerator=onset.numerator, denominator=onset.denominator))
    cells, _ = operation_computation_result('dataset.accompaniment_patterns.expected_bass_rhythm',
        'complete_developed_bass_rhythm_inputs_v1', inputs,
        lambda: [list(cell) for cell in calculate()])
    return tuple(tuple(cell) for cell in cells)


def _validate_grouped_melody_and_bass(source, events, measures, roles, ordinary_beams):
    from .harmony_response import response_selection
    from .voicing import expected_passing_rhythm
    passing_rhythm = expected_passing_rhythm(source)
    response = response_selection(source)
    from score_data_generator.notation.metric_rhythm import selected as metric_selected
    metrical = metric_selected(source)
    if metrical:
        from .metric_rhythm import validate_windows
        validate_windows(source)
    for measure in measures:
        number = measure['number']
        melody = [e for e in events if e['voice_id'] == roles['melody'] and e['measure_index'] == number]
        staff = next(v['semantic_staff_id'] for v in source['voices'] if v['voice_id'] == roles['melody'])
        if not metrical:
            _validate_grouped_voice(source, melody, number, roles['melody'], staff, 'melody',
                ordinary_beams=ordinary_beams)
        bass = [e for e in events if e['voice_id'] == roles['bass'] and e['measure_index'] == number]
        harmonies = [h for h in source['harmonies'] if h['anchor']['measure_index'] == number]
        silent = False
        from score_data_generator.notation.music_development import sentence_selected
        phrase_bass=sentence_selected(source.get('score_variation'))
        planned_rests={}
        planned_bass_cells={}
        if phrase_bass and (roles['bass'],number) not in passing_rhythm:
            for harmony in harmonies:
                cursor=_ratio(harmony['anchor']['onset'])
                declared=next(r for r in source['structured_harmony']['policy']['events']
                    if r['measure_index']==number and Fraction(*r['onset'])==cursor)
                cells=_expected_bass_rhythm(source['score_variation'],roles['bass'],number,
                    _ratio(harmony['duration']),fixed='octave' in (declared['bass'] or {}),onset=cursor)
                planned_bass_cells[cursor]=cells
                for base,dots,rest in cells:
                    planned_rests[cursor]=rest
                    cursor+=Fraction(2**(dots+1)-1,base*2**dots)
        if 'score_variation' in source:
            from score_data_generator.notation.sectional_form import descriptor
            silent = descriptor(source['seed'], source['grammar_plan']['policy']['section_form'], roles['bass'], number)['silent']
        require(all((e['beam_group_id'] is None or e['beam_group_id'] in ordinary_beams)
            and e['tuplet_group_id'] is None and any(_ratio(h['anchor']['onset']) <= _ratio(e['onset'])
                and _ratio(e['onset']) + _ratio(e['duration']) <= _ratio(h['anchor']['onset']) + _ratio(h['duration'])
                and e['kind'] == ('rest' if silent or response and h['harmony_kind'] == 'no_chord'
                    or planned_rests.get(_ratio(e['onset']),False) else 'note')
                and len(e['notes']) == (0 if silent or response and h['harmony_kind'] == 'no_chord'
                    or planned_rests.get(_ratio(e['onset']),False) else 1)
                for h in harmonies) for e in bass), 'GROUPED_BASS_HARMONIC_SPANS')
        expected = []
        options = sorted(((Fraction(2**(dots+1)-1, base*2**dots), base, dots)
            for base in (1, 2, 4, 8, 16, 32, 64) for dots in (0, 1, 2)),
            key=lambda row: (-row[0], row[2]))
        if (roles['bass'], number) in passing_rhythm:
            expected = passing_rhythm[roles['bass'], number]
        else:
            for harmony in harmonies:
                cursor = _ratio(harmony['anchor']['onset'])
                remaining = _ratio(harmony['duration'])
                from score_data_generator.notation.developed_bass import selected
                if selected(source.get('score_variation')):
                    declared=next(r for r in source['structured_harmony']['policy']['events']
                        if r['measure_index']==number and Fraction(*r['onset'])==cursor)
                    cells=(planned_bass_cells[cursor] if cursor in planned_bass_cells else
                        _expected_bass_rhythm(source['score_variation'],roles['bass'],number,remaining,
                            fixed='octave' in (declared['bass'] or {}), onset=cursor))
                    for base,dots,_ in cells:
                        duration=Fraction(2**(dots+1)-1,base*2**dots)
                        expected.append((cursor,duration,{'base':base,'dots':dots,'tuplet_ratio':None}));cursor+=duration
                    continue
                for duration, base, dots in options:
                    while duration <= remaining:
                        expected.append((cursor, duration, {'base':base, 'dots':dots, 'tuplet_ratio':None}))
                        cursor += duration
                        remaining -= duration
                require(remaining == 0, 'GROUPED_BASS_BINARY_DECOMPOSITION')
        require([(_ratio(e['onset']), _ratio(e['duration']), e['notated_duration']) for e in bass]
            == expected, 'GROUPED_BASS_EXACT_SPAN_DECOMPOSITION')


def _validate_metered_melody_and_bass(events, measures, roles, harmonies):
    """Check the declared cells and span ownership independently of allocation."""
    for measure in measures:
        number = measure['number']
        triple = _ratio(measure['duration']) == Fraction(3, 4)
        first = Fraction(1, 4) if triple else Fraction(1, 2)
        durations = ([first, Fraction(3, 8), Fraction(1, 8)] if number % 2
            else [Fraction(3, 8), Fraction(1, 8), first])
        melody = [e for e in events if e['voice_id'] == roles['melody'] and e['measure_index'] == number]
        require([_ratio(e['duration']) for e in melody] == durations
            and all(e['kind'] == 'note' and len(e['notes']) == 1 and e['beam_group_id'] is None
                and e['tuplet_group_id'] is None for e in melody),
            'METERED_ACCOMPANIMENT_MELODY_CELLS')
        local_harmonies = [h for h in harmonies if h['anchor']['measure_index'] == number]
        bass = [e for e in events if e['voice_id'] == roles['bass'] and e['measure_index'] == number]
        require(all(e['kind'] == 'note' and len(e['notes']) == 1
            and e['beam_group_id'] is None and e['tuplet_group_id'] is None
            and any(_ratio(h['anchor']['onset']) <= _ratio(e['onset'])
                and _ratio(e['onset']) + _ratio(e['duration'])
                    <= _ratio(h['anchor']['onset']) + _ratio(h['duration']) for h in local_harmonies)
            for e in bass), 'METERED_ACCOMPANIMENT_BASS_HARMONIC_SPANS')
