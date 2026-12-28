"""Independent stored-source, actual-component and fragment span validation."""
from .contract import require
from .grouped_graph import _fragments, _index, _paired_rows, _ratio, _geometry_projection

_AUX = {"natural": "E261", "sharp": "E262", "flat": "E260"}
_SPAN_KEYS = {"policy_id", "direction", "label", "auxiliary_upper", "auxiliary_lower"}


def _midi(note):
    pitch = note.get("written_pitch")
    require(type(pitch) is dict and pitch.get("step") in tuple("cdefgab") and type(pitch.get("octave")) is int
        and type(pitch.get("alter")) is int, "SPAN_WRITTEN_PITCH")
    return 12 * (pitch["octave"] + 1) + dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)[pitch["step"]] + pitch["alter"]


def validate_span_source(semantic, control):
    span = control.get("span")
    kind, value = control.get("kind"), control.get("value")
    require(type(span) is dict and set(span) == _SPAN_KEYS and span["policy_id"] == "pitched-span-v1"
        and (kind, value) in {("glissando", "straight"), ("glissando", "wavy"), ("ornament", "trill_extender")}
        and span["direction"] in {None, "up", "down"} and span["label"] in {None, "gliss."}
        and span["auxiliary_upper"] in {None, *_AUX} and span["auxiliary_lower"] in {None, *_AUX}
        and not (span["auxiliary_upper"] and span["auxiliary_lower"]), "SPAN_SOURCE_POLICY")
    require((semantic.get("musical_notation") or {}).get("policy_id") == "common-pitched-notation-v1", "SPAN_COMMON_POLICY_REQUIRED")
    require(not (kind == "glissando" and (span["auxiliary_upper"] or span["auxiliary_lower"]))
        and not (kind == "ornament" and (span["direction"] or span["label"])), "SPAN_INAPPLICABLE_OPTION")
    event_ids, note_ids = control.get("event_ids"), control.get("note_ids")
    require(type(event_ids) is list and type(note_ids) is list and len(event_ids) == len(note_ids) == 2
        and len(set(event_ids)) == len(set(note_ids)) == 2, "SPAN_LEAF_ENDPOINT_CARDINALITY")
    events = _index(semantic["events"], "event_id", "SPAN_EVENT_IDS")
    staves = _index(semantic["staves"], "staff_id", "SPAN_STAFF_IDS")
    voices = _index(semantic["voices"], "voice_id", "SPAN_VOICE_IDS")
    parts = _index(semantic["parts"], "part_id", "SPAN_PART_IDS")
    require(all(e in events for e in event_ids), "SPAN_ENDPOINT_EVENT_MEMBERSHIP")
    first, last = (events[i] for i in event_ids)
    staff_id, voice_id = first.get("semantic_staff_id"), first.get("voice_id")
    display = first.get("display_staff_id")
    require(staff_id in staves and display in staves and voice_id in voices
        and voices[voice_id].get("semantic_staff_id") == staff_id
        and staves[staff_id].get("part_id") in parts
        and staves[staff_id].get("part_id") == staves[display].get("part_id")
        and all(e.get("semantic_staff_id") == staff_id and e.get("display_staff_id") == display
            and e.get("voice_id") == voice_id for e in (first, last))
        and control.get("staff_id") == display and control.get("voice_id") == voice_id, "SPAN_PART_STAFF_VOICE_OWNER")
    require((first["measure_index"], _ratio(first["onset"])) < (last["measure_index"], _ratio(last["onset"]))
        and 0 <= last["measure_index"] - first["measure_index"] <= 3, "SPAN_BOUNDED_ORDERED_TIME")
    leaves = [next((n for n in e.get("notes", ()) if n.get("note_id") == identity), None)
        for e, identity in zip((first, last), note_ids)]
    require(all(n is not None and n.get("sound_kind", "pitched") == "pitched" and type(n.get("sounding_midi")) is int for n in leaves), "SPAN_LEAF_OWNER")
    require(control.get("performance_policy") == "NOT_COMPUTED_PERFORMANCE" and control.get("display_policy") == "ordinary"
        and control.get("placement") in {"above", "below"} and control.get("strokes") is None, "SPAN_DISPLAY_PERFORMANCE_POLICY")
    pitches = None
    if kind == "glissando":
        start_time, end_time = (first["measure_index"], _ratio(first["onset"])), (last["measure_index"], _ratio(last["onset"]))
        states = [s for s in semantic["state_timeline"] if s["staff_id"] == display]
        initial = max((s for s in states if (s["measure_index"], _ratio(s["onset"])) <= start_time),
            key=lambda s: (s["measure_index"], _ratio(s["onset"])))
        require(all((s["clef_shape"], s["clef_line"]) == (initial["clef_shape"], initial["clef_line"])
            for s in states if start_time < (s["measure_index"], _ratio(s["onset"])) <= end_time), "SPAN_CLEF_CHANGE_INTERVAL_NOT_IMPLEMENTED")
        written, sounding = [_midi(n) for n in leaves], [n["sounding_midi"] for n in leaves]
        require((written[1] - written[0]) * (sounding[1] - sounding[0]) > 0, "SPAN_DISTINCT_PITCH_DIRECTION")
        direction = "up" if written[1] > written[0] else "down"
        require(span["direction"] is None or span["direction"] == direction, "SPAN_REQUESTED_DIRECTION")
        pitches = {"written_midi": written, "sounding_midi": sounding, "written_direction": direction,
            "sounding_direction": direction, "intermediate_performance": "NOT_COMPUTED"}
    owner = {"part_id": staves[staff_id]["part_id"], "semantic_staff_id": staff_id,
        "display_staff_id": display, "voice_id": voice_id, "event_ids": event_ids, "note_ids": note_ids}
    return owner, first, last, pitches


