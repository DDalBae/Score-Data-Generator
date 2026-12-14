"""Thin-layer radiance with explicit finite-light poses and unchanged paper geometry."""
from score_data_generator.optics.appearance_policy import SLEEVE_ROLES
from score_data_generator.optics.sleeve_policy import normalize_sleeve_v2
from score_data_generator.optics.light_pose import light_frame
from score_data_generator.optics.light_footprints import finite_light_footprint, FOOTPRINT_MODELS
from score_data_generator.optics.sleeve_surface import plan_sleeve_surface, sleeve_shading_normals
from score_data_generator.optics.radiance import world_frame, count
from score_data_generator.optics.validation import seed as validate_seed


def apply_sleeve_v2(image, policy, *, world_points, world_normals, camera_position_mm,
                    seed, world_tangents=None, counters=None, light_observer=None):
    import numpy as np
    from copy import deepcopy
    policy = normalize_sleeve_v2(policy)
    seed = validate_seed(seed)
    h, w = image.shape[:2]
    frames = [light_frame(light) for light in policy["lights"]]
    surface_plan = plan_sleeve_surface(policy["surface"], seed)
    receipt = {"schema_version": "thin_sleeve_pose_v2", "policy": policy, "seed": seed,
        "frame": "SOURCE_PAPER_UV", "roles": dict(SLEEVE_ROLES), "light_frames": frames,
        "surface_parameters": surface_plan,
        "refraction_displacement_px": 0., "radiance_bound": 16., "reflection_radiance_normalizer": 12.,
        "scope": "Schlick_thin_layer_explicit_light_pose_shading_only_not_calibrated_BSDF",
        "light_footprint": {light["light_id"]: FOOTPRINT_MODELS[light["shape"]] for light in policy["lights"]},
        "reflection_support": {"field": "sleeve_reflection_contribution_over_twelve",
            "threshold": 1/255, "comparison": ">", "pixels": 0, "fraction": 0.}}
    if policy["strength"] == 0:
        if light_observer is not None:
            for light in policy["lights"]:light_observer(deepcopy(light),np.zeros((h,w),np.float32))
        return image, {"sleeve_reflection_contribution_over_twelve": np.zeros((h, w), np.float32),
            "sleeve_transmittance": np.ones((h, w), np.float32)}, receipt
    points, normal = world_frame(world_points, world_normals, (h, w), require_points=True)
    normal = sleeve_shading_normals(normal, world_tangents, surface_plan, counters=counters)
    camera = np.asarray(camera_position_mm, dtype=np.float32)
    if camera.shape != (3,) or not np.isfinite(camera).all():
        raise ValueError("OPTICS_SLEEVE_CAMERA")
    view = camera-points
    length = np.linalg.norm(view, axis=-1, keepdims=True)
    if np.any(length < 1e-6):
        raise ValueError("OPTICS_SLEEVE_CAMERA_ON_SURFACE")
    view /= length
    cosine = np.clip(np.sum(normal*view, axis=-1), 0, 1)
    reflected = 2*cosine[..., None]*normal-view
    f0 = ((policy["ior"]-1)/(policy["ior"]+1))**2
    fresnel = f0+(1-f0)*(1-cosine)**5 if policy["ior"] != 1 else np.zeros((h, w), np.float32)
    reflection = 2*fresnel/(1+fresnel)
    transmission = 1-policy["strength"]+policy["strength"]*policy["transmission"]*(1-reflection)
    light_rgb = np.zeros_like(image)
    for light, frame in zip(policy["lights"], frames, strict=True):
        if light["radiance"] == 0:
            if light_observer is not None:
                light_observer(deepcopy(light),np.zeros((h,w),np.float32))
            continue
        footprint = finite_light_footprint(reflected, light, policy["roughness"], frame=frame, counters=counters)
        if light_observer is not None:
            light_observer(deepcopy(light),footprint*(policy["strength"]*reflection)*light["radiance"]*max(light["color_rgb"])/12)
        light_rgb += footprint[..., None]*np.asarray(light["color_rgb"], np.float32)*light["radiance"]
        count(counters, "sleeve_light_pixels", w*h)
    contribution = light_rgb*(policy["strength"]*reflection)[..., None]
    result = image*transmission[..., None]+contribution
    field = (contribution.max(axis=2)/12).astype(np.float32)
    support_pixels = int(np.count_nonzero(field > 1/255))
    receipt["reflection_support"].update(pixels=support_pixels, fraction=support_pixels/(w*h))
    receipt.update(camera_position_mm=camera.tolist(), energy_coefficient_max=float(np.max(transmission+policy["strength"]*reflection)),
        observed_reflection_radiance_max=float(contribution.max()), observed_output_radiance_max=float(result.max()),
        transmission_range=[float(transmission.min()), float(transmission.max())])
    count(counters, "sleeve_evaluations")
    return result.astype(np.float32), {"sleeve_reflection_contribution_over_twelve": field,
        "sleeve_transmittance": transmission.astype(np.float32)}, receipt
