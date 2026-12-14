"""Actual native TAB carriers and source-owned qualified fret digit ink."""
from .geometry import envelope_for_shapes, geometry_for_shape
from .ontology import ontology_id
from .ownership import projected_staff_fields
from .semantic_join import source_id


def tab_augmentation_dots(index, carrier, event, *, source_event_ids=None):
    """Bind the pinned native duration circles to one validated TAB event."""
    from math import isfinite
    identity = event["event_id"]
    if (carrier.get("class") != "tabGrp" or source_id(carrier) != identity + "_tab_group"
            or carrier.get("data-corresp") != ' '.join('#'+i for i in (source_event_ids or [identity]))):
        raise ValueError("TAB_DOT_EVENT_CARRIER_BINDING")
    groups = [n for n in carrier.iter() if n.get("class") == "tabDurSym" and not index.hidden[n]]
    dots = event["notated_duration"]["dots"]
    if not groups and not dots:
        return ()
    if (len(groups) != 1 or index.parents.get(groups[0]) is not carrier
            or source_id(groups[0]) != identity + "_tab_duration"):
        raise ValueError("TAB_DOT_DURATION_CARRIER_BINDING")
    shapes = [s for s in index.descendant_shapes(groups[0])
              if s.visible and s.element.tag.rsplit("}", 1)[-1] == "ellipse"]
    if len(shapes) != dots:
        raise ValueError("TAB_ACTUAL_AUGMENTATION_DOT_COUNT")
    for shape in shapes:
        element = shape.element
        values = [float(element.get(k, "nan")) for k in ("cx", "cy", "rx", "ry")]
        if (index.parents.get(element) is not groups[0] or not all(map(isfinite, values))
                or values[2] <= 0 or values[2] != values[3]):
            raise ValueError("TAB_ACTUAL_AUGMENTATION_DOT_PRIMITIVE")
    return tuple(s.shape_number for s in shapes)


def validate_tab_rest_carrier(index, element, event, lane=None):
    """A native rest leaf inherits duration from its exact source tabGrp."""
    carrier = index.ancestor(element, "tabGrp")
    if (event is None or event["kind"] != "rest" or source_id(element) != event["event_id"] + "_tab_rest"
            or source_id(carrier) != event["event_id"] + "_tab_group"
            or carrier.get("data-corresp") != "#" + event["event_id"]
            or any(element.get(k) is not None for k in ("data-dur", "data-dots"))):
        raise ValueError("TAB_RENDERED_REST_LEAF_BINDING")
    if lane is not None:
        from score_data_generator.notation.tab_rest_placement import POLICY
        if element.get('data-loc') != str(lane) or element.get('data-type') != POLICY:
            raise ValueError('TAB_REST_NATIVE_LANE_BINDING')
        staff = index.ancestor(element, 'staff')
        # SvgShape.bbox includes stroke thickness even for a horizontal path.
        # Establish the line from transformed centerline points, retain its
        # stroke envelope for the outside test below.
        strokes = [s for s in index.descendant_shapes(staff)
            if s.visible and s.bbox and s.points and index.parents.get(s.element) is staff
            and max(p[1] for p in s.points) - min(p[1] for p in s.points) < 1e-7
            and max(p[0] for p in s.points) > min(p[0] for p in s.points)]
        from score_data_generator.geometry.tablature_alignment import join_tab_line_segments
        lines = join_tab_line_segments([tuple(dict.fromkeys(s.points)) for s in strokes])
        shapes = [s.bbox for s in index.descendant_shapes(element) if s.visible and s.bbox]
        if len(lines) != 6 or not shapes:
            raise ValueError('TAB_REST_NATIVE_LANE_GEOMETRY_UNOBSERVED')
        if (lane > 10 and max(b[3] for b in shapes) >= min(s.bbox[1] for s in strokes)
                or lane < 0 and min(b[1] for b in shapes) <= max(s.bbox[3] for s in strokes)):
            raise ValueError('TAB_REST_NATIVE_LANE_NOT_OUTSIDE_STAFF')
    elif 'source-owned-tab-rest-lanes-v1' in element.get('class', '').split():
        raise ValueError('TAB_REST_NATIVE_LANE_WITHOUT_SELECTION')


