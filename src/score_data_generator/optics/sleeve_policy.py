"""Opt-in sleeve pose policy, separate from historical angular-light defaults."""
from .validation import fields, number
from .light_pose import normalize_light_pose
from .sleeve_surface import normalize_sleeve_surface

SLEEVE_POLICY = "thin-sleeve-pose-v2"


def normalize_sleeve_v2(value):
    result = fields(value, {"policy_id": SLEEVE_POLICY, "strength": 1., "ior": 1.47,
        "transmission": .98, "roughness": .045, "surface": {"kind": "flat"},
        "lights": [{}]}, "SLEEVE_POSE")
    if result["policy_id"] != SLEEVE_POLICY:
        raise ValueError("OPTICS_SLEEVE_POSE_POLICY")
    for name, lo, hi in (("strength", 0, 1), ("ior", 1, 2), ("transmission", 0, 1), ("roughness", .015, .35)):
        result[name] = number(result[name], lo, hi, "SLEEVE_POSE_"+name.upper())
    result["surface"] = normalize_sleeve_surface(result["surface"])
    lights = result["lights"]
    if type(lights) not in (list, tuple) or not 1 <= len(lights) <= 4:
        raise ValueError("OPTICS_SLEEVE_LIGHT_COUNT")
    result["lights"] = [normalize_light_pose(light) for light in lights]
    if len({light["light_id"] for light in result["lights"]}) != len(lights):
        raise ValueError("OPTICS_SLEEVE_DUPLICATE_LIGHT_ID")
    if sum(light["radiance"] for light in result["lights"]) > 12:
        raise ValueError("OPTICS_SLEEVE_TOTAL_RADIANCE_BOUND")
    return result
