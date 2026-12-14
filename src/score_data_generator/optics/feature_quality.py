"""Local contrast, edge and separable beam-channel admission for new optics.

The historical 64-pixel tile policy is untouched. These bounded, source-owned
image proxies neither recognize a symbol nor claim an exact visible ink mask.
All pixel metrics use final encoded RGB8, allowing independent stored readback.
"""
from collections import deque
import math

from score_data_generator.contracts import canonical_json_bytes

from .feature_anchors import (FAMILIES, MAX_ANCHORS, MAX_PAGE_PIXELS, MAX_ROI_PIXELS,
    digest, target_windows, _require)
from .feature_pixels import linear_rgb, pixel_locations, clear_reference_pixels

POLICY = "source_owned_small_feature_quality_v1"
THRESHOLDS = {
    "easy": {"minimum_contrast_ratio": .60, "minimum_edge_ratio": .35,
        "minimum_detail_retention": .50, "minimum_gap_ratio": .60, "maximum_whiteout_fraction": .50},
    "medium": {"minimum_contrast_ratio": .35, "minimum_edge_ratio": .15,
        "minimum_detail_retention": .30, "minimum_gap_ratio": .35, "maximum_whiteout_fraction": .70},
    "strong_usable": {"minimum_contrast_ratio": .20, "minimum_edge_ratio": .07,
        "minimum_detail_retention": .20, "minimum_gap_ratio": .20, "maximum_whiteout_fraction": .85},
    "optical_challenge": None,
}
METRICS = ("contrast_ratio", "edge_ratio", "detail_retention", "gap_ratio", "whiteout_fraction")
UNKNOWN_REASONS = {"UNKNOWN_ROI_PIXEL_BUDGET", "UNKNOWN_REFERENCE_DOMAIN",
    "UNKNOWN_INSUFFICIENT_DARK_OR_PAPER", "UNKNOWN_SOURCE_CONTACT",
    "UNKNOWN_SOURCE_EDGE_SUPPORT", "UNKNOWN_SOURCE_GAP_NOT_SEPARABLE"}


def _number(value):
    return round(float(value), 8)


def _contact(dark, core):
    """A source-dark component continuing outside the window is ambiguous."""
    import numpy as np
    h, w = dark.shape
    reached = np.zeros_like(dark)
    pending = deque(zip(*np.nonzero(dark & core)))
    while pending:
        y, x = pending.popleft()
        if reached[y, x]:
            continue
        reached[y, x] = True
        if y == 0 or x == 0 or y == h - 1 or x == w - 1:
            return True
        for yy, xx in ((y-1,x), (y+1,x), (y,x-1), (y,x+1)):
            if dark[yy, xx] and not reached[yy, xx]:
                pending.append((yy, xx))
    return False


