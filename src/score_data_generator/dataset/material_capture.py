"""Portable independent evaluator and global proof for dried-fiber paper.

Uses only stored controls and scalar arithmetic. No generator, native engine,
image package or material evaluator participates in graph validation.
"""
from __future__ import annotations
import math
import hashlib
from .contract import require

ALGORITHM = "paper_uv_dried_fiber_material_v2"
MAP_KIND = "paper_uv_projected_spline_capture_v2"
DEEP_ALGORITHM = "paper_uv_deep_residual_material_v1"
DEEP_MAP_KIND = "paper_uv_deep_residual_spline_v1"
ROLES = ("surface_illumination_support", "liquid_effect_support", "ink_transmittance_support")


def material_forward(mapping, x, y):
    mesh = mapping["surface"]
    w, h, z = mesh["width"], mesh["height"], mesh["heights"]
    nx, ny = len(z[0]) - 1, len(z) - 1
    height = 0.
    if 0 <= x <= w and 0 <= y <= h:
        i, j = min(nx - 1, int(x / (w / nx))), min(ny - 1, int(y / (h / ny)))
        u, v = x / (w / nx) - i, y / (h / ny) - j
        def basis(t): return [(1 - t)**3 / 6, (4 - 6*t*t + 3*t**3) / 6, (1 + 3*t + 3*t*t - 3*t**3) / 6, t**3 / 6]
        a, b = basis(u), basis(v)
        height = sum(a[col] * b[row] * z[min(ny, max(0, j + row - 1))][min(nx, max(0, i + col - 1))] for row in range(4) for col in range(4))
    px, py = mapping["projection_xy"]
    p, q = mapping["perspective_x"], mapping["perspective_y"]
    corners = [(w*a/(1+p*a+q*b), h*b/(1+p*a+q*b)) for a in (-.5, .5) for b in (-.5, .5)]
    x0, x1 = min(a for a, _ in corners), max(a for a, _ in corners)
    y0, y1 = min(b for _, b in corners), max(b for _, b in corners)
    scale = min(w/(x1-x0), h/(y1-y0))
    u, v = (x + px*height)/w-.5, (y + py*height)/h-.5
    d = 1+p*u+q*v
    return w/2+scale*(w*u/d-(x0+x1)/2), h/2+scale*(h*v/d-(y0+y1)/2)


