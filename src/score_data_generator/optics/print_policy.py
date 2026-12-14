"""Closed, portable controls for a procedural source-raster print proxy."""
from hashlib import sha256
import math

POLICY = "source-print-transfer-v1"
ROLES = {
    "print_lost_ink": "source_uv_max_rgb_ink_proxy_loss_not_visible_symbol_ink",
    "print_added_ink": "source_uv_max_rgb_ink_proxy_gain_not_visible_symbol_ink",
}
DEFAULTS = dict(policy_id=POLICY, strength=1., density_loss=.12,
    dropout_fraction=.08, dropout_loss=.45, cell_mm=.22, edge_mm=0.)
ORDER = ["linear_rgb_ink_difference", "center_and_four_axial_bilinear_offsets",
    "density_and_four_midpoint_cell_transfer", "strength_blend"]
SCOPE = "procedural_raster_print_proxy_not_calibrated_toner_or_visible_ink"
GRID = "paper_mm_origin_top_left_four_pixel_quarter_centers_uint32_cell_hash_v1"
STENCIL = "center_plus_axial_offsets_white_outside_source"
MAX_TILE = 256


def bounded(value, low, high, code):
    # Range comparison precedes float conversion, including arbitrarily large ints.
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("PRINT_" + code)
    return float(value)


def normalize_print(value):
    if type(value) is not dict or set(value) - set(DEFAULTS):
        raise ValueError("PRINT_POLICY_FIELDS")
    result = {**DEFAULTS, **value}
    if type(result["policy_id"]) is not str or result["policy_id"] != POLICY:
        raise ValueError("PRINT_POLICY_ID")
    for key, low, high in (("strength", 0, 1), ("density_loss", 0, .45),
            ("dropout_fraction", 0, .2), ("dropout_loss", 0, .8),
            ("cell_mm", .08, .75), ("edge_mm", -.08, .08)):
        result[key] = bounded(result[key], low, high, "POLICY_" + key.upper())
    return result


def print_seed(droplet_component_seed):
    if type(droplet_component_seed) is not int or not 0 <= droplet_component_seed < 2**63:
        raise ValueError("PRINT_SEED")
    return int.from_bytes(sha256((POLICY + ":" + str(droplet_component_seed)).encode("ascii")).digest()[:8], "big") % 2**63


def frame(source_size, paper_size_mm, policy):
    if (type(source_size) not in (list, tuple) or len(source_size) != 2
            or any(type(n) is not int or n <= 0 for n in source_size)
            or math.prod(source_size) > 16_000_000):
        raise ValueError("PRINT_SOURCE_SIZE")
    if type(paper_size_mm) not in (list, tuple) or len(paper_size_mm) != 2:
        raise ValueError("PRINT_PAPER_SIZE")
    paper = [bounded(n, 1, 2000, "PAPER_SIZE") for n in paper_size_mm]
    radius = [abs(policy["edge_mm"]) * n / mm for n, mm in zip(source_size, paper)]
    if max(radius) > 4:
        raise ValueError("PRINT_EDGE_RASTER_RADIUS_BOUND")
    return paper, radius


def effective(policy):
    return bool(policy["strength"] and (policy["density_loss"] or policy["edge_mm"]
        or policy["dropout_fraction"] * policy["dropout_loss"]))


def loss_gain_bounds(policy):
    if not effective(policy):
        return 0., 0.
    retention = (1 - policy["density_loss"]) * (1 - (
        policy["dropout_loss"] if policy["dropout_fraction"] else 0))
    loss = policy["strength"] * (1 - retention) if policy["edge_mm"] >= 0 else policy["strength"]
    gain = policy["strength"] if policy["edge_mm"] > 0 else 0.
    return loss, gain
