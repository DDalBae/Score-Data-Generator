"""Concrete bounded optical parameter draws, independent per component/instance."""
from .instance_ids import instance_rng


def _rng(seed, component, variant, name):
    return instance_rng(seed, component, f"variant-{variant:03d}-{name}")


def illumination(seed, variant):
    from .shadow_policy import POLICY, SHAPES
    light = _rng(seed, "illumination", variant, "key")
    shadows = []
    for index in range(1+variant//4 % 4):
        name = f"shadow-{index+1:02d}"
        rng = _rng(seed, "illumination", variant, name)
        shape = SHAPES[(variant+index) % 4]
        size = {"soft_patch": [.35, .5], "curved_edge": [.45, 1.],
            "band_array": [.8, .8], "irregular_patch": [.42, .55]}[shape]
        value = {"shadow_id": name, "shape": shape, "center_uv": [rng.uniform(.25, .75), rng.uniform(.22, .78)],
            "size_uv": [axis*rng.uniform(.8, 1.15) for axis in size], "angle_degrees": rng.uniform(-65, 65),
            "softness_uv": rng.uniform(.035, .075), "strength": rng.uniform(.35, .58), "light_ids": ["key"]}
        if shape == "curved_edge": value.update(curvature=rng.uniform(.25, .6), phase_degrees=rng.uniform(-180, 180))
        elif shape == "band_array": value.update(band_count=rng.randint(2, 4), fill_fraction=rng.uniform(.25, .5))
        elif shape == "irregular_patch": value.update(irregularity=rng.uniform(.12, .28), phase_degrees=rng.uniform(-180, 180))
        shadows.append(value)
    return {"policy_id": POLICY, "strength": 1., "ambient": .62, "reflection_link": "independent",
        "lights": [{"light_id": "key", "direction_world": [light.uniform(-.4, .2), light.uniform(-.3, .25), 1.],
            "weight": .38}], "shadows": shadows}


def lens(seed, variant):
    from .lens_policy import POLICY
    mode = variant % 3
    ids = ["smear-left", "smear-right", "defocus"] if mode == 0 else ["film"] if mode == 1 else ["defocus"]
    banks = []
    for index, name in enumerate(ids):
        rng = _rng(seed, "lens", variant, name)
        sigma = rng.uniform(.7, 1.3) if mode == 0 else rng.uniform(1.4, 2.7)
        banks.append({"bank_id": name, "sigma_stored_px": sigma,
            "smear_stored_px": rng.uniform(6, 11) if name.startswith("smear") else rng.uniform(3, 6) if mode == 1 else 0.,
            "smear_angle_degrees": (-45 if index == 0 else 50)+rng.uniform(-12, 12)})
    regions = []
    for index in range(3 if mode == 0 else 1 if mode == 1 else 2):
        name = f"region-{index+1:02d}"
        rng = _rng(seed, "lens", variant, name)
        center = [.5, .5] if mode == 1 else [.24+index*(.25 if mode == 0 else .5), .3+.32*(index % 2)]
        regions.append({"region_id": name, "bank_id": ids[index % len(ids)],
            "shape": "continuous_film" if mode == 1 else "ellipse",
            "center_uv": [value+rng.uniform(-.06, .06) for value in center],
            "size_uv": [1.2, .55] if mode == 1 else [rng.uniform(.24, .4), rng.uniform(.17, .28)],
            "angle_degrees": rng.uniform(-65, 65), "weight": rng.uniform(.7, .95)})
    rng = _rng(seed, "lens", variant, "mixture")
    return {"policy_id": POLICY, "strength": rng.uniform(.5, .72), "veil": rng.uniform(.12, .22),
        "veil_radiance": 1., "banks": banks, "regions": regions}


def droplets(seed, variant):
    from .splatter_policy import POLICY
    mode = variant % 4
    drops = []
    for index in range((8, 15, 6, 9)[mode]):
        name = f"drop-{index+1:02d}"
        rng = _rng(seed, "droplets", variant, name)
        cluster_id = f"cluster-{index//5+1:02d}" if mode == 1 else f"isolated-{index+1:02d}"
        if mode == 1:
            cluster = _rng(seed, "droplets", variant, cluster_id)
            center = [cluster.uniform(.2, .8)+rng.uniform(-.04, .04) for _ in range(2)]
        else:
            center = [rng.uniform(.13, .87), rng.uniform(.13, .87)]
        lo, hi = ((.004, .01), (.006, .014), (.012, .022), (.009, .018))[mode]
        radius = rng.uniform(lo, hi)
        value = {"drop_id": name, "cluster_id": cluster_id, "shape": ("single", "single", "doublet", "irregular_rim")[mode],
            "kind": "water" if index % 3 == 1 else "coffee", "center_uv": center,
            "radius_uv": [radius, radius*rng.uniform(.7, 1.1)], "angle_degrees": rng.uniform(-180, 180),
            "concentration": rng.uniform(.45, .7), "drying_fraction": rng.uniform(.55, 1.),
            "moisture": rng.uniform(.15, .65) if index % 3 == 1 else 0.}
        if mode == 2: value["lobe_separation"] = rng.uniform(.8, 1.5)
        if mode == 3: value.update(irregularity=rng.uniform(.12, .25), phase_degrees=rng.uniform(-180, 180))
        drops.append(value)
    return {"policy_id": POLICY, "strength": .8, "drops": drops}


def sleeve(seed, variant):
    from .sleeve_policy import SLEEVE_POLICY
    lights = []
    for index in range(1+variant//9 % 4):
        name = ("key", "fill", "bounce", "strip")[index]
        rng = _rng(seed, "sleeve", variant, name)
        shape = (variant+index) % 3
        size = [rng.uniform(5, 14), rng.uniform(28, 65)] if shape == 0 else [rng.uniform(3, 12)]*2 if shape == 1 else [rng.uniform(6, 18), rng.uniform(18, 38)]
        lights.append({"light_id": name, "shape": "rectangle" if shape == 0 else "ellipse",
            "direction_world": [rng.uniform(-.25, .25), rng.uniform(-.25, .25), 1.], "up_world": [0., 1., 0.],
            "angular_size_degrees": size, "roll_degrees": rng.uniform(-70, 70),
            "radiance": (5., 3., 1.5, 1.)[index], "color_rgb": [1., 1., 1.]})
    rng = _rng(seed, "sleeve", variant, "surface")
    kind = ("flat", "bow", "wrinkle")[variant//3 % 3]
    surface = {"kind": kind}
    if kind != "flat":
        surface.update(height_mm=rng.uniform(.7, 1.6) if kind == "bow" else rng.uniform(.12, .25), angle_degrees=rng.uniform(-60, 60))
    if kind == "wrinkle": surface.update(frequency=rng.uniform(2.5, 5.5), component_count=4)
    return {"policy_id": SLEEVE_POLICY, "strength": .65, "ior": 1.47, "transmission": .98,
        "roughness": rng.uniform(.035, .085), "surface": surface, "lights": lights}


def sensor(seed, variant):
    rng = _rng(seed, "sensor", variant, "readout")
    return {"scale": (.75, .6, .45)[variant % 3], "read_noise_std": rng.uniform(.003, .009),
        "shot_noise": .003, "jpeg_quality": (92, 85, 78)[variant % 3]}
