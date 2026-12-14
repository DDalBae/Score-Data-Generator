"""Native MEI multiRest carriers for explicitly validated part print tokens."""
import xml.etree.ElementTree as ET


def apply_view_tokens(root, score):
    projection = getattr(score, "view_projection", None)
    if projection is None:
        return
    from score_data_generator.core.score_views import validate_view_projection
    validate_view_projection(score)
    parents = {child: parent for parent in root.iter() for child in parent}
    measures = {n.get("xml:id"): n for n in root.iter() if n.tag == "measure"}
    for token in projection.printed_tokens:
        if token.kind != "multi_rest":
            continue
        first = measures[token.source_measure_ids[0]]
        for staff in [n for n in first if n.tag == "staff"]:
            layers = [n for n in staff if n.tag == "layer"]
            if not layers:
                raise ValueError("VIEW_MULTIREST_STAFF_WITHOUT_LAYER")
            for layer in layers[1:]:
                staff.remove(layer)
            layer = layers[0]
            for child in list(layer):
                layer.remove(child)
            ET.SubElement(layer, "multiRest", {"xml:id": token.token_id + "_s" + staff.get("n"),
                "num": str(token.measure_count), "block": "true"})
        for identity in token.source_measure_ids[1:]:
            node = measures[identity]
            parents[node].remove(node)


def collapsed_event_carriers(score):
    projection = getattr(score, "view_projection", None)
    if projection is None:
        return {}
    numbers = {s.staff_id: s.number for s in score.staves}
    events = {e.event_id: e for e in score.events}
    return {identity: (token, token.token_id + "_s" + str(numbers[events[identity].semantic_staff_id]))
        for token in projection.printed_tokens if token.kind == "multi_rest" for identity in token.source_event_ids}
