"""Portable joins between full sounding source and actual repeat carrier ink."""
from math import isfinite
from .contract import require, canonical_digest
from .grouped_graph import _index
from .measure_repeats import validate_repeat_source, represented_control_ids
from .repeat_ownership import claims_repeat_ink, validate_captured_carrier_metadata

_OWNER = ("repeat_id", "owner_kind", "source_svg_id", "page_id", "page_no", "system_id",
    "engraving_system_id", "native_system_number", "measure_id", "measure_number",
    "semantic_staff_id", "display_staff_id", "voice_id", "antecedent_measure_id", "antecedent_event_ids")


def _box(geometry, frame, *, kind='conservative_envelope'):
    require(type(geometry) is dict and geometry.get("frame") == frame
        and geometry.get("kind") == kind, "MEASURE_REPEAT_GEOMETRY")
    box = geometry.get("bbox_xyxy")
    require(type(box) is list and len(box) == 4 and all(type(v) in (int, float) and isfinite(v) for v in box)
        and box[0] < box[2] and box[1] < box[3], "MEASURE_REPEAT_GEOMETRY")
    if kind == 'polyline':
        points = geometry.get('points')
        require(type(points) is list and len(points)>=2
            and all(type(p) is list and len(p)==2 and all(type(v) in (int,float) and isfinite(v) for v in p) for p in points),
            'MEASURE_REPEAT_STROKE_POINTS')
        if frame == 'CLEAN_PX':
            require(len({p[0] for p in points})==1 and points[0][1]<points[-1][1], 'MEASURE_REPEAT_STROKE_DIRECTION')
    return box


