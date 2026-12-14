"""Forward staff truth with analytic sine-shear tangent and spacing updates."""

from __future__ import annotations

import copy
import math
from typing import Any, Mapping

from score_data_generator.degradation.aligned import SmoothPageWarp
from score_data_generator.geometry.curves import tangent_at_x, transform_polyline, y_at_x


def warp_staff_truth(truth: Mapping[str, Any], warp: SmoothPageWarp, *, max_step: float) -> dict[str, Any]:
    result = copy.deepcopy(dict(truth))
    result["coordinate_space"] = "DEGRADED_RASTER_PIXEL"
    result["latent_geometry_status"] = "FORWARD_TRANSFORMED_FINAL_SVG_GEOMETRY"
    result["clean_to_degraded_frame"] = warp.as_mapping()
    result["frames"]["target_space"] = "CLEAN_RASTER_PIXEL"
    bound = abs(warp.amplitude_px) * (2 * math.pi / warp.width) ** 2
    for surface in result["surfaces"]:
        clean_center = surface["centerline_px"]
        clean_spacing = surface["local_spacing_px"]
        if not clean_spacing:
            raise ValueError("warp requires measured multi-line staff spacing")
        surface["ordered_line_curves_px"] = [
            transform_polyline(curve, warp.forward, max_step=max_step)
            for curve in surface["ordered_line_curves_px"]
        ]
        centers = transform_polyline(clean_center, warp.forward, max_step=max_step)
        surface["centerline_px"] = centers
        directions, spacings = [], []
        for x, _ in centers:
            tx, ty = tangent_at_x(clean_center, x)
            slope = warp.amplitude_px * 2 * math.pi / warp.width * math.cos(2 * math.pi * x / warp.width + warp.phase_radians)
            new_length = math.hypot(tx, ty + slope * tx)
            direction = (tx / new_length, (ty + slope * tx) / new_length)
            directions.append((x, *direction))
            spacings.append((x, y_at_x(clean_spacing, x) / new_length))
        surface["local_direction_unit"] = directions
        surface["local_spacing_px"] = spacings
        surface["spacing_basis"] = "analytic_normal_projection_of_forward_corresponding_lines"
        surface["max_warp_curvature_bound_px_inverse"] = bound
        surface["coordinate_domain"] = "inverse_pullback_of_finite_clean_staff_tube"
        surface["nearest_warped_curve_coordinate"] = "NOT_COMPUTED"
        points = [point for curve in surface["ordered_line_curves_px"] for point in curve]
        margin = bound * max_step**2 / 8
        box = [min(x for x, _ in points) - margin, min(y for _, y in points) - margin,
               max(x for x, _ in points) + margin, max(y for _, y in points) + margin]
        surface["warped_geometry_bbox_px"] = box
        outside = box[2] < 0 or box[3] < 0 or box[0] > warp.width or box[1] > warp.height
        clipped = box[0] < 0 or box[1] < 0 or box[2] > warp.width or box[3] > warp.height
        surface["page_clipping"] = "OUTSIDE_PAGE" if outside else "CLIPPED" if clipped else "NONE"
    for row in result.get("notehead_staff_alignment", []):
        clean_point = row["center_px"]
        row["clean_center_px"] = clean_point
        row["center_px"] = warp.forward(*clean_point)
        row["clean_staff_coordinate"] = row.get("staff_coordinate")
        row["staff_coordinate"] = {
            "status": "INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME",
            "clean_point_px": warp.inverse(*row["center_px"]),
            "coordinate": row["clean_staff_coordinate"],
            "not_nearest_warped_curve_coordinate": True,
        }
        row["pitch_geometry_frame"] = "inverse_pullback_to_verified_clean_notehead"
        x, y = row["center_px"]
        row["page_clipping"] = "NONE" if 0 <= x <= warp.width and 0 <= y <= warp.height else "OUTSIDE_PAGE"
    if "ledger_alignment" in result:
        from score_data_generator.degradation.geometry_v1 import warp_geometry

        ledger = result["ledger_alignment"]
        ledger["coordinate_space"] = "DEGRADED_PX"
        ledger["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
        for row in ledger["unique_ink"]:
            row["geometry"] = warp_geometry(row["geometry"], warp, max_step=max_step)
            row["clean_x_extent_px"] = row.pop("x_extent_px")
            row["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
        for row in ledger["note_links"]:
            row["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
        for row in ledger.get("rest_links", ()):
            row["staff_step_frame"] = "inverse_pullback_to_verified_clean_staff"
        result["register_domain_frame"] = "inverse_pullback_of_finite_clean_staff_tube"
    result["visible_staff_ink"] = {"status": "NOT_COMPUTED"}
    return result
