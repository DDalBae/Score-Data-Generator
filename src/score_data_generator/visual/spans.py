"""Actual native pitched span contours, components and continuation owners."""
from .geometry import envelope_for_shapes
from .semantic_join import codepoint, source_id
from .ownership import projected_staff_fields

ACCIDENTALS = {"natural": ("n", "E261"), "sharp": ("s", "E262"), "flat": ("f", "E260")}


def validate_span_ink(index, node, shapes, control):
    span = control["span"]
    if (node.get("data-startid") != "#" + control["note_ids"][0]
            or node.get("data-endid") != "#" + control["note_ids"][-1]):
        raise ValueError("ACTUAL_SPAN_LEAF_ENDPOINT_MISMATCH")
    glyphs = [codepoint(s.element) for s in shapes if codepoint(s.element)]
    if control["kind"] == "glissando":
        if node.get("data-lform") != {"straight": "solid", "wavy": "wavy"}[control["value"]]:
            raise ValueError("ACTUAL_GLISSANDO_FORM_MISMATCH")
        if control["value"] == "straight":
            if glyphs or len(shapes) != 1 or shapes[0].element.tag.rsplit("}", 1)[-1] != "path" or len(shapes[0].points or ()) < 2:
                raise ValueError("ACTUAL_GLISSANDO_STRAIGHT_LINE_MISSING")
        elif len(glyphs) < 2 or set(glyphs) != {"EAAF"} or len(glyphs) != len(shapes):
            raise ValueError("ACTUAL_GLISSANDO_WAVE_GLYPHS_MISSING")
    else:
        if node.get("data-extender") != "true" or node.get("data-place") != control["placement"]:
            raise ValueError("ACTUAL_TRILL_EXTENDER_ATTRIBUTES")
        start = "spanning" not in node.get("class", "").split()
        expected = {"E59D", "E59E"} | ({"E566"} if start else set())
        if glyphs.count("E59D") < 1 or glyphs.count("E59E") != 1 or glyphs.count("E566") != int(start):
            raise ValueError("ACTUAL_TRILL_EXTENDER_GLYPHS_MISSING")
        for suffix, field in (("upper", "auxiliary_upper"), ("lower", "auxiliary_lower")):
            selected = span[field]
            attr, glyph = ACCIDENTALS[selected] if selected else (None, None)
            if node.get("data-accid" + suffix) != attr:
                raise ValueError("ACTUAL_TRILL_AUXILIARY_ATTRIBUTE")
            if selected and start:
                expected.add(glyph)
                if glyphs.count(glyph) != 1:
                    raise ValueError("ACTUAL_TRILL_AUXILIARY_GLYPH_MISSING")
        if set(glyphs) != expected or len(glyphs) != len(shapes):
            raise ValueError("ACTUAL_TRILL_COMPONENT_GLYPHS_MISMATCH")
    box = envelope_for_shapes(index, shapes)["bbox_xyxy"]
    if box[2] <= box[0]:
        raise ValueError("ACTUAL_SPAN_WITHOUT_POSITIVE_EXTENT")
    validate_span_intrusions(index, shapes, control)


def validate_span_intrusions(index, shapes, control):
    """Reject proven contour penetration; staff/stem contact is not a bbox veto."""
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.geometry.readability_paths import actual_contours, penetration_witness
    from .ontology import GLYPHS
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    targets = [s for s in index.shapes if s.visible and GLYPHS.get(codepoint(s.element), "").startswith(("notehead_", "rhythm_slash_", "rest_"))
        and source_id(index.ancestor(s.element, "note")) not in control["note_ids"]]
    cache = {}
    def contours(shape):
        if shape.shape_number not in cache:
            cache[shape.shape_number] = actual_contours(index, shape)
        return cache[shape.shape_number]
    for shape in shapes:
        for target in targets:
            if not all(max(shape.bbox[i], target.bbox[i]) < min(shape.bbox[i + 2], target.bbox[i + 2]) for i in (0, 1)):
                continue
            source = (tuple(matrix.apply(*p) for p in shape.points),) if control["kind"] == "glissando" and control["value"] == "straight" else contours(shape)
            witness = penetration_witness(source, contours(target), 0.25)
            if witness is not None:
                raise ValueError("ACTUAL_SPAN_NONANCHOR_NOTE_OR_REST_INK_INTRUSION:" + control["control_id"])