def prepare_pixel_reference(anchor, reference, sx, sy, valid):
    """Source-only masks and edge weights; no observed child or receipt input."""
    import numpy as np
    before = reference.mean(axis=2, dtype=np.float64)
    x0, y0, x1, y1 = anchor["source_box_px"]
    core = valid & (sx >= x0) & (sx <= x1) & (sy >= y0) & (sy <= y1)
    # A normal staff/ledger crossing is not an independent symbol. Exclude only
    # the narrow actual admitted line neighbourhood; pixels of arbitrary
    # touching glyphs remain ambiguous. This is geometry exclusion, not ink.
    background = np.zeros_like(valid)
    for line in anchor.get("background_lines", []):
        radius = line["radius_px"]
        for a, b in zip(line["points"], line["points"][1:]):
            dx, dy = b[0]-a[0], b[1]-a[1]
            norm = dx*dx + dy*dy
            if not norm:
                continue
            t = np.clip(((sx-a[0])*dx + (sy-a[1])*dy) / norm, 0, 1)
            background |= ((sx-a[0]-t*dx)**2 + (sy-a[1]-t*dy)**2) <= radius*radius
    core &= ~background
    result = {"status": "QUALIFIED", "reason": None, "core_pixels": int(core.sum()),
        "dark_pixels": 0, "paper_pixels": 0, "edge_pairs": 0,
        **{key: None for key in METRICS}}
    prepared = {"result": result, "before": before, "core": core, "stage": "initial"}
    def unknown(reason):
        prepared["result"] = {**result, "status": "UNKNOWN", "reason": reason}
        return prepared
    if not core.any() or np.any(core & ~np.isfinite(before)):
        return unknown("UNKNOWN_REFERENCE_DOMAIN")
    dark = core & (before < .35)
    paper = valid & ~background & (before > .75)
    prepared.update(dark=dark, paper=paper)
    result.update(dark_pixels=int(dark.sum()), paper_pixels=int(paper.sum()))
    if dark.sum() < 2 or paper.sum() < 6:
        return unknown("UNKNOWN_INSUFFICIENT_DARK_OR_PAPER")
    if anchor["family"] != "beam_gap" and _contact((before < .45) & valid & ~background, dark):
        return unknown("UNKNOWN_SOURCE_CONTACT")
    clear_contrast = float(np.median(before[paper]) - np.median(before[dark]))
    prepared.update(clear_contrast=clear_contrast, stage="contrast")
    denominator, pairs, edges = 0., 0, []
    for axis in (0, 1):
        first = (slice(None, -1), slice(None)) if axis == 0 else (slice(None), slice(None, -1))
        second = (slice(1, None), slice(None)) if axis == 0 else (slice(None), slice(1, None))
        old = before[second] - before[first]
        selected = core[first] & core[second] & (np.abs(old) >= .15)
        edges.append((old[selected], selected))
        denominator += float(np.sum(old[selected] ** 2))
        pairs += int(selected.sum())
    result["edge_pairs"] = pairs
    prepared.update(edges=edges, denominator=denominator)
    if pairs < 2 or denominator <= .04:
        return unknown("UNKNOWN_SOURCE_EDGE_SUPPORT")
    prepared["stage"] = "edge"
    if anchor["family"] == "beam_gap":
        upper, lower = anchor["gap_intervals_px"]
        gap = core & (sy > upper[1]) & (sy < lower[0])
        flanks = core & (((sy >= upper[0]) & (sy <= upper[1])) | ((sy >= lower[0]) & (sy <= lower[1])))
        if gap.sum() < 2 or flanks.sum() < 4:
            return unknown("UNKNOWN_SOURCE_GAP_NOT_SEPARABLE")
        clear_gap = float(np.median(before[gap]) - np.median(before[flanks]))
        if clear_gap < .40 or np.mean(before[gap] > .70) < .6:
            return unknown("UNKNOWN_SOURCE_GAP_NOT_SEPARABLE")
        prepared.update(gap=gap, flanks=flanks, clear_gap=clear_gap)
    return prepared


def measure_pixel_reference(prepared, encoded):
    """Measure every current child against independently computed source data."""
    import numpy as np
    result = dict(prepared["result"])
    if prepared["stage"] == "initial":
        return result
    after = linear_rgb(encoded).mean(axis=2, dtype=np.float64)
    dark, paper = prepared["dark"], prepared["paper"]
    contrast = float(np.median(after[paper]) - np.median(after[dark]))
    ratio = contrast / prepared["clear_contrast"]
    result["contrast_ratio"] = _number(ratio)
    result["whiteout_fraction"] = _number(np.mean(np.all(encoded[dark] >= 250, axis=1)))
    if prepared["stage"] == "contrast":
        return result
    numerator = 0.
    for axis, (old, selected) in enumerate(prepared["edges"]):
        first = (slice(None, -1), slice(None)) if axis == 0 else (slice(None), slice(None, -1))
        second = (slice(1, None), slice(None)) if axis == 0 else (slice(None), slice(1, None))
        new = after[second] - after[first]
        numerator += float(np.sum(old * new[selected]))
    edge = numerator / prepared["denominator"]
    result["edge_ratio"] = _number(edge)
    result["detail_retention"] = _number(edge / max(.01, ratio))
    if "gap" in prepared:
        result["gap_ratio"] = _number((np.median(after[prepared["gap"]])
            - np.median(after[prepared["flanks"]])) / prepared["clear_gap"])
    return result


def _measure(anchor, reference, encoded, sx, sy, valid):
    return measure_pixel_reference(prepare_pixel_reference(anchor, reference, sx, sy, valid), encoded)


