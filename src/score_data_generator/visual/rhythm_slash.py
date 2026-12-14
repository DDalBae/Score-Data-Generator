"""Native pitch-unspecified slash carriers and their actual primitive owners."""
from copy import deepcopy

from score_data_generator.geometry.pitch_alignment import PITCH_TOLERANCE_STAFF_SPACES
from score_data_generator.geometry.register_domain import check_page_geometry
from score_data_generator.geometry.staff import extract_staff_surfaces, staff_coordinate
from score_data_generator.notation.score_display import staff_numbers

from .geometry import envelope_for_shapes, geometry_for_shape
from .semantic_join import codepoint, source_id
from .tempo_curve import primitive_sha256


SLASH_GLYPHS = {1: "E102", 2: "E103", 4: "E101", 8: "E101", 16: "E101"}


def _components(index, node):
    shapes = tuple(index.descendant_shapes(node))
    return shapes, {
        "head": [s for s in shapes if index.ancestor(s.element, "notehead") is not None],
        "stem": [s for s in shapes if index.ancestor(s.element, "stem") is not None
            and index.ancestor(s.element, "flag") is None],
        "flag": [s for s in shapes if index.ancestor(s.element, "flag") is not None],
        "dots": [s for s in shapes if index.ancestor(s.element, "dots") is not None],
    }


def validate_rendered_rhythm(index, node, event):
    """The MEI note is only a native carrier; source has no note or MIDI leaf."""
    if (event.get("kind") != "rhythm" or event.get("notes") != []
            or event.get("sound_kind") != "unspecified"
            or event.get("pitch_status") != "UNSPECIFIED_BY_NOTATION"
            or node.get("class") != "note" or source_id(node) != event["event_id"]):
        raise ValueError("RHYTHM_SLASH_NATIVE_SOURCE_KIND")
    if any(node.get("data-" + name) is not None for name in
            ("pname", "oct", "accid", "accid.ges", "oct.ges", "pnum", "midi", "midi.pitch")):
        raise ValueError("RHYTHM_SLASH_NATIVE_FAKE_PITCH")
    staff = index.ancestor(node, "staff")
    lines = sum(child.tag.rsplit("}", 1)[-1] in {"path", "line", "polyline"}
        for child in staff) if staff is not None else 0
    if (lines != 5 or node.get("data-loc") != str(event["display_staff_step"] + lines - 1)
            or node.get("data-head.shape") != "slash"):
        raise ValueError("RHYTHM_SLASH_NATIVE_DISPLAY_LOCATOR")
    shapes, components = _components(index, node)
    duration = event["notated_duration"]
    base, dots = duration["base"], duration["dots"]
    if (base not in SLASH_GLYPHS or len(components["head"]) != 1
            or codepoint(components["head"][0].element) != SLASH_GLYPHS[base]):
        raise ValueError("RHYTHM_SLASH_ACTUAL_HEAD_GLYPH")
    if len(components["stem"]) != int(base > 1):
        raise ValueError("RHYTHM_SLASH_ACTUAL_STEM_CARDINALITY")
    flags = components["flag"]
    expected_flags = int(base >= 8 and event.get("beam_group_id") is None)
    if len(flags) != expected_flags:
        raise ValueError("RHYTHM_SLASH_ACTUAL_FLAG_CARDINALITY")
    if flags and codepoint(flags[0].element) not in (
            {"E240", "E241"} if base == 8 else {"E242", "E243"}):
        raise ValueError("RHYTHM_SLASH_ACTUAL_FLAG_DURATION")
    if len(components["dots"]) != dots or any(codepoint(s.element) != "E1E7" for s in components["dots"]):
        raise ValueError("RHYTHM_SLASH_ACTUAL_DOTS")
    known = {s.shape_number for values in components.values() for s in values}
    # Any unexpected accidental, hidden pitched head or duplicated symbol is
    # rejected. The current bounded slash locator stays inside a five-line staff.
    if len(known) != sum(map(len, components.values())) or known != {s.shape_number for s in shapes}:
        raise ValueError("RHYTHM_SLASH_UNDECLARED_NATIVE_COMPONENT")
    for shape in shapes:
        geometry = geometry_for_shape(index, shape)
        if geometry["kind"] == "NOT_COMPUTED":
            raise ValueError("RHYTHM_SLASH_NATIVE_GEOMETRY_REQUIRED")
        check_page_geometry(geometry, index.raster_size, event["event_id"])
    return shapes, components


def _position(index, event, head, surfaces, numbers, measure_id):
    selected = [surface for surface in surfaces
        if int(surface.display_staff_id.removeprefix("staff_")) == numbers[event["display_staff_id"]]
        and measure_id in surface.source_measure_ids]
    if len(selected) != 1:
        raise ValueError("RHYTHM_SLASH_ACTUAL_STAFF_MEMBERSHIP")
    box = geometry_for_shape(index, head)["bbox_xyxy"]
    center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    coordinate = staff_coordinate(selected[0], center, stationary_endpoints_only=True)
    if coordinate.get("status") != "VALID":
        raise ValueError("RHYTHM_SLASH_ACTUAL_STAFF_COORDINATE")
    observed = float(coordinate["continuous_staff_step_above_center"])
    error = abs(observed - event["display_staff_step"]) / 2
    if error > PITCH_TOLERANCE_STAFF_SPACES:
        raise ValueError("RHYTHM_SLASH_ACTUAL_STAFF_POSITION")
    return {"coordinate_scope": "print_only_not_sounding_pitch", "basis": "actual_clean_head_and_staff",
        "expected_staff_step": event["display_staff_step"], "observed_staff_step": observed,
        "error_staff_spaces": error, "tolerance_staff_spaces": PITCH_TOLERANCE_STAFF_SPACES}