def validate_requested_spans(semantic):
    declaration = semantic.get("musical_notation") or {}
    if declaration.get("policy_id") != "common-pitched-notation-v1":
        require(not any(c.get("span") for c in semantic.get("notation_controls", ())), "SPAN_COMMON_POLICY_REQUIRED")
        return
    requests = {r["target"]: r for r in declaration.get("spans", ())}
    from score_data_generator.notation.context_symbols import validate_source as validate_symbols, is_control
    automatic=validate_symbols(semantic)
    for control in automatic['controls']:
        if control.get('span'):validate_span_source(semantic,control)
    controls = [c for c in semantic.get("notation_controls", ()) if c.get("span") and not is_control(c)]
    by_target = {}
    for control in controls:
        _, first, last, _ = validate_span_source(semantic, control)
        target = control["kind"] + ":" + control["value"]
        require(target in declaration["targets"] and target not in by_target, "SPAN_SOURCE_TARGET_MEMBERSHIP")
        by_target[target] = control
        request = requests.get(target, {})
        span = control["span"]
        require(last["measure_index"] - first["measure_index"] + 1 == request.get("measure_span", 1)
            and (request.get("start_measure") is None or first["measure_index"] == request["start_measure"])
            and all(span[key] == request.get(key) for key in ("direction", "label", "auxiliary_upper", "auxiliary_lower")), "SPAN_REQUEST_SOURCE_BINDING")
        if "endpoint_selection" in request:
            from fractions import Fraction
            from .notation_policy import validate_endpoint_request
            validate_endpoint_request(request)
            selected = request["endpoint_selection"]
            require(first["voice_id"] == selected["voice_id"]
                and _ratio(first["onset"]) == Fraction(*selected["start_onset"])
                and _ratio(last["onset"]) == Fraction(*selected["end_onset"]), "SPAN_EXPLICIT_ENDPOINT_TIME_VOICE")
            for event, identity, key in zip((first, last), control["note_ids"], ("start_leaf_index", "end_leaf_index")):
                require(selected[key] < len(event["notes"])
                    and event["notes"][selected[key]]["note_id"] == identity, "SPAN_EXPLICIT_ENDPOINT_LEAF")
    if not semantic.get("view_projection"):
        require({t for t in declaration.get("targets", ()) if t.startswith("glissando:") or t == "ornament:trill_extender"} == set(by_target), "SPAN_REQUIRED_SOURCE_MISSING")