def proxy_violations(row, threshold):
    if row["status"] != "QUALIFIED" or threshold is None:
        return []
    checks = [("contrast_ratio", "minimum_contrast_ratio"), ("edge_ratio", "minimum_edge_ratio"),
        ("detail_retention", "minimum_detail_retention"), ("gap_ratio", "minimum_gap_ratio")]
    return [key for key, limit in checks if row[key] is not None and row[key] < threshold[limit]] + (
        ["whiteout_fraction"] if row["whiteout_fraction"] > threshold["maximum_whiteout_fraction"] else [])


def _receipt(plan, transform, rows, stratum):
    threshold = THRESHOLDS[stratum]
    families = {}
    for family in FAMILIES:
        selected = [row for row in rows if row["family"] == family]
        qualified = [row for row in selected if row["status"] == "QUALIFIED"]
        families[family] = {**plan["families"][family], "qualified": len(qualified),
            "unknown": len(selected) - len(qualified),
            "failed": sum(bool(row["violations"]) for row in selected),
            "minima": {key: min((row[key] for row in qualified if row[key] is not None), default=None)
                for key in METRICS[:-1]},
            "maximum_whiteout_fraction": max((row["whiteout_fraction"] for row in qualified), default=None)}
    failures = sum(bool(row["violations"]) for row in rows)
    qualified = sum(row["status"] == "QUALIFIED" for row in rows)
    return {"policy": POLICY, "stratum": stratum, "thresholds": None if threshold is None else dict(threshold),
        "status": ("OPTICAL_CHALLENGE" if threshold is None else "REJECTED" if failures else
            "PASSED" if qualified else "UNKNOWN_NO_QUALIFIED_SMALL_FEATURE"),
        "anchor_plan_sha256": plan["plan_sha256"], "source_visual_sha256": plan["source_visual_sha256"],
        "clean_image_sha256": plan["clean_image_sha256"], "map_sha256": digest(transform.as_mapping()),
        "source_frame_size": plan["source_frame_size"], "target_frame_size": [transform.width, transform.height],
        "anchors": rows, "families": families, "qualified_anchors": qualified, "failed_anchors": failures,
        "unknown_anchors": len(rows) - qualified,
        "work_bound": {"selected_anchors": len(rows), "maximum_anchors": MAX_ANCHORS,
            "observed_roi_pixels": sum(row["observed_pixels"] for row in rows),
            "maximum_roi_pixels": MAX_ROI_PIXELS, "maximum_page_pixels": MAX_PAGE_PIXELS,
            "maximum_subpixels_per_reference_pixel": 64, "producer_reference_rerenders": 0},
        "measurement_frame": "same_geometry_directional_clear_linear_reference_final_encoded_rgb8",
        "measurement_scope": "source_owned_envelope_dark_paper_edges_and_separable_beam_channels",
        "metadata_validation_scope": "source_plan_geometry_thresholds_and_receipt_consistency_only",
        "decoded_validation_scope": "independent_sparse_clear_reference_and_actual_final_pixel_replay",
        "recognition_accuracy": "NOT_COMPUTED", "exact_visible_glyph_ink": "NOT_COMPUTED",
        "rendered_staff_contribution": "NOT_COMPUTED"}


def _observe(transform, plan, stratum, patches, *, reference=None):
    _require(stratum in THRESHOLDS, "FEATURE_QUALITY_STRATUM")
    windows = target_windows(transform, plan) if reference is None else reference["windows"]
    rows = []
    for index, (anchor, window) in enumerate(zip(plan["anchors"], windows, strict=True)):
        common = {"anchor_id": anchor["anchor_id"], "family": anchor["family"],
            "target_box_px": window["target_box_px"], "observed_pixels": 0}
        if window["status"] != "WITHIN_BUDGET":
            row = {**common, "status": "UNKNOWN", "reason": window["status"],
                "core_pixels": 0, "dark_pixels": 0, "paper_pixels": 0, "edge_pairs": 0,
                **{key: None for key in METRICS}}
        else:
            clear, output, valid, sx, sy = patches(window)
            row = {**common, "observed_pixels": window["pixels"],
                **(_measure(anchor, clear, output, sx, sy, valid) if reference is None else
                    measure_pixel_reference(reference["patches"][index]["prepared"], output))}
        row["violations"] = proxy_violations(row, THRESHOLDS[stratum])
        rows.append(row)
    return _receipt(plan, transform, rows, stratum)


