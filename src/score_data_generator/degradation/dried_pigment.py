"""Nonperiodic coalesced pigment, contact rings, impacts and separate drips.

Inspired by drying rims and absorption variation, not a fluid solver or a
calibration against photos. Fields live in page UV and never inspect symbol IDs.
"""
from __future__ import annotations
import math
import random


from score_data_generator.materials.texture import correlated_field


def pigment_parameters(spec, row, index):
    seed = row.get("seed", spec.component_seed(f"liquid:{index}:{row['effect']}"))
    rng = random.Random(seed)
    # Physical disc radius is measured in page-width units: an actual circular
    # contact does not become an ellipse merely because the page is portrait.
    radius = math.sqrt(row["coverage"] * spec.height / spec.width / math.pi)
    center = row.get("center_uv", [rng.uniform(.18, .82), rng.uniform(.16, .84)])
    effect = row["effect"]
    blobs = [[0., 0., rng.uniform(.63, .85), rng.uniform(.80, 1.10), rng.uniform(-.4, .4)]]
    if effect in {"coffee_spill", "water_tide"}:
        for _ in range(rng.randint(5, 9)):
            angle, distance = rng.uniform(-math.pi, math.pi), rng.uniform(.25, .85)
            blobs.append([distance * math.cos(angle), distance * math.sin(angle), rng.uniform(.28, .65), rng.uniform(.78, 1.18), angle])
    elif effect == "liquid_splash":
        flow = rng.uniform(-math.pi, math.pi)
        if row["morphology"] == "droplets": blobs = []
        else:
            blobs += [[rng.uniform(-.35, .35), rng.uniform(-.35, .35), rng.uniform(.25, .45), rng.uniform(.80, 1.15), flow] for _ in range(2)]
        for _ in range(rng.randint(9, 16)):
            angle = flow + rng.gauss(0, 1.1)
            distance, size = rng.uniform(.60, 1.65), rng.uniform(.025, .17)
            blobs.append([distance * math.cos(angle), distance * math.sin(angle), size, rng.uniform(.72, 1.20), flow + rng.uniform(-.25, .25)])
    return {**row, "instance_index": index, "seed": seed, "center_uv": list(center),
        "radius_page_width": radius, "page_aspect": spec.height / spec.width,
        "angle": rng.uniform(-math.pi, math.pi), "blobs": blobs,
        "ring_aspect": rng.uniform(.90, 1.06), "ring_gap_angle": rng.uniform(-math.pi, math.pi),
        "ring_gap_width": rng.uniform(.16, .9) if rng.random() < .65 else 0.,
        "rim_width_relative": rng.uniform(.005, .013),
        "opacity_scale": spec.amount * row["strength"] * (.60 if effect == "water_tide" else 1.38)}


def pigment_field(x, y, params):
    import numpy as np
    seed = params["seed"]
    px = (x - params["center_uv"][0]) / params["radius_page_width"]
    py = (y - params["center_uv"][1]) * params["page_aspect"] / params["radius_page_width"]
    c, s = math.cos(params["angle"]), math.sin(params["angle"])
    u, v = c * px + s * py, -s * px + c * py
    broad = correlated_field(u, v, seed, 1.7)
    fine = correlated_field(u, v, seed + 917, 11.)
    fiber = correlated_field(u * .6, v * 3.3, seed + 523, 7.)
    effect = params["effect"]
    if effect == "coffee_ring":
        radius = np.sqrt(u*u + (v / params["ring_aspect"])**2)
        # A spatial correlated edge breaks exact digital circles without a
        # fixed petal period. Cup contact and small drop drying are separate.
        boundary = 1 + .055 * (broad - .5)
        width = params["rim_width_relative"] * (.55 + fine)
        if params["morphology"] == "drop_rim": width *= .65
        rim = np.exp(-.5 * ((radius - boundary) / width)**2)
        spread = .14 * np.exp(-.5 * ((radius - boundary + .035) / (width * 2.8))**2)
        gap = params["ring_gap_width"]
        if gap:
            theta = np.arctan2(v, u) - params["ring_gap_angle"]
            angular = np.abs(np.arctan2(np.sin(theta), np.cos(theta)))
            rim *= np.clip((angular - gap * .5) / .15, 0, 1)
        field = (rim * (.16 + .84 * fine) + spread) * (.68 + .32 * fiber)
    elif effect == "liquid_drip":
        # One gravity-oriented continuous run with a pooled end, explicitly
        # separate from impact satellites. No independent elongated ellipses.
        centerline = .12 * (correlated_field(v * 0, v, seed + 7, 2.) - .5)
        distance = np.abs(u - centerline)
        trail = np.clip((.065 + .025 * broad - distance) * 50, 0, 1) * np.clip((1.25 - np.abs(v)) * 12, 0, 1)
        pool = np.clip((.26 - np.sqrt(u*u + (v - 1.1)**2)) * 30, 0, 1)
        field = np.maximum(trail * .55, pool * .75) * (.65 + .35 * fine)
    else:
        signed = np.full(np.broadcast_shapes(u.shape, v.shape), -20.)
        for cx, cy, radius, aspect, angle in params["blobs"]:
            a = (u - cx) * math.cos(angle) + (v - cy) * math.sin(angle)
            b = (-(u - cx) * math.sin(angle) + (v - cy) * math.cos(angle)) / aspect
            d = radius - np.sqrt(a*a + b*b)
            # Smooth maximum joins overlapping absorbed blobs with continuous
            # irregular shores, retaining genuine large connected interiors.
            k = .045
            blend = np.clip(.5 + .5 * (d - signed) / k, 0, 1)
            signed = signed * (1 - blend) + d * blend + k * blend * (1 - blend)
        signed += .075 * (broad - .5) + .043 * (fine - .5) + .008 * (fiber - .5)
        edge_width = params["rim_width_relative"]
        inside = np.clip(signed / .012, 0, 1)
        rim = np.exp(-.5 * ((signed - .009) / (edge_width * (.45 + 1.1 * fine)))**2)
        mottling = .28 + .40 * broad + .32 * fine + .09 * fiber
        interior = .18 if effect == "water_tide" else .58
        retreat = np.exp(-.5 * ((signed - .045 - .10 * broad) / (edge_width * 2.3))**2)
        field = interior * inside * mottling + .20 * rim * (.22 + .78 * fiber) + .12 * retreat * (.3 + .7 * fine)
    return np.clip(field * params["opacity_scale"], 0, 1)


