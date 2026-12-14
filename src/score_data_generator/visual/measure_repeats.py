"""Actual native mRpt carrier ink and explicit represented-event ownership."""
from copy import deepcopy
from .semantic_join import source_id, codepoint
from .geometry import envelope_for_shapes


def validate_repeat_carriers(index, score, page_measures, *, engraving=None):
    from score_data_generator.notation.repeat_display import print_expanded, expected_native_shapes, validate_layout
    policy = score.measure_repeats
    if engraving is not None:validate_layout(score.as_mapping(), engraving)
    if print_expanded(engraving):policy = None
    expected = {r.repeat_id: r for r in policy.repeats if r.target_measure_number in page_measures} if policy else {}
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    mapping = score.as_mapping();staffs = staff_numbers(mapping);bindings = voice_bindings(mapping)
    # Native SVG also gives diagnostic boxes the mRpt class. They are not
    # carriers; do not discard hidden *actual* carriers, which must reject.
    nodes = [n for n in index.elements if {"mRpt", 'mRpt2'}.intersection(n.get("class", "").split())
        and not {"bounding-box", "content-bounding-box"}.intersection(n.get("class", "").split())]
    if len(nodes) != len(expected) or {source_id(n) for n in nodes} != set(expected):
        raise ValueError("MEASURE_REPEAT_NATIVE_MEMBERSHIP")
    actual = {}
    for node in nodes:
        identity = source_id(node)
        row = expected[identity]
        from score_data_generator.core.wire import json_value
        two = getattr(row, 'unit_measures', 1) == 2
        if ('mRpt2' in node.get('class', '').split()) != two:
            raise ValueError('MEASURE_REPEAT_NATIVE_UNIT')
        staff, layer = index.ancestor(node, "staff"), index.ancestor(node, "layer")
        shapes = index.descendant_shapes(node)
        if (index.hidden[node] or staff is None or layer is None
                or staff.get("data-n") != str(staffs[row.staff_id]) or layer.get("data-n") != str(bindings[row.voice_id]['layer_number'])
                or source_id(index.ancestor(node, "measure")) != row.target_measure_id
                or any(node.get(k) is not None for k in ("data-num", "data-dur", "data-dots"))
                or [codepoint(s.element) for s in shapes] != expected_native_shapes(json_value(row))):
            raise ValueError("MEASURE_REPEAT_NATIVE_OWNER_OR_SYMBOL")
        if two:
            stroke = shapes[1]
            points = list(dict.fromkeys(stroke.points))
            if (stroke.element.tag.rsplit('}',1)[-1] != 'path' or len(points) != 2
                    or points[0][0] != points[1][0] or points[0][1] >= points[1][1]):
                raise ValueError('MEASURE_REPEAT_NATIVE_TWO_BAR_STROKE')
        target_events = [e for e in score.events if e.event_id in row.target_event_ids]
        ids = {*row.target_event_ids, *(n.note_id for e in target_events for n in e.notes)}
        if any(source_id(element) in ids for element in index.elements):
            raise ValueError("MEASURE_REPEAT_HIDDEN_OR_DUPLICATE_EVENT_INK")
        actual[identity] = node
    return actual


def bind_repeat_ink(index, score, carriers, owner, truth, alignment, *, engraving=None):
    graph = score.as_mapping()
    if "measure_repeats" not in graph:
        return
    from score_data_generator.rendering.repeat_layout import boundaries
    mixed={r['repeat_id']:r for r in boundaries(index,score,engraving)}
    rows = []
    for relation in graph["measure_repeats"]["repeats"]:
        identity = relation["repeat_id"]
        if identity not in carriers:
            continue
        node = carriers[identity]
        shapes = list(index.descendant_shapes(node))
        fields = {**owner(node), "source_svg_id": identity, "semantic_staff_id": relation["staff_id"],
            "display_staff_id": relation["staff_id"], "voice_id": relation["voice_id"],
            "owner_kind": "printed_measure_repeat", "repeat_id": identity,
            "antecedent_measure_id": relation["antecedent_measure_id"],
            "antecedent_event_ids": relation["antecedent_event_ids"]}
        controls = [c['control_id'] for c in graph.get('notation_controls', ())
            if c['event_ids'] and set(c['event_ids']) <= set(relation['target_event_ids'])]
        extra = {'represented_control_ids': controls} if controls else {}
        fields.update(extra)
        boundary_rows=mixed.get(identity,{}).get('ordinary',[])
        boundary_ids=[fields['page_id']+f".visual_{b['shape_number']:05d}" for b in boundary_rows]
        numbers = [s.shape_number for s in shapes]
        rows.append({**relation, **extra, "represented_event_ids": relation["target_event_ids"],
            "individual_event_geometry": "NOT_INDIVIDUALLY_PRINTED",
            "fragments": [{**fields, "fragment_id": fields["system_id"] + "." + identity,
                "shape_numbers": numbers, "observed_glyphs": [codepoint(s.element) for s in shapes],
                **({'ordinary_boundary_visual_ids':boundary_ids} if boundary_ids else {}),
                "geometry": envelope_for_shapes(index, shapes), "actual_symbol_validation": "PASSED"}]})
        for obj, link in zip(truth["objects"], alignment["links"]):
            boundary=next((b for b in boundary_rows if b['shape_number']==obj['source_shape_number']),None)
            if boundary is not None:
                for item in (obj,link):item.update(repeat_boundary_for=identity,
                    source_svg_id=boundary['source_svg_id'],voice_id=boundary['voice_id'],
                    semantic_staff_id=boundary['staff_id'],display_staff_id=boundary['staff_id'])
            if obj["source_shape_number"] in numbers:
                obj.update(fields, semantic_event_ids=list(relation["target_event_ids"]), tone_ids=[])
                link.update(fields, event_ids=list(relation["target_event_ids"]), note_ids=[])
                if controls:
                    obj['relation_ids'] = list(controls)
                    link['relation_ids'] = list(controls)
    truth["measure_repeats"] = rows
    alignment["measure_repeats"] = deepcopy(rows)


def validate_actual_repeat_ink(index, score, page_measures, owner, visual, alignment, *, engraving=None):
    from score_data_generator.dataset.measure_repeat_ink import validate_repeat_links
    from .geometry import geometry_for_shape
    mapped = engraving.as_mapping() if engraving is not None and not isinstance(engraving, dict) else engraving
    validate_repeat_links(score.as_mapping(), visual, alignment, engraving=mapped)
    carriers = validate_repeat_carriers(index, score, page_measures, engraving=engraving)
    if not carriers:
        return
    actual, links = {"objects": []}, {"links": []}
    bind_repeat_ink(index, score, carriers, owner, actual, links, engraving=engraving)
    if actual["measure_repeats"] != visual["measure_repeats"]:
        raise ValueError("MEASURE_REPEAT_ACTUAL_FRAGMENT_GEOMETRY")
    shapes = {s.shape_number: s for node in carriers.values() for s in index.descendant_shapes(node)}
    from score_data_generator.rendering.repeat_layout import boundaries
    boundary_shapes={b['shape_number'] for r in boundaries(index,score,engraving) for b in r['ordinary']}
    shapes.update({s.shape_number:s for s in index.shapes if s.shape_number in boundary_shapes})
    for obj in visual["objects"]:
        if obj.get("owner_kind") == "printed_measure_repeat" or obj.get('repeat_boundary_for') in carriers:
            shape = shapes.get(obj["source_shape_number"])
            if shape is None or obj["geometry"] != geometry_for_shape(index, shape):
                raise ValueError("MEASURE_REPEAT_ACTUAL_OBJECT_GEOMETRY")
