"""Bind actual tuplet-digit fill witnesses to declared source relations.

This only supplies obstacles to the existing bounded slur ribbon operation.
It does not exempt any collision, move a tuplet, or change its presentation.
"""
from score_data_generator.visual.semantic_join import codepoint, source_id


def tuplet_slur_failures(index, graph):
    policy = (graph.get("grammar_plan") or {}).get("policy", {}).get("tuplet_presentation")
    if policy is None:
        return []  # Historical implicit presentation has no new routing rule.
    from score_data_generator.visual.text_readability import audit_text_readability
    from score_data_generator.visual.tuplets import tuplet_presentation
    relations = {r["relation_id"]: r for r in graph["relations"]}
    events = {e["event_id"]: e for e in graph["events"]}
    result = []
    for failure in audit_text_readability(index)["hard_failures"]:
        pair = [index.shapes[n - 1] for n in failure["shape_numbers"]]
        slurs = [s for s in pair if index.ancestor(s.element, "slur") is not None
            and s.element.tag.rsplit("}", 1)[-1] == "path"]
        digits = [s for s in pair if (codepoint(s.element) or "").startswith("E88")
            and index.ancestor(s.element, "tupletNum") is not None]
        if len(slurs) != 1 or len(digits) != 1:
            continue  # Unrelated text/ink intrusion remains a hard failure.
        slur, digit = slurs[0], digits[0]
        node = index.ancestor(digit.element, "tuplet")
        owner = source_id(node)
        relation = relations.get(owner)
        if node is None or relation is None or relation["kind"] != "tuplet":
            raise ValueError("FINAL_SLUR_TUPLET_SOURCE_OWNER_MISMATCH")
        members = [events.get(identity) for identity in relation["event_ids"]]
        if "parent_tuplet_id" in relation:
            from score_data_generator.dataset.nested_tuplets import validate_nested_tuplets_source
            deepest = validate_nested_tuplets_source(graph)
            valid = all(e is not None and deepest.get(e["event_id"]) == e.get("tuplet_group_id") for e in members)
        else:
            valid = all(e is not None and e.get("tuplet_group_id") == owner for e in members)
        if not members or not valid:
            raise ValueError("FINAL_SLUR_TUPLET_SOURCE_MEMBERSHIP")
        expected_notes = {n["note_id"] for e in members for n in e["notes"]}
        actual_notes = {source_id(n) for n in node.iter() if "note" in n.get("class", "").split()}
        expected_rests = {e["event_id"] for e in members if e["kind"] == "rest"}
        actual_rests = {source_id(n) for n in node.iter() if "rest" in n.get("class", "").split()}
        all_notes = {n["note_id"] for e in events.values() for n in e["notes"]}
        if (actual_notes & all_notes != expected_notes
                or actual_rests & events.keys() != expected_rests):
            raise ValueError("FINAL_SLUR_TUPLET_RENDERED_MEMBERSHIP")
        number = index.ancestor(digit.element, "tupletNum")
        shapes = [s for s in index.descendant_shapes(node)
            if index.ancestor(s.element, "tuplet") is node and (index.ancestor(s.element, "tupletNum") is number
            or index.ancestor(s.element, "tupletBracket") is not None)]
        # The ordinary actual-glyph observer checks ratio, ordered digits,
        # source presentation and bracket presence without trusting a tag.
        tuplet_presentation(index, node, relation, graph, shapes)
        result.append({"failure_class": "SLUR_SOURCE_TUPLET_DIGIT_FILL_INTRUSION",
            "shape_numbers": [slur.shape_number, digit.shape_number],
            "owner_ids": [source_id(index.ancestor(slur.element, "slur")), owner],
            "point_px": failure["point_px"], "interior_depth_px": failure["interior_depth_px"]})
    return result
