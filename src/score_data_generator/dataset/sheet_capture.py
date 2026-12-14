"""Portable single-leaf world geometry and source-paper material validation.

Only shared scalar geometry/policy owners load for metadata. Raster diagnostics
describe material support and sampling domains, never reconstructed visible ink.
"""
from __future__ import annotations
import math

from score_data_generator.geometry.sheet_map import SheetMap
from score_data_generator.geometry.sheet_construction import build_sheet_surface
from score_data_generator.geometry.sheet_camera import single_leaf_camera
from score_data_generator.geometry.sheet_policy import normalize_sheet_policy
from score_data_generator.materials.policy import SHEET_ARRAY_ROLES, SHEET_CAPTURE_ROLES, normalize_sheet_material
from score_data_generator.materials.plan import plan_sheet_liquids
from .contract import canonical_digest, require

SHEET_ALGORITHM = "world_triangle_sheet_capture_v1"
SHEET_SAMPLING_POLICY = "triangle_projective_directional_pixel_quadrature_v1"


def validate_sheet_request(capture, slot):
    """Bind exact normalized public intent without importing the spec compiler."""
    require(capture.get("sheet") == normalize_sheet_policy(slot["preset"], slot.get("sheet"), slot["severity"])
        and capture.get("material") == normalize_sheet_material(slot.get("material")), "SHEET_REQUEST_BINDING")


def _observations(receipt, plans, size):
    observed = receipt["source_uv_observations"]
    require(type(observed) is dict and set(observed) == {"union_support_pixels", "union_support_fraction",
        "union_source_ink_pixels_lt192", "instances", "union_definition"}, "SHEET_OBSERVATION_SCHEMA")
    total = size[0] * size[1]
    count = observed["union_support_pixels"]
    require(type(count) is int and 0 <= count <= total
        and observed["union_support_fraction"] == count / total
        and type(observed["union_source_ink_pixels_lt192"]) is int
        and 0 <= observed["union_source_ink_pixels_lt192"] <= count, "SHEET_SOURCE_UNION_COUNTS")
    instances = observed["instances"]
    require(len(instances) == len(plans), "SHEET_SOURCE_INSTANCE_COUNT")
    for index, (row, plan) in enumerate(zip(instances, plans, strict=True)):
        require(type(row) is dict and set(row) == {"instance_index", "effect", "support_pixels",
            "source_ink_pixels_lt192", "pigment_support_pixels", "maximum_pigment_opacity"}, "SHEET_INSTANCE_OBSERVATION_SCHEMA")
        require(row["instance_index"] == index and row["effect"] == plan["effect"]
            and all(type(row[k]) is int for k in ("support_pixels", "source_ink_pixels_lt192", "pigment_support_pixels"))
            and 0 <= row["source_ink_pixels_lt192"] <= row["support_pixels"] <= count
            and 0 <= row["pigment_support_pixels"] <= row["support_pixels"]
            and type(row["maximum_pigment_opacity"]) in (int, float)
            and 0 <= row["maximum_pigment_opacity"] <= plan["concentration"], "SHEET_SOURCE_INSTANCE_OBSERVATIONS")
    require(count <= sum(row["support_pixels"] for row in instances)
        and observed["union_definition"] == "single_boolean_union_of_geometric_support_gt_1_over_255_not_sum_of_instances",
        "SHEET_UNION_MEANING")


