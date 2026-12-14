"""Explicit finite-light pose; continuity is local to a nondegenerate up chart."""
import math
import re

from .validation import fields, number, vector, choice

MIN_UP_CROSS = 1e-4


def _cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def light_frame(light):
    """Positive roll rotates first toward second about the direction axis."""
    direction = vector(light["direction_world"], 3, -10000, 10000, "LIGHT_DIRECTION", unit=True)
    up = vector(light["up_world"], 3, -10000, 10000, "LIGHT_UP", unit=True)
    first = _cross(up, direction)
    magnitude = math.hypot(*first)
    if magnitude < MIN_UP_CROSS:
        raise ValueError("OPTICS_LIGHT_UP_DIRECTION_DEGENERATE")
    first = [value/magnitude for value in first]
    second = _cross(direction, first)
    roll = math.radians(number(light["roll_degrees"], -180, 180, "LIGHT_ROLL"))
    cosine, sine = math.cos(roll), math.sin(roll)
    return {"light_id": light["light_id"], "direction_world": direction,
        "first_world": [a*cosine+b*sine for a, b in zip(first, second, strict=True)],
        "second_world": [-a*sine+b*cosine for a, b in zip(first, second, strict=True)]}


def normalize_light_pose(value):
    result = fields(value, {"light_id": "key", "shape": "rectangle",
        "direction_world": [0., 0., 1.], "up_world": [0., 1., 0.],
        "angular_size_degrees": [16., 48.], "roll_degrees": 0., "radiance": 8.,
        "color_rgb": [1., 1., 1.]}, "POSE_LIGHT")
    name = result["light_id"]
    if type(name) is not str or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", name):
        raise ValueError("OPTICS_LIGHT_ID")
    result["shape"] = choice(result["shape"], {"rectangle", "ellipse"}, "LIGHT_SHAPE")
    for key in ("direction_world", "up_world"):
        result[key] = vector(result[key], 3, -10000, 10000, "LIGHT_"+key.upper(), unit=True)
    result["angular_size_degrees"] = vector(result["angular_size_degrees"], 2, .25, 90, "LIGHT_SIZE")
    result["roll_degrees"] = number(result["roll_degrees"], -180, 180, "LIGHT_ROLL")
    result["radiance"] = number(result["radiance"], 0, 12, "LIGHT_RADIANCE")
    result["color_rgb"] = vector(result["color_rgb"], 3, 0, 1, "LIGHT_COLOR")
    light_frame(result)
    return result


def rectangle_footprint(reflected, light, roughness, *, frame=None):
    """Finite angular rectangle convolved with normalized cubic axis kernels."""
    import numpy as np
    frame = light_frame(light) if frame is None else frame
    ray = np.asarray(reflected)
    forward = ray @ np.asarray(frame["direction_world"])
    x = np.arctan2(ray @ np.asarray(frame["first_world"]), forward)
    y = np.arctan2(ray @ np.asarray(frame["second_world"]), forward)
    hx, hy = (math.radians(value)/2 for value in light["angular_size_degrees"])
    def cdf(value):
        t = np.clip(value*.5+.5, 0, 1)
        return t*t*(3-2*t)
    result = (cdf((x+hx)/roughness)-cdf((x-hx)/roughness)) * (cdf((y+hy)/roughness)-cdf((y-hy)/roughness))
    return result * (forward > 0)