def _foreign_head_intrusions(index, carriers):
    """Existing bounded contour witness applied to a slash beside pitched ink."""
    from score_data_generator.geometry.readability_paths import actual_contours, penetration_witness
    from .ontology import GLYPHS
    heads = [(shape, source_id(index.ancestor(shape.element, "note"))) for shape in index.shapes
        if shape.visible and GLYPHS.get(codepoint(shape.element), "").startswith(("notehead_", "rhythm_slash_", "rest_"))]
    cache = {}
    def contours(shape):
        if shape.shape_number not in cache:
            cache[shape.shape_number] = actual_contours(index, shape)
        return cache[shape.shape_number]
    for shape, identity in heads:
        if identity not in carriers:
            continue
        for other, other_id in heads:
            if other_id == identity or shape.shape_number == other.shape_number:
                continue
            if not all(max(shape.bbox[i], other.bbox[i]) < min(shape.bbox[i + 2], other.bbox[i + 2]) for i in (0, 1)):
                continue
            if (penetration_witness(contours(shape), contours(other), 0.25) is not None
                    or penetration_witness(contours(other), contours(shape), 0.25) is not None):
                raise ValueError("RHYTHM_SLASH_FOREIGN_HEAD_OR_REST_INK_INTRUSION:" + identity)


def bind_rhythm_slash_ink(index, score, carriers, owner, truth, alignment):
    graph = score.as_mapping()
    if "rhythm_slash" not in graph:
        if carriers:
            raise ValueError("RHYTHM_SLASH_UNSELECTED_CARRIER")
        return
    events = {e["event_id"]: e for e in graph["events"]}
    parts = {staff["staff_id"]: staff["part_id"] for staff in graph["staves"]}
    numbers = staff_numbers(graph)
    surfaces = extract_staff_surfaces(index, truth["page_id"], sample_step_staff_spaces=8,
        valid_tube_staff_spaces=8, native_unit=9.0) if carriers else ()
    rows = []
    objects = {obj["source_shape_number"]: obj for obj in truth["objects"]}
    links = {row["visual_id"]: row for row in alignment["links"]}
    measures = {m["number"]: m["measure_id"] for m in graph["measures"]}
    for identity, node in carriers.items():
        event = events[identity]
        shapes, components = validate_rendered_rhythm(index, node, event)
        fields = {**owner(node), "source_svg_id": identity, "rhythm_event_id": identity,
            "owner_kind": "rhythm_slash", "source_event_id": event["source_event_id"],
            "part_id": parts[event["semantic_staff_id"]],
            **{key: event[key] for key in ("semantic_staff_id", "display_staff_id", "voice_id",
                "pitch_status", "harmony_id", "display_staff_step")}}
        inventory = []
        for shape in shapes:
            obj = objects[shape.shape_number]
            link = links[obj["visual_id"]]
            primitive = {"source_shape_number": shape.shape_number,
                "source_node_number": shape.node_number, "native_codepoint": codepoint(shape.element),
                "primitive_sha256": primitive_sha256(shape.element)}
            obj.update(fields | primitive)
            link.update(fields | primitive)
            inventory.append({"visual_id": obj["visual_id"], "source_shape_number": shape.shape_number,
                "class_key": obj["class_key"], **primitive})
        rows.append({**fields, "native_loc": int(node.get("data-loc")),
            "onset": event["onset"], "duration": event["duration"],
            "notated_duration": event["notated_duration"], "beam_group_id": event.get("beam_group_id"),
            "components": {key: [objects[s.shape_number]["visual_id"] for s in value]
                for key, value in components.items()},
            "primitives": inventory, "geometry": envelope_for_shapes(index, shapes),
            "display_position": _position(index, event, components["head"][0], surfaces, numbers,
                measures[event["measure_index"]])})
    _foreign_head_intrusions(index, carriers)
    truth["rhythm_slashes"] = rows
    alignment["rhythm_slashes"] = deepcopy(rows)


def validate_actual_rhythm_slash_ink(index, score, engraving, page_no, owner, visual, alignment):
    from score_data_generator.dataset.rhythm_slash_ink import validate_rhythm_slash_links
    from .semantic_join import validate_rendered_events
    mapped = engraving.as_mapping() if hasattr(engraving, "as_mapping") else engraving
    validate_rhythm_slash_links(score.as_mapping(), visual, alignment, engraving=mapped)
    if "rhythm_slash" not in score.as_mapping():
        return
    joined = validate_rendered_events(index, score, mapped, page_no)
    actual = {"page_id": visual["page_id"], "objects": deepcopy(visual["objects"])}
    links = {"links": deepcopy(alignment["links"])}
    bind_rhythm_slash_ink(index, score, joined["rhythm_carriers"], owner, actual, links)
    if actual["rhythm_slashes"] != visual.get("rhythm_slashes") or links["rhythm_slashes"] != alignment.get("rhythm_slashes"):
        raise ValueError("RHYTHM_SLASH_ACTUAL_INVENTORY_MISMATCH")
    shapes = {shape.shape_number: shape for node in joined["rhythm_carriers"].values()
        for shape in index.descendant_shapes(node)}
    for obj in visual["objects"]:
        if obj.get("owner_kind") == "rhythm_slash":
            shape = shapes.get(obj.get("source_shape_number"))
            if shape is None or obj["geometry"] != geometry_for_shape(index, shape):
                raise ValueError("RHYTHM_SLASH_ACTUAL_OBJECT_GEOMETRY")
