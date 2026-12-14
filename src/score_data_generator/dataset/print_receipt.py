"""Independent print metadata checks; no producer or pixel replay imports."""
from score_data_generator.optics.print_policy import (
    POLICY, ROLES, ORDER, SCOPE, GRID, STENCIL, normalize_print, frame,
    effective, loss_gain_bounds, bounded)
from .contract import require, canonical_digest

FIELDS = {"schema_version", "policy", "seed", "frame", "roles", "source_raster_size",
    "paper_size_mm", "edge_radius_source_px", "processing_order", "stencil", "dropout_grid",
    "scope", "geometric_displacement", "visible_glyph_ink", "pixel_values_replayed",
    "evaluated_source_pixels", "edge_sample_positions", "dropout_sample_positions",
    "changed_pixels_gt_1_over_255", "observed_retention_range", "observed_lost_ink_max",
    "observed_added_ink_max"}


def _same(actual, expected):
    try:
        return canonical_digest(actual) == canonical_digest(expected)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("PRINT_RECEIPT_JSON_VALUE") from None


def validate_print_receipt(receipt, policy, seed, source, paper_mm):
    require(type(receipt) is dict and set(receipt) == FIELDS, "PRINT_RECEIPT_SCHEMA")
    policy = normalize_print(policy)
    paper, radius = frame(source, paper_mm, policy)
    fixed = dict(schema_version=POLICY, policy=policy, seed=seed, frame="SOURCE_PAPER_UV",
        roles=ROLES, source_raster_size=source, paper_size_mm=paper,
        edge_radius_source_px=radius, processing_order=ORDER, stencil=STENCIL,
        dropout_grid=GRID, scope=SCOPE, geometric_displacement="NONE",
        visible_glyph_ink="NOT_COMPUTED", pixel_values_replayed=False)
    require(all(_same(receipt[key], value) for key, value in fixed.items()), "PRINT_RECEIPT_BINDING")
    active = effective(policy)
    total = source[0] * source[1]
    expected_counts = dict(evaluated_source_pixels=total if active else 0,
        edge_sample_positions=4 * total if active and policy["edge_mm"] else 0,
        dropout_sample_positions=4 * total if active and policy["dropout_fraction"] * policy["dropout_loss"] else 0)
    require(all(type(receipt[k]) is int and receipt[k] == v for k, v in expected_counts.items()),
        "PRINT_RECEIPT_EVALUATION_COUNTS")
    changed = receipt["changed_pixels_gt_1_over_255"]
    require(type(changed) is int and 0 <= changed <= (total if active else 0), "PRINT_RECEIPT_CHANGED_COUNT")
    low = high = 1.
    if active:
        high = 1 - policy["density_loss"]
        low = high * (1 - (policy["dropout_loss"] if policy["dropout_fraction"] else 0))
    observed = receipt["observed_retention_range"]
    require(type(observed) is list and len(observed) == 2, "PRINT_RECEIPT_RETENTION")
    for value in observed:
        bounded(value, max(0, low - 2e-7), min(1, high + 2e-7), "RECEIPT_RETENTION")
    require(observed[0] <= observed[1], "PRINT_RECEIPT_RETENTION")
    maxima = []
    for name, bound in zip(("lost", "added"), loss_gain_bounds(policy)):
        value = receipt["observed_" + name + "_ink_max"]
        bounded(value, 0, min(1, bound + 2e-7) if bound else 0, "RECEIPT_CHANGE")
        maxima.append(value)
    require((max(maxima) > 1 / 255) == (changed > 0), "PRINT_RECEIPT_MAX_COUNT")
    if not active:
        require(observed == [1., 1.], "PRINT_RECEIPT_ZERO")
    return {"status": "METADATA_VALIDATED", "pixel_values_replayed": False}
