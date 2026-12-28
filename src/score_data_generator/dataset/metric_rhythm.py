"""Independent wire checks for the selected common metric rhythm context."""
from score_data_generator.notation.variation_context import form_graph
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio


def validate_states(source):
    from .piano_display import music_source
    source = music_source(source)
    from score_data_generator.notation.metric_rhythm import (validate_canonical_grammar,
        metric_context_from_grammar, pickup_selected)
    policy = source["grammar_plan"]["policy"]
    if 'context' in policy['metric_rhythm']:
        require(form_graph(source.get('score_variation')),
            'METRIC_CONTROLLED_FORM_CONTEXT')
    states = source["state_timeline"]
    parts = {p["part_id"]: p for p in source["parts"]}
    staves = {s["staff_id"]: s for s in source["staves"]}
    voices = {v["voice_id"]: v for v in source["voices"]}
    require(source["family"] in {"piano_grand_staff", "ensemble_score_bounded"}
        and source.get("composition", {}).get("policy_id") == "composable-music-v1"
        and len(source["events"]) <= 8192, "METRIC_CONTEXT_SOURCE")
    from .tonal_context import neutral_unpitched_staves
    neutral = neutral_unpitched_staves(source)
    first = next(s for s in states if s["measure_index"] == 1 and not _ratio(s["onset"]))
    if neutral:
        first = next((s for s in states if s['measure_index'] == 1 and not _ratio(s['onset'])
            and s['staff_id'] not in neutral), first)
    meter = first["meter_count"], first["meter_unit"]
    count = len(source["measures"])
    validate_canonical_grammar(policy, meter=meter, measure_count=count, family=source["family"])
    metrics = metric_context_from_grammar(policy, meter, policy["beat_groups"], count)
    pickup = pickup_selected(policy)
    keys = {c["measure_index"]: c for c in policy["key_changes"]}
    from score_data_generator.notation.metric_segments import selected as segmented, changes as segment_changes
    segment_context=segmented(policy)
    meter_changes=(segment_changes(policy['meter_timeline'],meter,policy['beat_groups']) if segment_context
        else policy['meter_timeline']['changes'])
    meters={(c['measure_index'],Fraction(*c.get('onset',[0,1]))):c for c in meter_changes}
    context = policy["state_context"]
    from score_data_generator.notation.register_reading import check_readings
    readings = check_readings(source)
    for staff, declaration in staves.items():
        part = parts[declaration["part_id"]]
        rows = sorted((s for s in states if s["staff_id"] == staff),
            key=lambda s: (s["measure_index"], _ratio(s["onset"])))
        require(rows and (rows[0]["measure_index"], _ratio(rows[0]["onset"])) == (1, 0), "METRIC_INITIAL_STATE")
        current = {k: v for k, v in rows[0].items() if k != "state_id"}
        clef = ("F", 4) if part["instrument_id"] == "cello" or part["instrument_id"] == "piano" and declaration["number"] == 2 else ("G", 2)
        from score_data_generator.notation.rule_sampling import selected as rule_selected
        if rule_selected(source.get('score_variation')) and source['family'] == 'ensemble_score_bounded':
            from score_data_generator.notation.instrument_registry import initial_clef
            from score_data_generator.notation.capability_routing import mixed_selected
            clef = initial_clef(part['instrument_id'], one_line_unpitched=(
                mixed_selected(source.get('score_variation')) and part['instrument_id'] == 'snare'))
            if staff in readings:
                clef = (readings[staff][0], int(readings[staff][1]))
        offset = 7 * part["transposition_semitones"] - 12 * part["transposition_diatonic"]
        unpitched = staff in neutral
        require((current["clef_shape"], current["clef_line"]) == clef
            and current["concert_key_fifths"] == (0 if unpitched else first["concert_key_fifths"])
            and current["key_fifths"] == (0 if unpitched else current["concert_key_fifths"] - offset)
            and (not unpitched or (current['key_mode'], current['minor_policy']) == ('major', 'natural'))
            and current["beat_groups"] == policy["beat_groups"]
            and (current["meter_count"], current["meter_unit"]) == meter
            and current["meter_display"] == "numeric", "METRIC_INITIAL_BINDING")
        clefs = {(c["measure_index"], Fraction(*c["onset"])): c for c in context["clef_changes"] if c["staff_id"] == staff}
        positions = sorted({(n, Fraction(0)) for n in keys} | set(meters) | set(clefs))
        require(len(rows) == len(positions) + 1, "METRIC_STATE_COUNT")
        for row, (number, onset) in zip(rows[1:], positions, strict=True):
            current.update(measure_index=number, onset={"numerator": onset.numerator, "denominator": onset.denominator})
            if (number,onset) in meters:
                change = meters[number,onset]
                current.update(meter_count=change["meter"][0], meter_unit=change["meter"][1], beat_groups=change["beat_groups"])
            if not onset and number in keys:
                change = keys[number]
                current.update(concert_key_fifths=0 if unpitched else change["concert_fifths"],
                    key_fifths=0 if unpitched else change["concert_fifths"] - offset,
                    key_mode='major' if unpitched else change["mode"],
                    minor_policy='natural' if unpitched else change["minor_policy"])
            if (number, onset) in clefs:
                change = clefs[number, onset]
                current.update(clef_shape=change["shape"], clef_line=change["line"])
            require({k: v for k, v in row.items() if k != "state_id"} == current, "METRIC_CHRONOLOGICAL_STATE_AXES")
    starts = []
    for measure, metric in zip(source["measures"], metrics, strict=True):
        is_pickup = pickup and metric.measure_index == 1
        require(type(measure["number"]) is int and measure["number"] == metric.measure_index
            and measure["kind"] == ("pickup" if is_pickup else 'segmented' if segment_context
                and metric.duration!=metric.nominal_duration else "complete")
            and _ratio(measure["duration"]) == metric.duration
            and _ratio(measure["nominal_duration"]) == metric.nominal_duration
            and (not pickup or measure["display_number"] == str(metric.measure_index - 1)),
            "METRIC_EXACT_MEASURE")
        for voice, declaration in voices.items():
            cursor = Fraction(0)
            rows = sorted((e for e in source["events"] if e["voice_id"] == voice and e["measure_index"] == metric.measure_index), key=lambda e: _ratio(e["onset"]))
            for event in rows:
                require(event["semantic_staff_id"] == event["display_staff_id"] == declaration["semantic_staff_id"]
                    and _ratio(event["onset"]) == cursor and _ratio(event["duration"]) > 0, "METRIC_VOICE_PARTITION")
                if is_pickup and source["family"] == "ensemble_score_bounded" and declaration["role"] != "melody":
                    require(event["kind"] == "rest" and not event["notes"]
                        and event["tuplet_group_id"] is None, "METRIC_PICKUP_OTHER_PART_SHORT_REST")
                cursor += _ratio(event["duration"])
            require(cursor == metric.duration, "METRIC_VOICE_CLOSURE")
        starts.append({"measure_index": metric.measure_index, "meter": list(metric.meter),
            "start": {"numerator": metric.absolute_start.numerator, "denominator": metric.absolute_start.denominator},
            "duration": {"numerator": metric.duration.numerator, "denominator": metric.duration.denominator}})
    total = metrics[-1].absolute_start + metrics[-1].duration
    return {"status": "PASSED", "policy_id": policy["meter_timeline"]["policy_id"],
        "initial_meter": list(meter), "measure_starts": starts,
        "total_duration": {"numerator": total.numerator, "denominator": total.denominator},
        "quarter_beats": {"numerator": (4 * total).numerator, "denominator": (4 * total).denominator},
        "state_ids": [s["state_id"] for s in states], "midi_meta_events": "NOT_COMPUTED"}


