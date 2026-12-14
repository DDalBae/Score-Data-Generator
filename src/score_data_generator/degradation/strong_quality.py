"""Actual final-frame staff distortion measurements, not requested amplitudes."""
from __future__ import annotations

import math
from statistics import median

from score_data_generator.geometry.curves import y_at_x
from .strong_spec import STRONG_SEVERITIES


def _singular_values(matrix):
    (a, b), (c, d) = matrix
    squared = a * a + b * b + c * c + d * d
    determinant = a * d - b * c
    upper = math.sqrt((squared + math.sqrt(max(0., squared * squared - 4 * determinant**2))) / 2)
    return determinant / upper, upper


def _chord_residual(points):
    first, last = points[0], points[-1]
    dx, dy = last[0] - first[0], last[1] - first[1]
    length = math.hypot(dx, dy)
    if length <= 0:
        raise ValueError("strong quality needs nondegenerate actual staff span")
    return max(abs(dx * (point[1] - first[1]) - dy * (point[0] - first[0])) / length for point in points)


def measure_strong_capture(clean_staff, transported_staff, transform, *, severity, transported_visual=None):
    if severity not in STRONG_SEVERITIES or not clean_staff.get("surfaces"):
        raise ValueError("strong quality requires actual source staff and planned severity")
    source = {row["surface_id"]: row for row in clean_staff["surfaces"]}
    if len(source) != len(clean_staff["surfaces"]):
        raise ValueError("strong quality ambiguous source staff identity")
    rows, all_scales, all_anisotropy, all_curvature = [], [], [], []
    for surface in transported_staff["surfaces"]:
        clean = source[surface["surface_id"]]
        frames = surface["metric_frames_px"]
        spacings = [frame["normal_projected_spacing_px"] for frame in frames]
        if not spacings or min(spacings) <= 0:
            raise ValueError("strong quality invalid actual staff spacing")
        angles = [math.atan2(frame["tangent_unit"][1], frame["tangent_unit"][0]) for frame in frames]
        # These maps preserve staff direction without wrapping through pi.
        for i in range(1, len(angles)):
            angles[i] = angles[i - 1] + math.atan2(math.sin(angles[i] - angles[i - 1]), math.cos(angles[i] - angles[i - 1]))
        for previous, current, a, b in zip(frames, frames[1:], angles, angles[1:]):
            distance = math.dist(previous["center_px"], current["center_px"])
            if distance > 0:
                all_curvature.append(abs(b - a) / distance)
        for frame in frames:
            x = frame["clean_parameter_x"]
            low, high = _singular_values(transform.jacobian(x, y_at_x(clean["centerline_px"], x)))
            if low <= 0:
                raise ValueError("strong quality nonpositive measured local scale")
            all_scales.extend((low, high))
            all_anisotropy.append(high / low)
        residual = max(_chord_residual(line) for line in surface["ordered_line_curves_px"])
        spacing = median(spacings)
        rows.append({"surface_id": surface["surface_id"], "line_count": len(surface["ordered_line_curves_px"]),
            "staff_span_chord_residual_px": residual, "staff_bow_staff_spaces": residual / spacing,
            "normal_projected_spacing_min_median_max_px": [min(spacings), spacing, max(spacings)],
            "direction_min_max_radians": [min(angles), max(angles)],
            "direction_range_degrees": math.degrees(max(angles) - min(angles)),
            "clipping": surface["page_clipping"], "spacing_basis": surface["spacing_basis"]})
    if len(rows) != len(source) or len({r["surface_id"] for r in rows}) != len(rows):
        raise ValueError("strong quality missing/duplicate transported staff")
    bows = [row["staff_bow_staff_spaces"] for row in rows]
    low, high = STRONG_SEVERITIES[severity]
    objects = (transported_visual or {}).get("objects", ())
    glyphs = [row for row in objects if row.get("class_key", "").startswith("notehead")]
    spans = []
    for row in glyphs:
        geometry = row.get("geometry", {})
        points = [point for contour in geometry.get("contours", ()) for point in contour] or geometry.get("points", ())
        if points:
            spans.append(min(max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1)))
    return {"schema_version": "strong_capture_actual_geometry_metrics_v5", "status": "MEASURED",
        "measurement_frame": "FINAL_FITTED_DEGRADED_RASTER_PIXEL", "severity": severity,
        "definition": "maximum_actual_line_chord_residual_divided_by_same_surface_median_normal_projected_spacing",
        "planned_target_staff_spaces": [low, high], "target_scope": "representative_actual_staff_span_not_every_fragment",
        "target_status": "WITHIN_ENGINEERING_TARGET" if low <= max(bows) <= high else "OUTSIDE_ENGINEERING_TARGET",
        "max_staff_bow_staff_spaces": max(bows), "median_staff_bow_staff_spaces": median(bows),
        "actual_staff_surface_count": len(rows), "surfaces": rows,
        "observed_local_scale_min_max": [min(all_scales), max(all_scales)],
        "observed_anisotropy_max": max(all_anisotropy),
        "observed_curvature_max_radians_per_pixel": max(all_curvature, default=0.),
        "clipped_staff_surface_count": sum(row["clipping"] != "NONE" for row in rows),
        "actual_notehead_sampled_span_min_px": min(spans, default=None),
        "symbol_size_scope": "forward_sampled_notehead_contour_axis_span_not_ink_visibility_or_general_glyph_bound",
        "not_human_readability_or_model_accuracy": True,
        "visible_staff_ink": "NOT_COMPUTED", "rendered_staff_contribution": "NOT_COMPUTED"}
