"""Portable REP2 joins between source-complete beats and actual carrier ink.

The native gate observes SVG. A package contains its bound shape inventory,
not the SVG itself, so this reader checks every stored reference, object, link,
and clean-parent transport without treating a saved PASS flag as authority.
"""

from math import isfinite

from .contract import canonical_digest, require
from .grouped_graph import _index
from .beat_repeats import validate_repeat_source
from .repeat_ownership import claims_repeat_ink, validate_captured_carrier_metadata


_OWNER = ("repeat_id", "owner_kind", "source_svg_id", "page_id", "page_no", "system_id",
    "engraving_system_id", "native_system_number", "measure_id", "measure_number",
    "semantic_staff_id", "display_staff_id", "voice_id", "antecedent_measure_id", "antecedent_event_ids")
_SHAPE = ("source_shape_number", "native_codepoint", "source_node_number", "primitive_sha256")


def _box(geometry, frame, *, envelope=False):
    require(type(geometry) is dict and geometry.get("frame") == frame
        and (geometry.get("kind") == "conservative_envelope" if envelope
            else geometry.get("kind") in {"conservative_envelope", "point", "polyline", "polygon"}),
        "BEAT_REPEAT_GEOMETRY")
    box = geometry.get("bbox_xyxy")
    require(type(box) is list and len(box) == 4
        and all(type(value) in (int, float) and isfinite(value) for value in box)
        and box[0] < box[2] and box[1] < box[3], "BEAT_REPEAT_GEOMETRY")
    return box


def _shape_inventory(fragment):
    numbers = fragment.get("shape_numbers")
    glyphs = fragment.get("observed_glyphs")
    nodes = fragment.get("source_node_numbers")
    digests = fragment.get("primitive_sha256s")
    require(type(numbers) is list and bool(numbers)
        and all(type(number) is int and number > 0 for number in numbers)
        and numbers == sorted(set(numbers))
        and type(glyphs) is list and len(glyphs) == len(numbers)
        and all(value is None or type(value) is str and bool(value) for value in glyphs)
        and type(nodes) is list and len(nodes) == len(numbers)
        and all(type(number) is int and number > 0 for number in nodes)
        and len(set(nodes)) == len(nodes)
        and type(digests) is list and len(digests) == len(numbers)
        and all(type(value) is str and len(value) == 64
            and all(char in "0123456789abcdef" for char in value) for value in digests),
        "BEAT_REPEAT_ACTUAL_SHAPE_INVENTORY")
    return list(zip(numbers, glyphs, nodes, digests, strict=True))


