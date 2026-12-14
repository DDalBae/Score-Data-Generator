"""Actual harmony and metronome ink joins; no nearest-note surrogate anchors."""
from dataclasses import asdict
from decimal import Decimal
from score_data_generator.core.harmony_display import is_displayed, displayed_text, display_for
from score_data_generator.core.metronome import DISPLAY_POLICY, GLYPH_CLASSES, glyphs_for
from score_data_generator.core.wire import json_value
from score_data_generator.mei.grouped import time_stamp
from .geometry import geometry_for_shape
from .grouped import _fragment
from .semantic_join import source_id, codepoint


def metronome_glyph(index, node, control, *, page_policy=None):
    shapes = [s for s in index.descendant_shapes(node) if codepoint(s.element) in GLYPH_CLASSES]
    from score_data_generator.notation.document_presentation import tempo_projection
    projection=tempo_projection(control,page_policy or {})
    if projection is not None and not projection["metronome_printed"]:
        if shapes:raise ValueError("UNPLANNED_HIDDEN_METRONOME_GLYPH")
        return {"status":"SOURCE_ONLY_NOT_PRINTED","source_control_id":control.control_id,
            "quarter_equivalent_bpm":projection["quarter_equivalent_bpm"],"actual_glyph_count":0}
    if control.metronome_bpm is None:
        if shapes:
            raise ValueError("UNPLANNED_METRONOME_GLYPH")
        return {"status": "NOT_APPLICABLE"}
    from score_data_generator.notation.metronome import all_glyphs_for,metric_relation
    primary = glyphs_for(control)
    expected = all_glyphs_for(control)
    if tuple(codepoint(s.element) for s in shapes) != expected:
        raise ValueError("ACTUAL_METRONOME_MUSIC_GLYPH_REQUIRED")
    shape = shapes[0]
    result = {"status": "PASSED", "codepoint": expected[0], "class_key": GLYPH_CLASSES[expected[0]],
        "source_shape_number": shape.shape_number, "geometry": geometry_for_shape(index, shape),
        "source_control_id": control.control_id, "beat_unit": control.beat_unit, "beat_dots": control.beat_dots,
        "provider_evidence": "actual_native_selected_bundled_woff2_outline_and_metrics"}
    if control.display_policy == DISPLAY_POLICY:
        result["quarter_equivalent_bpm"] = json_value(control.quarter_equivalent_bpm)
        result["dot_glyphs"] = [{"codepoint": codepoint(s.element), "class_key": GLYPH_CLASSES[codepoint(s.element)],
            "source_shape_number": s.shape_number, "geometry": geometry_for_shape(index, s),
            "source_control_id": control.control_id} for s in shapes[1:len(primary)]]
    relation=metric_relation(control)
    if relation:
        result['metric_equivalence']={'relation':relation,'source_control_id':control.control_id,
            'glyphs':[{'codepoint':codepoint(s.element),'class_key':GLYPH_CLASSES[codepoint(s.element)],
                'source_shape_number':s.shape_number,'geometry':geometry_for_shape(index,s)} for s in shapes[len(primary):]]}
    return result


def musical_fragments(index, score, owner, text_regions):
    rows = []
    actual_measures = {source_id(n) for n in index.elements if n.get("class") == "measure" and not index.hidden[n]}
    measures = {m.number: m.measure_id for m in score.measures}
    displayed = {h.harmony_id for h in score.harmonies if is_displayed(score, h)}
    actual_harmonies = {source_id(n) for n in index.elements if "harm" in n.get("class", "").split() and not index.hidden[n]}
    if not actual_harmonies <= displayed:
        raise ValueError("UNPLANNED_ACTUAL_HARMONY")
    for harmony in score.harmonies:
        if not is_displayed(score, harmony) or measures[harmony.anchor.measure_index] not in actual_measures:
            continue
        nodes = [n for n in index.source_instances(harmony.harmony_id) if "harm" in n.get("class", "").split() and not index.hidden[n]]
        if len(nodes) != 1:
            raise ValueError("HARMONY_ACTUAL_SOURCE_CARDINALITY")
        node = nodes[0]
        if (node.get("data-startid") is not None or owner(node)["measure_id"] != measures[harmony.anchor.measure_index]
                or Decimal(node.get("data-tstamp", "-1")) != Decimal(time_stamp(harmony.anchor, score))
                or node.get("data-staff") != str(next(s.number for s in score.staves if s.staff_id == harmony.anchor.staff_id))
                or node.get("data-place") != "above"):
            raise ValueError("HARMONY_ACTUAL_TIME_OWNER_MISMATCH")
        texts = [r for r in text_regions if r.get("source_svg_id") == harmony.harmony_id]
        if len(texts) != 1 or texts[0]["text"] != displayed_text(score, harmony):
            raise ValueError("HARMONY_ACTUAL_TEXT_MISMATCH")
        texts[0].update(owner_kind="harmony", harmony_id=harmony.harmony_id,
            time_anchor=json_value(asdict(harmony.anchor)), source_alignment="PASSED")
        fragment = _fragment(index, node, owner, identity=harmony.harmony_id, role="HARMONY_SYMBOL")
        if not fragment["shape_numbers"]:
            raise ValueError("HARMONY_WITHOUT_ACTUAL_INK")
        row = {**json_value(asdict(harmony)), "displayed_text": displayed_text(score, harmony),
            "fragments": [fragment], "source_alignment": "PASSED"}
        overlay = display_for(score, harmony)
        if overlay is not None:
            row["display_spelling"] = json_value(overlay)
        rows.append(row)
    return rows