def validate_tab_note(index, element, notation, assignment):
    if element is None or element.get("class") != "note":
        raise ValueError("TAB_MISSING_RENDERED_FRET_NOTE")
    if element.get("data-tab.course") != str(assignment["string_number"]) or element.get("data-tab.fret") != str(assignment["fret"]):
        raise ValueError("TAB_RENDERED_COURSE_OR_FRET_MISMATCH")
    pitch = notation["written_pitch"]
    if element.get("data-pname") is not None and (element.get("data-pname") != pitch["step"] or element.get("data-oct") != str(pitch["octave"])):
        raise ValueError("TAB_RENDERED_WRITTEN_PITCH_MISMATCH")
    groups = [n for n in element.iter() if "omr-text-outline" in n.get("class", "").split() and not index.hidden[n]]
    if len(groups) != 1 or groups[0].get("data-text") != str(assignment["fret"]):
        raise ValueError("TAB_ACTUAL_FRET_DIGIT_MISMATCH")
    shapes = [s for s in index.descendant_shapes(groups[0]) if s.visible]
    expected = [f"U+{ord(c):04X}" for c in str(assignment["fret"])]
    if [s.element.get("data-text-codepoint") for s in shapes] != expected:
        raise ValueError("TAB_ACTUAL_FRET_DIGIT_OUTLINE_MISMATCH")