def validate_sheet_material_receipt(receipt, policy, surface, *, seed, camera):
    """Common scalar receipt reconstruction for a standalone leaf or placed scene leaf."""
    require(type(receipt) is dict and set(receipt) == {"policy", "seed", "liquids", "source_raster_size",
        "source_uv_observations", "appearance_roles", "light_direction_world", "camera_position_mm",
        "observed_diffuse_gain_range", "physical_scope", "flow_conservation", "ink_bleeding", "visible_glyph_ink",
        "coverage_definition", "material_frame"}, "SHEET_MATERIAL_RECEIPT_SCHEMA")
    material = normalize_sheet_material(policy)
    source_size = [surface.source_width, surface.source_height]
    plans = plan_sheet_liquids(material, surface, seed)
    require(material == policy and receipt["policy"] == material and receipt["seed"] == seed
        and receipt["source_raster_size"] == source_size and canonical_digest(receipt["liquids"]) == canonical_digest(plans),
        "SHEET_SOURCE_MATERIAL_PLAN")
    require(receipt["appearance_roles"] == SHEET_ARRAY_ROLES, "SHEET_APPEARANCE_MEANINGS")
    _observations(receipt, plans, source_size)
    light = receipt["light_direction_world"]
    require(type(light) is list and len(light) == 3 and all(type(v) in (int, float) and math.isfinite(v) for v in light)
        and abs(math.hypot(*light) - 1) <= 1e-12
        and all(abs(a - b) <= 1e-12 for a, b in zip(light, material["light_direction_world"], strict=True))
        and receipt["camera_position_mm"] == list(camera.position_mm()), "SHEET_WORLD_LIGHT_CAMERA")
    require(receipt["material_frame"] == "SOURCE_PAPER_UV_BEFORE_SHARED_SHEET_CAMERA_SAMPLER"
        and all(receipt[k] == "NOT_COMPUTED" for k in ("flow_conservation", "ink_bleeding", "visible_glyph_ink")),
        "SHEET_MATERIAL_SCOPE")
    require(receipt["physical_scope"] == "procedural_connected_pigment_and_metric_downhill_path_with_actual_normal_diffuse_and_bounded_Blinn_wet_reflection_not_calibrated_fluid"
        and receipt["coverage_definition"] == "requested_nominal_disc_area_separate_from_actual_union_after_morphology_transport_and_clipping",
        "SHEET_MATERIAL_PHYSICAL_SCOPE")
    gains = receipt["observed_diffuse_gain_range"]
    denominator = .55 + .45 * max(light[2], 0.)
    require(type(gains) is list and len(gains) == 2 and all(type(v) in (int, float) and math.isfinite(v) for v in gains)
        and .55 / denominator - 1e-12 <= gains[0] <= gains[1] <= 1 / denominator + 1e-12, "SHEET_DIFFUSE_OBSERVATION_BOUNDS")


def validate_sheet_capture(capture, staff):
    require(capture.get("algorithm_id") == SHEET_ALGORITHM, "SHEET_CAPTURE_POLICY")
    transform = SheetMap.from_mapping(capture["transform"])
    source_size = [transform.source_width, transform.source_height]
    target_size = [transform.width, transform.height]
    require([capture["width"], capture["height"]] == capture["source_frame_size"] == source_size
        and capture["target_frame_size"] == target_size, "SHEET_CAPTURE_FRAMES")
    require(staff["frames"]["raster_size"] == source_size and staff["coordinate_space"] == "DEGRADED_RASTER_PIXEL"
        and canonical_digest(staff["clean_to_degraded_frame"]) == canonical_digest(capture["transform"]), "SHEET_STAFF_SOURCE_TARGET_FRAMES")
    policy = normalize_sheet_policy(capture["preset"], capture["sheet"], capture["severity"])
    material = normalize_sheet_material(capture["material"])
    require(policy == capture["sheet"] and material == capture["material"]
        and [policy["width_mm"], policy["height_mm"]] == [transform.surface.width_mm, transform.surface.height_mm],
        "SHEET_NORMALIZED_POLICY")
    expected_surface = build_sheet_surface(capture["preset"], *source_size,
        severity=capture["severity"], seed=capture["seed"], sheet=policy)
    require(canonical_digest(expected_surface.as_mapping()) == canonical_digest(transform.surface.as_mapping())
        and single_leaf_camera(expected_surface).as_mapping() == transform.camera.as_mapping(), "SHEET_ACTUAL_REQUEST_GEOMETRY")
    validate_sheet_material_receipt(capture["material_parameters"], material, transform.surface,
        seed=capture["seed"], camera=transform.camera)
    require(capture["appearance_support"] == SHEET_CAPTURE_ROLES, "SHEET_APPEARANCE_MEANINGS")
    require(capture["sampling_policy"] == capture["interpolation"] == SHEET_SAMPLING_POLICY
        and capture["sampling_context_key"] == canonical_digest({"map": capture["transform"], "sampling_policy": SHEET_SAMPLING_POLICY}),
        "SHEET_SAMPLING_BINDING")
    require(capture["sampling_valid_mask"] == "inverse_source_sampling_defined_at_pixel_center_not_ink_not_occlusion"
        and capture["actual_occlusion"] == "NONE_GLOBALLY_INJECTIVE_SINGLE_LEAF"
        and capture["semantic_graph"] == "UNCHANGED_AMODAL_SOURCE"
        and capture["visible_staff_ink_status"] == capture["rendered_staff_contribution"] == capture["exact_visible_glyph_ink"] == "NOT_COMPUTED",
        "SHEET_AMODAL_SCOPE")
    require(capture["family"] == capture["observed_effects"] == [capture["preset"], *(r["effect"] for r in material["liquids"])]
        and capture["geometry_material_independent"] is True, "SHEET_EFFECT_MEMBERSHIP")
    for note in staff.get("notehead_staff_alignment", []):
        clean = note["clean_center_px"]
        require(math.dist(transform.forward(*clean), note["center_px"]) <= 1e-6
            and math.dist(clean, note["staff_coordinate"]["clean_point_px"]) <= 1e-6, "SHEET_NOTE_FORWARD_PULLBACK")
    return {"status": "INDEPENDENTLY_VALIDATED", "triangle_count": len(transform.surface.triangle_indices),
        "source_owned_note_centers": len(staff.get("notehead_staff_alignment", [])),
        "effect_roles": list(SHEET_CAPTURE_ROLES), "sampling_valid_is_visibility": False,
        "source_support_counts": "BOUNDS_CHECKED_NOT_RECONSTRUCTED_FROM_VISIBLE_INK"}


