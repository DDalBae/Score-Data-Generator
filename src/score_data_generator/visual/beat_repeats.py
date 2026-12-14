"""Actual native beatRpt carriers for source-complete previous-beat relations."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.geometry.register_domain import check_page_geometry
from score_data_generator.notation.score_display import staff_numbers, voice_bindings

from .geometry import envelope_for_shapes, geometry_for_shape
from .semantic_join import codepoint, source_id


_DIAGNOSTIC = frozenset({"bounding-box", "content-bounding-box"})
_EVENT_CLASSES = frozenset({"note", "chord", "rest", "mRest", "space"})


def _diagnostic_ancestor(index, node) -> bool:
    while node is not None:
        if _DIAGNOSTIC.intersection(node.get("class", "").split()):
            return True
        node = index.parents.get(node)
    return False


def _printed_id(event) -> str:
    # Both policies select a monophonic note/rest voice. A beam remains a
    # structural wrapper; its child note ID is the printed event carrier.
    return event.notes[0].note_id if event.kind == "note" else event.event_id


def _check_layer_order(index, score, rows, carriers) -> None:
    """Check native layer sequence against exact source beat positions.

    Horizontal envelopes alone cannot prove onset. The typed score supplies
    time; this check independently requires the native layer to retain the
    corresponding ordinary note/rest and marker order.
    """
    by_measure = {}
    for row in rows:
        by_measure.setdefault((row.target_measure_number, row.voice_id), []).append(row)
    for (measure_number, voice_id), repeats in by_measure.items():
        layer = index.ancestor(carriers[repeats[0].repeat_id], "layer")
        if any(index.ancestor(carriers[row.repeat_id], "layer") is not layer for row in repeats):
            raise ValueError("BEAT_REPEAT_NATIVE_LAYER_OWNER")
        hidden_events = {identity for row in repeats for identity in row.target_event_ids}
        entries = [(event.onset, _printed_id(event)) for event in score.events
            if event.measure_index == measure_number and event.voice_id == voice_id
            and event.event_id not in hidden_events]
        entries.extend((row.target_onset, row.repeat_id) for row in repeats)
        expected = [identity for _, identity in sorted(entries)]
        if len(expected) != len(set(expected)):
            raise ValueError("BEAT_REPEAT_SOURCE_LAYER_DUPLICATE")
        recognized = set(expected)
        metric_chain = score.musical.beat_repeats.policy.policy_id == "previous-beat-repeat-v2"
        candidates = layer.iter() if metric_chain else layer
        actual = [source_id(child) for child in candidates
            if source_id(child) in recognized and not _diagnostic_ancestor(index, child)]
        if actual != expected:
            raise ValueError("BEAT_REPEAT_NATIVE_LAYER_ORDER")


def validate_beat_repeat_carriers(index, score, page_measures, *, engraving=None):
    from score_data_generator.notation.beat_repeats import displayed_repeats, selected_v2

    policy = getattr(getattr(score, "musical", None), "beat_repeats", None)
    graph = score.as_mapping()
    displayed = {row["repeat_id"] for row in displayed_repeats(graph, engraving)}
    expected = {row.repeat_id: row for row in policy.repeats
        if row.target_measure_number in page_measures and row.repeat_id in displayed} if policy is not None else {}
    metric_chain = selected_v2(graph.get("beat_repeats", {}).get("policy"))
    # The native diagnostic boxes can repeat the beatRpt class. They are not
    # carriers; a hidden non-diagnostic carrier is still a hard failure.
    nodes = [node for node in index.elements
        if "beatRpt" in node.get("class", "").split()
        and not _diagnostic_ancestor(index, node)]
    if len(nodes) != len(expected) or {source_id(node) for node in nodes} != set(expected):
        raise ValueError("BEAT_REPEAT_NATIVE_MEMBERSHIP")
    staffs = staff_numbers(graph)
    voices = {identity: row["layer_number"] for identity, row in voice_bindings(graph).items()}
    actual = {}
    for node in nodes:
        identity = source_id(node)
        row = expected[identity]
        staff, layer = index.ancestor(node, "staff"), index.ancestor(node, "layer")
        shapes = index.descendant_shapes(node)
        if (index.hidden[node] or index.in_defs[node] or staff is None or layer is None
                or index.parents.get(node) is not layer
                or int(staff.get("data-n", "0")) != staffs[row.display_staff_id]
                or int(layer.get("data-n", "0")) != voices[row.voice_id]
                or source_id(index.ancestor(node, "measure")) != row.target_measure_id
                or row.antecedent_measure_id != row.target_measure_id
                or any(node.get(key) is not None for key in ("data-num", "data-dur", "data-dots"))
                or not shapes):
            raise ValueError("BEAT_REPEAT_NATIVE_OWNER_OR_INK")
        if metric_chain:
            from score_data_generator.core.notation import active_state
            state = active_state(score, row.semantic_staff_id,
                row.target_measure_number, row.target_onset)
            units = row.effective_duration * state.meter_unit
            if (units.denominator != 1 or units <= 0
                    or node.get("data-beatdef") != str(units.numerator)
                    or node.get("data-slash") != "1"
                    or not any(codepoint(shape.element) in {"E503", "E504", "E505"} for shape in shapes)):
                raise ValueError("BEAT_REPEAT_NATIVE_METRIC_UNIT_OR_GLYPH")
        for shape in shapes:
            if _diagnostic_ancestor(index, shape.element):
                raise ValueError("BEAT_REPEAT_DIAGNOSTIC_AS_INK")
            ancestor = shape.element
            while ancestor is not node:
                if _EVENT_CLASSES.intersection(ancestor.get("class", "").split()):
                    raise ValueError("BEAT_REPEAT_EVENT_GLYPH_OVERLAY")
                ancestor = index.parents.get(ancestor)
            geometry = geometry_for_shape(index, shape)
            if geometry["kind"] == "NOT_COMPUTED":
                raise ValueError("BEAT_REPEAT_NATIVE_INK_WITHOUT_GEOMETRY")
            check_page_geometry(geometry, index.raster_size, identity)
        targets = [event for event in score.events if event.event_id in row.target_event_ids]
        latent_ids = {*row.target_event_ids, *(note.note_id for event in targets for note in event.notes)}
        if any(source_id(element) in latent_ids for element in index.elements):
            raise ValueError("BEAT_REPEAT_HIDDEN_OR_DUPLICATE_EVENT_INK")
        actual[identity] = node
    if expected:
        _check_layer_order(index, score, tuple(expected.values()), actual)
    return actual


def bind_beat_repeat_ink(index, score, carriers, owner, truth, alignment):
    graph = score.as_mapping()
    if "beat_repeats" not in graph:
        return
    rows = []
    for relation in graph["beat_repeats"]["repeats"]:
        identity = relation["repeat_id"]
        if identity not in carriers:
            continue
        node = carriers[identity]
        layer = index.ancestor(node, "layer")
        shapes = list(index.descendant_shapes(node))
        fields = {**owner(node), "source_svg_id": identity,
            "semantic_staff_id": relation["semantic_staff_id"],
            "display_staff_id": relation["display_staff_id"], "voice_id": relation["voice_id"],
            "owner_kind": "printed_beat_repeat", "repeat_id": identity,
            "antecedent_measure_id": relation["antecedent_measure_id"],
            "antecedent_event_ids": relation["antecedent_event_ids"]}
        numbers = [shape.shape_number for shape in shapes]
        glyphs = [codepoint(shape.element) for shape in shapes]
        nodes = [shape.node_number for shape in shapes]
        if graph['beat_repeats']['policy']['policy_id'] == 'previous-beat-repeat-v2':
            # Reuse the prefix-independent primitive contract. Historical v1
            # keeps its original serialization digest.
            from .tempo_curve import primitive_sha256
            digests = [primitive_sha256(shape.element) for shape in shapes]
        else:
            digests = [sha256(ET.tostring(shape.element, encoding="utf-8")).hexdigest()
                for shape in shapes]
        rows.append({**relation, "represented_event_ids": relation["target_event_ids"],
            "individual_event_geometry": "NOT_INDIVIDUALLY_PRINTED",
            "fragments": [{**fields, "fragment_id": fields["system_id"] + "." + identity,
                "native_layer_child_index": list(layer).index(node),
                "shape_numbers": numbers, "observed_glyphs": glyphs,
                "source_node_numbers": nodes, "primitive_sha256s": digests,
                "geometry": envelope_for_shapes(index, shapes),
                "actual_symbol_validation": "PASSED"}]})
        by_number = {shape.shape_number: (glyph, ordinal, digest)
            for shape, glyph, ordinal, digest in zip(shapes, glyphs, nodes, digests)}
        for obj, link in zip(truth["objects"], alignment["links"]):
            details = by_number.get(obj["source_shape_number"])
            if details is None:
                continue
            glyph, ordinal, digest = details
            primitive = {"native_codepoint": glyph, "source_node_number": ordinal,
                "primitive_sha256": digest}
            obj.update({**fields, **primitive,
                "semantic_event_ids": list(relation["target_event_ids"]), "tone_ids": []})
            link.update({**fields, **primitive,
                "event_ids": list(relation["target_event_ids"]), "note_ids": []})
    truth["beat_repeats"] = rows
    alignment["beat_repeats"] = deepcopy(rows)


def validate_actual_beat_repeat_ink(index, score, page_measures, owner, visual, alignment, *, engraving=None):
    from score_data_generator.dataset.beat_repeat_ink import validate_beat_repeat_links

    mapped=engraving.as_mapping() if engraving is not None and not isinstance(engraving,dict) else engraving
    validate_beat_repeat_links(score.as_mapping(), visual, alignment, engraving=mapped)
    carriers = validate_beat_repeat_carriers(index, score, page_measures, engraving=mapped)
    if not carriers:
        return
    actual, links = {"objects": []}, {"links": []}
    bind_beat_repeat_ink(index, score, carriers, owner, actual, links)
    if actual["beat_repeats"] != visual["beat_repeats"]:
        raise ValueError("BEAT_REPEAT_ACTUAL_FRAGMENT_GEOMETRY")
    shapes = {shape.shape_number: shape for node in carriers.values()
        for shape in index.descendant_shapes(node)}
    for obj in visual["objects"]:
        if obj.get("owner_kind") == "printed_beat_repeat":
            shape = shapes.get(obj["source_shape_number"])
            if shape is None or obj["geometry"] != geometry_for_shape(index, shape):
                raise ValueError("BEAT_REPEAT_ACTUAL_OBJECT_GEOMETRY")
