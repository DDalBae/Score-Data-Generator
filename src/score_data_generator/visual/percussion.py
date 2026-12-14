"""Actual native hit/shape validation; typed semantics do not rely on MIDI."""
from .semantic_join import codepoint


def validate_rendered_hit(index, element, notation):
    # The one-line encoder loc=0 and five-line loc=center-step+4 are
    # distinguished by the actual number of direct source staff strokes.
    staff = index.ancestor(element, "staff")
    count = sum(child.tag.rsplit("}", 1)[-1] in {"path", "line", "polyline"} for child in staff)
    if count not in {1, 5} or element.get("data-loc") != str(notation["display_staff_step"] + count - 1):
        raise ValueError("RENDERED_UNPITCHED_POSITION_LOCATOR_MISMATCH")
    expected = "x" if notation["notehead_kind"] == "x" else None
    if element.get("data-head.shape") != expected:
        raise ValueError("RENDERED_UNPITCHED_NOTEHEAD_KIND_MISMATCH")
    if any(element.get("data-" + field) is not None for field in ("pname", "oct", "accid", "accid.ges")):
        raise ValueError("UNPITCHED_NATIVE_LEAF_EXPOSES_MELODIC_PITCH")
    glyphs = [codepoint(shape.element) for shape in index.descendant_shapes(element)
        if index.ancestor(shape.element, "notehead") is not None]
    if notation['technique']=='ghost':
        all_glyphs=[codepoint(shape.element) for shape in index.descendant_shapes(element)
            if index.ancestor(shape.element,'accid') is None]
        if element.get('data-head.mod')!='paren' or all_glyphs.count('E26A')!=1 or all_glyphs.count('E26B')!=1:
            raise ValueError('ACTUAL_GHOST_PARENTHESES_REQUIRED')
        glyphs=[g for g in glyphs if g not in {'E26A','E26B'}]
    expected_glyphs = {"E0A9"} if expected == "x" else {"E0A2", "E0A3", "E0A4"}
    if len(glyphs) != 1 or glyphs[0] not in expected_glyphs:
        raise ValueError("ACTUAL_UNPITCHED_NOTEHEAD_GLYPH_MISMATCH")


def bind_sticking_regions(regions, graph, relations):
    controls = {control["control_id"]: control for control in graph.get("notation_controls", ()) if control["kind"] == "sticking"}
    actual = {row["relation_id"]: row for row in relations if row["kind"] == "sticking"}
    for region in regions:
        identity = region.get("source_svg_id")
        if identity not in controls:
            continue
        control = controls[identity]
        if identity not in actual or region["text"] != control["value"]:
            raise ValueError("STICKING_TEXT_ACTUAL_CONTROL_BINDING")
        shapes = {n for fragment in actual[identity]["fragments"] for n in fragment["shape_numbers"]}
        if not set(region["source_shape_numbers"]) <= shapes:
            raise ValueError("STICKING_TEXT_ACTUAL_INK_BINDING")
        region.update(role="percussion_sticking", notation_control_id=identity,
            event_id=control["event_ids"][0], semantic_staff_id=control["staff_id"], voice_id=control["voice_id"])
