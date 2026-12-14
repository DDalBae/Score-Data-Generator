"""Measure qualified native tuplet digits and optional bracket primitives."""
from math import isfinite

from .semantic_join import codepoint, source_id


def tuplet_presentation(index, node, relation, graph, shapes):
    from score_data_generator.notation.tab_presentation import printed_tuplet_selection
    policy = printed_tuplet_selection(graph)
    if policy is None:
        return {}
    ratio = relation["ratio"]
    expected = [f"E88{int(n):X}" for n in str(ratio[0])]
    if policy["number_format"] == "ratio":
        expected += ["E88A", *(f"E88{int(n):X}" for n in str(ratio[1]))]
    digits = [s for s in shapes if codepoint(s.element)]
    glyphs = [codepoint(s.element) for s in digits]
    brackets = [s for s in shapes if not codepoint(s.element)]
    boxes = [s.bbox for s in digits]
    if any(box is None or not all(isfinite(v) for v in box) or box[0] >= box[2] or box[1] >= box[3] for box in boxes):
        raise ValueError("TUPLET_NATIVE_DIGIT_GEOMETRY:" + relation["relation_id"])
    centers = [(box[0] + box[2]) / 2 for box in boxes]
    if any(a >= b for a, b in zip(centers, centers[1:])):
        raise ValueError("TUPLET_NATIVE_DIGIT_SPATIAL_ORDER:" + relation["relation_id"])
    observed_format = "ratio" if "E88A" in glyphs else "number"
    if ((int(node.get("data-num", "0")), int(node.get("data-numbase", "0"))) != tuple(ratio)
            or observed_format != policy["number_format"]
            or glyphs != expected or policy["bracket"] != "auto" and bool(brackets) != (policy["bracket"] == "visible")):
        raise ValueError("TUPLET_NATIVE_PRESENTATION_MISMATCH:" + relation["relation_id"])
    ancestry = {}
    if 'logical_leaves' in relation:
        from .rational_boundaries import fragment_evidence
        ancestry['global_fragment']=fragment_evidence(index,node,relation,graph)
    if "parent_tuplet_id" in relation:
        actual_parent = source_id(index.ancestor(index.parents.get(node), "tuplet"))
        if actual_parent != relation["parent_tuplet_id"]:
            raise ValueError("NESTED_NATIVE_PARENT_CARRIER")
        ancestry["native_parent_tuplet_id"] = actual_parent
    return {"tuplet_presentation": {**ancestry,"number_format": observed_format,
        "actual_num": ratio[0], "actual_numbase": ratio[1], "glyph_codepoints": glyphs,
        "digit_shape_numbers": [s.shape_number for s in digits],
        "bracket_shape_numbers": [s.shape_number for s in brackets], "bracket_present": bool(brackets),
        "basis": "native_source_tuplet_carrier_and_actual_glyph_and_bracket_shapes"}}