def component_rows(index, shapes, control):
    groups = {}
    for shape in shapes:
        glyph = codepoint(shape.element)
        role = "glissando_line" if control["kind"] == "glissando" else "trill_extender"
        if glyph == "E566":
            role = "trill_glyph"
        if glyph in {"E260", "E261", "E262"}:
            role = "auxiliary_upper" if control["span"]["auxiliary_upper"] else "auxiliary_lower"
        groups.setdefault(role, []).append(shape)
    return [{"role": role, "source_control_id": control["control_id"],
        "shape_numbers": [s.shape_number for s in members],
        "observed_glyphs": [codepoint(s.element) for s in members if codepoint(s.element)],
        "geometry": envelope_for_shapes(index, members)} for role, members in groups.items()]


def bind_span_relations(index, score, graph, engraving, page_no, relations, regions):
    controls = {c["control_id"]: c for c in graph.get("notation_controls", ()) if c.get("span")}
    if not controls:
        return
    events = {e["event_id"]: e for e in graph["events"]}
    staves = {s["staff_id"]: s for s in graph["staves"]}
    voices = {v["voice_id"]: v for v in graph["voices"]}
    actual = {r["relation_id"]: r for r in relations}
    for identity, control in controls.items():
        first, last = (events[e] for e in control["event_ids"])
        expected = [s for s in engraving["systems"] if s["page_number"] == page_no
            and any(first["measure_index"] <= m <= last["measure_index"] for m in s["measure_numbers"])]
        row = actual.get(identity)
        if not expected:
            if row is not None:
                raise ValueError("ACTUAL_SPAN_OUTSIDE_SOURCE_INTERVAL")
            continue
        if row is None or [f["engraving_system_id"] for f in row["fragments"]] != [s["system_id"] for s in expected]:
            raise ValueError("ACTUAL_SPAN_REQUIRED_MIDDLE_FRAGMENT_MISSING")
        row["span"] = dict(control["span"])
        row["span_owner"] = {"part_id": staves[first["semantic_staff_id"]]["part_id"],
            **{k: first[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")},
            "event_ids": list(control["event_ids"]), "note_ids": list(control["note_ids"])}
        if control["kind"] == "glissando":
            leaves = [next(n for n in e["notes"] if n["note_id"] == i) for e, i in zip((first, last), control["note_ids"])]
            def midi(n):
                p = n["written_pitch"]
                return 12 * (p["octave"] + 1) + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[p["step"]] + p["alter"]
            row["endpoint_pitch"] = {"written_midi": [midi(n) for n in leaves],
                "sounding_midi": [n["sounding_midi"] for n in leaves],
                "written_direction": "up" if midi(leaves[1]) > midi(leaves[0]) else "down",
                "sounding_direction": "up" if leaves[1]["sounding_midi"] > leaves[0]["sounding_midi"] else "down",
                "intermediate_performance": "NOT_COMPUTED"}
        for fragment, system in zip(row["fragments"], expected):
            start = first["measure_index"] in system["measure_numbers"]
            end = last["measure_index"] in system["measure_numbers"]
            fragment.update(boundary_role="SINGLE" if start and end else "START" if start else "END" if end else "CONTINUE",
                semantic_start_present=start, semantic_end_present=end)
            components = fragment["span_components"]
            if control["kind"] == "ornament" and any(c["role"] == "trill_glyph" for c in components) != start:
                raise ValueError("ACTUAL_TRILL_START_GLYPH_SYSTEM_OWNER")
            if control["kind"] == "glissando" and not start and not end:
                typed = next(c for c in score.notation_controls if c.control_id == identity)
                nodes = [n for n in index.source_instances(identity) if "gliss" in n.get("class", "").split()
                    and set(fragment["shape_numbers"]) == {s.shape_number for s in index.descendant_shapes(n)}]
                if len(nodes) != 1:
                    raise ValueError("ACTUAL_GLISSANDO_MIDDLE_SOURCE_NODE")
                fragment["span_staff_reference"] = validate_middle_staff(index, nodes[0], score, typed, fragment)
        label_regions = [r for r in regions if r.get("source_svg_id") == identity + "_label"]
        needs_label = control["span"]["label"] is not None and first["measure_index"] in {m for s in expected for m in s["measure_numbers"]}
        if len(label_regions) != int(needs_label):
            raise ValueError("ACTUAL_GLISSANDO_LABEL_CARDINALITY")
        for region in label_regions:
            nodes = [n for n in index.source_instances(identity + "_label") if "dir" in n.get("class", "").split() and not index.hidden[n]]
            if (len(nodes) != 1 or nodes[0].get("data-corresp") != "#" + identity
                    or nodes[0].get("data-type") != "glissando-label"
                    or nodes[0].get("data-startid") != "#" + control["note_ids"][0]
                    or nodes[0].get("data-staff") != str(staves[first["display_staff_id"]]["number"])
                    or nodes[0].get("data-layer") != str(voices[first["voice_id"]]["number"])
                    or region["text"] != control["span"]["label"] or not region["source_shape_numbers"]):
                raise ValueError("ACTUAL_GLISSANDO_LABEL_SOURCE_OR_TEXT")
            region.update(role="glissando_label", notation_control_id=identity, owner_kind="event_anchored_notation_control",
                event_id=control["event_ids"][0], note_id=control["note_ids"][0], **{k: row["span_owner"][k]
                    for k in ("part_id", "semantic_staff_id", "display_staff_id", "voice_id")})
            region.update(projected_staff_fields(graph, first["display_staff_id"]))
        row["label_region_ids"] = [r["region_id"] for r in label_regions]


def bind_auxiliary_object(obj, link, actual_relations, graph):
    controls = {c["control_id"]: c for c in graph.get("notation_controls", ()) if c.get("span")}
    for row in actual_relations:
        control = controls.get(row["relation_id"])
        if control is None or control["kind"] != "ornament":
            continue
        for component in (c for f in row["fragments"] for c in f["span_components"]):
            if obj["source_shape_number"] in component["shape_numbers"]:
                fields = {"notation_role": component["role"], "notation_control_id": control["control_id"]}
                obj.update(fields)
                link.update(fields)


def validate_middle_staff(index, node, score, control, fragment):
    import json
    from dataclasses import asdict
    from score_data_generator.geometry.frames import PageFrames
    from score_data_generator.rendering.span_finalization import middle_reference, POLICY
    reference = middle_reference(index, node, score, control)
    if reference is None or abs(reference["delta_y"]) > POLICY.tolerance_staff_spaces * reference["staff_space"]:
        raise ValueError("ACTUAL_GLISSANDO_MIDDLE_WRONG_PRINTED_STAFF")
    try:
        receipt = json.loads(node.get("data-omr-span-layout", ""))
    except (ValueError, TypeError):
        raise ValueError("ACTUAL_GLISSANDO_MIDDLE_LAYOUT_RECEIPT") from None
    if (receipt.get("policy") != asdict(POLICY) or receipt.get("source_control_id") != control.control_id
            or receipt.get("display_staff_id") != control.staff_id or receipt.get("voice_id") != control.voice_id
            or receipt.get("measure_numbers") != reference["measure_numbers"]
            or receipt.get("source_start_note_id") != control.note_ids[0]
            or receipt.get("source_end_note_id") != control.note_ids[-1]
            or receipt.get("source_end_staff_step") != reference["source_end_staff_step"]
            or receipt.get("native_contour") != "PRESERVED"):
        raise ValueError("ACTUAL_GLISSANDO_MIDDLE_LAYOUT_SOURCE_BINDING")
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    def geometry(points, kind="polyline"):
        points = [list(matrix.apply(*p)) for p in points]
        return {"kind": kind, "frame": "CLEAN_PX", "points": points,
            "bbox_xyxy": [min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)]}
    x0, x1, y0, y1 = (reference[k] for k in ("staff_left_x", "right_barline_x", "staff_top_y", "staff_bottom_y"))
    return {"policy_id": POLICY.policy_id, "source_end_note_id": control.note_ids[-1],
        "source_start_staff_step": reference["source_start_staff_step"], "source_end_staff_step": reference["source_end_staff_step"],
        "display_staff_id": control.staff_id, "system_id": fragment["system_id"],
        "staff_line_shape_numbers": reference["staff_line_shape_numbers"],
        "native_slope_factor": reference["native_slope_factor"] * matrix.d / matrix.a,
        "staff_geometry": geometry([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "polygon"),
        "baseline_geometry": geometry([reference["baseline_start"], reference["baseline_end"]]),
        "layout": receipt}