def validate_span_links(semantic, visual, alignment):
    controls = {c["control_id"]: c for c in semantic.get("notation_controls", ()) if c.get("span")}
    actual = [r for r in visual["relations"] if r.get("span") or "span_owner" in r]
    aligned = [r for r in alignment["relations"] if r.get("span") or "span_owner" in r]
    if not (controls or actual or aligned):
        return
    validate_requested_spans(semantic)
    owners = {i: validate_span_source(semantic, c) for i, c in controls.items()}
    systems = {}
    for obj in visual["objects"]:
        if obj.get("measure_number") is not None:
            systems.setdefault(obj["engraving_system_id"], set()).add(obj["measure_number"])
    for token in visual.get("printed_tokens", ()):
        for fragment in token.get("fragments", ()):
            systems.setdefault(fragment["engraving_system_id"], set()).update(token["source_measure_numbers"])
    expected_systems = {i: [system for system, measures in systems.items()
        if any(first["measure_index"] <= m <= last["measure_index"] for m in measures)]
        for i, (_, first, last, _) in owners.items()}
    expected = {i for i, s in expected_systems.items() if s}
    rows = _paired_rows({"relations": actual, "coordinate_space": visual["coordinate_space"]},
        {"relations": aligned}, "relations", "relation_id", expected)
    require(set(rows) <= set(controls), "SPAN_ACTUAL_SOURCE_IDS")
    objects = {o["source_shape_number"]: o for o in visual["objects"]}
    all_ids = set()
    for identity, row in rows.items():
        source = controls[identity]
        owner, first, last, pitches = owners[identity]
        require(row.get("span_owner") == owner and row.get("span") == source["span"]
            and all(row.get(k) == source.get(k) for k in ("kind", "value", "event_ids", "note_ids", "placement", "strokes", "performance_policy", "display_policy", "voice_id"))
            and row.get("semantic_staff_id") == source["staff_id"]
            and row.get("start_event_id") == source["event_ids"][0] and row.get("end_event_id") == source["event_ids"][-1]
            and row.get("notation_feature_key") == source["kind"] + ":" + source["value"]
            and row.get("source_endpoint_validation") == row.get("actual_symbol_validation") == "PASSED", "SPAN_ACTUAL_SOURCE_FIELDS")
        require(row.get("endpoint_pitch") == pitches, "SPAN_ACTUAL_ENDPOINT_PITCH")
        fragments = _fragments(row, visual, all_ids)
        require([f["engraving_system_id"] for f in fragments] == expected_systems[identity], "SPAN_REQUIRED_MIDDLE_FRAGMENT_MISSING")
        for fragment in fragments:
            measures = systems[fragment["engraving_system_id"]]
            start, end = first["measure_index"] in measures, last["measure_index"] in measures
            role = "SINGLE" if start and end else "START" if start else "END" if end else "CONTINUE"
            require(fragment.get("boundary_role") == role and fragment.get("semantic_start_present") is start
                and fragment.get("semantic_end_present") is end and fragment.get("source_svg_id") == identity
                and all(fragment.get(k) == owner[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")), "SPAN_FRAGMENT_SOURCE_BOUNDARY")
            components = _index(fragment.get("span_components", []), "role", "SPAN_COMPONENT_ROLES")
            expected_roles = {"glissando_line"} if source["kind"] == "glissando" else {"trill_extender"}
            if source["kind"] == "ornament" and start:
                expected_roles.add("trill_glyph")
                expected_roles.update(key for key in ("auxiliary_upper", "auxiliary_lower") if source["span"][key])
            require(set(components) == expected_roles, "SPAN_REQUIRED_COMPONENT_MISSING")
            membership = []
            for component_role, component in components.items():
                shapes, glyphs = component.get("shape_numbers"), component.get("observed_glyphs")
                require(component.get("source_control_id") == identity and type(shapes) is list and bool(shapes)
                    and len(shapes) == len(set(shapes)) and all(n in objects for n in shapes)
                    and component.get("geometry", {}).get("kind") not in {None, "NOT_COMPUTED"}, "SPAN_COMPONENT_SOURCE_INK")
                membership.extend(shapes)
                if component_role == "glissando_line":
                    require(glyphs == [] if source["value"] == "straight" else type(glyphs) is list and len(glyphs) >= 2 and set(glyphs) == {"EAAF"}, "SPAN_GLISSANDO_FORM_GLYPHS")
                elif component_role == "trill_extender":
                    require(type(glyphs) is list and glyphs.count("E59D") >= 1 and glyphs.count("E59E") == 1 and set(glyphs) == {"E59D", "E59E"}, "SPAN_TRILL_EXTENDER_GLYPHS")
                else:
                    require(glyphs == ["E566" if component_role == "trill_glyph" else _AUX[source["span"][component_role]]], "SPAN_TRILL_AUXILIARY_GLYPH")
                expected_classes = {"glissando_line", "glissando_wave"} if component_role == "glissando_line" else {"trill_extender_wave", "trill_extender_end"} if component_role == "trill_extender" else {"ornament_trill"} if component_role == "trill_glyph" else {"accidental_" + source["span"][component_role]}
                for number in shapes:
                    obj = objects[number]
                    require(obj["class_key"] in expected_classes and identity in obj.get("relation_ids", ())
                        and obj.get("semantic_event_ids") == sorted(source["event_ids"]) and obj.get("tone_ids") == sorted(source["note_ids"])
                        and all(obj.get(k) == owner[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")), "SPAN_COMPONENT_ACTUAL_OBJECT_OWNER")
                    if source["kind"] == "ornament":
                        require(obj.get("notation_role") == component_role and obj.get("notation_control_id") == identity, "SPAN_AUXILIARY_DISTINCT_NOTE_ACCIDENTAL")
                _geometry_projection(component, visual["coordinate_space"])
            require(len(membership) == len(set(membership)) and set(membership) == set(fragment["shape_numbers"]), "SPAN_COMPONENT_FRAGMENT_MEMBERSHIP")
            if source["kind"] == "glissando" and source["value"] == "straight" and end:
                _validate_grace_approach(semantic, source, fragment, visual)
                _validate_inner_attacks(semantic, source, fragment, visual)
            if source["kind"] == "glissando" and role == "CONTINUE":
                from .span_staff import validate_middle_staff_reference
                clean_row = next(r for r in aligned if r["relation_id"] == identity)
                clean_fragment = next(f for f in clean_row["fragments"] if f["fragment_id"] == fragment["fragment_id"])
                validate_middle_staff_reference(semantic, source, fragment, clean_fragment, objects, measures, visual["coordinate_space"])
        label = source["span"]["label"]
        regions = [r for r in visual.get("text_regions", ()) if r.get("notation_control_id") == identity and r.get("role") == "glissando_label"]
        needs_label = label is not None and any(f["semantic_start_present"] for f in fragments)
        require(len(regions) == int(needs_label) and row.get("label_region_ids") == [r["region_id"] for r in regions], "SPAN_ACTUAL_LABEL_MEMBERSHIP")
        for region in regions:
            require(region.get("source_svg_id") == identity + "_label" and region.get("text") == label
                and region.get("event_id") == source["event_ids"][0] and region.get("note_id") == source["note_ids"][0]
                and region.get("source_shape_numbers") and region.get("geometry", {}).get("kind") not in {None, "NOT_COMPUTED"}
                and all(region.get(k) == owner[k] for k in ("part_id", "semantic_staff_id", "display_staff_id", "voice_id")), "SPAN_ACTUAL_LABEL_SOURCE")
            _geometry_projection(region, visual["coordinate_space"])


def _validate_inner_attacks(semantic, control, fragment, visual):
    """Rebind both ends and every intervening head/rest from package objects."""
    from score_data_generator.geometry.span_clearance import shared_staff_crossing, segment_shift

    if visual["coordinate_space"] != "CLEAN_PX" or not shared_staff_crossing(semantic, control["event_ids"]):
        return
    rows = [o for o in visual["objects"] if o["engraving_system_id"] == fragment["engraving_system_id"]]
    strokes = [o for o in rows if o["source_shape_number"] in fragment["shape_numbers"]]
    require(len(strokes) == 1 and strokes[0]["class_key"] == "glissando_line", "SPAN_LOCAL_STRAIGHT_LINE")
    targets, obstacles = {}, []
    for obj in rows:
        if not obj["class_key"].startswith(("notehead_", "rhythm_slash_", "rest_")):
            continue
        owners = set(obj.get("tone_ids", ())) & set(control["note_ids"])
        box = obj["geometry"]["bbox_xyxy"]
        if owners and obj["class_key"].startswith("notehead_"):
            require(len(owners) == 1 and not targets.keys() & owners, "SPAN_LOCAL_AMBIGUOUS_HEAD")
            targets[owners.pop()] = box
        else:
            obstacles.append(box)
    require(set(targets) == set(control["note_ids"]), "SPAN_LOCAL_TARGET_HEADS")
    segment_shift(strokes[0]["geometry"], [targets[i] for i in control["note_ids"]],
                  obstacles, validate_only=True)


def _validate_grace_approach(semantic, control, fragment, visual):
    """Recompute clean clearance from package primitives, not producer receipts.

    Child coordinates are checked by the ordinary clean-to-child replay; this
    source inequality is evaluated in its clean frame, not on warped boxes.
    """
    if visual['coordinate_space'] != 'CLEAN_PX':
        return
    groups = [g for g in semantic.get('grace_groups', ())
        if g['placement'] == 'before' and g['anchor_event_id'] == control['event_ids'][-1]]
    for group in groups:
        rows = [r for r in visual['relations'] if r['relation_id'] == group['group_id']]
        require(len(rows) == 1, 'SPAN_GRACE_APPROACH_GROUP')
        fragments = [f for f in rows[0]['fragments'] if f['engraving_system_id'] == fragment['engraving_system_id']]
        require(len(fragments) == 1, 'SPAN_GRACE_APPROACH_SYSTEM')
        ids = {n['note_id'] for n in group['notes']}
        heads = [o for o in visual['objects'] if o['class_key'].startswith('notehead_')
            and set(o.get('tone_ids', ())) & ids]
        require(len(heads) == len(ids), 'SPAN_GRACE_APPROACH_HEADS')
        margin = min(o['geometry']['bbox_xyxy'][3] - o['geometry']['bbox_xyxy'][1] for o in heads) / 2
        left = fragments[0]['geometry']['bbox_xyxy'][0]
        lines = [o for o in visual['objects'] if o['source_shape_number'] in fragment['shape_numbers']]
        require(len(lines) == 1 and lines[0]['geometry']['kind'] == 'polyline', 'SPAN_GRACE_APPROACH_LINE')
        box = lines[0]['geometry']['bbox_xyxy']
        require(margin > 0 and box[2] > box[0] and box[2] <= left - margin + 1e-5,
            'SPAN_GRACE_APPROACH_CLEARANCE')
