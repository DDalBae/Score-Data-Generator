"""Independent portable joins for pitch-unspecified rhythm and actual slash ink.

The source is authoritative for rhythm and owner. The final native publisher
binds real primitives; this reader checks their inventory and clean/child
transport without importing the composer, renderer, font or native runtime.
"""
from math import isfinite

from .contract import require
from .grouped_graph import _index, _paired_rows


_HEADS = {1: ("E102", "rhythm_slash_whole"), 2: ("E103", "rhythm_slash_half"),
    4: ("E101", "rhythm_slash_black"), 8: ("E101", "rhythm_slash_black"),
    16: ("E101", "rhythm_slash_black")}
_OWNER = ("source_svg_id", "rhythm_event_id", "owner_kind", "source_event_id", "part_id",
    "semantic_staff_id", "display_staff_id", "voice_id", "pitch_status", "harmony_id",
    "display_staff_step", "page_id", "page_no", "system_id", "engraving_system_id",
    "native_system_number", "measure_id", "measure_number")
_PRIMITIVE = ("source_shape_number", "source_node_number", "native_codepoint", "primitive_sha256")
_PITCH_FIELDS = frozenset({"pitch", "written_pitch", "sounding_pitch", "sounding_midi",
    "playback_midi_key", "pname", "oct", "pnum", "midi", "midi_pitch"})


def validate_rhythm_slash_mei(source, payload):
    """Independently bind pitchless native input to original time and owners."""
    if "rhythm_slash" not in source:
        return
    from fractions import Fraction
    from xml.etree import ElementTree as ET
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    root = ET.fromstring(payload)
    parents = {child: parent for parent in root.iter() for child in parent}
    identity = lambda node: node.get("{http://www.w3.org/XML/1998/namespace}id", node.get("xml:id"))
    tag = lambda node: node.tag.rsplit("}", 1)[-1]
    def ancestor(node, kind):
        while node is not None and tag(node) != kind:
            node = parents.get(node)
        return node
    expected = {e["event_id"]: e for e in source["events"] if e["kind"] == "rhythm"}
    candidates = [node for node in root.iter() if tag(node) == "note" and node.get("head.shape") == "slash"]
    require(len(candidates) == len(expected) and {identity(n) for n in candidates} == set(expected),
        "RHYTHM_SLASH_MEI_MEMBERSHIP")
    staffs, voices = staff_numbers(source), voice_bindings(source)
    measures = {m["number"]: m["measure_id"] for m in source["measures"]}
    for node in candidates:
        event = expected[identity(node)]
        require(not any(node.get(k) is not None for k in ("pname", "oct", "accid", "accid.ges", "oct.ges", "pnum", "midi", "midi.pitch"))
            and not list(node), "RHYTHM_SLASH_MEI_FAKE_PITCH_OR_CHILD")
        require(node.get("loc") == str(event["display_staff_step"] + 4)
            and node.get("dur") == str(event["notated_duration"]["base"])
            and node.get("dots", "0") == str(event["notated_duration"]["dots"]),
            "RHYTHM_SLASH_MEI_RHYTHM_OR_LOCATOR")
        staff, layer, measure = ancestor(node, "staff"), ancestor(node, "layer"), ancestor(node, "measure")
        require(staff is not None and layer is not None and measure is not None
            and staff.get("n") == str(staffs[event["semantic_staff_id"]])
            and layer.get("n") == str(voices[event["voice_id"]]["layer_number"])
            and node.get("staff", staff.get("n")) == str(staffs[event["display_staff_id"]])
            and identity(measure) == measures[event["measure_index"]], "RHYTHM_SLASH_MEI_OWNER")
        beam = ancestor(node, "beam")
        require((identity(beam) if beam is not None else None) == event.get("beam_group_id")
            and ancestor(node, "tuplet") is None and ancestor(node, "graceGrp") is None,
            "RHYTHM_SLASH_MEI_STRUCTURAL_OWNER")
        ordered = sorted((e for e in source["events"] if e["voice_id"] == event["voice_id"]
            and e["measure_index"] == event["measure_index"]),
            key=lambda e: Fraction(**e["onset"]))
        ids = [e["event_id"] for e in ordered]
        require([identity(n) for n in layer.iter() if identity(n) in set(ids)] == ids,
            "RHYTHM_SLASH_MEI_EVENT_ORDER")


def _claim(row):
    return (row.get("owner_kind") == "rhythm_slash" or "rhythm_event_id" in row
        or row.get("class_key", "").startswith("rhythm_slash_")
        or row.get("ontology_id", "").startswith("omr.visual.v1/rhythm_slash_"))