def _validate_v1_links(source, visual, alignment, engraving=None):
    checked = validate_repeat_source(source)
    if checked is None:
        require("measure_repeats" not in visual and "measure_repeats" not in alignment,
            "MEASURE_REPEAT_UNREQUESTED_INK")
        if "beat_repeats" in source:
            from .beat_repeat_ink import validate_beat_repeat_links
            validate_beat_repeat_links(source, visual, alignment, engraving=engraving)
        else:
            require(not any(claims_repeat_ink(row) for row in
                [*visual.get("objects", []), *alignment.get("links", [])]),
                "MEASURE_REPEAT_UNREQUESTED_INK")
        return
    require(visual.get("page_no") == 1 and visual.get("page_id") == alignment.get("page_id")
        and visual.get("score_id") == alignment.get("score_id") == source["score_id"]
        and visual.get("view_id") == alignment.get("view_id") == "full_score"
        and visual.get("source") == "actual_final_svg", "MEASURE_REPEAT_INK_PAGE")
    frame = visual.get("coordinate_space")
    require(frame in {"CLEAN_PX", "DEGRADED_PX"}, "MEASURE_REPEAT_INK_FRAME")
    expected = source["measure_repeats"]["repeats"]
    source_repeat_ids = {row["repeat_id"] for row in expected}
    rows = visual.get("measure_repeats")
    aligned = alignment.get("measure_repeats")
    _index(rows, "repeat_id", "MEASURE_REPEAT_INK_IDS")
    _index(aligned, "repeat_id", "MEASURE_REPEAT_ALIGNMENT_IDS")
    require([r["repeat_id"] for r in rows] == [r["repeat_id"] for r in aligned]
        == [r["repeat_id"] for r in expected], "MEASURE_REPEAT_INK_MEMBERSHIP")
    objects = _index(visual.get("objects"), "visual_id", "MEASURE_REPEAT_OBJECT_IDS")
    links = _index(alignment.get("links"), "visual_id", "MEASURE_REPEAT_LINK_IDS")
    represented = {i for r in expected for i in r["target_event_ids"]}
    latent_notes = {n["note_id"] for e in source["events"] if e["event_id"] in represented for n in e["notes"]}
    require(set(alignment.get("event_ids", [])) == {e["event_id"] for e in source["events"]},
        "MEASURE_REPEAT_PAGE_SOURCE_EVENTS")
    claimed = set()
    claimed_shapes = set()
    for declaration, row, clean in zip(expected, rows, aligned):
        for value in (row, clean):
            require(set(value) == {*declaration, "represented_event_ids", "individual_event_geometry", "fragments"}
                and all(value.get(k) == v for k, v in declaration.items())
                and value.get("represented_event_ids") == declaration["target_event_ids"]
                and value.get("individual_event_geometry") == "NOT_INDIVIDUALLY_PRINTED",
                "MEASURE_REPEAT_INK_SOURCE_RELATION")
            require(type(value.get("fragments")) is list and len(value["fragments"]) == 1,
                "MEASURE_REPEAT_CARRIER_COUNT")
        fragment, before = row["fragments"][0], clean["fragments"][0]
        require({k: v for k, v in fragment.items() if k != "geometry"}
            == {k: v for k, v in before.items() if k != "geometry"}, "MEASURE_REPEAT_FRAGMENT_IDENTITY")
        require(fragment.get("repeat_id") == fragment.get("source_svg_id") == declaration["repeat_id"]
            and fragment.get("owner_kind") == "printed_measure_repeat"
            and fragment.get("measure_id") == declaration["target_measure_id"]
            and fragment.get("measure_number") == declaration["target_measure_number"]
            and fragment.get("semantic_staff_id") == fragment.get("display_staff_id") == declaration["staff_id"]
            and fragment.get("voice_id") == declaration["voice_id"]
            and fragment.get("antecedent_measure_id") == declaration["antecedent_measure_id"]
            and fragment.get("antecedent_event_ids") == declaration["antecedent_event_ids"]
            and fragment.get("page_id") == visual["page_id"] and fragment.get("page_no") == 1
            and type(fragment.get("native_system_number")) is int and fragment["native_system_number"] > 0
            and all(type(fragment.get(k)) is str and fragment[k] for k in ("system_id", "engraving_system_id"))
            and fragment.get("fragment_id") == fragment["system_id"] + "." + declaration["repeat_id"]
            and fragment.get("actual_symbol_validation") == "PASSED", "MEASURE_REPEAT_FRAGMENT_OWNER")
        numbers = fragment.get("shape_numbers")
        require(type(numbers) is list and numbers and all(type(n) is int and n > 0 for n in numbers)
            and numbers == sorted(set(numbers)) and len(numbers) == 2
            and fragment.get("observed_glyphs") == ["E500", "E882"],
            "MEASURE_REPEAT_ACTUAL_GLYPH_SHAPES")
        require(not claimed_shapes.intersection(numbers), "MEASURE_REPEAT_SHARED_SHAPE")
        claimed_shapes.update(numbers)
        owned = [o for o in objects.values() if o.get("repeat_id") == declaration["repeat_id"]]
        require([o.get("source_shape_number") for o in owned] == numbers, "MEASURE_REPEAT_OBJECT_SHAPES")
        boxes = []
        for ordinal, obj in enumerate(owned):
            link = links.get(obj["visual_id"])
            kind = "measure_repeat" if ordinal == 0 else "measure_repeat_number"
            require(link is not None and obj.get("class_key") == kind
                and obj.get("ontology_id") == "omr.visual.v1/" + kind
                and link.get("class_key", kind) == kind
                and link.get("ontology_id", obj["ontology_id"]) == obj["ontology_id"]
                and all(obj.get(k) == fragment[k] == link.get(k) for k in _OWNER)
                and obj.get("semantic_event_ids") == link.get("event_ids") == declaration["target_event_ids"]
                and obj.get("tone_ids") == link.get("note_ids") == []
                and obj.get("relation_ids") == link.get("relation_ids") == []
                and link.get("ownership_validation") == "PASSED", "MEASURE_REPEAT_OBJECT_OWNER")
            boxes.append(_box(obj.get("geometry"), frame))
            claimed.add(obj["visual_id"])
        box = _box(fragment.get("geometry"), frame)
        _box(before.get("geometry"), "CLEAN_PX")
        if frame == "CLEAN_PX":
            union = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
            require(box == union and row == clean and all(o.get("visibility") == "VISIBLE" for o in owned),
                "MEASURE_REPEAT_ACTUAL_ENVELOPE")
    for obj in objects.values():
        if claims_repeat_ink(obj, source_repeat_ids):
            require(obj["visual_id"] in claimed, "MEASURE_REPEAT_UNOWNED_SYMBOL")
        if obj.get("source_shape_number") in claimed_shapes:
            require(obj["visual_id"] in claimed, "MEASURE_REPEAT_CARRIER_SHAPE_ALIAS")
        require(not latent_notes.intersection(obj.get("tone_ids", [])), "MEASURE_REPEAT_FAKE_NOTEHEAD")
        if represented.intersection(obj.get("semantic_event_ids", [])):
            require(obj["visual_id"] in claimed, "MEASURE_REPEAT_FAKE_INDIVIDUAL_GEOMETRY")
    for link in links.values():
        if claims_repeat_ink(link, source_repeat_ids):
            require(link["visual_id"] in claimed, "MEASURE_REPEAT_UNOWNED_LINK")


