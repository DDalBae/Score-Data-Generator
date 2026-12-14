"""Capture-aware latent staff; transported semantic steps and metric frames differ."""
from __future__ import annotations

import copy
import math
from dataclasses import fields
from statistics import median

from score_data_generator.geometry.curves import sample_polyline, tangent_at_x, transform_polyline, y_at_x
from score_data_generator.geometry.staff import StaffSurface, staff_coordinate


def pullback_staff_coordinate(clean_truth: dict, surface_id: str, capture_map, point) -> dict:
    """Evaluate the original finite staff frame, never nearest warped distance."""
    rows = [row for row in clean_truth["surfaces"] if row["surface_id"] == surface_id]
    if len(rows) != 1:
        raise ValueError("CAPTURE_STAFF_UNKNOWN_OR_AMBIGUOUS_SURFACE")
    clean_point = capture_map.inverse(*point)
    surface = StaffSurface(**{field.name: rows[0][field.name] for field in fields(StaffSurface)})
    coordinate = staff_coordinate(surface, clean_point, stationary_endpoints_only=True)
    return {"status": "INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME", "clean_point_px": clean_point,
        "coordinate": coordinate, "not_nearest_warped_curve_coordinate": True,
        "source_finite_domain_preserved": True}


def _surface(row: dict, capture_map, max_step: float) -> dict:
    result = copy.deepcopy(row)
    center, lines = row["centerline_px"], row["ordered_line_curves_px"]
    declared = len(lines) == 1 and row.get("spacing_status") == "NATIVE_DECLARED_UNIT"
    if not row["local_spacing_px"] or len(lines) < 2 and not declared:
        raise ValueError("CAPTURE_STAFF_REQUIRES_MEASURED_MULTI_LINE_SURFACE")
    adaptive = getattr(capture_map, "sample_source_polyline", None)
    clean_centers = adaptive(center, max_step=max_step) if adaptive else sample_polyline(center, max_step)
    transformed = [capture_map.forward(*point) for point in clean_centers]
    result["centerline_px"] = transformed
    result["ordered_line_curves_px"] = [tuple(capture_map.forward(*p) for p in adaptive(line, max_step=max_step))
        if adaptive else transform_polyline(line, capture_map.forward, max_step=max_step) for line in lines]
    metrics = []
    for (x, y), target in zip(clean_centers, transformed):
        tx, ty = tangent_at_x(center, x)
        (a, b), (c, d) = capture_map.jacobian(x, y)
        vx, vy = a * tx + b * ty, c * tx + d * ty
        length = math.hypot(vx, vy)
        if length <= 0:
            raise ValueError("CAPTURE_STAFF_DEGENERATE_TANGENT")
        tangent, normal = (vx / length, vy / length), (-vy / length, vx / length)
        correspondences = [capture_map.forward(x, y_at_x(line, x)) for line in lines]
        spacings = [sum((q[i] - p[i]) * normal[i] for i in (0, 1))
                    for p, q in zip(correspondences, correspondences[1:])]
        if declared:
            spacing = y_at_x(row["local_spacing_px"], x)
            # Transport a declared normal vector through the actual Jacobian;
            # do not invent a second physical staff line.
            nx, ny = -ty * spacing, tx * spacing
            spacings = [(a * nx + b * ny) * normal[0] + (c * nx + d * ny) * normal[1]]
        if min(spacings) <= 0:
            raise ValueError("CAPTURE_STAFF_LINE_ORDER_OR_SPACING_INVALID")
        metrics.append({"clean_parameter_x": x, "center_px": target, "tangent_unit": tangent,
            "normal_below_unit": normal, "normal_projected_spacing_px": median(spacings)})
    result["metric_frames_px"] = metrics
    # These compatibility tuples are target-x samples of explicit metric frames,
    # not the domain used to infer a semantic staff step.
    result["local_spacing_px"] = [(row["center_px"][0], row["normal_projected_spacing_px"]) for row in metrics]
    result["local_direction_unit"] = [(row["center_px"][0], *row["tangent_unit"]) for row in metrics]
    result["spacing_basis"] = "jacobian_transport_of_native_declared_unit" if declared else "normal_projection_of_forward_corresponding_actual_line_points"
    result["coordinate_domain"] = "inverse_pullback_of_finite_clean_staff_tube"
    result["source_coordinate_domain"] = {"frame": "CLEAN_PX", "valid_x": row["valid_x"],
        "valid_normal_distance_px": row["valid_normal_distance_px"]}
    result["valid_x_frame"] = "CLEAN_PX_INVERSE_PULLBACK_ONLY"
    result["valid_normal_distance_frame"] = "CLEAN_PX_INVERSE_PULLBACK_ONLY"
    result["nearest_warped_curve_coordinate"] = "NOT_COMPUTED"
    points = [point for line in result["ordered_line_curves_px"] for point in line]
    from score_data_generator.geometry.capture_transport import transport_error_bound
    error = transport_error_bound(capture_map, max_step)
    box = [min(p[0] for p in points) - error, min(p[1] for p in points) - error,
        max(p[0] for p in points) + error, max(p[1] for p in points) + error]
    result["warped_geometry_bbox_px"] = box
    result["approximation"] = {"max_clean_segment_px": max_step, "max_error_px": error}
    if adaptive:
        result["approximation"]["method"] = "strong_adaptive_forward_staff_with_analytic_remainder_bound"
        if getattr(capture_map, "kind", None) in {"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
            result["approximation"]["method"] = "spline_control_second_difference_global_remainder_bound"
        if hasattr(capture_map, "transport_method"):
            result["approximation"]["method"] = capture_map.transport_method
            result["approximation"]["max_clean_segment_px"] = None
            result["approximation"]["requested_max_step_px"] = max_step
    result["page_clipping"] = "NONE" if (0 <= box[0] <= box[2] <= capture_map.width
        and 0 <= box[1] <= box[3] <= capture_map.height) else "CLIPPED"
    return result


def warp_staff_truth_v3(truth: dict, capture_map, *, max_step: float = 2.0) -> dict:
    """Forward all staff/ledger geometry while retaining unchanged pitch checks."""
    from score_data_generator.geometry.capture_transport import warp_capture_geometry

    if truth.get("latent_geometry_status") != "FINAL_SVG_DERIVED" or not 0 < max_step <= 4:
        raise ValueError("CAPTURE_STAFF_INVALID_SOURCE_OR_SAMPLING")
    if list(truth["frames"]["raster_size"]) != [getattr(capture_map, "source_width", capture_map.width),
                                                getattr(capture_map, "source_height", capture_map.height)]:
        raise ValueError("CAPTURE_STAFF_IMAGE_FRAME_MISMATCH")
    result = copy.deepcopy(truth)
    result.update(schema_version="omr_staff_truth_core_v3", coordinate_space="DEGRADED_RASTER_PIXEL",
        latent_geometry_status="FORWARD_TRANSFORMED_FINAL_SVG_GEOMETRY",
        clean_to_degraded_frame=capture_map.as_mapping(), visible_staff_ink={"status": "NOT_COMPUTED"})
    result["frames"]["target_space"] = "CLEAN_RASTER_PIXEL"
    result["frames"]["scope"] = "original_svg_to_clean_frame_capture_mapping_is_separate"
    result["surfaces"] = [_surface(row, capture_map, max_step) for row in truth["surfaces"]]
    for row in (*result.get("notehead_staff_alignment", ()),
                *result.get("cue_notehead_staff_alignment", ()),
                *result.get("ossia_notehead_staff_alignment", ())):
        clean = row["center_px"]
        row["clean_center_px"] = clean
        row["center_px"] = capture_map.forward(*clean)
        recovered = capture_map.inverse(*row["center_px"])
        if math.dist(clean, recovered) > 1e-6:
            raise ValueError("CAPTURE_STAFF_NOTEHEAD_ROUNDTRIP_FAILED")
        row["clean_staff_coordinate"] = row["staff_coordinate"]
        row["staff_coordinate"] = {"status": "INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME",
            "clean_point_px": recovered, "coordinate": row["clean_staff_coordinate"],
            "not_nearest_warped_curve_coordinate": True, "source_finite_domain_preserved": True}
        row["tablature_geometry_frame" if row.get("notation_kind") == "tablature_fret" else "unpitched_geometry_frame" if row.get("sound_kind") == "unpitched" else "pitch_geometry_frame"] = "inverse_pullback_to_verified_clean_notehead"
        row["page_clipping"] = "NONE" if capture_map.source_valid(*row["center_px"]) else "OUTSIDE_SAMPLING_DOMAIN"
        if "ownership_geometry" in row:
            row["ownership_geometry_frame"] = "verified_clean_source_ownership_inverse_pullback"
    for ledger in (result.get("ledger_alignment"), result.get("cue_ledger_alignment"), result.get("ossia_ledger_alignment")):
        if ledger is None:
            continue
        ledger.update(coordinate_space="DEGRADED_PX", staff_step_frame="inverse_pullback_to_verified_clean_staff")
        for row in ledger["unique_ink"]:
            row["geometry"] = warp_capture_geometry(row["geometry"], capture_map, max_step=max_step)
            if "x_extent_px" in row:
                row["clean_x_extent_px"] = row.pop("x_extent_px")
            row["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
        for row in (*ledger["note_links"], *ledger.get("rest_links", ())):
            row["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
    for row in result.get("register_domains", ()):
        row["radius_frame"] = "CLEAN_PX_INVERSE_PULLBACK_ONLY"
    result["register_domain_frame"] = "inverse_pullback_of_finite_clean_staff_tube"
    return result