def _box(geometry, frame):
    require(type(geometry) is dict and geometry.get("frame") == frame
        and geometry.get("kind") in {"conservative_envelope", "point", "polyline", "polygon"},
        "RHYTHM_SLASH_GEOMETRY")
    box = geometry.get("bbox_xyxy")
    require(type(box) is list and len(box) == 4
        and all(type(x) in (int, float) and isfinite(x) for x in box)
        and box[0] <= box[2] and box[1] <= box[3], "RHYTHM_SLASH_GEOMETRY")
    return box


def _position(row, event):
    value = row.get("display_position")
    require(type(value) is dict and set(value) == {"coordinate_scope", "basis", "expected_staff_step",
        "observed_staff_step", "error_staff_spaces", "tolerance_staff_spaces"}
        and value["coordinate_scope"] == "print_only_not_sounding_pitch"
        and value["basis"] == "actual_clean_head_and_staff"
        and value["expected_staff_step"] == event["display_staff_step"]
        and all(type(value[k]) in (int, float) and isfinite(value[k])
            for k in ("observed_staff_step", "error_staff_spaces", "tolerance_staff_spaces"))
        and value["tolerance_staff_spaces"] == .15
        and value["error_staff_spaces"] == abs(value["observed_staff_step"] - event["display_staff_step"]) / 2
        and 0 <= value["error_staff_spaces"] <= .15, "RHYTHM_SLASH_DISPLAY_POSITION")


