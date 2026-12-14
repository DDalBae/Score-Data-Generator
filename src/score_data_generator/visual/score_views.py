"""Source-bound native multiRest ink, counts and many-to-one silence alignment."""
from dataclasses import asdict
from score_data_generator.core.wire import json_value
from score_data_generator.mei.score_views import collapsed_event_carriers
from .geometry import envelope_for_shapes
from .semantic_join import source_id, codepoint


def validate_multirest_carriers(index, score, page_measures):
    collapsed = collapsed_event_carriers(score)
    expected = {carrier: token for event_id, (token, carrier) in collapsed.items()
        if next(e.measure_index for e in score.events if e.event_id == event_id) in page_measures}
    actual = {source_id(n): n for n in index.elements if n.get("class") == "multiRest" and not index.hidden[n]}
    if set(actual) != set(expected):
        raise ValueError("VIEW_MULTIREST_ACTUAL_MEMBERSHIP")
    for carrier, token in expected.items():
        node = actual[carrier]
        nodes = [n for n in index.source_instances(carrier) if n.get("class") == "multiRest" and not index.hidden[n]]
        staff = index.ancestor(node, "staff")
        shapes = [s for s in index.descendant_shapes(node) if s.visible]
        if (len(nodes) != 1 or node.get("data-num") != str(token.measure_count) or node.get("data-block") != "true"
                or node.get("data-dur") is not None or node.get("data-dots") is not None
                or source_id(index.ancestor(node, "measure")) != token.source_measure_ids[0]
                or staff is None or not carrier.endswith("_s" + staff.get("data-n", ""))
                or not shapes):
            raise ValueError("VIEW_MULTIREST_ACTUAL_SOURCE_OR_COUNT")
        digits = [str(int(cp[-1], 16)) for s in shapes if (cp := codepoint(s.element))
            and cp[:3] in {"E08", "E88"} and cp[-1] in "0123456789"]
        text = [n.get("data-text") for n in node.iter() if "omr-text-outline" in n.get("class", "").split()]
        if digits != list(str(token.measure_count)) and text != [str(token.measure_count)]:
            raise ValueError("VIEW_MULTIREST_ACTUAL_NUMERAL_INK")
        if not any(codepoint(s.element) is None and index.ancestor(s.element, "omr-text-outline") is None for s in shapes):
            raise ValueError("VIEW_MULTIREST_ACTUAL_REST_INK")
    return actual


def multirest_fragments(index, score, owner):
    projection = score.view_projection
    if projection is None:
        return []
    events = {event.event_id: event for event in score.events}
    rows = []
    for token in projection.printed_tokens:
        if token.kind != "multi_rest":
            continue
        fragments = []
        for staff in score.staves:
            carrier = token.token_id + "_s" + str(staff.number)
            for node in index.source_instances(carrier):
                if node.get("class") != "multiRest" or index.hidden[node]:
                    continue
                shapes = [s for s in index.descendant_shapes(node) if s.visible]
                fragments.append({"fragment_id": owner(node)["system_id"] + "." + carrier,
                    **owner(node), "source_svg_id": carrier, "semantic_staff_id": staff.staff_id,
                    "display_staff_id": staff.staff_id, "source_event_ids": [identity for identity in token.source_event_ids
                        if events[identity].semantic_staff_id == staff.staff_id],
                    "geometry": envelope_for_shapes(index, shapes), "shape_numbers": [s.shape_number for s in shapes],
                    "actual_count": token.measure_count, "actual_symbol_validation": "PASSED"})
        if fragments:
            if len(fragments) != len(score.staves):
                raise ValueError("VIEW_MULTIREST_REQUIRED_STAFF_CARRIER_MISSING")
            rows.append({**json_value(asdict(token)), "measure_count": token.measure_count,
                "view_id": projection.view_id, "source_alignment": "PASSED", "fragments": fragments})
    return rows


def bind_multirest_objects(index, score, truth, alignment):
    """Bind each actual staff carrier to all collapsed silence events it prints."""
    events = {e.event_id: e for e in score.events}
    fragments = {n: (row, fragment) for row in truth["printed_tokens"]
        for fragment in row["fragments"] for n in fragment["shape_numbers"]}
    for obj, link in zip(truth["objects"], alignment["links"]):
        match = fragments.get(obj["source_shape_number"])
        if match is None:
            continue
        token, fragment = match
        ids = fragment["source_event_ids"]
        common = {"owner_kind": "printed_multi_rest", "printed_token_id": token["token_id"],
            "source_measure_ids": token["source_measure_ids"], "semantic_staff_id": fragment["semantic_staff_id"],
            "display_staff_id": fragment["display_staff_id"], "voice_ids": sorted({events[e].voice_id for e in ids})}
        obj.update(**common, semantic_event_ids=ids)
        link.update(**common, event_ids=ids)