def validate_windows(source):
    """Reconstruct numerator units, local hierarchy and effective product time."""
    from score_data_generator.notation.rational_tuplets import selected as rational_selected
    if rational_selected(source):
        from .rational_tuplets import validate_windows as rational_windows
        return rational_windows(source)
    from score_data_generator.notation.metric_rhythm import normalize
    policy = normalize(source["grammar_plan"]["policy"]["metric_rhythm"])
    events = {e["event_id"]: e for e in source["events"]}
    voices = {v["voice_id"] for v in source["voices"]}
    relations = {r["relation_id"]: r for r in source["relations"] if r["kind"] == "tuplet"}
    require(len(relations) <= 512, "METRIC_TUPLET_GROUP_CAP")
    # A selected procedural rhythm chart owns the exact chord leaves. Metric
    # windows still own every duration/rest/group/beam and cannot invent notes.
    chart = (source.get('tablature') or {}).get('harmony_chart') or {}
    chart_policy = chart.get('policy') or {}
    chart_chords = bool(policy['windows'] and chart_policy.get('policy_id') == 'guitar-harmony-chart-v3'
        and chart_policy.get('kind') == 'guitar_rhythm_chart')
    from score_data_generator.notation.guitar_realization import selected as event_selected
    chart_events=bool(policy['windows'] and event_selected(chart_policy))
    event_rows={r['event_id']:r for r in chart.get('event_realizations',())} if chart_events else {}
    # Chart positions describe the stopped/open base. Check the harmonic's
    # owner, touch and sounding interval before using that base on the grid.
    bases = {}
    if chart_events and source.get('instrument_techniques', {}).get('harmonics'):
        from .harmonics import validate_harmonics
        validate_harmonics(source)
        bases = {h['note_id']: h['base_sounding_midi']
                 for h in source['instrument_techniques']['harmonics']}
    if chart_chords or chart_events:
        from score_data_generator.notation.guitar_chart import validate_source as validate_chart
        validate_chart(source)
    from score_data_generator.notation.pulse_plan import selected as phrase_pulses
    local_beams = phrase_pulses(source.get('score_variation'))
    beam_members = {}
    for beam in source['relations']:
        if beam['kind'] == 'beam':
            for member in beam['event_ids']:
                require(member not in beam_members, 'METRIC_BEAM_MULTIPLE_OWNERS')
                beam_members[member] = beam
    seen, owned = set(), {}
    for window in policy["windows"]:
        voice = window["voice_id"]
        if voice not in voices:
            require(source.get("view_projection") is not None, "METRIC_WINDOW_VOICE")
            continue
        start, span = Fraction(*window["onset"]), Fraction(*window["span"])
        rows = sorted((e for e in events.values() if e["voice_id"] == voice and e["measure_index"] == window["measure_index"]
            and start <= _ratio(e["onset"]) < start + span), key=lambda e: _ratio(e["onset"]))
        roots = [r for r in relations.values() if r.get("parent_tuplet_id") is None and rows
            and r["event_ids"] == [e["event_id"] for e in rows]]
        require(len(roots) == 1, "METRIC_WINDOW_ROOT_MEMBERSHIP")
        root = roots[0]; outer = window["ratio"]
        require(root["ratio"] == outer, "METRIC_WINDOW_LOCAL_RATIO")
        children = [r for r in relations.values() if r.get("parent_tuplet_id") == root["relation_id"]]
        nested = window["kind"] == "nested"
        require(len(children) == int(nested), "METRIC_WINDOW_DEPTH_TWO")
        local = window["inner_ratio"] if nested else outer
        weights = [2] + [1] * (local[0] - 2) if window["pattern"].startswith("long_short") else [1] * local[0]
        base = Fraction(outer[1], 1) / span
        require(base.denominator == 1, "METRIC_WINDOW_BINARY_BASE")
        expected = [(int(base) * local[1] // w if nested else int(base) // w,
            [outer[0] * local[0], outer[1] * local[1]] if nested else outer,
            i == len(weights) - 1 and window["pattern"].endswith("rest")) for i, w in enumerate(weights)]
        lo, hi = 0, 0
        if nested:
            lo, hi = window["inner_slot"], window["inner_slot"] + len(weights)
            expected = [(int(base), outer, False)] * lo + expected + [(int(base), outer, False)] * (outer[0] - lo - 1)
            child = children[0]
            require(child["ratio"] == local and child["event_ids"] == root["event_ids"][lo:hi]
                and "parent_tuplet_id" in root, "METRIC_WINDOW_INNER_LOCAL_MEMBERSHIP")
        require(len(rows) == len(expected), "METRIC_WINDOW_WEIGHTED_LEAVES")
        beam_size = len(expected) - int(expected[-1][2])
        if not (local_beams and not nested and beam_size >= 2
                and all(base >= 8 and not rest for base, _, rest in expected[:beam_size])):
            beam_size = 0
        if beam_size:
            beam = beam_members.get(rows[0]['event_id'])
            require(beam is not None
                and beam['voice_id'] == voice and beam['staff_id'] == root['staff_id']
                and beam['event_ids'] == root['event_ids'][:beam_size]
                and beam['beam_levels'] == [v[0].bit_length() - 3 for v in expected[:beam_size]]
                and not beam['breaks'] and not beam['note_ids'] and beam['value'] is None,
                'METRIC_WINDOW_BEAM_PARTITION')
        cursor = start
        for index, (event, (leaf_base, ratio, rest)) in enumerate(zip(rows, expected, strict=True)):
            owner = children[0] if nested and lo <= index < hi else root
            duration = Fraction(ratio[1], leaf_base * ratio[0])
            require(event["event_id"] not in owned
                and event["beam_group_id"] == (beam['relation_id'] if index < beam_size else None)
                and (event['event_id'] in beam_members) == (index < beam_size)
                and event["notated_duration"] == {"base": leaf_base, "dots": 0, "tuplet_ratio": ratio}
                and _ratio(event["duration"]) == duration and _ratio(event["onset"]) == cursor
                and event["tuplet_group_id"] == owner["relation_id"]
                and event["semantic_staff_id"] == owner["staff_id"] and event["voice_id"] == owner["voice_id"]
                and (event['kind'] == 'rest' and not event['notes'] if rest else
                    event['event_id'] in event_rows and event['kind']==('chord' if len(event_rows[event['event_id']]['sounding_midi'])>1 else 'note')
                        and [bases.get(n['note_id'],n['sounding_midi']) for n in event['notes']]
                            == event_rows[event['event_id']]['sounding_midi'] if chart_events else
                    event['kind'] == 'chord' and len(event['notes']) >= 2 if chart_chords else
                    event['kind'] == 'note' and len(event['notes']) == 1),
                "METRIC_WINDOW_LEAF_REALIZATION")
            owned[event["event_id"]] = owner["relation_id"]
            cursor += duration
        require(cursor == start + span, "METRIC_WINDOW_SUM")
        seen.update([root["relation_id"], *(r["relation_id"] for r in children)])
    require(seen == set(relations), "METRIC_UNREQUESTED_TUPLET")
    from score_data_generator.notation.difficulty import selected as difficulty_selected, grade
    selection = source.get('score_variation', {}).get('policy')
    ordinary_bases = {1, 2, 4, 8, 16, 32}
    if difficulty_selected(selection) and grade(selection) == 5:
        ordinary_bases.add(64)
    for event in events.values():
        require((event["event_id"] in owned) == (event["tuplet_group_id"] is not None)
            == (event["notated_duration"]["tuplet_ratio"] is not None), "METRIC_UNOWNED_TUPLET_LEAF")
        if event["event_id"] not in owned:
            require(event["notated_duration"]["base"] in ordinary_bases
                and 0 <= event["notated_duration"]["dots"] <= 1, "METRIC_ORDINARY_DURATION_SCOPE")
    if any('group' in slur for slur in policy.get('slurs',())):
        from score_data_generator.notation.metric_rhythm import metric_context_from_grammar
        state = source['state_timeline'][0]
        metrics = metric_context_from_grammar(source['grammar_plan']['policy'],
            (state['meter_count'],state['meter_unit']),state['beat_groups'],len(source['measures']))
    for slur in policy.get("slurs", []):
        if slur["voice_id"] not in voices:
            require(source.get("view_projection") is not None, "METRIC_SLUR_VOICE")
            continue
        local = sorted((e for e in events.values() if e["voice_id"] == slur["voice_id"]
            and e["measure_index"] == slur["measure_index"] and e["notes"] and e["tuplet_group_id"] is None),
            key=lambda e: _ratio(e["onset"]))
        if 'group' in slur:
            groups = metrics[slur['measure_index']-1].group_intervals
            require(slur['group'] < len(groups), 'METRIC_SLUR_ACTUAL_GROUP')
            a,b = groups[slur['group']]
            local = [e for e in local if a <= _ratio(e['onset']) and
                _ratio(e['onset'])+_ratio(e['duration']) <= b]
            cursor = a
            for e in local:
                require(_ratio(e['onset'])==cursor,'METRIC_SLUR_CONTINUOUS')
                cursor += _ratio(e['duration'])
            require(cursor == b, 'METRIC_SLUR_DURATION')
        require(len(local) >= 2, "METRIC_SLUR_ORDINARY_ENDPOINTS")
        expected = [local[0]["event_id"], local[-1]["event_id"]]
        matches = [r for r in source["relations"] if r["kind"] == "slur" and r["event_ids"] == expected
            and r["voice_id"] == slur["voice_id"] and r["staff_id"] == local[0]["semantic_staff_id"]
            and r["note_ids"] == [local[0]["notes"][0]["note_id"], local[-1]["notes"][0]["note_id"]]]
        require(len(matches) == 1, "METRIC_SLUR_ENDPOINT_BINDING")
    return owned