def validate_rhythm_slash_links(source, visual, alignment, *, engraving=None):
    events = {e["event_id"]: e for e in source["events"] if e["kind"] == "rhythm"}
    if "rhythm_slash" not in source:
        require(not events and "rhythm_slashes" not in visual and "rhythm_slashes" not in alignment
            and not any(_claim(row) for row in [*visual.get("objects", []), *alignment.get("links", [])]),
            "RHYTHM_SLASH_UNSELECTED_INK")
        return
    page_no = visual.get("page_no")
    require(type(page_no) is int and page_no > 0 and type(engraving) is dict
        and source["score_id"] == engraving.get("score_id") == visual.get("score_id") == alignment.get("score_id")
        and visual.get("page_id") == alignment.get("page_id") == f"{source['score_id']}_p{page_no:03d}"
        and visual.get("source") == "actual_final_svg", "RHYTHM_SLASH_PAGE_BINDING")
    systems = [s for s in engraving["systems"] if s["page_number"] == page_no]
    require(bool(systems), "RHYTHM_SLASH_PAGE_SYSTEMS")
    by_measure = {number: (ordinal, system) for ordinal, system in enumerate(systems, 1)
        for number in system["measure_numbers"]}
    measures = {m["number"]: m["measure_id"] for m in source["measures"]}
    staves = {s["staff_id"]: s for s in source["staves"]}
    expected = {identity: e for identity, e in events.items() if e["measure_index"] in by_measure}
    require(set(alignment.get("event_ids", [])) == {e["event_id"] for e in source["events"]
        if e["measure_index"] in by_measure}, "RHYTHM_SLASH_PAGE_EVENTS")
    rows = _paired_rows(visual, alignment, "rhythm_slashes", "rhythm_event_id", expected)
    require("rhythm_slashes" in visual and "rhythm_slashes" in alignment, "RHYTHM_SLASH_INVENTORY_REQUIRED")
    objects = _index(visual.get("objects"), "visual_id", "RHYTHM_SLASH_OBJECT_IDS")
    links = _index(alignment.get("links"), "visual_id", "RHYTHM_SLASH_LINK_IDS")
    frame = visual["coordinate_space"]
    claimed, shape_numbers = set(), set()
    for identity, event in expected.items():
        row = rows[identity]
        ordinal, system = by_measure[event["measure_index"]]
        require(event.get("notes") == [] and event.get("sound_kind") == "unspecified"
            and event.get("pitch_status") == "UNSPECIFIED_BY_NOTATION"
            and not _PITCH_FIELDS.intersection(event), "RHYTHM_SLASH_FAKE_SOURCE_PITCH")
        source_fields = {"source_svg_id": identity, "rhythm_event_id": identity, "owner_kind": "rhythm_slash",
            "source_event_id": event["source_event_id"], "part_id": staves[event["semantic_staff_id"]]["part_id"],
            **{key: event[key] for key in ("semantic_staff_id", "display_staff_id", "voice_id", "pitch_status",
                "harmony_id", "display_staff_step", "onset", "duration", "notated_duration")},
            "beam_group_id": event.get("beam_group_id"), "native_loc": event["display_staff_step"] + 4,
            "page_id": visual["page_id"], "page_no": page_no,
            "system_id": f"{visual['page_id']}.system_{ordinal:03d}", "native_system_number": ordinal,
            "engraving_system_id": system["system_id"], "measure_number": event["measure_index"],
            "measure_id": measures[event["measure_index"]]}
        require(set(source_fields) | {"components", "primitives", "geometry", "display_position"} <= set(row)
            and set(row) <= set(source_fields) | {"components", "primitives", "geometry", "display_position", "view_local_staff_number"}
            and all(row.get(k) == v for k, v in source_fields.items())
            and not _PITCH_FIELDS.intersection(row), "RHYTHM_SLASH_SOURCE_OWNER")
        _position(row, event)
        components = row.get("components")
        require(type(components) is dict and set(components) == {"head", "stem", "flag", "dots"}
            and all(type(v) is list and all(type(i) is str for i in v) for v in components.values()),
            "RHYTHM_SLASH_COMPONENTS")
        ids = [i for members in components.values() for i in members]
        require(len(ids) == len(set(ids)) and not claimed.intersection(ids), "RHYTHM_SLASH_DUPLICATE_COMPONENT")
        base, dots = event["notated_duration"]["base"], event["notated_duration"]["dots"]
        require(base in _HEADS and len(components["head"]) == 1 and len(components["stem"]) == int(base > 1)
            and len(components["flag"]) == int(base >= 8 and not event.get("beam_group_id"))
            and len(components["dots"]) == dots, "RHYTHM_SLASH_COMPONENT_CARDINALITY")
        inventory = row.get("primitives")
        require(type(inventory) is list and len(inventory) == len(ids)
            and all(type(p) is dict and set(p) == {"visual_id", "class_key", *_PRIMITIVE} for p in inventory)
            and {p["visual_id"] for p in inventory} == set(ids), "RHYTHM_SLASH_PRIMITIVE_INVENTORY")
        numbers = [p["source_shape_number"] for p in inventory]
        require(all(type(n) is int and n > 0 for n in numbers) and numbers == sorted(set(numbers))
            and not shape_numbers.intersection(numbers), "RHYTHM_SLASH_SHAPE_ALIAS")
        shape_numbers.update(numbers)
        boxes = []
        for primitive in inventory:
            visual_id = primitive["visual_id"]
            obj, link = objects.get(visual_id), links.get(visual_id)
            require(obj is not None and link is not None
                and obj.get("semantic_event_ids") == link.get("event_ids") == [identity]
                and obj.get("tone_ids") == link.get("note_ids") == []
                and all(obj.get(k) == row[k] == link.get(k) for k in _OWNER)
                and all(obj.get(k) == primitive[k] == link.get(k) for k in _PRIMITIVE)
                and obj.get("class_key") == primitive["class_key"]
                and obj.get("ontology_id") == "omr.visual.v1/" + primitive["class_key"]
                and link.get("ownership_validation") == "PASSED"
                and not _PITCH_FIELDS.intersection(obj) and not _PITCH_FIELDS.intersection(link),
                "RHYTHM_SLASH_PRIMITIVE_OWNER")
            digest = primitive["primitive_sha256"]
            require(type(digest) is str and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
                and type(primitive["source_node_number"]) is int and primitive["source_node_number"] > 0,
                "RHYTHM_SLASH_PRIMITIVE_IDENTITY")
            key, cp = obj["class_key"], primitive["native_codepoint"]
            if visual_id in components["head"]:
                require((cp, key) == _HEADS[base], "RHYTHM_SLASH_HEAD_GLYPH")
            elif visual_id in components["stem"]:
                require(cp is None and key == "stem", "RHYTHM_SLASH_STEM")
            elif visual_id in components["flag"]:
                expected = {"E240": "flag_8_up", "E241": "flag_8_down"} if base == 8 else {
                    "E242": "flag_16_up", "E243": "flag_16_down"}
                require(cp in expected and key == expected[cp], "RHYTHM_SLASH_FLAG")
            else:
                require(cp == "E1E7" and key == "augmentation_dot", "RHYTHM_SLASH_DOT")
            boxes.append(_box(obj.get("geometry"), frame))
            if frame == "CLEAN_PX":
                require(obj.get("visibility") == "VISIBLE", "RHYTHM_SLASH_HIDDEN_NATIVE_INK")
            claimed.add(visual_id)
        box = _box(row.get("geometry"), frame)
        if frame == "CLEAN_PX":
            require(box == [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)], "RHYTHM_SLASH_ACTUAL_ENVELOPE")
        if event.get("beam_group_id"):
            relations = [r for r in visual.get("relations", []) if r["relation_id"] == event["beam_group_id"]]
            source_beam = next((r for r in source["relations"] if r["relation_id"] == event["beam_group_id"]), None)
            require(len(relations) == 1 and source_beam is not None and relations[0]["kind"] == source_beam["kind"] == "beam"
                and relations[0]["event_ids"] == source_beam["event_ids"] and identity in source_beam["event_ids"]
                and relations[0].get("fragments"), "RHYTHM_SLASH_BEAM_OWNER")
    for obj in objects.values():
        if _claim(obj) or obj.get("source_shape_number") in shape_numbers:
            require(obj["visual_id"] in claimed, "RHYTHM_SLASH_UNOWNED_INK_OR_SHAPE_ALIAS")
        if events.keys() & set(obj.get("semantic_event_ids", [])):
            require(obj["visual_id"] in claimed, "RHYTHM_SLASH_FAKE_EXTRA_EVENT_GEOMETRY")
    for link in links.values():
        if _claim(link) or events.keys() & set(link.get("event_ids", [])):
            require(link["visual_id"] in claimed, "RHYTHM_SLASH_UNOWNED_LINK")