def _center_domain(boundary, width, height):
    """Even/odd scanline domain of the certified simple projected boundary."""
    import numpy as np
    result = np.zeros((height, width), dtype=bool)
    for row in range(height):
        y, cuts, on_edge = row + .5, [], []
        for a, b in zip(boundary, boundary[1:]):
            if (a[1] > y) != (b[1] > y):
                cuts.append(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]))
            elif a[1] == b[1] == y:
                on_edge.append(sorted((a[0], b[0])))
        cuts.sort()
        require(len(cuts) % 2 == 0, "SHEET_BOUNDARY_SCANLINE")
        for lo, hi in [*zip(cuts[::2], cuts[1::2]), *on_edge]:
            start, stop = max(0, math.ceil(lo - .5 - 1e-10)), min(width, math.floor(hi - .5 + 1e-10) + 1)
            result[row, start:stop] = True
    return result


def validate_sheet_arrays(capture, arrays, valid):
    import numpy as np
    w, h = capture["target_frame_size"]
    require(set(arrays) == set(SHEET_CAPTURE_ROLES) and valid is not None and valid.shape == (h, w), "SHEET_ARRAY_ROLES")
    for array in arrays.values():
        require(array.dtype == np.uint8 and array.shape == (h, w), "SHEET_ARRAY_FRAME")
    expected = _center_domain(capture["transform"]["valid_domain_boundary_px"], w, h)
    require(np.array_equal(valid, expected), "SHEET_ACTUAL_CENTER_DOMAIN")
    count = int(expected.sum())
    require(capture["valid_pixel_count"] == count and capture["clipped_pixel_count"] == w * h - count, "SHEET_VALID_ACTUAL_COUNT")
    validate_sheet_material_arrays(capture["material"], arrays, [w, h])


def validate_sheet_material_arrays(policy, arrays, size):
    """Common premultiplied diagnostics; source support is distinct from opacity/ink."""
    import numpy as np
    w, h = size
    require(set(arrays) == set(SHEET_CAPTURE_ROLES), "SHEET_ARRAY_ROLES")
    for array in arrays.values():
        require(array.dtype == np.uint8 and array.shape == (h, w), "SHEET_ARRAY_FRAME")
    coverage = arrays["leaf_coverage"]
    require(np.array_equal(arrays["ink_transmittance_support"], coverage), "SHEET_INK_PRESERVING_COVERAGE")
    for name in SHEET_ARRAY_ROLES:
        require(not np.any(arrays[name] > coverage), "SHEET_PREMULTIPLIED_SUPPORT")
    union, moisture = arrays["liquid_effect_support"], arrays["liquid_moisture_support"]
    require(not np.any(moisture > union) and not np.any(arrays["drying_edge_support"] > union)
        and not np.any(arrays["wet_reflection_support"] > moisture), "SHEET_INDEPENDENT_MATERIAL_AXIS_BOUNDS")
    liquids = policy["liquids"]
    if not liquids:
        require(not np.any(union), "SHEET_ABSENT_LIQUID")
    if not any(row["moisture"] for row in liquids):
        require(not np.any(moisture) and not np.any(arrays["wet_reflection_support"]), "SHEET_DRY_REFLECTION")