def observe_small_features(reference_linear_rgb, encoded_rgb, valid, transform, plan, *, stratum, quality_policy=None, sensor=None):
    """Producer: slice its existing clear reference; no clear image is rerendered."""
    import numpy as np
    shape = (transform.height, transform.width)
    _require(reference_linear_rgb.shape == encoded_rgb.shape == shape + (3,)
        and encoded_rgb.dtype == np.uint8 and valid.shape == shape and valid.dtype == np.bool_, "FEATURE_OBSERVER_FRAME")
    def patches(window):
        left, top, right, bottom = window["target_box_px"]
        _, _, sx, sy, tid = pixel_locations(transform, window["target_box_px"])
        domain = valid[top:bottom, left:right]
        _require(np.array_equal(domain, tid >= 0), "FEATURE_OBSERVER_DOMAIN")
        return (reference_linear_rgb[top:bottom, left:right], encoded_rgb[top:bottom, left:right], domain, sx, sy)
    if quality_policy is None:
        return _observe(transform, plan, stratum, patches)
    windows = target_windows(transform, plan)
    prepared = []
    for anchor, window in zip(plan["anchors"], windows, strict=True):
        if window["status"] != "WITHIN_BUDGET":
            prepared.append(None)
            continue
        clear, _, domain, sx, sy = patches(window)
        prepared.append({"prepared": prepare_pixel_reference(anchor, clear, sx, sy, domain)})
    reference = {"windows": windows, "patches": prepared}
    legacy = _observe(transform, plan, stratum, patches, reference=reference)
    from .feature_sensor import sensor_receipt
    return sensor_receipt(legacy, plan, transform, reference, encoded_rgb, quality_policy, sensor)


def prepare_feature_reference(clean_rgb8, transform, plan):
    """Independently reconstruct each bounded clear ROI once for this source/map."""
    return prepare_sparse_reference(clean_rgb8, transform, plan["anchors"], target_windows(transform, plan))


def prepare_sparse_reference(clean_rgb8, transform, anchors, windows):
    """Common sparse reference arithmetic; callers independently bind owners/windows."""
    from score_data_generator.geometry.sheet_sampling import directional_counts
    source = linear_rgb(clean_rgb8)
    _require(source.shape == (transform.source_height, transform.source_width, 3), "FEATURE_REPLAY_SOURCE_FRAME")
    subdivisions = directional_counts(transform) if any(w["status"] == "WITHIN_BUDGET" for w in windows) else ()
    patches = []
    for anchor, window in zip(anchors, windows, strict=True):
        if window["status"] != "WITHIN_BUDGET":
            patches.append(None)
            continue
        xx, yy, sx, sy, tid = pixel_locations(transform, window["target_box_px"])
        clear, valid = clear_reference_pixels(source, transform, xx, yy,
            subdivisions=subdivisions, center=(sx, sy, tid))
        patches.append({"clear": clear, "valid": valid, "sx": sx, "sy": sy,
            "prepared": prepare_pixel_reference(anchor, clear, sx, sy, valid)})
    return {"windows": windows, "patches": patches}


def replay_small_features(clean_rgb8, encoded_rgb8, transform, plan, *, stratum, _reference=None, quality_policy=None, sensor=None):
    """Consumer: reconstruct bounded clear pixels from actual clean RGB only."""
    import numpy as np
    _require(encoded_rgb8.dtype == np.uint8 and encoded_rgb8.shape == (transform.height, transform.width, 3), "FEATURE_REPLAY_OUTPUT_FRAME")
    reference = prepare_feature_reference(clean_rgb8, transform, plan) if _reference is None else _reference
    by_anchor = {window["anchor_id"]: patch for window, patch in zip(reference["windows"], reference["patches"], strict=True)}
    def patches(window):
        left, top, right, bottom = window["target_box_px"]
        patch = by_anchor[window["anchor_id"]]
        return patch["clear"], encoded_rgb8[top:bottom, left:right], patch["valid"], patch["sx"], patch["sy"]
    legacy = _observe(transform, plan, stratum, patches, reference=reference)
    if quality_policy is None:
        return legacy
    from .feature_sensor import sensor_receipt
    return sensor_receipt(legacy, plan, transform, reference, encoded_rgb8, quality_policy, sensor)


