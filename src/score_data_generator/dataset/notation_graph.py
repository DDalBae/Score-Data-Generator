"""Portable leaf ownership for piano marks, independent of the score engine.

These checks join stored source, actual ink and clean alignment evidence. They
do not rerender ink or infer a performed glissando/arpeggio from notation.
"""
from .contract import require
from .grouped_graph import _fragments, _geometry_projection, _index, _paired_rows, _ratio


def _mark(row):
    return not row.get("span") and not row.get('occurrence') and (row.get("kind") in {"fingering", "glissando"}
        or (row.get("kind"), row.get("value")) == ("arpeggio", "down"))


def _identities(values, code):
    require(type(values) is list and bool(values)
        and all(type(v) is str and v for v in values) and len(values) == len(set(values)), code)
    return values


def _owner(control, events, staves, voices, parts, resolved=None, *, display_selected=False):
    event_ids = _identities(control.get("event_ids"), "PIANO_MARK_EVENT_IDS")
    note_ids = _identities(control.get("note_ids"), "PIANO_MARK_NOTE_IDS")
    require(all(i in events for i in event_ids), "PIANO_MARK_EVENT_MEMBERSHIP")
    members = [events[i] for i in event_ids]
    first = members[0]
    require(first.get("semantic_staff_id") in staves and first.get("display_staff_id") in staves
        and first.get("voice_id") in voices, "PIANO_MARK_OWNER")
    staff, voice = staves[first["semantic_staff_id"]], voices[first["voice_id"]]
    require(staff.get("part_id") in parts and voice.get("semantic_staff_id") == first["semantic_staff_id"], "PIANO_MARK_PART")
    part_id = staff["part_id"]
    require(control.get("staff_id") == first["display_staff_id"] and control.get("voice_id") == first["voice_id"]
        and all(e.get("voice_id") == first["voice_id"] and e.get("semantic_staff_id") == first["semantic_staff_id"]
            and e.get("display_staff_id") in staves and staves[e["display_staff_id"]].get("part_id") == part_id
            for e in members), "PIANO_MARK_STAFF_VOICE")
    require(control.get("placement") in {"above", "below"} and control.get("strokes") is None, "PIANO_MARK_DISPLAY")
    kind, value = control["kind"], control.get("value")
    hand = None
    if kind in {"fingering", "glissando"}:
        piano_staves = sorted((s for s in staves.values() if s.get("part_id") == part_id), key=lambda s: s["number"])
        require(parts[part_id].get("instrument_id") == "piano" and len(piano_staves) == 2, "PIANO_MARK_GRAND_STAFF")
        require(len(event_ids) == len(note_ids) == (1 if kind == "fingering" else 2)
            and all(n in {leaf["note_id"] for leaf in event["notes"]} for n, event in zip(note_ids, members)), "PIANO_MARK_LEAF_MEMBERSHIP")
        if kind == "fingering":
            require(value in {str(n) for n in range(1, 6)}, "FINGERING_VALUE")
            if resolved is not None:
                hand = resolved['hand']
            elif display_selected:
                policies = {'piano_right_hand_v1': 'right', 'piano_left_hand_v1': 'left'}
                require(control.get('display_policy') in policies, 'PIANO_DISPLAY_FINGERING_HAND_REQUIRED')
                hand = policies[control['display_policy']]
            else:
                hand = "right" if first["semantic_staff_id"] == piano_staves[0]["staff_id"] else "left"
        else:
            end = members[-1]
            require(value == "straight" and (first["measure_index"], _ratio(first["onset"]))
                < (end["measure_index"], _ratio(end["onset"]))
                and 0 <= end["measure_index"] - first["measure_index"] <= 1, "GLISSANDO_ORDERED_TIME")
            pitches = [next(n for n in e["notes"] if n["note_id"] == note_id).get("written_pitch")
                for e, note_id in zip(members, note_ids)]
            require(all(type(p) is dict for p in pitches) and pitches[0] != pitches[1], "GLISSANDO_DISTINCT_PITCHES")
    else:
        require(len(event_ids) == 1 and first.get("kind") == "chord"
            and set(note_ids) == {n["note_id"] for n in first["notes"]}, "ARPEGGIO_CHORD_LEAVES")
    display = ('explicit_hand_fingering_v1' if resolved is not None else
        "piano_" + hand + "_hand_v1" if hand else "ordinary")
    require(control.get("display_policy") == display, "PIANO_MARK_DISPLAY_POLICY")
    require(control.get("performance_policy") == ("ordinary_metrical" if kind == "fingering" else "NOT_COMPUTED_PERFORMANCE"), "PIANO_MARK_PERFORMANCE_POLICY")
    return {"part_id": part_id, "semantic_staff_id": first["semantic_staff_id"],
        "display_staff_id": first["display_staff_id"], "voice_id": first["voice_id"],
        "event_ids": event_ids, "note_ids": note_ids, "hand": hand}