def srgb_to_linear(values):
    import numpy as np
    values = np.asarray(values, dtype=np.float64) / 255.
    return np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055)**2.4)


def linear_to_srgb(values):
    import numpy as np
    values = np.clip(values, 0., 1.)
    return np.where(values <= .0031308, values * 12.92, 1.055 * values**(1 / 2.4) - .055)


def material_arrays(source, spec, transform):
    import numpy as np
    from .capture_spec import MAX_BATCH_ROWS
    pixels = np.asarray(source)
    result = np.empty((spec.height, spec.width, 3), dtype=np.float32)
    fields = [np.zeros((spec.height, spec.width), dtype=np.float32) for _ in range(3)]
    params = [pigment_parameters(spec, row, n) for n, row in enumerate(spec.liquids)]
    direction = spec.rng("surface_light").uniform(-math.pi, math.pi)
    light = (1.0 * math.cos(direction), 1.0 * math.sin(direction), 1.)
    x = np.arange(spec.width, dtype=np.float64)[None, :] + .5
    counts = {}
    minimum, maximum = 1., 0.
    for start in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, start + MAX_BATCH_ROWS)
        y = np.arange(start, end, dtype=np.float64)[:, None] + .5
        ink = pixels[start:end].min(axis=2) < 192
        tint = np.ones((end - start, spec.width, 3))
        union = np.zeros((end - start, spec.width))
        for row in params:
            alpha = pigment_field(x / spec.width, y / spec.height, row)
            tint *= (1 - alpha[..., None]) + alpha[..., None] * srgb_to_linear(row["color_rgb"])
            union = 1 - (1 - union) * (1 - alpha)
            support = np.rint(alpha * 255) > 0
            count = counts.setdefault(row["effect"], {"support_pixels": 0, "source_ink_pixels_lt192": 0, "instance_count": sum(p["effect"] == row["effect"] for p in params)})
            count["support_pixels"] += int(support.sum())
            count["source_ink_pixels_lt192"] += int((support & ink).sum())
        loss = union * spec.ink_attenuation
        reflectance = srgb_to_linear(pixels[start:end])
        material = (1 - .016 * spec.amount) + .014 * spec.amount * (correlated_field(x / spec.width, y / spec.height, spec.component_seed("material"), 210.) - .5)
        material += .009 * spec.amount * (correlated_field(x / spec.width, y / spec.height, spec.component_seed("material") + 9, 57.) - .5)
        nx, ny, nz = transform.normal_arrays(x, y)
        # Area-light approximation averages dominant direction with ambient
        # irradiance. No invented self-shadow or unrelated normal texture.
        directional = nx * light[0] + ny * light[1] + nz
        gain = 1 + .78 * (directional - 1)
        gain *= 1 - .065 * spec.amount + .028 * spec.amount * (correlated_field(x / spec.width, y / spec.height, spec.component_seed("surface_light"), 2.4) - .5)
        gain = np.clip(gain, .64, 1.075) if spec.strength else np.ones_like(gain)
        result[start:end] = (reflectance + (1 - reflectance) * loss[..., None]) * tint * (gain * material)[..., None]
        fields[0][start:end] = np.clip(np.abs(gain - 1) / .42, 0, 1)
        fields[1][start:end], fields[2][start:end] = union, 1 - loss
        minimum, maximum = min(minimum, float(gain.min())), max(maximum, float(gain.max()))
    return result, fields, {"liquids": params, "source_uv_observations": counts,
        "paper_color_compositing": "linear_sRGB_reflectance_multiplicative_pigment_then_surface_irradiance",
        "coverage_parameter_definition": "nominal_disc_area_before_coalescence_satellites_rims_and_page_clipping_not_observed_support",
        "observation_counts": "per_effect_sum_of_instance_support_overlap_may_count_twice_union_array_is_separate",
        "ink_attenuation": spec.ink_attenuation, "ink_bleeding": "NOT_COMPUTED",
        "ink_material_model": "separate_fractional_print_material_loss_default_zero",
        "light_vector": list(light), "observed_gain_range": [minimum, maximum],
        "normal_definition": "actual_projected_xyz_cubic_spline_tangent_cross_product",
        "material_grain": "bounded_rotated_correlated_reflectance_only_not_geometry",
        "illumination": "ambient_plus_broad_area_light_proxy_no_exact_self_shadow",
        "paper_effect_frame": "SOURCE_PAPER_UV_THEN_SAME_CAMERA_MAP", "sensor_overlay": False,
        "sensor": "linear_geometric_sampling_then_sRGB_transfer_clip_round_RGB8_lossless_PNG_no_JPEG_blur_hiding",
        "effect_support_is_visibility_or_visible_staff_ink": False}
