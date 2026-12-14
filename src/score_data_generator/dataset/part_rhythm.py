"""Independent packet-to-source joins for planned instrumental rhythms."""
from fractions import Fraction
from score_data_generator.notation.part_rhythm import AUTO_POLICY, normalize_plan, packet, require, resolve_auto, validate_topology
from .grouped_graph import _ratio
from .grammar_plan import _duration


def _beat_prototype_cells(prototype):
    """Reconstruct ordinary short-note runs without importing event allocation."""
    result, run, rests = [], [], []
    for item in prototype:
        duration = (item["base"], item["dots"], None)
        if item["base"] < 8 or item['kind'] == 'rest':
            if run:
                result.append((tuple(run), tuple(rests), len(run) > 1))
                run, rests = [], []
            result.append(((duration,), (0,) if item["kind"] == "rest" else (), False))
        else:
            if item["kind"] == "rest":
                rests.append(len(run))
            run.append(duration)
    if run:
        result.append((tuple(run), tuple(rests), len(run) > 1))
    return result


def validate_part_rhythm_source(source):
    policy = source.get("grammar_plan", {}).get("policy", {})
    if "part_rhythm_plan" not in policy:
        return
    validate_topology(source)
    from .instrumentation import validate_instrumentation
    validate_instrumentation(source)
    declared = source["instrumentation"]["parts"]
    plan = policy["part_rhythm_plan"]
    tonal = 'tonal_context' in policy
    if tonal:
        from .tonal_context import validate_tonal_source
        validate_tonal_source(source)
    automatic = type(plan) is dict and plan.get("policy_id") == AUTO_POLICY
    from score_data_generator.notation.beat_repeats import selected_v2
    beat_policy = source.get("beat_repeats", {}).get("policy")
    beat_chain = selected_v2(beat_policy)
    require(normalize_plan(plan, part_ids=[p["part_id"] for p in declared],
        measure_count=len(source["measures"]), group_count=len(policy["beat_groups"]),
        canonical=automatic, beat_repeats=beat_policy) == plan, "SOURCE_CANONICAL_PLAN")
    require(set(policy) == ({"policy_id", "style", "mode", "minor_policy", "beat_groups", "meter_display",
        "rhythm_targets", "pickup_duration", "key_changes", "midbar_clef", "part_rhythm_plan"}
        | ({"phrase_variation"} if automatic else set()) | ({"state_context"} if "state_context" in policy else set())
        | ({'tonal_context'} if tonal else set()))
        and policy["style"] == "naturalistic" and (tonal or policy["mode"] == "major" and policy["minor_policy"] == "natural")
        and policy["meter_display"] == "numeric" and policy["rhythm_targets"] == []
        and policy["pickup_duration"] is None and (policy["key_changes"] == [] or "state_context" in policy or tonal) and policy["midbar_clef"] is False, "SOURCE_POLICY")
    states = source["state_timeline"]
    meter = states[0]["meter_count"], states[0]["meter_unit"]
    require(meter in ({(2, 4), (3, 4), (4, 4), (6, 8)} if beat_chain else {(4, 4), (6, 8)})
        and all((s["meter_count"], s["meter_unit"]) == meter for s in states)
        and policy["beat_groups"] == ([1] * meter[0] if beat_chain and meter[1] == 4 else [1, 1, 1, 1] if meter == (4, 4) else [3, 3]), "SOURCE_METER")
    if automatic:
        require(plan["selection_seed"] == source["seed"], "SOURCE_SELECTION_SEED")
        require(plan == resolve_auto(source_seed=source["seed"], phrase_variation=policy["phrase_variation"],
            part_ids=[p["part_id"] for p in declared], meter=meter,
            measure_count=len(source["measures"]),silence_windows=plan.get('silence_windows'),
            phrase_distribution=source.get('phrase_distribution'), repeat_policy=source.get('measure_repeats',{}).get('policy')), "SOURCE_AUTOMATIC_PLAN_REPLAY")
    voices = {p['part_id']:[v['voice_id'] for v in source['voices'] if v['part_id']==p['part_id']] for p in source['parts']}
    events = {e["event_id"]: e for e in source["events"]}
    relations = {r["relation_id"]: r for r in source["relations"]}
    cells = source["grammar_plan"]["cells"]
    from .voicing import expected_passing_rhythm
    passing_rhythm = expected_passing_rhythm(source)
    ensemble=source.get('ensemble_context',{})
    for part,voice in ((p,v) for p in plan['parts'] for v in voices.get(p['part_id'],())):
        for bar in part["bars"]:
            actual = [c for c in cells if c["voice_id"] == voice and c["measure_index"] == bar["measure_index"]]
            from score_data_generator.notation.part_silence import bars
            inactive=False
            if ensemble:
                from score_data_generator.notation.ensemble_context import subgroup_state
                owner=next(r for r in ensemble['voice_owners'] if r['voice_id']==voice)
                inactive=(owner['subgroup_id'] is not None and owner['subgroup_id'] not in
                    subgroup_state(ensemble['selection'],owner['player_id'],bar['measure_index'])['active_subgroups'])
            if inactive or bar['measure_index'] in bars(plan.get('silence_windows'),part['part_id']):
                members=[e for e in source['events'] if e['voice_id']==voice and e['measure_index']==bar['measure_index']]
                require(not actual and len(members)==1 and members[0]['kind']=='mrest' and not members[0]['notes']
                    and _ratio(members[0]['onset'])==0 and _ratio(members[0]['duration'])==Fraction(*meter), 'SOURCE_EXPLICIT_FULL_SILENCE')
                continue
            from score_data_generator.notation.beat_repeats import selected_v2, metric_intervals, group_plan
            beat_policy = source.get("beat_repeats", {}).get("policy")
            selected_groups = {}
            if selected_v2(beat_policy) and (beat_policy["part_id"], beat_policy["voice_id"]) == (part["part_id"], voice):
                intervals = metric_intervals(meter, len(source["measures"]), bar["measure_index"], policy["beat_groups"])
                selected_groups = group_plan(beat_policy, intervals, bar["measure_index"])
            expected = []
            for index, (name, group) in enumerate(zip(bar["cells"], policy["beat_groups"], strict=True), 1):
                expected.extend(_beat_prototype_cells(selected_groups[index]["prototype"]) if index in selected_groups
                    else packet(name, Fraction(group, meter[1]), policy_id=plan["policy_id"]))
            replacement = passing_rhythm.get((voice, bar['measure_index']))
            if replacement is not None:
                require(all(not rest_indices and all(ratio is None for _, _, ratio in durations)
                    for durations, rest_indices, _ in expected), 'SOURCE_PASSING_ORIGINAL_SOUNDING_CELLS')
                expected = [(((wire['base'], wire['dots'], None),), (), False)
                    for _, _, wire in replacement]
            require(len(actual) == len(expected), "SOURCE_CELL_COUNT")
            onset = Fraction(0)
            for cell, (durations, rest_indices, beam) in zip(actual, expected, strict=True):
                wire = [{"base": base, "dots": dots, "tuplet_ratio": list(ratio) if ratio else None}
                    for base, dots, ratio in durations]
                require(_ratio(cell["onset"]) == onset and cell["durations"] == wire
                    and len(cell["event_ids"]) == len(wire), "SOURCE_CELL_DURATION_OR_RATIO")
                members = [events[i] for i in cell["event_ids"]]
                for index, (event, duration) in enumerate(zip(members, wire, strict=True)):
                    require(event["kind"] == ("rest" if index in rest_indices else "note")
                        and len(event["notes"]) == (0 if index in rest_indices else 1)
                        and event["measure_index"] == bar["measure_index"] and event["voice_id"] == voice
                        and _ratio(event["onset"]) == onset and event["notated_duration"] == duration
                        and _ratio(event["duration"]) == _duration(duration), "SOURCE_ATTACK_OR_REST")
                    onset += _duration(duration)
                for kind, field, needed in (("beam", "beam_group_id", beam),
                        ("tuplet", "tuplet_group_id", wire[0]["tuplet_ratio"] is not None)):
                    ids = {e.get(field) for e in members}
                    require(len(ids) == 1, "SOURCE_PACKET_RELATION_MEMBERSHIP")
                    identity = next(iter(ids))
                    if needed:
                        relation = relations.get(identity, {})
                        require(relation.get("kind") == kind and relation.get("event_ids") == cell["event_ids"], "SOURCE_PACKET_RELATION")
                        if kind == "tuplet":
                            require(relation.get("ratio") == wire[0]["tuplet_ratio"], "SOURCE_PACKET_TUPLET_RATIO")
                    else:
                        require(identity is None, "SOURCE_UNREQUESTED_PACKET_RELATION")
            require(onset == Fraction(*meter), "SOURCE_BAR_CLOSURE")