def _validate_native_measure_owners(source, engraving, objects, links, represented):
    """Ordinary second-bar ink retains logical ownership and its actual container."""
    from score_data_generator.notation.repeat_display import printed_measure_ids
    printed = printed_measure_ids(source, engraving)
    measures = {m['number']:m for m in source['measures']}
    by_measure = {m['measure_id']:m for m in source['measures']}
    events = {e['event_id']:e for e in source['events']}
    fields = {'native_measure_id','native_measure_number'}
    for obj in objects.values():
        link = links.get(obj['visual_id'],{})
        ids = obj.get('semantic_event_ids',[])
        moved = [events[identity] for identity in ids if identity in events and identity not in represented
            and printed[measures[events[identity]['measure_index']]['measure_id']]
                != measures[events[identity]['measure_index']]['measure_id']]
        if not moved:
            require(not fields.intersection(obj) and not fields.intersection(link),
                'MEASURE_REPEAT_UNREQUESTED_NATIVE_MEASURE_OWNER')
            continue
        require(len(moved) == len(ids) == 1 and fields <= obj.keys() and fields <= link.keys(),
            'MEASURE_REPEAT_NATIVE_MEASURE_OWNER')
        event = moved[0]; logical = measures[event['measure_index']]
        native = by_measure[printed[logical['measure_id']]]
        expected = {'measure_id':logical['measure_id'],'measure_number':logical['number'],
            'native_measure_id':native['measure_id'],'native_measure_number':native['number'],
            **{key:event[key] for key in ('semantic_staff_id','display_staff_id','voice_id')}}
        require(all(obj.get(key) == link.get(key) == value for key,value in expected.items())
            and all(type(value.get(key)) is int for value in (obj,link)
                for key in ('measure_number','native_measure_number'))
            and link.get('event_ids') == ids and obj.get('tone_ids',[]) == link.get('note_ids',[])
            and set(obj.get('tone_ids',[])) <= {n['note_id'] for n in event['notes']},
            'MEASURE_REPEAT_NATIVE_MEASURE_OWNER')
    require(all(not fields.intersection(link) or identity in objects for identity,link in links.items()),
        'MEASURE_REPEAT_NATIVE_MEASURE_OWNER')


