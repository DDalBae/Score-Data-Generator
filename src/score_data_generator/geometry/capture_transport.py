"""Forward transport of existing typed geometry through a Core-v3 capture map."""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping

from score_data_generator.geometry.kinds import GEOMETRY_KINDS
from score_data_generator.geometry.curves import transform_polyline


def _points(value: Any) -> list[tuple[float, float]]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("capture geometry requires nonempty coordinate pairs")
    if any(not isinstance(p, (list, tuple)) or len(p) != 2
           or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in p) for p in value):
        raise ValueError("capture geometry must have finite coordinate pairs")
    return [tuple(p) for p in value]


def warp_capture_geometry(geometry: Mapping[str, Any], transform: Any, *, max_step: float = 2.0) -> dict[str, Any]:
    result = copy.deepcopy(dict(geometry))
    kind = result.get("kind")
    if kind not in GEOMETRY_KINDS:
        raise ValueError(f"UNSUPPORTED_GEOMETRY_KIND: {kind}")
    if kind == "NOT_COMPUTED":
        if result.get("frame") == "CLEAN_PX":
            result["frame"] = "DEGRADED_PX"
        return result
    if result.get("frame") != "CLEAN_PX" or not 0 < max_step <= 4:
        raise ValueError("capture geometry requires bounded sampling and clean frame")
    source_error = float(result.get("approximation", {}).get("max_error_px", 0.0))
    stroke = float(result.get("stroke_width_upper_bound_px", result.get("stroke_width_px", 0.0)))
    join = float(result.get("stroke_join_cap_extent_factor", 1.0))
    if not all(math.isfinite(v) for v in (source_error, stroke, join)) or min(source_error, stroke) < 0 or join < 1:
        raise ValueError("invalid capture source geometry approximation or stroke bound")
    error = source_error * transform.scale_bound
    if kind in {"point", "keypoint"}:
        contours = [_points(result.get("points", [result.get("point")]))]
        if len(contours[0]) != 1:
            raise ValueError("point geometry must have exactly one point")
        mapped = [[transform.forward(*contours[0][0])]]
        if "point" in result:
            result["point"] = mapped[0][0]
    else:
        if kind in {"conservative_envelope", "tight_bbox"}:
            box = result.get("bbox_xyxy")
            if not isinstance(box, (list, tuple)) or len(box) != 4 or not all(math.isfinite(v) for v in box) or box[2] < box[0] or box[3] < box[1]:
                raise ValueError("capture envelope needs ordered finite bbox")
            x0, y0, x1, y1 = box
            contours = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]
            result.update(kind="conservative_envelope", scope="forward_sampled_bbox_boundary_not_silhouette")
        else:
            contours = [_points(c) for c in result["contours"]] if "contours" in result else [_points(result.get("points"))]
        mapped = []
        for contour in contours:
            if kind in {"polygon", "multipolygon"} and contour[0] != contour[-1]:
                contour = [*contour, contour[0]]
            if len(contour) < 2:
                raise ValueError("capture contour needs at least two vertices")
            if hasattr(transform, "sample_source_polyline"):
                mapped.append([transform.forward(*p) for p in transform.sample_source_polyline(contour, max_step=max_step)])
            else:
                mapped.append(list(transform_polyline(contour, transform.forward, max_step=max_step)))
        # Standard linear interpolation error for bounded second derivative.
        error += transport_error_bound(transform, max_step)
    points = [p for contour in mapped for p in contour]
    if not points:
        raise ValueError("capture geometry has no contour")
    result["points"] = mapped[0] if len(mapped) == 1 else []
    if "contours" in result or len(mapped) > 1:
        result["contours"] = mapped
    margin = error + (stroke * join * transform.scale_bound / 2 if kind not in {"conservative_envelope", "tight_bbox"} else 0)
    box = [min(p[0] for p in points) - margin, min(p[1] for p in points) - margin,
           max(p[0] for p in points) + margin, max(p[1] for p in points) + margin]
    outside = box[2] < 0 or box[3] < 0 or box[0] > transform.width or box[1] > transform.height
    clipped = box[0] < 0 or box[1] < 0 or box[2] > transform.width or box[3] > transform.height
    result.update(frame="DEGRADED_PX", bbox_xyxy=box, bbox_kind="conservative_envelope",
                  clipping="OUTSIDE_PAGE" if outside else "CLIPPED" if clipped else "NONE",
                  sampling_mask_is_not_visible_ink=True,
                  approximation={"method": "capture_forward_sampled_geometry", "max_error_px": error,
                                 "max_clean_segment_px": max_step, "global_curvature_bound":
                                 transform.curvature_bound if math.isfinite(transform.curvature_bound) else None})
    if stroke:
        result["stroke_width_upper_bound_px"] = stroke * transform.scale_bound
        result["stroke_width_bound_px"] = stroke * transform.scale_bound
        if "stroke_width_px" in result:
            result["clean_stroke_width_px"] = result.pop("stroke_width_px")
        result["stroke_width_scope"] = "forward_stroke_conservative_bound_not_constant_width"
    if hasattr(transform, "sample_source_polyline"):
        result["approximation"]["method"] = "strong_adaptive_forward_geometry_with_analytic_remainder_bound"
        if getattr(transform, "kind", None) in {"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
            result["approximation"]["method"] = "spline_control_second_difference_global_remainder_bound"
        if hasattr(transform, "transport_method"):
            result["approximation"]["method"] = transform.transport_method
            result["approximation"]["max_clean_segment_px"] = None
            result["approximation"]["requested_max_step_px"] = max_step
    return result


def transport_error_bound(transform, max_step):
    """Bound actual map transport, including exact triangle-boundary splitting."""
    method = getattr(transform, "transport_error_bound", None)
    value = method(max_step) if method else transform.curvature_bound * max_step**2 / 8
    if not math.isfinite(value) or value < 0:
        raise ValueError("CAPTURE_TRANSPORT_ERROR_BOUND")
    return value


def warp_capture_modern_truth(truth: Mapping[str, Any], transform: Any, *, max_step: float = 2.0) -> dict[str, Any]:
    """Transport all actual geometry, including nested text/relation fragments."""
    def visit(value: Any) -> Any:
        if isinstance(value, Mapping):
            if "kind" in value and ("frame" in value or value.get("kind") == "NOT_COMPUTED"):
                return warp_capture_geometry(value, transform, max_step=max_step)
            row = {key: visit(child) for key, child in value.items()}
            if "center_px" in row:
                row["center_px"] = transform.forward(*row["center_px"])
            if row.get("coordinate_space") in {"CLEAN_PX", "RASTER_PIXEL"}:
                row["coordinate_space"] = "DEGRADED_PX"
            if "visibility" in row and isinstance(row.get("geometry"), Mapping):
                row["clean_visibility"] = row["visibility"]
                clipping = row["geometry"].get("clipping")
                if clipping in {"OUTSIDE_PAGE", "CLIPPED"}:
                    row["visibility"] = "OUTSIDE_PAGE" if clipping == "OUTSIDE_PAGE" else "PARTIALLY_CLIPPED"
            return row
        return [visit(item) for item in value] if isinstance(value, (tuple, list)) else value

    result = visit(truth)
    if hasattr(transform, "source_width") and "raster_size" in result:
        result["raster_size"] = [transform.width, transform.height]
    result["clean_to_degraded_frame"] = transform.as_mapping()
    result["visible_staff_ink"] = {"status": "NOT_COMPUTED"}
    return result