def validate_material_capture(capture, staff, arrays=None, valid=None):
    mapping = capture["transform"]
    deep = capture.get("algorithm_id") == DEEP_ALGORITHM
    require((capture.get("algorithm_id"), capture.get("material_policy"), mapping.get("kind")) ==
        ((DEEP_ALGORITHM, "deep_residual_paper_v1", DEEP_MAP_KIND) if deep else
         (ALGORITHM, "dried_fiber_paper_v2", MAP_KIND)), "MATERIAL_POLICY")
    mesh = mapping["surface"]
    w, h, z = mesh["width"], mesh["height"], mesh["heights"]
    require(type(w) is int and type(h) is int and min(w,h) >= 2 and [w,h] == [capture["width"],capture["height"]] == [mapping["width"],mapping["height"]], "MATERIAL_FRAME")
    require(type(z) in (list,tuple) and 4 <= len(z) <= 193 and type(z[0]) in (list,tuple) and 4 <= len(z[0]) <= 193
        and all(type(row) in (list,tuple) and len(row) == len(z[0]) for row in z), "MATERIAL_GRID")
    require(all(type(v) in (int,float) and math.isfinite(v) for row in z for v in row) and mesh["projection"] == 0, "MATERIAL_HEIGHTS")
    nx, ny = len(z[0])-1, len(z)-1
    require(all(z[j][i] == 0 for j in range(ny+1) for i in range(nx+1) if i in (0,1,nx-1,nx) or j in (0,1,ny-1,ny)), "MATERIAL_FIXED_C1_BOUNDARY")
    projection = mapping["projection_xy"]
    require(type(projection) in (list,tuple) and len(projection) == 2 and all(type(v) in (int,float) and math.isfinite(v) for v in projection) and 0 < math.hypot(*projection) <= .5, "MATERIAL_PROJECTION")
    sx = max(abs(row[i+1]-row[i])/(w/nx) for row in z for i in range(nx))
    sy = max(abs(z[j+1][i]-z[j][i])/(h/ny) for j in range(ny) for i in range(nx+1))
    lipschitz = math.hypot(*projection)*math.hypot(sx,sy)
    require(lipschitz <= (.72 if deep else .32), "MATERIAL_GLOBAL_CONTRACTION")
    if deep:
        require(mapping.get("inverse") == "inverse_camera_then_monotone_rank_one_scalar_solve_residual_1e-10px"
            and capture.get("component_seed_domain") == ALGORITHM
            and capture.get("sampling_policy") == "cell_control_hull_with_global_inverse_pixel_footprint_halo_upward_gaussian_levels_v1",
            "DEEP_MATERIAL_INVERSE_SEED_CONTRACT")
    require(mapping["proof"] == {"fixed_rectangle_boundary_and_C1_extension": True,
        "displacement_lipschitz_upper_bound": lipschitz,
        "global_nonoverlap": "identity_plus_strict_contraction_flat_extension_fixed_rectangle_boundary",
        "derivative_authority": "nonnegative_bspline_basis_convex_hull_of_all_control_first_differences",
        "camera": "positive_denominator_homography_of_entire_paper_rectangle",
        "sampled_jacobians_are_admission_authority": False}, "MATERIAL_GLOBAL_PROOF")
    p, q = mapping["perspective_x"], mapping["perspective_y"]
    require(all(type(v) in (int,float) and math.isfinite(v) for v in (p,q)) and abs(p)+abs(q) <= .35, "MATERIAL_CAMERA_BOUND")
    corners = [(w*a/(1+p*a+q*b), h*b/(1+p*a+q*b)) for a in (-.5,.5) for b in (-.5,.5)]
    scale = min(w/(max(a for a,_ in corners)-min(a for a,_ in corners)), h/(max(b for _,b in corners)-min(b for _,b in corners)))
    require(mapping["fit_scale"] == scale and mapping["source_frame"] == "RASTER_PIXEL" and mapping["target_frame"] == "DEGRADED_RASTER_PIXEL"
        and mapping["globally_injective"] is True and mapping["self_occlusion"] == "NOT_SUPPORTED", "MATERIAL_DERIVED_FRAME")
    require(mapping["view"] == capture["view"] and mapping["view"] in {"raw_camera","rectified_residual"} and (mapping["view"] != "rectified_residual" or p == q == 0), "MATERIAL_CAMERA_VIEW")
    dmin, dmax = 1-(abs(p)+abs(q))/2, 1+(abs(p)+abs(q))/2
    aa, bb, cc, dd = 1+abs(q)/2, w/h*abs(q)/2, h/w*abs(p)/2, 1+abs(p)/2
    norm2 = aa*aa+bb*bb+cc*cc+dd*dd
    camera_norm = math.sqrt((norm2+math.sqrt(max(0.,norm2**2-4*(aa*dd-bb*cc)**2)))/2)/dmin**2
    upper, lower = scale*camera_norm*(1+lipschitz), scale/dmax**3/camera_norm*(1-lipschitz)
    xx = max(abs(row[i+2]-2*row[i+1]+row[i])/(w/nx)**2 for row in z for i in range(nx-1))
    yy = max(abs(z[j+2][i]-2*z[j+1][i]+z[j][i])/(h/ny)**2 for j in range(ny-1) for i in range(nx+1))
    xy = max(abs(z[j+1][i+1]-z[j+1][i]-z[j][i+1]+z[j][i])/((w/nx)*(h/ny)) for j in range(ny) for i in range(nx))
    gd = math.hypot(p/w,q/h)
    camera_hessian = scale*(2*gd/dmin**2+math.hypot(w,h)*gd**2/dmin**3)
    curvature = camera_hessian*(1+lipschitz)**2+scale*camera_norm*math.hypot(*projection)*math.sqrt(xx*xx+2*xy*xy+yy*yy)
    require(all(math.isclose(mapping[key],value,rel_tol=1e-12,abs_tol=1e-12) for key,value in (("scale_upper_bound",upper),("scale_lower_bound",lower),("curvature_upper_bound",curvature))), "MATERIAL_DERIVED_BOUNDS")
    require(mapping["surface_basis"] == "uniform_tensor_cubic_bspline_two_zero_boundary_control_rings" and mapping["normal_definition"] == "cross_product_of_actual_projected_xyz_spline_tangents", "MATERIAL_NORMAL_POLICY")
    require(mapping["geometry_unchanged"] is (not any(v for row in z for v in row) and p == q == 0), "MATERIAL_IDENTITY_CLAIM")
    for note in staff.get("notehead_staff_alignment",[]):
        require("clean_center_px" in note and math.dist(material_forward(mapping,*note["clean_center_px"]),note["center_px"]) <= 1e-6, "MATERIAL_NOTE_FORWARD")
        require(math.dist(note["staff_coordinate"]["clean_point_px"],note["clean_center_px"]) <= 1e-6, "MATERIAL_NOTE_PULLBACK")
    require(capture.get("appearance_support") == {
        "surface_illumination_support": "uint8_abs_gain_minus_one_over_point42_diagnostic",
        "liquid_effect_support": "uint8_union_of_source_uv_liquid_opacity_same_inverse_resampling",
        "ink_transmittance_support": "uint8_fraction_of_source_ink_contrast_retained_by_print_material_before_illumination_zero_outside_domain"}, "MATERIAL_ARRAY_MEANINGS")
    require(capture.get("semantic_graph") == "UNCHANGED_AMODAL_SOURCE" and capture.get("visible_staff_ink_status") == capture.get("rendered_staff_contribution") == "NOT_COMPUTED"
        and capture.get("actual_occlusion") == "NONE_NON_SELF_OCCLUDING_SURFACE_AND_TRANSLUCENT_LIQUID", "MATERIAL_AMODAL_VISIBILITY")
    attenuation = capture["ink_attenuation"]
    require(type(attenuation) in (int,float) and math.isfinite(attenuation) and 0 <= attenuation <= .6, "MATERIAL_INK_BOUND")
    require(capture["supervision_disposition"] == ("AMODAL_CHALLENGE" if attenuation >= .35 else "AMODAL_WITH_APPEARANCE_EFFECTS"), "MATERIAL_SUPERVISION")
    params = capture["parameters"]["paper_surface_and_liquid"]
    require(params["paper_color_compositing"] == "linear_sRGB_reflectance_multiplicative_pigment_then_surface_irradiance"
        and params["paper_effect_frame"] == "SOURCE_PAPER_UV_THEN_SAME_CAMERA_MAP" and params["sensor_overlay"] is False, "MATERIAL_FRAME_COLOR_SPACE")
    declared, instances = capture["liquids"], params["liquids"]
    require(type(declared) in (list,tuple) and len(declared) <= 8 and type(instances) is list and len(instances) == len(declared), "MATERIAL_LIQUID_INSTANCES")
    levels = {"strong":1.,"dramatic":1.} if deep else {"low":.38,"medium":.70,"challenge":1.}
    require(capture["severity"] in levels and type(capture["strength"]) in (int,float)
        and math.isfinite(capture["strength"]) and 0 <= capture["strength"] <= 1, "MATERIAL_STRENGTH")
    amount = capture["strength"] * levels[capture["severity"]]
    if deep:
        design = capture.get("surface_design", {})
        require(capture.get("preset") == "crumpled_flattened"
            and design.get("reference_profile") == "dried_fiber_paper_v2:challenge"
            and design.get("physical_height_gain") == {"strong":1.7,"dramatic":2.3}[capture["severity"]]
            and design.get("geometry_budget") == "global_displacement_lipschitz_le_point72"
            and design.get("appearance_strength_independent_of_height_gain") is True, "DEEP_MATERIAL_PROFILE")
    for index,(row,instance) in enumerate(zip(declared,instances,strict=True)):
        require(type(row) is dict and {"effect","strength","coverage","color_rgb","morphology"} <= set(row)
            <= {"effect","strength","coverage","color_rgb","morphology","center_uv","seed"}, "MATERIAL_LIQUID_FIELDS")
        effect = row["effect"]
        require(effect in {"coffee_ring","coffee_spill","liquid_splash","water_tide","liquid_drip"}
            and all(type(row[k]) in (int,float) and math.isfinite(row[k]) for k in ("strength","coverage"))
            and 0 <= row["strength"] <= 1 and .002 <= row["coverage"] <= .6, "MATERIAL_LIQUID_BOUNDS")
        choices = {"coffee_ring":{"cup_contact","drop_rim"},"liquid_splash":{"impact","droplets"}}
        require(row["morphology"] in choices.get(effect,{"coalesced"}), "MATERIAL_LIQUID_MORPHOLOGY")
        color = row["color_rgb"]
        require(type(color) in (list,tuple) and len(color) == 3 and all(type(v) is int and 40 <= v <= 245 for v in color), "MATERIAL_LIQUID_COLOR")
        require(type(instance) is dict and all(instance.get(k) == v for k,v in row.items()), "MATERIAL_LIQUID_PARAMETER_BINDING")
        seed = row.get("seed", int.from_bytes(hashlib.sha256(f"{ALGORITHM}:{capture['seed']}:liquid:{index}:{effect}".encode()).digest()[:8],"big"))
        center = instance["center_uv"]
        require(type(seed) is int and 0 <= seed < 2**64 and instance["seed"] == seed and instance["instance_index"] == index
            and type(center) in (list,tuple) and len(center) == 2 and all(type(v) in (int,float) and math.isfinite(v) and 0 <= v <= 1 for v in center), "MATERIAL_INSTANCE_SEED_CENTER")
        require(instance["page_aspect"] == h/w and math.isclose(instance["radius_page_width"],math.sqrt(row["coverage"]*h/w/math.pi),rel_tol=1e-12)
            and instance["opacity_scale"] == amount*row["strength"]*(.60 if effect == "water_tide" else 1.38), "MATERIAL_INSTANCE_SIZE_CONCENTRATION")
    observations = params["source_uv_observations"]
    require(set(observations) == {r["effect"] for r in declared}, "MATERIAL_OBSERVATION_EFFECTS")
    for effect,row in observations.items():
        count = sum(r["effect"] == effect for r in declared)
        require(row.get("instance_count") == count and all(type(row.get(k)) is int for k in ("support_pixels","source_ink_pixels_lt192"))
            and 0 <= row["source_ink_pixels_lt192"] <= row["support_pixels"] <= w*h*count, "MATERIAL_OBSERVATION_COUNTS")
    if arrays is not None:
        import numpy as np
        require(set(arrays) == set(ROLES) and valid is not None and valid.shape == (h,w), "MATERIAL_ARRAY_ROLES")
        for array in arrays.values(): require(array.dtype == np.uint8 and array.shape == (h,w) and not np.any(array[~valid]), "MATERIAL_ARRAY_DOMAIN")
        transmission = arrays["ink_transmittance_support"]
        require(not np.any(transmission[valid] < math.floor(255*(1-attenuation))), "MATERIAL_TRANSMITTANCE_BOUND")
        if attenuation == 0: require(np.all(transmission[valid] == 255), "MATERIAL_INK_PRESERVING")
        if not capture["liquids"]: require(not np.any(arrays["liquid_effect_support"]), "MATERIAL_ABSENT_LIQUID")
        count = capture.get("paper_geometry_quality",{}).get("liquid_support_pixels")
        if count is not None: require(count == int(np.count_nonzero(arrays["liquid_effect_support"])), "MATERIAL_ACTUAL_SUPPORT")
    return {"status":"INDEPENDENTLY_VALIDATED", "spline_cell_count":nx*ny, "source_owned_note_centers":len(staff.get("notehead_staff_alignment",[])), "effect_roles":list(ROLES), "sampling_valid_is_visibility":False}
