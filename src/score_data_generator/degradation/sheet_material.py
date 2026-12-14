"""Source-paper material and actual world-normal wet/dry appearance for new sheets.

Historical dried_pigment callers and arrays are untouched. Pigment, moisture,
deposition and source-print contrast are distinct from surface visibility.
"""
import math

from score_data_generator.materials.plan import plan_sheet_liquids
from score_data_generator.materials.policy import SHEET_ARRAY_ROLES, normalize_sheet_material


from score_data_generator.materials.liquid_field import liquid_fields


def build_sheet_material(source_rgb, policy, surface, *, seed, light_direction=None,
                         camera_position_mm=(0., 0., 1000.), return_light_components=False):
    """Return linear RGB, named scalar fields, and source-UV material evidence."""
    import numpy as np
    from .dried_pigment import srgb_to_linear
    from .capture_spec import MAX_BATCH_ROWS
    policy = normalize_sheet_material(policy)
    if light_direction is not None:
        policy = normalize_sheet_material({**policy, "light_direction_world": list(light_direction)})
    plans = plan_sheet_liquids(policy, surface, seed)
    pixels = np.asarray(source_rgb)
    if pixels.ndim != 3 or pixels.shape[2] != 3 or pixels.dtype != np.uint8:
        raise ValueError("SHEET_MATERIAL_SOURCE_RGB8")
    height, width = pixels.shape[:2]
    light, camera = np.asarray(policy["light_direction_world"], dtype=float), np.asarray(camera_position_mm, dtype=float)
    if light.shape != (3,) or camera.shape != (3,) or not np.isfinite(light).all() or not np.isfinite(camera).all() or np.linalg.norm(light) < 1e-12:
        raise ValueError("SHEET_MATERIAL_WORLD_LIGHT_CAMERA")
    light = light / np.linalg.norm(light)
    result = np.empty((height, width, 3), dtype=np.float32)
    components = ({name: np.empty_like(result) for name in ("ambient_rgb", "direct_rgb")}
        if return_light_components else None)
    fields = {key: np.zeros((height, width), dtype=np.float32) for key in SHEET_ARRAY_ROLES}
    counts = [{"instance_index": i, "effect": row["effect"], "support_pixels": 0, "source_ink_pixels_lt192": 0,
        "pigment_support_pixels": 0, "maximum_pigment_opacity": 0.}
        for i, row in enumerate(plans)]
    u = (np.arange(width, dtype=float)[None, :] + .5) / width
    union_count, union_ink, gain_min, gain_max = 0, 0, 10., -10.
    for start in range(0, height, MAX_BATCH_ROWS):
        end = min(height, start + MAX_BATCH_ROWS)
        v = (np.arange(start, end, dtype=float)[:, None] + .5) / height
        shape = (end - start, width)
        tint = np.ones((*shape, 3))
        union, moisture, drying = (np.zeros(shape) for _ in range(3))
        ink = pixels[start:end].min(axis=2) < 192
        for index, row in enumerate(plans):
            support, pigment, deposited = liquid_fields(u, v, row)
            alpha = np.clip(pigment * row["concentration"], 0, 1)
            tint *= 1 - alpha[..., None] + alpha[..., None] * srgb_to_linear(row["color_rgb"])
            union = np.maximum(union, support)
            moisture = np.maximum(moisture, support * row["moisture"])
            drying = np.maximum(drying, deposited)
            active = support > 1 / 255
            counts[index]["support_pixels"] += int(active.sum())
            counts[index]["source_ink_pixels_lt192"] += int((active & ink).sum())
            counts[index]["pigment_support_pixels"] += int((alpha > 1 / 255).sum())
            counts[index]["maximum_pigment_opacity"] = max(counts[index]["maximum_pigment_opacity"], float(alpha.max()))
        if hasattr(surface, "frame_uv_arrays"):
            position, normal = surface.frame_uv_arrays(u, v)
        else:
            position, normal = surface.position_uv_arrays(u, v), surface.normal_uv_arrays(u, v)
        normal = np.broadcast_to(normal, (*shape, 3))
        position = np.broadcast_to(position, (*shape, 3))
        if not np.isfinite(normal).all() or not np.isfinite(position).all() or not np.allclose(np.linalg.norm(normal, axis=-1), 1., atol=1e-7):
            raise ValueError("SHEET_MATERIAL_ACTUAL_WORLD_SURFACE")
        view = camera - position
        view /= np.maximum(np.linalg.norm(view, axis=-1, keepdims=True), 1e-12)
        half = view + light
        half /= np.maximum(np.linalg.norm(half, axis=-1, keepdims=True), 1e-12)
        diffuse = (.55 + .45 * np.maximum(normal @ light, 0.)) / (.55 + .45 * max(float(light[2]), 0.))
        specular = .24 * moisture**1.4 * np.maximum(np.sum(normal * half, axis=-1), 0.)**32
        reflectance = srgb_to_linear(pixels[start:end]) * policy["paper_reflectance"] * tint * (1 - .14 * moisture[..., None])
        result[start:end] = np.clip(reflectance * diffuse[..., None] + specular[..., None], 0, 1)
        if components is not None:
            denominator=.55+.45*max(float(light[2]),0.)
            components["ambient_rgb"][start:end]=reflectance*(.55/denominator)
            components["direct_rgb"][start:end]=reflectance*(.45*np.maximum(normal@light,0.)/denominator)[...,None]+specular[...,None]
        fields["liquid_effect_support"][start:end] = union
        fields["liquid_moisture_support"][start:end] = moisture
        fields["drying_edge_support"][start:end] = drying
        fields["wet_reflection_support"][start:end] = specular / .24
        fields["ink_transmittance_support"][start:end] = 1.
        fields["surface_illumination_support"][start:end] = np.clip(np.abs(diffuse - 1) / .6, 0, 1)
        active = union > 1 / 255
        union_count += int(active.sum())
        union_ink += int((active & ink).sum())
        gain_min, gain_max = min(gain_min, float(diffuse.min())), max(gain_max, float(diffuse.max()))
    receipt = {"policy": policy, "seed": seed, "liquids": plans, "source_raster_size": [width, height],
        "source_uv_observations": {"union_support_pixels": union_count, "union_support_fraction": union_count / (width * height),
            "union_source_ink_pixels_lt192": union_ink, "instances": counts,
            "union_definition": "single_boolean_union_of_geometric_support_gt_1_over_255_not_sum_of_instances"},
        "appearance_roles": dict(SHEET_ARRAY_ROLES), "light_direction_world": light.tolist(),
        "camera_position_mm": camera.tolist(), "observed_diffuse_gain_range": [gain_min, gain_max],
        "physical_scope": "procedural_connected_pigment_and_metric_downhill_path_with_actual_normal_diffuse_and_bounded_Blinn_wet_reflection_not_calibrated_fluid",
        "flow_conservation": "NOT_COMPUTED", "ink_bleeding": "NOT_COMPUTED", "visible_glyph_ink": "NOT_COMPUTED",
        "coverage_definition": "requested_nominal_disc_area_separate_from_actual_union_after_morphology_transport_and_clipping",
        "material_frame": "SOURCE_PAPER_UV_BEFORE_SHARED_SHEET_CAMERA_SAMPLER"}
    return (result,fields,receipt,components) if return_light_components else (result,fields,receipt)
