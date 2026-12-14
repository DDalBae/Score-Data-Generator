"""Independent portable validation of paper UV splines and actual effect maps.

No generator, renderer, resource loader or compiled extension is imported.
The portable implementation derives global derivative bounds from all control
differences, then checks transported source-owned note centers and array meanings.
"""
from __future__ import annotations
import math
from .contract import require

PAPER_ALGORITHM = "paper_uv_crumple_dried_liquid_v1"
PAPER_ROLES = ("surface_illumination_support", "liquid_effect_support", "ink_transmittance_support")


def paper_forward(mapping, x, y):
    """Portable source→capture point, independent of the generation evaluator."""
    if mapping.get("kind") in {"paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
        from .material_capture import material_forward
        return material_forward(mapping, x, y)
    mesh = mapping["surface"]
    w, h, z, projection = mesh["width"], mesh["height"], mesh["heights"], mesh["projection"]
    nx, ny = len(z[0]) - 1, len(z) - 1
    height = 0.
    if 0 <= x <= w and 0 <= y <= h:
        i, j = min(nx - 1, int(x / (w / nx))), min(ny - 1, int(y / (h / ny)))
        u, v = x / (w / nx) - i, y / (h / ny) - j
        def weights(t):
            return [(1 - t)**3 / 6, (4 - 6 * t**2 + 3 * t**3) / 6,
                (1 + 3 * t + 3 * t**2 - 3 * t**3) / 6, t**3 / 6]
        a, b = weights(u), weights(v)
        height = sum(a[col] * b[row] * z[min(ny, max(0, j + row - 1))][min(nx, max(0, i + col - 1))]
            for row in range(4) for col in range(4))
    p, q = mapping["perspective_x"], mapping["perspective_y"]
    corners = [(w * u / (1 + p * u + q * v), h * v / (1 + p * u + q * v)) for u in (-.5, .5) for v in (-.5, .5)]
    x0, x1 = min(a for a, _ in corners), max(a for a, _ in corners)
    y0, y1 = min(b for _, b in corners), max(b for _, b in corners)
    scale = min(w / (x1 - x0), h / (y1 - y0))
    u, v = x / w - .5, (y + projection * height) / h - .5
    d = 1 + p * u + q * v
    return (w / 2 + scale * (w * u / d - (x0 + x1) / 2), h / 2 + scale * (h * v / d - (y0 + y1) / 2))


def validate_paper_capture(capture, staff, arrays=None, valid=None):
    if capture.get("algorithm_id") in {"paper_uv_dried_fiber_material_v2", "paper_uv_deep_residual_material_v1"}:
        from .material_capture import validate_material_capture
        return validate_material_capture(capture, staff, arrays, valid)
    mapping = capture["transform"]
    require(capture.get("algorithm_id") == PAPER_ALGORITHM and mapping.get("kind") == "paper_uv_spline_capture_v1", "PAPER_POLICY")
    mesh = mapping["surface"]
    w, h = mesh["width"], mesh["height"]
    z, projection = mesh["heights"], mesh["projection"]
    require(type(w) is int and type(h) is int and min(w, h) >= 2 and [w, h] == [capture["width"], capture["height"]]
        == [mapping["width"], mapping["height"]], "PAPER_FRAME")
    require(type(z) in (list, tuple) and 4 <= len(z) <= 97 and type(z[0]) in (list, tuple) and 4 <= len(z[0]) <= 97
        and all(type(row) in (list, tuple) and len(row) == len(z[0]) for row in z), "PAPER_GRID")
    require(all(type(v) in (int, float) and math.isfinite(v) for row in z for v in row)
        and type(projection) in (int, float) and 0 <= projection <= .5, "PAPER_FINITE_HEIGHTS")
    nx, ny = len(z[0]) - 1, len(z) - 1
    require(all(z[j][i] == 0 for j in range(ny + 1) for i in range(nx + 1)
        if i in (0, 1, nx - 1, nx) or j in (0, 1, ny - 1, ny)), "PAPER_FIXED_C1_BOUNDARY")
    sx = max(abs(row[i + 1] - row[i]) / (w / nx) for row in z for i in range(nx))
    sy = max(abs(z[j + 1][i] - z[j][i]) / (h / ny) for j in range(ny) for i in range(nx + 1))
    require(projection * sy <= .36 and projection * sx <= .50, "PAPER_GLOBAL_SPLINE_MONOTONICITY")
    proof = mapping["proof"]
    require(proof == {"fixed_projected_x": True, "fixed_rectangle_boundary_and_C1_extension": True,
        "vertical_derivative_lower_bound": 1 - projection * sy,
        "global_nonoverlap": "continuous_strictly_monotone_vertical_fibers_with_fixed_endpoints",
        "derivative_authority": "nonnegative_bspline_basis_convex_hull_of_all_control_first_differences",
        "camera": "positive_denominator_homography_of_entire_paper_rectangle",
        "sampled_jacobians_are_admission_authority": False}, "PAPER_GLOBAL_PROOF")
    p, q = mapping["perspective_x"], mapping["perspective_y"]
    require(all(type(v) in (int, float) and math.isfinite(v) for v in (p, q)) and abs(p) + abs(q) <= .35, "PAPER_CAMERA_BOUND")
    corners = [(w * u / (1 + p * u + q * v), h * v / (1 + p * u + q * v)) for u in (-.5, .5) for v in (-.5, .5)]
    x0, x1 = min(x for x, _ in corners), max(x for x, _ in corners)
    y0, y1 = min(y for _, y in corners), max(y for _, y in corners)
    scale = min(w / (x1 - x0), h / (y1 - y0))
    require(mapping["fit_scale"] == scale and mapping["source_frame"] == "RASTER_PIXEL" and mapping["target_frame"] == "DEGRADED_RASTER_PIXEL"
        and mapping["globally_injective"] is True and mapping["self_occlusion"] == "NOT_SUPPORTED", "PAPER_MAP_DERIVED_FRAME")
    require(mapping["view"] == capture["view"] and mapping["view"] in {"raw_camera", "rectified_residual"}
        and (mapping["view"] != "rectified_residual" or p == q == 0), "PAPER_CAMERA_VIEW")

    minimum_d, maximum_d = 1 - (abs(p) + abs(q)) / 2, 1 + (abs(p) + abs(q)) / 2
    aa, bb, cc, dd = 1 + abs(q) / 2, w / h * abs(q) / 2, h / w * abs(p) / 2, 1 + abs(p) / 2
    norm2 = aa*aa + bb*bb + cc*cc + dd*dd
    camera_norm = math.sqrt((norm2 + math.sqrt(max(0., norm2**2 - 4 * (aa * dd - bb * cc)**2))) / 2) / minimum_d**2
    surface_norm = 1 + projection * math.hypot(sx, sy)
    upper = scale * camera_norm * surface_norm
    lower = scale / maximum_d**3 / camera_norm * (1 - projection * sy) / surface_norm
    xx = max(abs(row[i + 2] - 2 * row[i + 1] + row[i]) / (w / nx)**2 for row in z for i in range(nx - 1))
    yy = max(abs(z[j + 2][i] - 2 * z[j + 1][i] + z[j][i]) / (h / ny)**2 for j in range(ny - 1) for i in range(nx + 1))
    xy = max(abs(z[j + 1][i + 1] - z[j + 1][i] - z[j][i + 1] + z[j][i]) / ((w / nx) * (h / ny)) for j in range(ny) for i in range(nx))
    gradient_d = math.hypot(p / w, q / h)
    camera_hessian = scale * (2 * gradient_d / minimum_d**2 + math.hypot(w, h) * gradient_d**2 / minimum_d**3)
    curvature = camera_hessian * surface_norm**2 + scale * camera_norm * projection * math.sqrt(xx*xx + 2*xy*xy + yy*yy)
    require(all(math.isclose(mapping[key], value, rel_tol=1e-12, abs_tol=1e-12) for key, value in
        (("scale_upper_bound", upper), ("scale_lower_bound", lower), ("curvature_upper_bound", curvature))), "PAPER_DERIVED_GLOBAL_BOUNDS")
    require(mapping["surface_basis"] == "uniform_tensor_cubic_bspline_two_zero_boundary_control_rings"
        and mapping["normal_definition"] == "cross_product_of_actual_projected_xyz_spline_tangents", "PAPER_SURFACE_NORMAL_POLICY")
    for note in staff.get("notehead_staff_alignment", []):
        require("clean_center_px" in note and math.dist(paper_forward(mapping, *note["clean_center_px"]), note["center_px"]) <= 1e-6, "PAPER_NOTE_FORWARD_FRAME")
        require(math.dist(note["staff_coordinate"]["clean_point_px"], note["clean_center_px"]) <= 1e-6, "PAPER_NOTE_PULLBACK")
    require(set(capture.get("appearance_support", {})) == set(PAPER_ROLES)
        and capture.get("semantic_graph") == "UNCHANGED_AMODAL_SOURCE"
        and capture.get("visible_staff_ink_status") == capture.get("rendered_staff_contribution") == "NOT_COMPUTED"
        and capture.get("actual_occlusion") == "NONE_NON_SELF_OCCLUDING_SURFACE_AND_TRANSLUCENT_LIQUID", "PAPER_TARGET_MEANINGS")
    attenuation = capture["ink_attenuation"]
    require(type(attenuation) in (int, float) and 0 <= attenuation <= .6, "PAPER_INK_MATERIAL_BOUND")
    require(capture["supervision_disposition"] == ("AMODAL_CHALLENGE" if attenuation >= .35 else "AMODAL_WITH_APPEARANCE_EFFECTS"), "PAPER_SUPERVISION_DISPOSITION")
    if arrays is not None:
        import numpy as np
        require(set(arrays) == set(PAPER_ROLES) and valid is not None and valid.shape == (h, w), "PAPER_ARRAY_ROLES")
        for array in arrays.values():
            require(array.dtype == np.uint8 and array.shape == (h, w) and not np.any(array[~valid]), "PAPER_ARRAY_FRAME_AND_DOMAIN")
        transmission = arrays["ink_transmittance_support"]
        require(not np.any(transmission[valid] < math.floor(255 * (1 - attenuation))), "PAPER_INK_TRANSMITTANCE_BOUND")
        if attenuation == 0: require(np.all(transmission[valid] == 255), "PAPER_INK_PRESERVING_DEFAULT")
        if not capture["liquids"]: require(not np.any(arrays["liquid_effect_support"]), "PAPER_ABSENT_LIQUID_ARRAY")
        measured = capture.get("paper_geometry_quality", {}).get("liquid_support_pixels")
        if measured is not None: require(measured == int(np.count_nonzero(arrays["liquid_effect_support"])), "PAPER_SUPPORT_ACTUAL_COUNT")
    return {"status": "INDEPENDENTLY_VALIDATED", "spline_cell_count": nx * ny,
        "source_owned_note_centers": len(staff.get("notehead_staff_alignment", [])),
        "effect_roles": list(PAPER_ROLES), "sampling_valid_is_visibility": False}
