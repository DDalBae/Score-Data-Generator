"""Continuous virtual sleeve height and its exact derivative shading normals.

The virtual graph is S(u,v)+h(u,v)*world_Z. Its tangents drive shading only;
paper positions, ray intersections, semantic geometry and refraction stay fixed.
"""
import math
import random
from hashlib import sha256

from .validation import fields, number, integer, choice, seed as validate_seed


def normalize_sleeve_surface(value):
    if type(value) is not dict:
        raise ValueError("OPTICS_SLEEVE_SURFACE_FIELDS")
    kind = choice(value.get("kind", "flat"), {"flat", "bow", "wrinkle"}, "SLEEVE_SURFACE_KIND")
    defaults = {"kind": kind}
    if kind != "flat":
        defaults.update(height_mm=1.2 if kind == "bow" else .18, angle_degrees=0.)
    if kind == "wrinkle":
        defaults.update(frequency=4., component_count=4)
    result = fields(value, defaults, "SLEEVE_SURFACE")
    if kind != "flat":
        result["height_mm"] = number(result["height_mm"], 0, 3 if kind == "bow" else .35, "SLEEVE_HEIGHT")
        result["angle_degrees"] = number(result["angle_degrees"], -180, 180, "SLEEVE_ANGLE")
    if kind == "wrinkle":
        result["frequency"] = number(result["frequency"], .5, 8, "SLEEVE_FREQUENCY")
        result["component_count"] = integer(result["component_count"], 2, 6, "SLEEVE_COMPONENT_COUNT")
    return result


def plan_sleeve_surface(surface, seed):
    surface = normalize_sleeve_surface(surface)
    validate_seed(seed)
    terms = []
    if surface["kind"] == "bow":
        angle = math.radians(surface["angle_degrees"])
        terms.append({"term_id": "bow", "height_mm": surface["height_mm"],
            "wave_number_uv": [math.pi*math.cos(angle), math.pi*math.sin(angle)], "phase_radians": 0.})
    elif surface["kind"] == "wrinkle":
        for index in range(surface["component_count"]):
            name = f"wrinkle-{index+1:02d}"
            derived = int.from_bytes(sha256(f"{seed}/sleeve-surface/{name}".encode()).digest()[:8], "big")
            rng = random.Random(derived)
            angle = math.radians(surface["angle_degrees"]+rng.uniform(-80, 80))
            frequency = surface["frequency"]*rng.uniform(.75, 1.25)*2*math.pi
            terms.append({"term_id": name, "height_mm": surface["height_mm"]*2**(-index-1),
                "wave_number_uv": [frequency*math.cos(angle), frequency*math.sin(angle)],
                "phase_radians": rng.uniform(0, 2*math.pi)})
    return {"kind": surface["kind"], "height_axis_world": [0., 0., 1.], "terms": terms,
        "normal_source": "actual_sheet_tangents_plus_continuous_world_z_height_derivatives",
        "surface_scope": "virtual_height_shading_only_paper_positions_and_refraction_unchanged"}


def height_derivatives(plan, u, v):
    import numpy as np
    u, v = np.broadcast_arrays(u, v)
    height, du, dv = (np.zeros(u.shape, dtype=np.float64) for _ in range(3))
    for term in plan["terms"]:
        ku, kv = term["wave_number_uv"]
        phase = ku*(u-.5)+kv*(v-.5)+term["phase_radians"]
        height += term["height_mm"]*np.cos(phase)
        derivative = -term["height_mm"]*np.sin(phase)
        du += ku*derivative
        dv += kv*derivative
    return height, du, dv


def sleeve_shading_normals(normal, tangents, plan, *, counters=None, sample_uv=None):
    import numpy as np
    from .radiance import count
    if not any(term["height_mm"] for term in plan["terms"]):
        return normal
    if type(tangents) not in (list, tuple) or len(tangents) != 2:
        raise ValueError("OPTICS_SLEEVE_ACTUAL_TANGENTS_REQUIRED")
    su, sv = (np.asarray(value, dtype=np.float64) for value in tangents)
    if any(value.shape != normal.shape or not np.isfinite(value).all() for value in (su, sv)):
        raise ValueError("OPTICS_SLEEVE_TANGENT_FRAME")
    cross = np.cross(su, sv)
    size = np.linalg.norm(cross, axis=-1, keepdims=True)
    if np.any(size < 1e-10) or not np.allclose(cross/size, normal, atol=2e-6):
        raise ValueError("OPTICS_SLEEVE_TANGENT_NORMAL_BINDING")
    h, w = normal.shape[:2]
    u,v=((np.arange(w)[None, :]+.5)/w,(np.arange(h)[:, None]+.5)/h) if sample_uv is None else sample_uv
    if sample_uv is not None:
        u,v=np.broadcast_arrays(u,v)
        if u.shape!=(h,w) or not np.isfinite(u).all() or not np.isfinite(v).all() or np.any((u<0)|(u>1)|(v<0)|(v>1)):
            raise ValueError('OPTICS_SLEEVE_SAMPLE_UV')
    _, du, dv = height_derivatives(plan, u, v)
    # cross(Su + hu*Z, Sv + hv*Z); avoid two additional HxWx3 arrays.
    cross[..., 0] += -du*sv[..., 1]+dv*su[..., 1]
    cross[..., 1] += du*sv[..., 0]-dv*su[..., 0]
    size = np.linalg.norm(cross, axis=-1, keepdims=True)
    if np.any(size < 1e-10) or np.any(np.sum(cross*normal, axis=-1) <= 0):
        raise ValueError("OPTICS_SLEEVE_VIRTUAL_NORMAL_ORIENTATION")
    count(counters, "sleeve_height_derivative_pixels", h*w)
    return (cross/size).astype(np.float32)