def validate_beat_repeat_links(source, visual, alignment, *, engraving=None):
    checked = validate_repeat_source(source)
    if checked is None:
        require("beat_repeats" not in visual and "beat_repeats" not in alignment,
            "BEAT_REPEAT_UNREQUESTED_INK")
        if "measure_repeats" in source:
            from .measure_repeat_ink import validate_repeat_links
            validate_repeat_links(source, visual, alignment, engraving=engraving)
        else:
            require(not any(claims_repeat_ink(row) for row in
                [*visual.get("objects", []), *alignment.get("links", [])]),
                "BEAT_REPEAT_UNREQUESTED_INK")
        return
    metric_chain = checked["policy_id"] == "previous-beat-repeat-v2"
    page_no = visual.get("page_no")
    view_id = (source.get("view_projection") or {}).get("view_id", "full_score") if metric_chain else "full_score"
    require((type(page_no) is int and page_no > 0 if metric_chain else page_no == 1)
        and visual.get("page_id") == alignment.get("page_id")
        and visual.get("score_id") == alignment.get("score_id") == source["score_id"]
        and visual.get("view_id") == alignment.get("view_id") == view_id
        and visual.get("source") == "actual_final_svg", "BEAT_REPEAT_INK_PAGE")
    frame = visual.get("coordinate_space")
    require(frame in {"CLEAN_PX", "DEGRADED_PX"}, "BEAT_REPEAT_INK_FRAME")
    expected = source["beat_repeats"]["repeats"]
    source_repeat_ids = {row["repeat_id"] for row in expected}
    expected_events = {event["event_id"] for event in source["events"]}
    systems, measure_systems = [], {}
    if metric_chain:
        from score_data_generator.notation.beat_repeats import displayed_repeats
        from score_data_generator.notation.repeat_display import validate_layout
        require(type(engraving) is dict and engraving.get("score_id") == source["score_id"]
            and engraving.get("semantic_sha256") == canonical_digest(source), "BEAT_REPEAT_ENGRAVING_BINDING")
        validate_layout(source, engraving)
        require(visual["page_id"] == f"{source['score_id']}_p{page_no:03d}", "BEAT_REPEAT_INK_PAGE")
        systems = [system for system in engraving.get("systems", []) if system.get("page_number") == page_no]
        require(systems, "BEAT_REPEAT_PAGE_SYSTEMS")
        measure_systems = {number: system for system in systems for number in system["measure_numbers"]}
        require(len(measure_systems) == sum(len(system["measure_numbers"]) for system in systems),
            "BEAT_REPEAT_PAGE_SYSTEM_MEMBERSHIP")
        expected_events = {event["event_id"] for event in source["events"] if event["measure_index"] in measure_systems}
        expected = [row for row in displayed_repeats(source, engraving)
            if row["target_measure_number"] in measure_systems]
    rows = visual.get("beat_repeats", [] if metric_chain else None)
    aligned = alignment.get("beat_repeats", [] if metric_chain else None)
    _index(rows, "repeat_id", "BEAT_REPEAT_INK_IDS")
    _index(aligned, "repeat_id", "BEAT_REPEAT_ALIGNMENT_IDS")
    require([row["repeat_id"] for row in rows] == [row["repeat_id"] for row in aligned]
        == [row["repeat_id"] for row in expected], "BEAT_REPEAT_INK_MEMBERSHIP")
    objects = _index(visual.get("objects"), "visual_id", "BEAT_REPEAT_OBJECT_IDS")
    links = _index(alignment.get("links"), "visual_id", "BEAT_REPEAT_LINK_IDS")
    represented = {identity for row in expected for identity in row["target_event_ids"]}
    latent_notes = {note["note_id"] for event in source["events"]
        if event["event_id"] in represented for note in event["notes"]}
    require(set(alignment.get("event_ids", [])) == expected_events
        and (not metric_chain or type(alignment.get("event_ids")) is list
            and len(alignment["event_ids"]) == len(expected_events)),
        "BEAT_REPEAT_PAGE_SOURCE_EVENTS")
    claimed = set()
    claimed_shapes = set()
    for declaration, row, clean in zip(expected, rows, aligned, strict=True):
        for value in (row, clean):
            require(set(value) == {*declaration, "represented_event_ids", "individual_event_geometry", "fragments"}
                and all(value.get(key) == expected_value for key, expected_value in declaration.items())
                and value.get("represented_event_ids") == declaration["target_event_ids"]
                and value.get("individual_event_geometry") == "NOT_INDIVIDUALLY_PRINTED"
                and type(value.get("fragments")) is list and len(value["fragments"]) == 1,
                "BEAT_REPEAT_INK_SOURCE_RELATION")
        fragment, before = row["fragments"][0], clean["fragments"][0]
        require({key: value for key, value in fragment.items() if key != "geometry"}
            == {key: value for key, value in before.items() if key != "geometry"},
            "BEAT_REPEAT_FRAGMENT_IDENTITY")
        require(fragment.get("repeat_id") == fragment.get("source_svg_id") == declaration["repeat_id"]
            and fragment.get("owner_kind") == "printed_beat_repeat"
            and fragment.get("measure_id") == declaration["target_measure_id"]
            and fragment.get("measure_number") == declaration["target_measure_number"]
            and fragment.get("semantic_staff_id") == declaration["semantic_staff_id"]
            and fragment.get("display_staff_id") == declaration["display_staff_id"]
            and fragment.get("voice_id") == declaration["voice_id"]
            and fragment.get("antecedent_measure_id") == declaration["antecedent_measure_id"]
            and fragment.get("antecedent_event_ids") == declaration["antecedent_event_ids"]
            and fragment.get("page_id") == visual["page_id"] and fragment.get("page_no") == page_no
            and type(fragment.get("native_system_number")) is int and fragment["native_system_number"] > 0
            and all(type(fragment.get(key)) is str and bool(fragment[key])
                for key in ("system_id", "engraving_system_id"))
            and type(fragment.get("native_layer_child_index")) is int
            and fragment["native_layer_child_index"] >= 0
            and fragment.get("fragment_id") == fragment["system_id"] + "." + declaration["repeat_id"]
            and fragment.get("actual_symbol_validation") == "PASSED", "BEAT_REPEAT_FRAGMENT_OWNER")
        if metric_chain:
            system = measure_systems[declaration["target_measure_number"]]
            require(fragment["engraving_system_id"] == system["system_id"]
                and fragment["native_system_number"] == systems.index(system) + 1
                and fragment["system_id"] == f"{visual['page_id']}.system_{systems.index(system) + 1:03d}",
                "BEAT_REPEAT_FRAGMENT_SYSTEM")
        inventory = _shape_inventory(fragment)
        if metric_chain:
            require(any(item[1] in {"E503", "E504", "E505"} for item in inventory),
                "BEAT_REPEAT_ACTUAL_METRIC_GLYPH")
        numbers = [item[0] for item in inventory]
        require(not claimed_shapes.intersection(numbers), "BEAT_REPEAT_SHARED_SHAPE")
        claimed_shapes.update(numbers)
        owned = [obj for obj in visual["objects"] if obj.get("repeat_id") == declaration["repeat_id"]]
        require([obj.get("source_shape_number") for obj in owned] == numbers,
            "BEAT_REPEAT_OBJECT_SHAPES")
        boxes = []
        for obj, (number, glyph, node_number, digest) in zip(owned, inventory, strict=True):
            link = links.get(obj["visual_id"])
            require(link is not None and obj.get("class_key") == "beat_repeat"
                and obj.get("ontology_id") == "omr.visual.v1/beat_repeat"
                and link.get("class_key", obj["class_key"]) == obj["class_key"]
                and link.get("ontology_id", obj["ontology_id"]) == obj["ontology_id"]
                and all(obj.get(key) == fragment[key] == link.get(key) for key in _OWNER)
                and obj.get("source_shape_number") == number
                and obj.get("native_codepoint") == link.get("native_codepoint") == glyph
                and obj.get("source_node_number") == link.get("source_node_number") == node_number
                and obj.get("primitive_sha256") == link.get("primitive_sha256") == digest
                and obj.get("semantic_event_ids") == link.get("event_ids") == declaration["target_event_ids"]
                and obj.get("tone_ids") == link.get("note_ids") == []
                and obj.get("relation_ids") == link.get("relation_ids") == []
                and link.get("ownership_validation") == "PASSED", "BEAT_REPEAT_OBJECT_OWNER")
            boxes.append(_box(obj.get("geometry"), frame))
            claimed.add(obj["visual_id"])
        box = _box(fragment.get("geometry"), frame, envelope=True)
        _box(before.get("geometry"), "CLEAN_PX", envelope=True)
        if frame == "CLEAN_PX":
            union = [min(value[0] for value in boxes), min(value[1] for value in boxes),
                max(value[2] for value in boxes), max(value[3] for value in boxes)]
            require(box == union and row == clean
                and all(obj.get("visibility") == "VISIBLE" for obj in owned),
                "BEAT_REPEAT_ACTUAL_ENVELOPE")
    for obj in objects.values():
        if claims_repeat_ink(obj, source_repeat_ids):
            require(obj["visual_id"] in claimed, "BEAT_REPEAT_UNOWNED_SYMBOL")
        if obj.get("source_shape_number") in claimed_shapes:
            require(obj["visual_id"] in claimed, "BEAT_REPEAT_CARRIER_SHAPE_ALIAS")
        require(not latent_notes.intersection(obj.get("tone_ids", [])), "BEAT_REPEAT_FAKE_NOTEHEAD")
        if represented.intersection(obj.get("semantic_event_ids", [])):
            require(obj["visual_id"] in claimed, "BEAT_REPEAT_FAKE_INDIVIDUAL_GEOMETRY")
    for link in links.values():
        if claims_repeat_ink(link, source_repeat_ids):
            require(link["visual_id"] in claimed, "BEAT_REPEAT_UNOWNED_LINK")


