"""Dried liquid fields fixed to source paper UV, independent of score class."""
from __future__ import annotations
import math
import random


def liquid_parameters(spec, row):
    seed = row.get("seed", spec.component_seed(row["effect"]))
    rng = random.Random(seed)
    angle = rng.uniform(-math.pi, math.pi)
    scale = math.sqrt(row["coverage"] / math.pi)
    result = {**row, "seed": seed,
        "center_uv": [rng.uniform(.18, .82), rng.uniform(.15, .85)],
        "radius_uv": [scale * rng.uniform(.7, 1.2), scale * rng.uniform(.55, .95)],
        "angle": angle, "phases": [rng.uniform(-math.pi, math.pi) for _ in range(3)],
        "incomplete_arc": rng.random() < .6, "second_ring": rng.random() < .45,
        "opacity_scale": spec.amount * row["strength"] * (.38 if row["effect"] == "water_tide" else .78)}
    if row["effect"] != "coffee_ring":
        result.pop("incomplete_arc")
        result.pop("second_ring")
    if row["effect"] == "liquid_splash":
        # Parent drops, satellite droplets and elongated streaks share a region,
        # with independent sizes/angles. Union compositing merges close drops.
        result["droplets"] = [[rng.gauss(0, .6), rng.gauss(0, .6), rng.uniform(.04, .30),
            rng.uniform(.25, 1.25) if n < 18 else rng.uniform(.06, .14), rng.uniform(-math.pi, math.pi)]
            for n in range(23)]
    return result


def liquid_field(x, y, params):
    import numpy as np
    cx, cy = params["center_uv"]
    rx, ry = params["radius_uv"]
    angle = params["angle"]
    xx, yy = x - cx, y - cy
    u = (math.cos(angle) * xx + math.sin(angle) * yy) / rx
    v = (-math.sin(angle) * xx + math.cos(angle) * yy) / ry
    radius, theta = np.sqrt(u * u + v * v), np.arctan2(v, u)
    p, q, r = params["phases"]
    if params["effect"] == "coffee_ring":
        boundary = 1 + .055 * np.sin(5 * theta + p) + .035 * np.sin(9 * theta + q)
        width = .04 + .035 * (1 + np.sin(3 * theta + r)) / 2
        field = np.exp(-.5 * ((radius - boundary) / width)**2) * (.55 + .45 * (1 + np.sin(4 * theta + q)) / 2)
        if params["incomplete_arc"]:
            field *= np.clip((np.cos(theta - p) + .75) * 5, 0, 1)
        if params["second_ring"]:
            second = np.sqrt((u - .32)**2 + (v + .18)**2)
            field = 1 - (1 - field) * (1 - .55 * np.exp(-.5 * ((second - .93) / .055)**2))
    elif params["effect"] == "liquid_splash":
        field = np.zeros(np.broadcast_shapes(u.shape, v.shape))
        for du, dv, size, aspect, direction in params["droplets"]:
            a = ((u - du) * math.cos(direction) + (v - dv) * math.sin(direction)) / size
            b = (-(u - du) * math.sin(direction) + (v - dv) * math.cos(direction)) / (size * aspect)
            distance = np.sqrt(a * a + b * b)
            drop = np.clip((1.08 - distance) * 7, 0, 1) * (.5 + .35 * np.exp(-((distance - .85) / .14)**2))
            field = 1 - (1 - field) * (1 - drop)
    else:
        boundary = 1 + .15 * np.sin(3 * theta + p) + .09 * np.sin(7 * theta + q) + .04 * np.sin(13 * theta + r)
        edge = np.exp(-.5 * ((radius - boundary) / .035)**2)
        inside = np.clip((boundary - radius) * 22, 0, 1)
        variation = .70 + .16 * np.sin(6 * u + p) * np.cos(9 * v + q)
        field = (.20 if params["effect"] == "water_tide" else .52) * inside * variation + .65 * edge
    return np.clip(field * params["opacity_scale"], 0., 1.)


