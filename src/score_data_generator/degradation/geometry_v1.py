"""Versioned forward transformation of explicitly typed modern geometry.

Envelopes remain envelopes, never glyph silhouettes. Sampled outlines carry an
absolute approximation bound; bounding boxes include that bound conservatively.
This module has no imaging dependency and never mutates a clean-parent payload.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping

from score_data_generator.degradation.aligned import SmoothPageWarp
from score_data_generator.geometry.curves import transform_polyline

from score_data_generator.geometry.kinds import GEOMETRY_KINDS


def _bbox(points: list[tuple[float, float]], margin: float = 0.0) -> list[float]:
    return [min(p[0] for p in points) - margin, min(p[1] for p in points) - margin,
            max(p[0] for p in points) + margin, max(p[1] for p in points) + margin]


def _points(value: Any) -> list[tuple[float, float]]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("geometry requires explicit nonempty points")
    points = [tuple(point) for point in value]
    if any(len(point) != 2 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in point)
           for point in points):
        raise ValueError("geometry points must be finite coordinate pairs")
    return points


def warp_geometry(geometry: Mapping[str, Any], warp: SmoothPageWarp, *, max_step: float) -> dict[str, Any]:
    result = copy.deepcopy(dict(geometry))
    kind = result.get("kind")
    if kind not in GEOMETRY_KINDS:
        raise ValueError(f"UNSUPPORTED_GEOMETRY_KIND: {kind}")
    if kind == "NOT_COMPUTED":
        if result.get("frame") == "CLEAN_PX":
            result["frame"] = "DEGRADED_PX"
        return result
    if result.get("frame") != "CLEAN_PX":
        raise ValueError("modern geometry must identify its clean raster frame")
    if not 0 < max_step <= 4:
        raise ValueError("geometry sampling step must be bounded")
    result["frame"] = "DEGRADED_PX"
    source_error = float(result.get("approximation", {}).get("max_error_px", 0.0))
    if not math.isfinite(source_error) or source_error < 0:
        raise ValueError("geometry approximation error must be finite and nonnegative")
    scale_bound = 1 + abs(warp.amplitude_px) * 2 * math.pi / warp.width
    sampling_error = abs(warp.amplitude_px) * (2 * math.pi / warp.width) ** 2 * max_step**2 / 8
    error = source_error * scale_bound
    stroke = float(result.get("stroke_width_upper_bound_px", result.get("stroke_width_px", 0.0)))
    if not math.isfinite(stroke) or stroke < 0:
        raise ValueError("stroke width bound must be finite and nonnegative")
    join_cap_factor = float(result.get("stroke_join_cap_extent_factor", 1.0))
    if not math.isfinite(join_cap_factor) or join_cap_factor < 1:
        raise ValueError("stroke join/cap extent factor must be finite and at least one")
    if kind in {"point", "keypoint"}:
        points = _points(result.get("points", [result.get("point")]))
        if len(points) != 1:
            raise ValueError("point geometry must contain exactly one point")
        transformed = [warp.forward(*points[0])]
        result["points"] = transformed
        if "point" in result:
            result["point"] = transformed[0]
    else:
        if kind in {"conservative_envelope", "tight_bbox"}:
            box = result.get("bbox_xyxy")
            if not isinstance(box, (tuple, list)) or len(box) != 4 or box[2] < box[0] or box[3] < box[1]:
                raise ValueError("envelope requires an ordered bbox")
            x0, y0, x1, y1 = box
            contours = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]
            result["kind"] = "conservative_envelope"
            result["scope"] = "forward_bbox_boundary_not_silhouette"
        elif "contours" in result:
            contours = [_points(contour) for contour in result["contours"]]
        else:
            contours = [_points(result.get("points"))]
        transformed_contours = []
        for contour in contours:
            if kind in {"polygon", "multipolygon"} and contour[0] != contour[-1]:
                contour = [*contour, contour[0]]
            if len(contour) < 2:
                raise ValueError("non-point geometry needs at least two points")
            transformed_contours.append(list(transform_polyline(contour, warp.forward, max_step=max_step)))
        transformed = [point for contour in transformed_contours for point in contour]
        if not transformed:
            raise ValueError("geometry contains no transformable contour")
        result["points"] = transformed_contours[0] if len(transformed_contours) == 1 else []
        if "contours" in result or len(transformed_contours) > 1:
            result["contours"] = transformed_contours
        error += sampling_error
    stroke_margin = stroke * scale_bound * join_cap_factor / 2 if kind not in {"conservative_envelope", "tight_bbox"} else 0.0
    result["bbox_xyxy"] = _bbox(transformed, error + stroke_margin)
    result["bbox_kind"] = "conservative_envelope"
    result["approximation"] = {"method": "forward_sampled_geometry", "max_error_px": error,
                               "max_clean_segment_px": max_step}
    box = result["bbox_xyxy"]
    outside = box[2] < 0 or box[3] < 0 or box[0] > warp.width or box[1] > warp.height
    clipped = box[0] < 0 or box[1] < 0 or box[2] > warp.width or box[3] > warp.height
    result["clipping"] = "OUTSIDE_PAGE" if outside else "CLIPPED" if clipped else "NONE"
    result["sampling_mask_is_not_visible_ink"] = True
    if stroke:
        result["stroke_width_upper_bound_px"] = stroke * scale_bound
        result["stroke_width_bound_px"] = stroke * scale_bound
        if "stroke_width_px" in result:
            result["clean_stroke_width_px"] = result.pop("stroke_width_px")
        result["stroke_width_scope"] = "forward_stroke_conservative_bound_not_constant_width"
    return result


def warp_modern_truth(truth: Mapping[str, Any], warp: SmoothPageWarp, *, max_step: float) -> dict[str, Any]:
    """Transform every typed geometry, including nested relation/text fragments."""
    def visit(value: Any) -> Any:
        if isinstance(value, Mapping):
            if "kind" in value and ("frame" in value or value.get("kind") == "NOT_COMPUTED"):
                return warp_geometry(value, warp, max_step=max_step)
            result = {key: visit(child) for key, child in value.items()}
            if "center_px" in result:
                result["center_px"] = warp.forward(*result["center_px"])
            if result.get("coordinate_space") in {"CLEAN_PX", "RASTER_PIXEL"}:
                result["coordinate_space"] = "DEGRADED_PX"
            if "visibility" in result and isinstance(result.get("geometry"), Mapping):
                result["clean_visibility"] = result["visibility"]
                clipping = result["geometry"].get("clipping")
                if clipping in {"OUTSIDE_PAGE", "CLIPPED"}:
                    result["visibility"] = "OUTSIDE_PAGE" if clipping == "OUTSIDE_PAGE" else "PARTIALLY_CLIPPED"
            return result
        if isinstance(value, (list, tuple)):
            return [visit(child) for child in value]
        return value

    result = visit(truth)
    result["clean_to_degraded_frame"] = warp.as_mapping()
    result["visible_staff_ink"] = {"status": "NOT_COMPUTED"}
    return result