def validate_small_feature_receipt(receipt, plan, transform, *, stratum, quality_policy=None, sensor=None):
    """Metadata consistency; actual decoded replay is separately mandatory."""
    if quality_policy is not None:
        from .feature_sensor import validate_sensor_receipt
        legacy = dict(receipt)
        legacy["policy"], legacy["status"] = POLICY, legacy.pop("legacy_status", None)
        legacy.pop("sensor_grid", None)
        validate_small_feature_receipt(legacy, plan, transform, stratum=stratum)
        validate_sensor_receipt(receipt, legacy, plan, quality_policy, sensor)
        return
    _require(stratum in THRESHOLDS, "FEATURE_QUALITY_STRATUM")
    _require(type(receipt) is dict and type(receipt.get("anchors")) is list, "FEATURE_RECEIPT_SCHEMA")
    rows = receipt["anchors"]
    windows = target_windows(transform, plan)
    _require(len(rows) == len(plan["anchors"]), "FEATURE_RECEIPT_ANCHOR_COUNT")
    row_keys = {"anchor_id", "family", "target_box_px", "observed_pixels", "status", "reason",
        "core_pixels", "dark_pixels", "paper_pixels", "edge_pairs", "violations", *METRICS}
    for row, anchor, window in zip(rows, plan["anchors"], windows, strict=True):
        _require(type(row) is dict and set(row) == row_keys and row["anchor_id"] == anchor["anchor_id"]
            and row["family"] == anchor["family"] and canonical_json_bytes(row["target_box_px"]) ==
                canonical_json_bytes(window["target_box_px"]), "FEATURE_RECEIPT_ANCHOR_BINDING")
        observed = window["pixels"] if window["status"] == "WITHIN_BUDGET" else 0
        _require(type(row["observed_pixels"]) is int and row["observed_pixels"] == observed, "FEATURE_RECEIPT_PIXEL_BUDGET")
        for key in ("core_pixels", "dark_pixels", "paper_pixels", "edge_pairs"):
            _require(type(row[key]) is int and 0 <= row[key] <= observed * (2 if key == "edge_pairs" else 1), "FEATURE_RECEIPT_COUNTS")
        _require(row["dark_pixels"] <= row["core_pixels"], "FEATURE_RECEIPT_CORE_COUNTS")
        _require(row["status"] in {"QUALIFIED", "UNKNOWN"}, "FEATURE_RECEIPT_STATUS")
        _require(row["reason"] is None if row["status"] == "QUALIFIED" else row["reason"] in UNKNOWN_REASONS, "FEATURE_RECEIPT_UNKNOWN_REASON")
        if window["status"] != "WITHIN_BUDGET":
            _require(row["reason"] == window["status"], "FEATURE_RECEIPT_BOUND_REASON")
        for key in METRICS:
            value = row[key]
            _require(value is None or type(value) in (int, float) and math.isfinite(value) and -1000 <= value <= 1000,
                "FEATURE_RECEIPT_METRIC")
        if row["status"] == "QUALIFIED":
            _require(all(row[key] is not None for key in METRICS if key != "gap_ratio")
                and (row["gap_ratio"] is not None) == (row["family"] == "beam_gap")
                and row["dark_pixels"] >= 2 and row["paper_pixels"] >= 6 and row["edge_pairs"] >= 2
                and 0 <= row["whiteout_fraction"] <= 1, "FEATURE_RECEIPT_QUALIFICATION")
        _require(row["violations"] == proxy_violations(row, THRESHOLDS[stratum]), "FEATURE_RECEIPT_VIOLATIONS")
    _require(canonical_json_bytes(receipt) == canonical_json_bytes(_receipt(plan, transform, rows, stratum)), "FEATURE_RECEIPT_BINDING")


def validate_small_feature_pixels(receipt, clean_rgb8, encoded_rgb8, transform, plan, *, stratum, _reference=None, quality_policy=None, sensor=None):
    """Every field must replay exactly after explicit eight-decimal rounding."""
    validate_small_feature_receipt(receipt, plan, transform, stratum=stratum, quality_policy=quality_policy, sensor=sensor)
    actual = replay_small_features(clean_rgb8, encoded_rgb8, transform, plan, stratum=stratum, _reference=_reference,
        quality_policy=quality_policy, sensor=sensor)
    _require(canonical_json_bytes(receipt) == canonical_json_bytes(actual), "FEATURE_RECEIPT_ACTUAL_PIXEL_REPLAY")