def apply_paper_appearance(source, spec, transform):
    import numpy as np
    from PIL import Image
    from .capture_spec import MAX_BATCH_ROWS

    pixels = np.asarray(source)
    result = np.empty_like(pixels)
    fields = [np.zeros((spec.height, spec.width), dtype=np.uint8) for _ in range(3)]
    params = [liquid_parameters(spec, row) for row in spec.liquids]
    direction = spec.rng("surface_light").uniform(-math.pi, math.pi)
    light = (.65 * math.cos(direction), .65 * math.sin(direction), .85)
    flat_exposure = 1 - .04 * spec.amount if spec.preset == "crumpled_flattened" else 1.
    x = (np.arange(spec.width, dtype=np.float64)[None, :] + .5)
    effect_counts = {row["effect"]: {"support_pixels": 0, "source_ink_pixels_lt192": 0} for row in params}
    minimum, maximum = 1., 1.
    for start in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, start + MAX_BATCH_ROWS)
        y = np.arange(start, end, dtype=np.float64)[:, None] + .5
        ink = pixels[start:end].min(axis=2) < 192
        tint = np.full((end - start, spec.width, 3), 255., dtype=np.float64)
        union = np.zeros((end - start, spec.width))
        for row in params:
            alpha = liquid_field(x / spec.width, y / spec.height, row)
            tint *= (1 - alpha[..., None]) + alpha[..., None] * np.asarray(row["color_rgb"]) / 255
            union = 1 - (1 - union) * (1 - alpha)
            support = np.rint(alpha * 255) > 0
            effect_counts[row["effect"]]["support_pixels"] += int(support.sum())
            effect_counts[row["effect"]]["source_ink_pixels_lt192"] += int((support & ink).sum())
        loss = union * spec.ink_attenuation
        # Multiplicative paper absorption leaves zero-valued black ink black.
        # Optional print-material loss is separately declared and quantified.
        reflectance = pixels[start:end] / 255
        output = tint * (reflectance + (1 - reflectance) * loss[..., None])
        nx, ny, nz = transform.surface.normal_arrays(x, y)
        gain = np.clip(1 + spec.strength * ((nx * light[0] + ny * light[1] + nz * light[2]) / light[2] - 1), .58, 1.10)
        gain *= flat_exposure
        result[start:end] = np.rint(output * gain[..., None]).clip(0, 255).astype(np.uint8)
        fields[0][start:end] = np.rint(np.abs(gain - 1) / .42 * 255).clip(0, 255).astype(np.uint8)
        fields[1][start:end] = np.rint(union * 255).clip(0, 255).astype(np.uint8)
        fields[2][start:end] = np.rint((1 - loss) * 255).clip(0, 255).astype(np.uint8)
        minimum, maximum = min(minimum, float(gain.min())), max(maximum, float(gain.max()))
    return Image.fromarray(result), tuple(Image.fromarray(array) for array in fields), {
        "liquids": params, "source_uv_observations": effect_counts,
        "paper_color_compositing": "componentwise_multiplicative_RGB8_sRGB_code_value_reflectance_approximation",
        "coverage_parameter_definition": "nominal_unit_disc_area_scale_before_seeded_ellipse_irregularity_and_page_clipping_not_observed_pixel_fraction",
        "ink_attenuation": spec.ink_attenuation, "ink_bleeding": "NOT_COMPUTED",
        "ink_material_model": "separate_fractional_loss_toward_stained_paper_default_zero_loss",
        "light_vector": list(light), "observed_gain_range": [minimum, maximum],
        "flat_paper_exposure": flat_exposure,
        "normal_definition": "actual_xyz_cubic_spline_surface_tangent_cross_product",
        "paper_effect_frame": "SOURCE_PAPER_UV_THEN_SAME_CAMERA_MAP",
        "sensor_overlay": False, "effect_support_is_visibility_or_visible_staff_ink": False}