def validate_rhythm_slash_staff(source, visual, staff):
    """Recompute the print-only locator from packaged clean head/staff geometry."""
    rows = visual.get("rhythm_slashes", [])
    if not rows:
        return
    from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
    require(visual.get("coordinate_space") == "CLEAN_PX" and staff.get("page_id") == visual["page_id"],
        "RHYTHM_SLASH_STAFF_FRAME")
    objects = _index(visual["objects"], "visual_id", "RHYTHM_SLASH_OBJECT_IDS")
    for row in rows:
        surfaces = [s for s in staff.get("surfaces", []) if s.get("display_staff_id") == row["display_staff_id"]
            and s.get("system_id") == row["system_id"] and row["measure_id"] in s.get("source_measure_ids", [])]
        require(len(surfaces) == 1 and surfaces[0].get("line_count") == 5, "RHYTHM_SLASH_STAFF_OWNER")
        heads = row.get("components", {}).get("head")
        require(type(heads) is list and len(heads) == 1 and type(heads[0]) is str and heads[0] in objects,
            "RHYTHM_SLASH_STAFF_HEAD_MEMBERSHIP")
        head = objects[heads[0]]
        box = _box(head["geometry"], "CLEAN_PX")
        center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        surface = StaffSurface(**surfaces[0])
        coordinate = staff_coordinate(surface, center, stationary_endpoints_only=True)
        require(coordinate.get("status") == "VALID", "RHYTHM_SLASH_STAFF_COORDINATE")
        observed = float(coordinate["continuous_staff_step_above_center"])
        require(abs(observed - row["display_staff_step"]) / 2 <= .15
            and abs(observed - row["display_position"]["observed_staff_step"]) <= 1e-9,
            "RHYTHM_SLASH_STAFF_GEOMETRY")


def validate_rhythm_slash_capture_parent(source, visual, alignment, clean_payload, transform, *, engraving=None):
    clean = clean_payload.get("visual_truth", clean_payload)
    validate_rhythm_slash_links(source, clean, alignment, engraving=engraving)
    validate_rhythm_slash_links(source, visual, alignment, engraving=engraving)
    if "rhythm_slash" not in source:
        return
    require(visual.get("coordinate_space") == "DEGRADED_PX" and clean.get("coordinate_space") == "CLEAN_PX"
        and all(clean.get(k) == visual.get(k) for k in ("score_id", "page_id", "page_no", "view_id"))
        and alignment.get("rhythm_slashes") == clean.get("rhythm_slashes"), "RHYTHM_SLASH_CAPTURE_PARENT")
    from .primitive_transport import PrimitiveTransport
    from .repeat_ownership import validate_captured_carrier_metadata
    # The clean publisher binds these boxes to actual final-SVG shapes, whose
    # native line boxes may already include stroke extent. Containment and
    # exact child points, paint bounds and metadata remain independently checked.
    replay = PrimitiveTransport(transform["transform"], conservative_clean_bbox=True)
    before = {o["visual_id"]: o for o in clean["objects"] if _claim(o)}
    after = {o["visual_id"]: o for o in visual["objects"] if _claim(o)}
    require(before.keys() == after.keys(), "RHYTHM_SLASH_CAPTURE_MEMBERSHIP")
    for identity, obj in after.items():
        replay.validate(before[identity]["geometry"], obj["geometry"], prefix="RHYTHM_SLASH_CAPTURE_PRIMITIVE")
        validate_captured_carrier_metadata(before[identity], obj, "RHYTHM_SLASH_CAPTURE_METADATA")
    for first, last in zip(clean.get("rhythm_slashes", []), visual.get("rhythm_slashes", []), strict=True):
        replay.validate(first["geometry"], last["geometry"], prefix="RHYTHM_SLASH_CAPTURE_ENVELOPE")