def validate_notation_links(semantic, visual, alignment, *, engraving=None):
    """Apply additive invariants only where the new source/actual marks exist."""
    if semantic.get('sound_kind') == 'unpitched' and 'occurrence_plan' in (semantic.get('musical_notation') or {}):
        from .musical_notation import validate_notation_links as validate_occurrences
        validate_occurrences(semantic, visual, alignment, engraving=engraving)
    _validate_tab_event_anchors(semantic, visual, alignment)
    from .tab_tie import validate_links as validate_tab_ties
    validate_tab_ties(semantic, engraving, visual, alignment)
    from .slur_contour import validate_links as validate_slur_contours
    validate_slur_contours(semantic, visual, alignment)
    from .spans_graph import validate_span_links
    validate_span_links(semantic, visual, alignment)
    from .expression_graph import validate_expression_links
    validate_expression_links(semantic, visual, alignment, engraving=engraving)
    sources = [c for c in semantic.get("notation_controls", []) if _mark(c)]
    actual = [r for r in visual["relations"] if _mark(r) or "piano_mark_owner" in r]
    aligned = [r for r in alignment["relations"] if _mark(r) or "piano_mark_owner" in r]
    text = [r for r in visual.get("text_regions", []) if r.get("role") == "fingering"]
    if not (sources or actual or aligned or text):
        return
    controls = _index(sources, "control_id", "PIANO_MARK_SOURCE_IDS")
    from .fingering import controls as selected_fingering_controls
    finger_controls = selected_fingering_controls(semantic,
        None if engraving is None else engraving.get('page_layout', {}).get('fingering'))
    events = _index(semantic["events"], "event_id", "PIANO_MARK_SOURCE_EVENTS")
    staves = _index(semantic["staves"], "staff_id", "PIANO_MARK_SOURCE_STAVES")
    voices = _index(semantic["voices"], "voice_id", "PIANO_MARK_SOURCE_VOICES")
    parts = _index(semantic["parts"], "part_id", "PIANO_MARK_SOURCE_PARTS")
    owners = {identity: _owner(c, events, staves, voices, parts, finger_controls.get(identity),
        display_selected='piano_display_plan' in semantic)
        for identity, c in controls.items()}
    rows = _index(actual, "relation_id", "PIANO_MARK_ACTUAL_IDS")
    require(set(rows) <= set(controls), "PIANO_MARK_ACTUAL_SOURCE")
    expected = {i for i, c in controls.items() if set(c["event_ids"]) & set(alignment["event_ids"])}
    require(expected <= set(rows), "PIANO_MARK_MISSING_ACTUAL")
    _paired_rows({"relations": actual, "coordinate_space": visual.get("coordinate_space")},
        {"relations": aligned}, "relations", "relation_id", rows)
    fragment_ids = set()
    for identity, row in rows.items():
        control, owner = controls[identity], owners[identity]
        require(row.get("piano_mark_owner") == owner, "PIANO_MARK_ACTUAL_OWNER")
        require(all(row.get(k) == control.get(k) for k in ("kind", "value", "event_ids", "note_ids",
            "placement", "strokes", "performance_policy", "display_policy", "voice_id"))
            and row.get("semantic_staff_id") == control["staff_id"]
            and row.get("start_event_id") == control["event_ids"][0]
            and row.get("end_event_id") == control["event_ids"][-1]
            and row.get("notation_feature_key") == control["kind"] + ":" + control["value"], "PIANO_MARK_ACTUAL_SOURCE_FIELDS")
        selected = finger_controls.get(identity)
        printed = selected is None or selected['printed']
        if selected is not None:
            require(row.get('fingering_plan_control') == selected
                and row.get('status') == ('PRINTED' if printed else 'SOURCE_ONLY_NOT_PRINTED'),
                'FINGERING_ACTUAL_PRINT_SELECTION')
        require(row.get("source_endpoint_validation") == "PASSED"
            and row.get("actual_symbol_validation") == ('PASSED' if printed else 'SOURCE_ONLY_NOT_PRINTED'),
            "PIANO_MARK_ACTUAL_VALIDATION")
        if not printed:
            require(row.get('fragments') == [], 'FINGERING_HIDDEN_CARRIERS')
            continue
        for fragment in _fragments(row, visual, fragment_ids):
            require(fragment["source_svg_id"] == identity and all(fragment.get(k) == owner[k]
                for k in ("semantic_staff_id", "display_staff_id", "voice_id")), "PIANO_MARK_FRAGMENT_OWNER")
            shapes = fragment.get("shape_numbers")
            require(type(shapes) is list and bool(shapes) and all(type(n) is int and n >= 0 for n in shapes)
                and len(shapes) == len(set(shapes)) and fragment["geometry"].get("kind") != "NOT_COMPUTED", "PIANO_MARK_ACTUAL_INK")
            if control["kind"] == "arpeggio":
                glyphs = fragment.get("observed_glyphs", [])
                require(glyphs.count("EAAA") >= 1 and glyphs.count("EAAE") == 1
                    and set(glyphs) == {"EAAA", "EAAE"}, "ARPEGGIO_DOWN_ACTUAL_GLYPHS")
        if control["kind"] == "arpeggio":
            require(row.get("actual_direction") == "down" and row.get("actual_arrow") is True, "ARPEGGIO_DOWN_ACTUAL_DIRECTION")
    regions = _index(text, "notation_control_id", "FINGERING_TEXT_CONTROL_IDS")
    require(set(regions) == {i for i, r in rows.items() if r["kind"] == "fingering"
        and (i not in finger_controls or finger_controls[i]['printed'])}, "FINGERING_ACTUAL_TEXT_MEMBERSHIP")
    _index(text, "region_id", "FINGERING_TEXT_REGION_IDS")
    for identity, region in regions.items():
        control, owner, relation = controls[identity], owners[identity], rows[identity]
        require(region.get("source_svg_id") == identity and region.get("text") == control["value"]
            and region.get("event_id") == control["event_ids"][0] and region.get("note_id") == control["note_ids"][0]
            and region.get("target_disposition") == "MUSIC_NOTATION_TARGET"
            and region.get("page_id") == visual["page_id"]
            and all(region.get(k) == owner[k] for k in ("part_id", "semantic_staff_id", "display_staff_id", "voice_id", "hand")), "FINGERING_TEXT_SOURCE_OWNER")
        shapes = region.get("source_shape_numbers")
        require(type(shapes) is list and bool(shapes) and all(type(n) is int for n in shapes)
            and len(shapes) == len(set(shapes)) and any(set(shapes) <= set(f["shape_numbers"])
                and region.get("system_id") == f["system_id"] for f in relation["fragments"]), "FINGERING_TEXT_ACTUAL_SHAPES")
        require(type(region.get("geometry")) is dict and region["geometry"].get("kind") != "NOT_COMPUTED", "FINGERING_TEXT_ACTUAL_GEOMETRY")
        _geometry_projection(region, visual["coordinate_space"])



def _validate_tab_event_anchors(semantic, visual, alignment):
    """Reconstruct TAB event/leaf references from source, never PASSED flags."""
    from score_data_generator.notation.tab_controls import event_binding, event_attributes
    controls = {c['control_id']: c for c in semantic.get('notation_controls', ())}
    expected = {identity: binding for identity, control in controls.items()
        if (binding := event_binding(semantic, control)) is not None}
    for graph in (visual, alignment):
        for row in graph['relations']:
            identity = row['relation_id']
            binding = expected.get(identity)
            for fragment in row.get('fragments', ()):
                actual = fragment.get('tab_event_anchors')
                if binding is None:
                    require(actual is None, 'TAB_EVENT_CONTROL_UNEXPECTED_NATIVE_BINDING')
                    continue
                attributes = event_attributes(semantic, controls[identity], binding)
                require(actual == {**binding, 'native_attributes': attributes},
                    'TAB_EVENT_CONTROL_NATIVE_BINDING')
                require(fragment.get('source_svg_id') == identity,
                    'TAB_EVENT_CONTROL_NATIVE_IDENTITY')