def _validate_v2_links(source, visual, alignment, engraving):
    from score_data_generator.notation.repeat_display import (
        displayed_repeats, print_expanded, validate_layout, expected_native_glyphs,
        expected_native_shapes, expected_native_classes)
    validate_repeat_source(source)
    require(type(engraving) is dict and engraving.get("score_id") == source["score_id"]
        and engraving.get("semantic_sha256") == canonical_digest(source), "MEASURE_REPEAT_ENGRAVING_BINDING")
    validate_layout(source, engraving)
    view_id = (source.get("view_projection") or {}).get("view_id", "full_score")
    require(not view_id.endswith("_repeat_expanded") or print_expanded(engraving),
        "MEASURE_REPEAT_EXPANDED_VIEW_DISPLAY")
    page_no = visual.get("page_no")
    require(type(page_no) is int and page_no > 0 and visual.get("page_id") == alignment.get("page_id")
        and visual.get("score_id") == alignment.get("score_id") == source["score_id"]
        and visual.get("view_id", "full_score") == alignment.get("view_id", "full_score") == view_id
        and visual.get("source") == "actual_final_svg", "MEASURE_REPEAT_INK_PAGE")
    systems = [system for system in engraving.get("systems", []) if system.get("page_number") == page_no]
    require(systems, "MEASURE_REPEAT_PAGE_SYSTEMS")
    measure_systems = {number: system for system in systems for number in system["measure_numbers"]}
    expected_events = {event["event_id"] for event in source["events"] if event["measure_index"] in measure_systems}
    require(type(alignment.get("event_ids")) is list and len(alignment["event_ids"]) == len(expected_events)
        and set(alignment["event_ids"]) == expected_events, "MEASURE_REPEAT_PAGE_SOURCE_EVENTS")
    expected = [row for row in displayed_repeats(source, engraving)
        if row["target_measure_number"] in measure_systems]
    for declaration in expected:
        require(set(declaration["target_measure_numbers"]) <= set(measure_systems)
            and len({measure_systems[number]["system_id"] for number in declaration["target_measure_numbers"]}) == 1,
            "MEASURE_REPEAT_TWO_BAR_SYSTEM_PAGE_ATOMICITY")
    rows, aligned = visual.get("measure_repeats", []), alignment.get("measure_repeats", [])
    _index(rows, "repeat_id", "MEASURE_REPEAT_INK_IDS")
    _index(aligned, "repeat_id", "MEASURE_REPEAT_ALIGNMENT_IDS")
    require([row["repeat_id"] for row in rows] == [row["repeat_id"] for row in aligned]
        == [row["repeat_id"] for row in expected], "MEASURE_REPEAT_INK_MEMBERSHIP")
    objects = _index(visual.get("objects"), "visual_id", "MEASURE_REPEAT_OBJECT_IDS")
    links = _index(alignment.get("links"), "visual_id", "MEASURE_REPEAT_LINK_IDS")
    frame = visual.get("coordinate_space")
    require(frame in {"CLEAN_PX", "DEGRADED_PX"}, "MEASURE_REPEAT_INK_FRAME")
    represented = {identity for row in expected for identity in row["target_event_ids"]}
    _validate_native_measure_owners(source, engraving, objects, links, represented)
    latent_notes = {note["note_id"] for event in source["events"] if event["event_id"] in represented for note in event["notes"]}
    source_repeat_ids = {row["repeat_id"] for row in source["measure_repeats"]["repeats"]}
    claimed, claimed_shapes = set(), set()
    for declaration, row, clean in zip(expected, rows, aligned, strict=True):
        control_ids = represented_control_ids(source, declaration)
        control_field = {"represented_control_ids"} if control_ids else set()
        for value in (row, clean):
            require(set(value) == {*declaration, "represented_event_ids", "individual_event_geometry", "fragments"} | control_field
                and all(value.get(key) == item for key, item in declaration.items())
                and value.get("represented_event_ids") == declaration["target_event_ids"]
                and value.get("represented_control_ids", []) == control_ids
                and value.get("individual_event_geometry") == "NOT_INDIVIDUALLY_PRINTED"
                and type(value.get("fragments")) is list and len(value["fragments"]) == 1,
                "MEASURE_REPEAT_INK_SOURCE_RELATION")
        fragment, before = row["fragments"][0], clean["fragments"][0]
        require({key: item for key, item in fragment.items() if key != "geometry"}
            == {key: item for key, item in before.items() if key != "geometry"}, "MEASURE_REPEAT_FRAGMENT_IDENTITY")
        system = measure_systems[declaration["target_measure_number"]]
        require(fragment.get("repeat_id") == fragment.get("source_svg_id") == declaration["repeat_id"]
            and fragment.get("owner_kind") == "printed_measure_repeat"
            and fragment.get("measure_id") == declaration["target_measure_id"]
            and fragment.get("measure_number") == declaration["target_measure_number"]
            and fragment.get("semantic_staff_id") == fragment.get("display_staff_id") == declaration["staff_id"]
            and fragment.get("voice_id") == declaration["voice_id"]
            and fragment.get("antecedent_measure_id") == declaration["antecedent_measure_id"]
            and fragment.get("antecedent_event_ids") == declaration["antecedent_event_ids"]
            and fragment.get("represented_control_ids", []) == control_ids
            and fragment.get("page_id") == visual["page_id"] and fragment.get("page_no") == page_no
            and fragment.get("engraving_system_id") == system["system_id"]
            and type(fragment.get("native_system_number")) is int
            and fragment["native_system_number"] == systems.index(system) + 1
            and type(fragment.get("system_id")) is str and fragment["system_id"]
            and fragment.get("fragment_id") == fragment["system_id"] + "." + declaration["repeat_id"]
            and fragment.get("actual_symbol_validation") == "PASSED", "MEASURE_REPEAT_FRAGMENT_OWNER")
        glyphs = list(expected_native_glyphs(declaration))
        shapes = list(expected_native_shapes(declaration))
        classes = list(expected_native_classes(declaration))
        numbers = fragment.get("shape_numbers")
        require(type(numbers) is list and len(numbers) == len(shapes) == len(classes) and numbers
            and all(type(number) is int and number > 0 for number in numbers)
            and numbers == sorted(set(numbers)) and fragment.get("observed_glyphs") == shapes
            and [glyph for glyph in fragment["observed_glyphs"] if glyph is not None] == glyphs,
            "MEASURE_REPEAT_ACTUAL_GLYPH_SHAPES")
        require(not claimed_shapes.intersection(numbers), "MEASURE_REPEAT_SHARED_SHAPE")
        claimed_shapes.update(numbers)
        owned = [obj for obj in objects.values() if obj.get("repeat_id") == declaration["repeat_id"]]
        require([obj.get("source_shape_number") for obj in owned] == numbers, "MEASURE_REPEAT_OBJECT_SHAPES")
        boxes = []
        for ordinal, obj in enumerate(owned):
            link = links.get(obj["visual_id"])
            kind = classes[ordinal]
            require(link is not None and obj.get("class_key") == kind
                and obj.get("ontology_id") == "omr.visual.v1/" + kind
                and link.get("class_key", kind) == kind
                and link.get("ontology_id", obj["ontology_id"]) == obj["ontology_id"]
                and all(obj.get(key) == fragment[key] == link.get(key) for key in _OWNER)
                and obj.get("semantic_event_ids") == link.get("event_ids") == declaration["target_event_ids"]
                and obj.get("tone_ids") == link.get("note_ids") == []
                and obj.get("relation_ids") == link.get("relation_ids") == control_ids
                and obj.get("represented_control_ids", []) == link.get("represented_control_ids", []) == control_ids
                and link.get("ownership_validation") == "PASSED", "MEASURE_REPEAT_OBJECT_OWNER")
            boxes.append(_box(obj.get("geometry"), frame, kind='polyline' if kind=='barline' else 'conservative_envelope'))
            claimed.add(obj["visual_id"])
        box = _box(fragment.get("geometry"), frame)
        _box(before.get("geometry"), "CLEAN_PX")
        if frame == "CLEAN_PX":
            union = [min(value[0] for value in boxes), min(value[1] for value in boxes),
                max(value[2] for value in boxes), max(value[3] for value in boxes)]
            require(box == union and row == clean and all(obj.get("visibility") == "VISIBLE" for obj in owned),
                "MEASURE_REPEAT_ACTUAL_ENVELOPE")
        ordinary=[v for v in source['voices'] if v['voice_id'] not in declaration.get('voice_ids',[declaration['voice_id']])] if declaration.get('unit_measures')==2 else []
        boundary_ids=fragment.get('ordinary_boundary_visual_ids',[])
        require(len(boundary_ids)==len(ordinary) and len(set(boundary_ids))==len(boundary_ids),
            'MEASURE_REPEAT_BOUNDARY_MEMBERSHIP')
        for voice,identity in zip(ordinary,boundary_ids,strict=True):
            boundary=objects.get(identity);link=links.get(identity)
            expected_id=declaration['repeat_id']+'_boundary_'+voice['voice_id']
            require(boundary is not None and link is not None and boundary.get('class_key')=='barline'
                and all(item.get('source_svg_id')==expected_id
                    and item.get('repeat_boundary_for')==declaration['repeat_id']
                    and item.get('voice_id')==voice['voice_id']
                    and item.get('measure_id')==declaration['target_measure_id']
                    and item.get('display_staff_id')==voice['semantic_staff_id']
                    for item in (boundary,link))
                and not boundary.get('semantic_event_ids') and not boundary.get('tone_ids'),
                'MEASURE_REPEAT_BOUNDARY_OWNER')
            _box(boundary.get('geometry'),frame,kind='polyline')
            if frame=='CLEAN_PX':
                require(abs(boundary['geometry']['points'][0][0]-owned[1]['geometry']['points'][0][0])<=1e-7,
                    'MEASURE_REPEAT_BOUNDARY_ALIGNMENT')
    for obj in objects.values():
        if claims_repeat_ink(obj, source_repeat_ids) or obj.get("source_shape_number") in claimed_shapes:
            require(obj["visual_id"] in claimed, "MEASURE_REPEAT_UNOWNED_SYMBOL")
        require(not latent_notes.intersection(obj.get("tone_ids", [])), "MEASURE_REPEAT_FAKE_NOTEHEAD")
        if represented.intersection(obj.get("semantic_event_ids", [])):
            require(obj["visual_id"] in claimed, "MEASURE_REPEAT_FAKE_INDIVIDUAL_GEOMETRY")
    for link in links.values():
        if claims_repeat_ink(link, source_repeat_ids):
            require(link["visual_id"] in claimed, "MEASURE_REPEAT_UNOWNED_LINK")
    relevant = {identity for declaration in source["measure_repeats"]["repeats"]
        for identity in [*declaration["antecedent_event_ids"], *declaration["target_event_ids"]]}
    actual_relations = {row["relation_id"] for row in visual.get("relations", [])}
    for relation in [*source.get("relations", []), *source.get("notation_controls", [])]:
        members = set(relation.get("event_ids", []))
        if not members.intersection(relevant & expected_events):
            continue
        identity = relation.get("relation_id", relation.get("control_id"))
        if members <= represented:
            require(identity not in actual_relations, "MEASURE_REPEAT_DUPLICATE_REPRESENTED_RELATION_INK")
        else:
            require(identity in actual_relations, "MEASURE_REPEAT_MISSING_INDIVIDUAL_RELATION_INK")
    if print_expanded(engraving):
        targets = {identity for row in source["measure_repeats"]["repeats"] for identity in row["target_event_ids"]}
        targets &= expected_events
        event_ink = {identity for obj in objects.values() for identity in obj.get("semantic_event_ids", [])}
        note_ink = {identity for obj in objects.values() for identity in obj.get("tone_ids", [])}
        require(targets <= event_ink and all(note["note_id"] in note_ink for event in source["events"]
            if event["event_id"] in targets for note in event["notes"]), "MEASURE_REPEAT_EXPANDED_EVENT_INK")