def validate_beat_repeat_capture_parent(source, visual, alignment, clean_payload, transform, *, engraving=None):
    clean = clean_payload.get("visual_truth", clean_payload)
    require(visual.get("coordinate_space") == "DEGRADED_PX" and clean.get("coordinate_space") == "CLEAN_PX"
        and all(clean.get(key) == visual.get(key) for key in ("score_id", "page_id", "page_no", "view_id")),
        "BEAT_REPEAT_CAPTURE_PARENT")
    require(alignment.get("beat_repeats") == clean.get("beat_repeats"),
        "BEAT_REPEAT_CAPTURE_CLEAN_RELATION")
    validate_beat_repeat_links(source, clean, alignment, engraving=engraving)
    validate_beat_repeat_links(source, visual, alignment, engraving=engraving)
    if "beat_repeats" not in source:
        return
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform["transform"])
    identities = {row["repeat_id"] for row in source["beat_repeats"]["repeats"]}
    before = {obj["visual_id"]: obj for obj in clean["objects"] if obj.get("repeat_id") in identities}
    after = {obj["visual_id"]: obj for obj in visual["objects"] if obj.get("repeat_id") in identities}
    require(set(before) == set(after), "BEAT_REPEAT_CAPTURE_OBJECT_MEMBERSHIP")
    for identity, obj in after.items():
        require(all(obj.get(key) == before[identity].get(key) for key in
            (*_OWNER, *_SHAPE, "class_key", "semantic_event_ids", "tone_ids", "relation_ids")),
            "BEAT_REPEAT_CAPTURE_SOURCE_BINDING")
        replay.validate(before[identity]["geometry"], obj["geometry"],
            prefix="BEAT_REPEAT_CAPTURE_OBJECT")
        validate_captured_carrier_metadata(before[identity], obj, "BEAT_REPEAT_CAPTURE_VISIBILITY")
    for before_row, after_row in zip(clean.get("beat_repeats", []), visual.get("beat_repeats", []), strict=True):
        replay.validate(before_row["fragments"][0]["geometry"],
            after_row["fragments"][0]["geometry"], prefix="BEAT_REPEAT_CAPTURE_FRAGMENT")
