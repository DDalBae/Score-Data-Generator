"""Independent state-axis and exact tie-leaf replay for selected sources."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio


def validate_state_context_source(source):
    from .piano_display import music_source
    source = music_source(source)
    policy = (source.get("grammar_plan") or {}).get("policy", {})
    if "state_context" not in policy:
        return
    if "metric_rhythm" in policy:
        from .metric_rhythm import validate_states
        validate_states(source)
        _validate_ties(source, policy["state_context"])
        return
    if 'tonal_context' in policy:
        from .tonal_context import validate_tonal_source
        validate_tonal_source(source)
        _validate_ties(source, policy['state_context'])
        return
    from score_data_generator.notation.state_context import grammar_scope
    states = source["state_timeline"]
    first = next(s for s in states if s["measure_index"] == 1 and not _ratio(s["onset"]))
    context = grammar_scope(policy, family=source["family"],
        meter=(first["meter_count"], first["meter_unit"]), measures=len(source["measures"]), fifths=first["concert_key_fifths"], phrase_distribution=source.get("phrase_distribution"))
    require(context == policy["state_context"], "STATE_CONTEXT_CANONICAL_SELECTION")
    keys = policy["key_changes"]
    require(type(keys) is list and len(keys) <= 3 and all(type(r) is dict
        and set(r) == {"measure_index", "concert_fifths", "mode", "minor_policy"}
        and type(r["measure_index"]) is int and 2 <= r["measure_index"] <= 8 for r in keys)
        and [r["measure_index"] for r in keys] == sorted({r["measure_index"] for r in keys}), "STATE_CONTEXT_KEY_SELECTION")
    staves = {s["staff_id"]: s for s in source["staves"]}
    parts = {p["part_id"]: p for p in source["parts"]}
    projected = source.get("view_projection") is not None
    require(projected or all(c["staff_id"] in staves for c in context["clef_changes"]), "STATE_CONTEXT_CLEF_OWNER")
    durations = {m["number"]: _ratio(m["duration"]) for m in source["measures"]}
    for staff, declaration in staves.items():
        actual = sorted((s for s in states if s["staff_id"] == staff), key=lambda s: (s["measure_index"], _ratio(s["onset"])))
        require(actual and (actual[0]["measure_index"], _ratio(actual[0]["onset"])) == (1, 0), "STATE_CONTEXT_INITIAL_REQUIRED")
        part = parts[declaration["part_id"]]
        current = {k: v for k, v in actual[0].items() if k != "state_id"}
        if part["instrument_id"] == "piano":
            expected_clef = ("F", 4) if staff == "staff_2" else ("G", 2)
        else:
            expected_clef = {"flute": ("G", 2), "clarinet_bb": ("G", 2), "cello": ("F", 4)}.get(part["instrument_id"])
        require(expected_clef is not None and (current["clef_shape"], current["clef_line"]) == expected_clef,
            "STATE_CONTEXT_INITIAL_CLEF_BINDING")
        require((current["concert_key_fifths"] in {-2,-1,0,1,2} if "phrase_distribution" in source else current["concert_key_fifths"] == 0) and current["key_fifths"] ==
            current["concert_key_fifths"]-(7 * part["transposition_semitones"] - 12 * part["transposition_diatonic"]), "STATE_CONTEXT_INITIAL_KEY")
        key_at = {r["measure_index"]: r for r in keys}
        clef_at = {(r["measure_index"], Fraction(*r["onset"])): r for r in context["clef_changes"] if r["staff_id"] == staff}
        positions = sorted({(m, Fraction(0)) for m in key_at} | set(clef_at))
        require(len(actual) == len(positions) + 1, "STATE_CONTEXT_EXACT_STATE_COUNT")
        for row, (measure, onset) in zip(actual[1:], positions, strict=True):
            require(onset < durations[measure], "STATE_CONTEXT_TIME_BOUNDS")
            current.update(measure_index=measure, onset={"numerator": onset.numerator, "denominator": onset.denominator})
            if not onset and measure in key_at:
                k = key_at[measure]
                current.update(concert_key_fifths=k["concert_fifths"], key_fifths=k["concert_fifths"] -
                    (7 * part["transposition_semitones"] - 12 * part["transposition_diatonic"]), key_mode=k["mode"], minor_policy=k["minor_policy"])
            if (measure, onset) in clef_at:
                clef = clef_at[measure, onset]
                current.update(clef_shape=clef["shape"], clef_line=clef["line"])
                if onset:
                    require(all(any(e["voice_id"] == v["voice_id"] and e["measure_index"] == measure
                        and _ratio(e["onset"]) == onset and e["notes"] for e in source["events"])
                        for v in source["voices"] if v["semantic_staff_id"] == staff), "STATE_CONTEXT_EXISTING_ATTACK_BOUNDARY")
            require({k: v for k, v in row.items() if k != "state_id"} == current, "STATE_CONTEXT_CHRONOLOGICAL_AXES")
    _validate_ties(source, context)


def _validate_ties(source, context):
    projected = source.get('view_projection') is not None
    durations = {m['number']: _ratio(m['duration']) for m in source['measures']}
    voices = {v["voice_id"]: v for v in source["voices"]}
    events = {e["event_id"]: e for e in source["events"]}
    expected = []
    for row in context["ties"]:
        if projected and row["voice_id"] not in voices:
            continue
        require(row["voice_id"] in voices and voices[row["voice_id"]]["role"] in ({"melody", "support"} if "phrase_distribution" in source else {"melody"}), "STATE_CONTEXT_TIE_OWNER")
        local = sorted((e for e in events.values() if e["voice_id"] == row["voice_id"]),
            key=lambda e: (e["measure_index"], _ratio(e["onset"])))
        before = [e for e in local if e["measure_index"] == row["from_measure"]]
        after = [e for e in local if e["measure_index"] == row["from_measure"] + 1]
        require(before and after, "STATE_CONTEXT_TIE_BARS")
        a, b = before[-1], after[0]
        require(_ratio(a["onset"]) + _ratio(a["duration"]) == durations[a["measure_index"]]
            and not _ratio(b["onset"]) and b["notes"] and a['notes'], "STATE_CONTEXT_TIE_ADJACENT_ATTACK")
        if 'leaf_selection' in row:
            from score_data_generator.notation.guitar_surface import tie_leaf
            leaf = tie_leaf(source, row)
            require(leaf in a['notes'], 'STATE_CONTEXT_PREPARED_LEAF_OWNER')
        else:
            require(row['leaf_index'] < len(a['notes']), 'STATE_CONTEXT_TIE_ADJACENT_ATTACK')
            leaf = a['notes'][row['leaf_index']]
        targets = [n for n in b["notes"] if n["written_pitch"] == leaf["written_pitch"] and n["sounding_midi"] == leaf["sounding_midi"]]
        require(len(targets) == 1, "STATE_CONTEXT_EXACT_TIE_PITCH")
        if 'tonal_context' in source['grammar_plan']['policy']:
            from .tonal_context import validate_tie_domain
            validate_tie_domain(source, local, a, b, leaf)
        expected.append(([a["event_id"], b["event_id"]], [leaf["note_id"], targets[0]["note_id"]]))
    cross = [(r["event_ids"], r["note_ids"]) for r in source["relations"] if r["kind"] == "tie"
        and events[r["event_ids"][0]]["measure_index"] != events[r["event_ids"][-1]]["measure_index"]]
    global_groups=[g for g in source['relations'] if 'logical_leaves' in g and g.get('parent_tuplet_id') is None]
    if global_groups:
        from .rational_tuplets import validate_windows
        validate_windows(source)
        for group in global_groups:
            for leaf in group['logical_leaves']:
                if leaf['rest']:continue
                for left,right in zip(leaf['fragment_event_ids'],leaf['fragment_event_ids'][1:]):
                    a,b=events[left],events[right]
                    if a['measure_index']!=b['measure_index']:
                        expected.append(([left,right],[a['notes'][0]['note_id'],b['notes'][0]['note_id']]))
    require(sorted(cross) == sorted(expected), "STATE_CONTEXT_EXACT_CROSSBAR_TIES")


def validate_state_context_links(source, visual, alignment, *, engraving=None):
    """Bind each changed state to destination carriers and aligned actual ink."""
    policy = (source.get("grammar_plan") or {}).get("policy", {})
    if not {'state_context', 'tonal_context'}.intersection(policy) and 'piano_display_plan' not in source:
        return
    from collections import Counter
    from .grouped_graph import _index
    validate_state_context_source(source)
    if 'tonal_context' in policy:
        from .tonal_context import validate_tonal_source
        validate_tonal_source(source)
    from score_data_generator.notation.document_context import page_measures
    local = page_measures(engraving, visual.get('page_no'))
    require((local is not None or visual.get("page_no") == 1) and visual.get("coordinate_space") in {"CLEAN_PX", "DEGRADED_PX"}, "STATE_CONTEXT_INK_PAGE")
    carriers = visual.get("notation_states")
    require(type(carriers) is list, "STATE_CONTEXT_INK_CARRIERS")
    links = _index(alignment.get("links"), "visual_id", "STATE_CONTEXT_INK_LINKS")
    measures = {m["number"]: m["measure_id"] for m in source["measures"]}
    owners = ("state_id", "display_staff_id", "measure_id", "measure_number", "page_id", "page_no", "system_id", "engraving_system_id", "native_system_number")
    classes = {"E260": "accidental_flat", "E261": "accidental_natural", "E262": "accidental_sharp",
        "E050": "clef_g", "E07A": "clef_g", "E062": "clef_f", "E07C": "clef_f", "E05C": "clef_c", "E07B": "clef_c"}
    from .state_display import selected as selected_state_display
    if selected_state_display(engraving):
        classes.update(E07A='clef_g_change', E07B='clef_c_change', E07C='clef_f_change')
    for staff in source["staves"]:
        states = sorted((s for s in source["state_timeline"] if s["staff_id"] == staff["staff_id"]),
            key=lambda s: (s["measure_index"], _ratio(s["onset"])))
        for before, state in zip(states, states[1:]):
            if local is not None and state['measure_index'] not in local:
                continue
            kinds = []
            if (before["clef_shape"], before["clef_line"]) != (state["clef_shape"], state["clef_line"]): kinds.append("clef")
            if before["key_fifths"] != state["key_fifths"]: kinds.append("keySig")
            for kind in kinds:
                rows = [r for r in carriers if r.get("state_id") == state["state_id"] and r.get("kind") == kind
                    and not r.get("cautionary") and r.get("measure_number") == state["measure_index"]]
                require(rows and all(r.get("validation") == "PASSED" and r.get("display_staff_id") == staff["staff_id"]
                    and r.get("notation_measure_number") == state["measure_index"]
                    and r.get("measure_id") == measures[state["measure_index"]]
                    and r.get("page_id") == visual["page_id"] and r.get("page_no") == visual['page_no']
                    and _ratio(r.get("onset", {"numerator": 0, "denominator": 1})) == _ratio(state["onset"])
                    for r in rows), "STATE_CONTEXT_DESTINATION_CARRIER_REQUIRED")
                glyphs = [cp for r in rows for cp in r.get("observed_glyphs", ())]
                if kind == "clef":
                    allowed = {"G": {"E050", "E07A"}, "F": {"E062", "E07C"}, "C": {"E05C", "E07B"}}[state["clef_shape"]]
                    require(len(glyphs) == 1 and glyphs[0] in allowed, "STATE_CONTEXT_CLEF_GLYPH")
                else:
                    require(glyphs and all(cp in {"E260", "E261", "E262"} for cp in glyphs), "STATE_CONTEXT_KEY_GLYPH")
                    fifths = state["key_fifths"]
                    require(glyphs.count("E262" if fifths > 0 else "E260") == abs(fifths)
                        if fifths else all(cp == "E261" for cp in glyphs), "STATE_CONTEXT_KEY_VALUE_INK")
                class_set = {classes[cp] for cp in glyphs}
                objects = [o for o in visual["objects"] if o.get("state_id") == state["state_id"]
                    and o.get("measure_number") == state["measure_index"] and o.get("class_key") in class_set
                    and (kind != "clef" or o.get("source_svg_id") in {r["source_svg_id"] for r in rows})]
                require(Counter(o["class_key"] for o in objects) == Counter(classes[cp] for cp in glyphs), "STATE_CONTEXT_ACTUAL_GLYPH_MEMBERSHIP")
                for obj in objects:
                    link = links.get(obj["visual_id"])
                    require(link is not None and link.get("ownership_validation") == "PASSED"
                        and all(obj.get(k) == link.get(k) for k in owners)
                        and any(all(obj.get(k) == row.get(k) for k in owners) for row in rows)
                        and obj.get("geometry", {}).get("frame") == visual["coordinate_space"], "STATE_CONTEXT_INK_OWNER_FRAME")


def validate_state_context_capture(visual, clean, *, engraving=None, transform=None):
    require(visual.get("coordinate_space") == "DEGRADED_PX" and clean.get("coordinate_space") == "CLEAN_PX"
        , "STATE_CONTEXT_CAPTURE_CARRIERS")
    from .state_display import validate_capture_carriers
    validate_capture_carriers(visual, clean, engraving=engraving, transform=transform,
        prefix='STATE_CONTEXT_CAPTURE')