def validate_repeat_links(source, visual, alignment, *, engraving=None):
    if source.get("measure_repeats", {}).get("policy", {}).get("policy_id") in {"previous-measure-repeat-v2","previous-measure-repeat-v3"}:
        return _validate_v2_links(source, visual, alignment, engraving)
    return _validate_v1_links(source, visual, alignment, engraving)


def validate_repeat_capture_parent(source, visual, alignment, clean_payload, transform, *, engraving=None):
    clean = clean_payload.get("visual_truth", clean_payload)
    require(visual.get("coordinate_space") == "DEGRADED_PX" and clean.get("coordinate_space") == "CLEAN_PX"
        and all(clean.get(k) == visual.get(k) for k in ("score_id", "page_id", "page_no", "view_id")),
        "MEASURE_REPEAT_CAPTURE_PARENT")
    require(alignment.get("measure_repeats") == clean.get("measure_repeats"), "MEASURE_REPEAT_CAPTURE_CLEAN_RELATION")
    validate_repeat_links(source, clean, alignment, engraving=engraving)
    validate_repeat_links(source, visual, alignment, engraving=engraving)
    if "measure_repeats" not in source:
        return
    from .primitive_transport import PrimitiveTransport
    # Native two-bar strokes carry conservative SVG paint envelopes. Their
    # points/stroke and forward geometry still replay independently; the clean
    # envelope must contain those bounds, as for other native linear carriers.
    replay = PrimitiveTransport(transform["transform"], conservative_clean_bbox=
        source["measure_repeats"]["policy"]["policy_id"] in {"previous-measure-repeat-v2","previous-measure-repeat-v3"})
    identities = {row["repeat_id"] for row in source["measure_repeats"]["repeats"]}
    before = {o["visual_id"]: o for o in clean["objects"]
        if o.get("repeat_id") in identities or o.get('repeat_boundary_for') in identities}
    after = {o["visual_id"]: o for o in visual["objects"]
        if o.get("repeat_id") in identities or o.get('repeat_boundary_for') in identities}
    require(set(before) == set(after), "MEASURE_REPEAT_CAPTURE_OBJECT_MEMBERSHIP")
    for identity, obj in after.items():
        require(all(obj.get(k) == before[identity].get(k) for k in (*_OWNER, "class_key", "source_shape_number",
            "semantic_event_ids", "tone_ids", "relation_ids", "repeat_boundary_for")), "MEASURE_REPEAT_CAPTURE_SOURCE_BINDING")
        replay.validate(before[identity]["geometry"], obj["geometry"], prefix="MEASURE_REPEAT_CAPTURE")
        validate_captured_carrier_metadata(before[identity], obj, "MEASURE_REPEAT_CAPTURE_VISIBILITY")
    for a, b in zip(clean["measure_repeats"], visual["measure_repeats"], strict=True):
        replay.validate(a["fragments"][0]["geometry"], b["fragments"][0]["geometry"], prefix="MEASURE_REPEAT_CAPTURE_FRAGMENT")
