"""R5 text/tuplet actual-ink intrusion and bounded straight-stroke checks.

Existing PR12 tests and thresholds are untouched. No note/staff, chord or
beam/stem pair is tested unless one shape is an actual text/tuplet glyph.
Unknown stroke topology is counted as unchecked, never a bbox pass/fail.
"""
import math
from statistics import median

from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.readability_paths import (actual_contours, has_filled_ink,
    path_segments, penetration_witness, FLATTEN_ERROR_PX, _effective_paint)
from score_data_generator.geometry.staff import extract_staff_surfaces
from .geometry import _inherited
from .semantic_join import codepoint, nearest_source_id

SCHEMA = "omr_text_ink_readability_core_v3_v1"


def _stroke_contours(index, shape, matrix):
    element = shape.element
    stroke = _inherited(index, element, "stroke", "none")
    paint = _effective_paint(index, element)
    opacity = paint["opacity"] * float(_inherited(index, element, "stroke-opacity", "1"))
    if stroke in {"none", "transparent"} or opacity == 0:
        return (), True
    color = paint["color"] if stroke == "currentColor" else stroke
    if opacity != 1 or color not in {"black", "#000", "#000000", "rgb(0,0,0)", "rgb(0, 0, 0)"}:
        return (), False
    if (_inherited(index, element, "stroke-linecap", "butt") != "butt"
            or _inherited(index, element, "stroke-dasharray", "none") != "none"):
        return (), False
    tag = element.tag.rsplit("}", 1)[-1]
    if tag == "path":
        contours = path_segments(element.get("d", ""))
        if len(contours) != 1 or len(contours[0]) != 1 or len(contours[0][0]) != 2:
            return (), False
        a, b = contours[0][0]
    elif tag == "line":
        a = float(element.get("x1", 0)), float(element.get("y1", 0))
        b = float(element.get("x2", 0)), float(element.get("y2", 0))
    else:
        return (), False
    width = float(_inherited(index, element, "stroke-width", "1"))
    norm = math.dist(a, b)
    if not norm or width <= 0:
        return (), True
    nx, ny = -(b[1] - a[1]) / norm * width / 2, (b[0] - a[0]) / norm * width / 2
    actual = matrix @ index.matrices[element]
    return (tuple(actual.apply(x, y) for x, y in ((a[0] + nx, a[1] + ny),
        (a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny))),), True


def audit_text_readability(index):
    surfaces = extract_staff_surfaces(index, "r5_text_readability", sample_step_staff_spaces=8, native_unit=9.0,
        split_tab_strokes=any(n.get("class") == "tabGrp" and not index.hidden[n] for n in index.elements))
    spacing = median(v for surface in surfaces for _, v in surface.local_spacing_px)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    shapes = [s for s in index.shapes if s.visible and s.bbox is not None]
    targets = [s for s in shapes if index.ancestor(s.element, "omr-text-outline") is not None
               or (codepoint(s.element) or "").startswith("E88")]
    cache, unchecked, failures, seen = {}, set(), [], set()
    def contours(shape):
        if shape.shape_number not in cache:
            tag = shape.element.tag.rsplit("}", 1)[-1]
            fill = ()
            if has_filled_ink(index, shape.element):
                if tag in {"path", "use"}:
                    fill = actual_contours(index, shape)
                elif tag in {"rect", "polygon"}:
                    fill = (tuple(matrix.apply(*p) for p in shape.points),)
                elif tag not in {"line", "polyline"}:
                    unchecked.add(shape.shape_number)
            stroke, supported = _stroke_contours(index, shape, matrix)
            if not supported:
                unchecked.add(shape.shape_number)
            cache[shape.shape_number] = fill + stroke
        return cache[shape.shape_number]
    candidates = 0
    margin = max(.15, .025 * spacing)
    for target in targets:
        for other in shapes:
            key = tuple(sorted((target.shape_number, other.shape_number)))
            if target is other or key in seen or not all(max(target.bbox[i], other.bbox[i]) <
                    min(target.bbox[i + 2], other.bbox[i + 2]) for i in (0, 1)):
                continue
            seen.add(key)
            candidates += 1
            a, b = contours(target), contours(other)
            witness = penetration_witness(a, b, margin) or penetration_witness(b, a, margin)
            if witness:
                failures.append({"failure_class": "TEXT_OR_TUPLET_ACTUAL_INK_INTRUSION",
                    "shape_numbers": list(key), "source_ids": [nearest_source_id(index, target.element),
                        nearest_source_id(index, other.element)], **witness})
    return {"schema_version": SCHEMA, "status": "REJECTED" if failures else "PASSED",
        "scope": "outlined_text_and_tuplet_digits_against_actual_fills_and_straight_butt_strokes",
        "coordinate_frame": "CLEAN_PX", "target_shape_count": len(targets), "candidate_pairs": candidates,
        "minimum_penetration_px": margin, "flatten_error_px": FLATTEN_ERROR_PX,
        "hard_failures": failures, "unsupported_candidate_stroke_or_shape_numbers": sorted(unchecked),
        "unchecked_scope": ["curved_or_multi_segment_stroke_outline", "round_square_caps",
            "dashed_strokes", "universal_collision_freedom", "human_readability"]}
