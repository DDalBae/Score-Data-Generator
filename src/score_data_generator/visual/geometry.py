"""Explicit geometry scope for actual SVG primitives in the clean raster frame."""

from __future__ import annotations

import math
import re

from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.affine import Affine2D, parse_transform
from score_data_generator.rendering.svg_index import box_points, local_name, points_box


def _inherited(index, element, name, default):
    while element is not None:
        style = dict(item.split(":", 1) for item in element.get("style", "").split(";") if ":" in item)
        style = {key.strip(): value.strip() for key, value in style.items()}
        if name in style:
            return style[name]
        if element.get(name) is not None:
            return element.get(name)
        element = index.parents.get(element)
    return default


def _stroke_metrics(index, element, local_matrix):
    # Frobenius norm bounds the largest singular value, including shear.
    stroke_scale = math.sqrt(sum(value * value for value in
                                 (local_matrix.a, local_matrix.b, local_matrix.c, local_matrix.d)))
    stroke = float(_inherited(index, element, "stroke-width", "1")) * stroke_scale
    if not math.isfinite(stroke) or stroke < 0:
        raise ValueError("INVALID_SVG_STROKE_WIDTH")
    if _inherited(index, element, "stroke", "none") == "none":
        stroke = 0.0
    join = _inherited(index, element, "stroke-linejoin", "miter")
    if join not in {"miter", "miter-clip", "round", "bevel"}:
        raise ValueError("UNSUPPORTED_SVG_STROKE_JOIN")
    join_bound = max(1.0, float(_inherited(index, element, "stroke-miterlimit", "4"))) if join.startswith("miter") else 1.0
    cap = _inherited(index, element, "stroke-linecap", "butt")
    if cap not in {"butt", "round", "square"}:
        raise ValueError("UNSUPPORTED_SVG_STROKE_CAP")
    # Acute miters can extend beyond half the stroke width; square caps also
    # require the diagonal bound. This is deliberately not a painted tight box.
    paint_bound = max(join_bound, math.sqrt(2) if cap == "square" else 1.0)
    if not math.isfinite(paint_bound):
        raise ValueError("INVALID_SVG_STROKE_EXTENT")
    return stroke, paint_bound


def _actual_stroke_metrics(index, element, matrix):
    local_matrix = matrix @ index.matrices[element]
    if local_name(element) != "use":
        return _stroke_metrics(index, element, local_matrix)
    href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
    definition = index.by_id[href[1:]]
    local_matrix = local_matrix @ Affine2D(e=float(element.get("x", 0)), f=float(element.get("y", 0)))
    metrics = []

    def walk(node, parent_matrix):
        actual_matrix = parent_matrix @ parse_transform(node.get("transform"))
        if local_name(node) in {"path", "rect", "ellipse", "circle", "polygon", "polyline", "line"}:
            metrics.append(_stroke_metrics(index, node, actual_matrix))
        for child in node:
            walk(child, actual_matrix)

    walk(definition, local_matrix)
    return max((row[0] for row in metrics), default=0), max((row[1] for row in metrics), default=1)


def geometry_for_shape(index, shape) -> dict:
    if shape.bbox is None:
        return {"kind": "NOT_COMPUTED", "frame": "CLEAN_PX", "reason": "no_native_geometry"}
    element = shape.element
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    tag = local_name(element)
    straight = tag in {"line", "polyline", "polygon", "rect"} or (
        tag == "path" and not re.search("[CcQqSsTtAa]", element.get("d", "")))
    points = tuple(matrix.apply(*point) for point in shape.points)
    envelope = tuple(matrix.apply(*point) for point in box_points(shape.bbox))
    box = points_box(envelope)
    kind = "conservative_envelope"
    if straight and tag in {"line", "polyline"}:
        kind = "polyline"
    elif straight and tag in {"rect", "polygon"}:
        kind = "polygon"
    elif straight and tag == "path" and element.get("d", "").strip().lower().endswith("z"):
        kind = "polygon"
    elif straight:
        kind = "polyline"
    stroke, paint_bound = _actual_stroke_metrics(index, element, matrix)
    if stroke:
        margin = stroke * paint_bound / 2
        box = box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin
    return {"kind": kind, "frame": "CLEAN_PX", "bbox_xyxy": list(box),
            "points": [list(point) for point in (points if kind != "conservative_envelope" else box_points(box))],
            "stroke_width_upper_bound_px": stroke,
            "stroke_join_cap_extent_factor": paint_bound,
            "scope": "actual_linear_geometry" if straight else "transformed_local_bbox_envelope_not_silhouette",
            "tight_bbox_status": "NOT_COMPUTED", "outline_status": "NOT_COMPUTED"}


def envelope_for_shapes(index, shapes) -> dict:
    geometries = [geometry_for_shape(index, shape) for shape in shapes]
    boxes = [row["bbox_xyxy"] for row in geometries if "bbox_xyxy" in row]
    if not boxes:
        return {"kind": "NOT_COMPUTED", "frame": "CLEAN_PX", "reason": "no_native_geometry"}
    box = (min(row[0] for row in boxes), min(row[1] for row in boxes),
           max(row[2] for row in boxes), max(row[3] for row in boxes))
    return {"kind": "conservative_envelope", "frame": "CLEAN_PX",
            "bbox_xyxy": list(box), "points": [list(point) for point in box_points(box)],
            "scope": "union_of_actual_primitive_envelopes_not_silhouette",
            "outline_status": "NOT_COMPUTED"}