def add_tablature_frets(index, graph, joined, owner, regions, objects, links, noteheads):
    declaration = graph.get("tablature")
    if not declaration or declaration["view_kind"] != "tablature":
        return []
    assignments = {r["note_id"]: r for r in declaration["assignments"]}
    rows = []
    for region in regions:
        if region["role"] != "tablature_fret":
            continue
        identity = region.get("source_svg_id")
        assignment, event = assignments.get(identity), joined["note_owners"].get(identity)
        if assignment is None or event is None or region["text"] != str(assignment["fret"]):
            raise ValueError("TAB_FRET_REGION_SOURCE_BINDING")
        nodes = [n for n in index.source_instances(identity) if n.get("class") == "note" and not index.hidden[n]]
        if len(nodes) != 1:
            raise ValueError("TAB_FRET_ACTUAL_NOTE_INSTANCE")
        node = nodes[0]
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        if not shapes or region["source_shape_numbers"] != [s.shape_number for s in shapes]:
            raise ValueError("TAB_FRET_REGION_ACTUAL_SHAPES")
        geometry = envelope_for_shapes(index, shapes)
        if region["geometry"] != geometry:
            raise ValueError("TAB_FRET_REGION_ACTUAL_GEOMETRY")
        ownership = owner(node)
        ownership.update({k: event[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        ownership.update(projected_staff_fields(graph, event["display_staff_id"]))
        visual_id = f"{ownership['page_id']}.visual_tab_{index.node_numbers[node]:05d}"
        obj = {"visual_id": visual_id, "ontology_id": ontology_id("tablature_fret"),
            "class_key": "tablature_fret", "source_svg_id": identity,
            "source_shape_number": shapes[0].shape_number,
            "source_shape_numbers": [s.shape_number for s in shapes], "geometry": geometry,
            "visibility": "VISIBLE", "semantic_event_ids": [event["event_id"]], "tone_ids": [identity],
            "relation_ids": [], "state_id": None, "notation_role": "tablature_fret",
            "tablature_assignment": assignment, **ownership}
        objects.append(obj)
        links.append({"visual_id": visual_id, "event_ids": [event["event_id"]], "note_ids": [identity],
            "source_svg_id": identity, "relation_ids": [], "state_id": None,
            "ownership_validation": "PASSED", "tablature_assignment": assignment, **ownership})
        box = geometry["bbox_xyxy"]
        noteheads.append({"tone_id": identity, "note_id": identity, "event_id": event["event_id"],
            "source_event_id": event["source_event_id"], "visual_id": visual_id,
            "center_px": [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], **ownership})
        region.update(part_id=assignment["part_id"], event_id=event["event_id"], note_id=identity,
            string_number=assignment["string_number"], fret=assignment["fret"], visual_id=visual_id,
            **{k: ownership[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        rows.append({**assignment, "visual_id": visual_id, "region_id": region["region_id"],
            "source_shape_numbers": list(region["source_shape_numbers"]),
            "course_number": assignment["string_number"], "line_number_from_top": assignment["string_number"],
            "actual_text": region["text"], "source_endpoint_validation": "PASSED"})
        carrier = joined.get('ensemble_note_carriers', {}).get(identity)
        if carrier is not None:
            members=carrier['note_ids']
            event_ids=[joined['note_owners'][i]['event_id'] for i in members]
            bindings=[{k:joined['note_owners'][i][k] for k in
                ('event_id','voice_id','semantic_staff_id','display_staff_id')} for i in members]
            obj.update(tone_ids=list(members),semantic_event_ids=event_ids,
                source_owner_bindings=bindings, source_assignments=[assignments[i] for i in members])
            links[-1].update(note_ids=list(members),event_ids=event_ids,
                source_owner_bindings=bindings, source_assignments=[assignments[i] for i in members])
            region.update(source_note_ids=list(members),source_event_ids=event_ids)
            primary=noteheads.pop();fret=rows.pop()
            for i in members:
                e=joined['note_owners'][i]
                noteheads.append({**primary,'tone_id':i,'note_id':i,'event_id':e['event_id'],
                    'source_event_id':e['source_event_id'],'shared_native_carrier_id':identity})
                rows.append({**fret,**assignments[i],'shared_native_carrier_id':identity})
    return rows


def rendered_tab_states(index, score, owner):
    from score_data_generator.core.notation import active_state
    from .semantic_join import codepoint
    from .state import _state_symbol
    staffs = {s.number: s.staff_id for s in score.staves}
    rows = []
    for node in index.elements:
        if node.get("class") not in {"clef", "keySig", "meterSig"} or index.hidden[node]:
            continue
        staff = index.ancestor(node, "staff")
        measure = index.ancestor(node, "measure")
        if staff is None or measure is None:
            raise ValueError("TAB_STATE_WITHOUT_EXPLICIT_STAFF_MEASURE")
        number = int(measure.get("data-n"))
        cautionary = any(child.get("class") == "layer" for child in list(staff)[:list(staff).index(node)]) if node in list(staff) else False
        state_number = number + 1 if cautionary else number
        if state_number > len(score.measures):
            raise ValueError("TAB_CAUTIONARY_STATE_OUTSIDE_SCORE")
        state = active_state(score, staffs[int(staff.get("data-n"))], state_number)
        cps = [codepoint(s.element) for s in index.descendant_shapes(node) if codepoint(s.element)]
        if node.get("class") != "meterSig":
            if cps or index.descendant_shapes(node):
                raise ValueError("TAB_UNDECLARED_PRINTED_CLEF_OR_KEY")
            continue
        _state_symbol(node, "meterSig", state, cps)
        rows.append({"source_svg_id": source_id(node), "state_id": state.state_id,
            "kind": "meterSig", "notation_measure_number": state_number,
            "cautionary": cautionary, "observed_glyphs": cps, "validation": "PASSED", **owner(node)})
    from fractions import Fraction
    for staff in [n for n in index.elements if n.get("class") == "staff" and not index.hidden[n]]:
        measure = int(index.ancestor(staff, "measure").get("data-n"))
        staff_id = staffs[int(staff.get("data-n"))]
        current = active_state(score, staff_id, measure)
        prior = active_state(score, staff_id, measure - 1, Fraction(1024)) if measure > 1 else None
        changed = prior is None or any(getattr(prior, k) != getattr(current, k)
            for k in ("meter_count", "meter_unit", "meter_display", "beat_groups"))
        if changed and not any(r["display_staff_id"] == staff_id and r["measure_number"] == measure
                and r["state_id"] == current.state_id and not r["cautionary"] for r in rows):
            raise ValueError("TAB_REQUIRED_METER_MISSING")
    return rows


def add_tablature_diagrams(index, graph, owner, regions, objects, links):
    declaration = graph.get("tablature")
    if not declaration or declaration["view_kind"] != "tablature":
        return []
    events = {e["event_id"]: e for e in graph["events"]}
    source = {d["diagram_id"]: d for d in declaration["diagrams"]}
    rows = []
    for node in index.elements:
        if node.get("class") != "tab-chord-diagram" or index.hidden[node]:
            continue
        identity = source_id(node)
        diagram = source.get(identity)
        if diagram is None or diagram["event_id"] not in events:
            raise ValueError("TAB_DIAGRAM_WITHOUT_SOURCE_EVENT")
        event = events[diagram["event_id"]]
        if (node.get("data-event-id") != event["event_id"] or node.get("data-part-id") != diagram["part_id"]
                or node.get("data-first-fret") != str(diagram["first_fret"])
                or node.get("data-backend") != "source-chord-grid-svg-v1"
                or node.get("data-geometry-policy") != "native_event_x_staff_top_minus_1800_grid_160_v1"):
            raise ValueError("TAB_DIAGRAM_ACTUAL_SOURCE_DECLARATION")
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        label = [r for r in regions if r.get("role") == "tablature_diagram_fret" and r.get("source_svg_id") == identity]
        if len(label) != 1 or label[0]["text"] != str(diagram["first_fret"]) + "fr":
            raise ValueError("TAB_DIAGRAM_FIRST_FRET_LABEL")
        primitives = diagram_primitives(index,shapes)
        # Independent primitive membership is also checked by the portable
        # consumer; this shared exact graph check has no renderer dependency.
        from score_data_generator.dataset.tablature_graph import validate_diagram_geometry
        validate_diagram_geometry(diagram, primitives)
        ownership = owner(node)
        ownership.update({k: event[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        ownership.update(projected_staff_fields(graph, event["display_staff_id"]))
        geometry = envelope_for_shapes(index, shapes)
        visual_id = f"{ownership['page_id']}.visual_tab_diagram_{index.node_numbers[node]:05d}"
        obj = {"visual_id": visual_id, "ontology_id": ontology_id("tablature_chord_diagram"),
            "class_key": "tablature_chord_diagram", "source_svg_id": identity,
            "source_shape_number": shapes[0].shape_number, "source_shape_numbers": [s.shape_number for s in shapes],
            "geometry": geometry, "visibility": "VISIBLE", "semantic_event_ids": [event["event_id"]],
            "tone_ids": [n["note_id"] for n in event["notes"]], "relation_ids": [], "state_id": None,
            "notation_role": "tablature_chord_diagram", "diagram_id": identity, **ownership}
        objects.append(obj)
        links.append({"visual_id": visual_id, "event_ids": obj["semantic_event_ids"], "note_ids": obj["tone_ids"],
            "source_svg_id": identity, "relation_ids": [], "state_id": None, "diagram_id": identity,
            "ownership_validation": "PASSED", **ownership})
        label[0].update(diagram_id=identity, event_id=event["event_id"], part_id=diagram["part_id"],
            **{k: ownership[k] for k in ("semantic_staff_id", "display_staff_id", "voice_id")})
        label[0].update(projected_staff_fields(graph, event["display_staff_id"]))
        rows.append({**diagram, "visual_id": visual_id, "region_id": label[0]["region_id"],
            "backend": "source-chord-grid-svg-v1", "geometry_policy": node.get("data-geometry-policy"),
            "source_shape_numbers": obj["source_shape_numbers"], "primitives": primitives,
            "actual_first_fret_label": label[0]["text"], "source_endpoint_validation": "PASSED"})
    return rows


def diagram_primitives(index, shapes):
    primitives = []
    for shape in shapes:
        element = shape.element
        if index.ancestor(element, "omr-text-outline") is not None:
            continue
        role = element.get("data-tab-diagram-role")
        if role not in {"string", "fret", "finger", "open", "muted", "barre"}:
            raise ValueError("TAB_DIAGRAM_UNKNOWN_ACTUAL_PRIMITIVE")
        primitive = {"role": role, "shape_number": shape.shape_number, "geometry": geometry_for_shape(index, shape)}
        for attr, key in (("data-string-number", "string_number"), ("data-fret", "fret"),
                ("data-first-string", "first_string"), ("data-last-string", "last_string")):
            if element.get(attr) is not None:
                primitive[key] = "muted" if element.get(attr) == "muted" else int(element.get(attr))
        primitives.append(primitive)
    return primitives
