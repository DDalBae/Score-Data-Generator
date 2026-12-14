"""Actual text/primitive envelope separation, without claiming ink silhouettes.

The boxes are supplied by the shared final-SVG geometry owner.  Positive area
is deliberately tested without a tolerance: edge contact has area zero.
"""
from __future__ import annotations

import math


def positive_envelope_overlap(first, second):
    """Return the CLEAN_PX intersection area of two finite ordered boxes."""
    for box in (first, second):
        if (not isinstance(box, (list, tuple)) or len(box) != 4
                or any(type(v) not in {int, float} or not math.isfinite(v) for v in box)
                or box[0] > box[2] or box[1] > box[3]):
            raise ValueError("INVALID_TEXT_ENVELOPE_BOX")
    width = max(0., min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0., min(first[3], second[3]) - max(first[1], second[1]))
    return width * height


def has_visible_primitive_paint(index, shape):
    """Conservatively select actual painted notation obstacles.

    Hidden/definition shapes have already been excluded by SvgIndex.  White
    page background and explicitly absent/transparent paint are not notation.
    Local glyph uses retain their full primitive envelope; their definition
    can override the use's fill, so a fill="none" use is not discarded.
    Unknown nonwhite paint is retained rather than asserted to be empty.
    """
    if not shape.visible:
        return False
    element = shape.element
    chain, opacity = [], 1.
    while element is not None:
        chain.append(element)
        element = index.parents.get(element)
    paint = {"fill": "black", "stroke": "none", "color": "black",
             "fill-opacity": "1", "stroke-opacity": "1", "stroke-width": "1"}
    for node in reversed(chain):
        style = {key.strip(): value.strip() for item in node.get("style", "").split(";")
                 if ":" in item for key, value in [item.split(":", 1)]}
        own_opacity = float(style.get("opacity", node.get("opacity", "1")))
        if not math.isfinite(own_opacity) or not 0 <= own_opacity <= 1:
            raise ValueError("INVALID_TEXT_ENVELOPE_PAINT_OPACITY")
        opacity *= own_opacity
        for key in paint:
            value = style.get(key, node.get(key))
            if value is not None and value != "inherit":
                paint[key] = value
    if opacity == 0:
        return False
    if shape.element.tag.rsplit("}", 1)[-1] == "use":
        return True
    empty = {"none", "transparent", "white", "#fff", "#ffffff", "rgb(255,255,255)", "rgb(255, 255, 255)"}
    def painted(key):
        alpha = float(paint[key + "-opacity"])
        if not math.isfinite(alpha) or not 0 <= alpha <= 1:
            raise ValueError("INVALID_TEXT_ENVELOPE_PAINT_OPACITY")
        color = paint["color"] if paint[key] == "currentColor" else paint[key]
        if key == "stroke":
            width = float(paint["stroke-width"])
            if not math.isfinite(width) or width < 0:
                raise ValueError("INVALID_TEXT_ENVELOPE_STROKE_WIDTH")
            if width == 0:
                return False
        return alpha > 0 and color.lower() not in empty
    fill = shape.element.tag.rsplit("}", 1)[-1] not in {"line", "polyline"} and painted("fill")
    return fill or painted("stroke")
