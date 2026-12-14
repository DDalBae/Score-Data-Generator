"""Shared pure material policy for world-space sheets; old paper wires stay separate."""
from copy import deepcopy
from math import isfinite, hypot

SHEET_MATERIAL_POLICY = "surface-liquid-material-v1"
LIQUID_KINDS = ("coffee_spill", "poured_trail", "edge_spill", "liquid_splash", "coffee_ring", "water_tide")
HISTORIES = ("stained_flat_then_deformed", "spilled_on_curved_surface")
SHEET_ARRAY_ROLES = {
    "liquid_effect_support": "source_uv_union_geometric_liquid_coverage_not_opacity_or_visibility",
    "liquid_moisture_support": "source_uv_union_moisture_fraction_not_visible_ink",
    "drying_edge_support": "source_uv_deposited_shore_strength_not_a_geometry_edge",
    "wet_reflection_support": "source_uv_actual_normal_light_view_bounded_specular_over_point24",
    "ink_transmittance_support": "source_print_material_contrast_retained_before_illumination_no_ink_loss",
    "surface_illumination_support": "source_uv_abs_actual_normal_diffuse_gain_minus_one_over_point6",
}
SHEET_CAPTURE_ROLES = {**SHEET_ARRAY_ROLES,
    "leaf_coverage": "uint8_projected_sheet_fraction_from_shared_subpixel_inverse_not_visible_ink"}


def _number(value, minimum, maximum, name):
    if type(value) not in (int, float) or not isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("SHEET_MATERIAL_" + name)
    return value


def _vector(value, size, name, *, nonzero=False, unit_domain=False):
    if type(value) not in (list, tuple) or len(value) != size:
        raise ValueError("SHEET_MATERIAL_" + name)
    result = [_number(v, 0 if unit_domain else -10000, 1 if unit_domain else 10000, name) for v in value]
    if nonzero and not any(result):
        raise ValueError("SHEET_MATERIAL_" + name)
    return result


def normalize_sheet_material(value=None):
    if value is None:
        value = {}
    defaults = {"policy_id": SHEET_MATERIAL_POLICY, "history": HISTORIES[0], "paper_reflectance": .92,
        "gravity_world": [0., .35, -1.], "light_direction_world": [-.64, -.48, .6], "liquids": []}
    if type(value) is not dict or set(value) - set(defaults):
        raise ValueError("SHEET_MATERIAL_FIELDS")
    result = {**defaults, **deepcopy(value)}
    if result["policy_id"] != SHEET_MATERIAL_POLICY or result["history"] not in HISTORIES:
        raise ValueError("SHEET_MATERIAL_POLICY_HISTORY")
    _number(result["paper_reflectance"], .75, 1., "PAPER_REFLECTANCE")
    result["gravity_world"] = _vector(result["gravity_world"], 3, "GRAVITY", nonzero=True)
    light = _vector(result["light_direction_world"], 3, "LIGHT", nonzero=True)
    magnitude = hypot(*light)
    result["light_direction_world"] = light if abs(magnitude - 1.) <= 1e-12 else [v / magnitude for v in light]
    if type(result["liquids"]) not in (list, tuple) or len(result["liquids"]) > 8:
        raise ValueError("SHEET_MATERIAL_INSTANCE_BOUND")
    result["liquids"] = [_liquid(row) for row in result["liquids"]]
    return result


def _liquid(value):
    defaults = {"effect": "coffee_spill", "coverage": .28, "concentration": .65,
        "moisture": 0., "drying_fraction": 1., "center_uv": [.48, .38],
        "direction_uv": [.15, 1.], "flow_length": .7}
    if type(value) is not dict or "effect" not in value or set(value) - {*defaults, "color_rgb", "seed"}:
        raise ValueError("SHEET_MATERIAL_LIQUID_FIELDS")
    if value["effect"] == "edge_spill":
        defaults["flow_length"] = 1.5
    result = {**defaults, **deepcopy(value)}
    if result["effect"] not in LIQUID_KINDS:
        raise ValueError("SHEET_MATERIAL_LIQUID_EFFECT")
    result["color_rgb"] = result.get("color_rgb", [147, 100, 55] if result["effect"] != "water_tide" else [211, 220, 221])
    if (type(result["color_rgb"]) not in (list, tuple) or len(result["color_rgb"]) != 3
            or any(type(c) is not int or not 35 <= c <= 245 for c in result["color_rgb"])):
        raise ValueError("SHEET_MATERIAL_LIQUID_COLOR")
    result["color_rgb"] = list(result["color_rgb"])
    for key, low, high in (("coverage", .005, .7), ("concentration", 0, 1), ("moisture", 0, 1),
                           ("drying_fraction", 0, 1), ("flow_length", .03, 2.)):
        _number(result[key], low, high, key.upper())
    result["center_uv"] = _vector(result["center_uv"], 2, "CENTER", unit_domain=True)
    result["direction_uv"] = _vector(result["direction_uv"], 2, "DIRECTION", nonzero=True)
    if "seed" in result and (type(result["seed"]) is not int or not 0 <= result["seed"] < 2**64):
        raise ValueError("SHEET_MATERIAL_SEED")
    return result


def wet_state(moisture):
    return "dry" if moisture == 0 else "partly_dried" if moisture < .65 else "wet"
