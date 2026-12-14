"""Bounded known-feature measurements on globally aligned logical sensor cells.

These cells integrate the actual final stored RGB8, after any restore/encoding.
They are explicitly not a reconstruction of the original pre-restore signal.
No OCR, glyph silhouette, or recognition decision is made.
"""
import math
from collections import Counter

from .feature_anchors import FAMILIES, _require
from .feature_pixels import linear_rgb
from .feature_sensor_policy import POLICY, MINIMUM_HEIGHT, LIMITS, normalize_feature_quality
from .camera_policy import logical_sensor_size


UNKNOWN = {"UNKNOWN_LEGACY_SOURCE_SUPPORT", "UNKNOWN_LOGICAL_WINDOW", "UNKNOWN_MINIMUM_HEIGHT",
    "UNKNOWN_LOGICAL_DARK_OR_PAPER", "UNKNOWN_LOGICAL_EDGE_SUPPORT", "UNKNOWN_LOGICAL_SEPARATION"}


def _axis_weights(start, stop, stored, logical):
    import numpy as np
    scale = stored / logical
    first, last = math.ceil(start / scale), math.floor(stop / scale)
    if first >= last:
        return None
    pixels = np.arange(start, stop, dtype=np.float64)
    lo = np.arange(first, last, dtype=np.float64)[:, None] * scale
    return np.maximum(0., np.minimum(pixels[None, :] + 1, lo + scale)
        - np.maximum(pixels[None, :], lo)) / scale


def _separations(before, core):
    """Source-bright cells bounded by source-dark cells within one local line."""
    import numpy as np
    dark = (before < .45) & core
    result = np.zeros_like(core)
    for axis in (0, 1):
        seen_before = np.cumsum(dark, axis=axis) - dark
        seen_after = np.flip(np.cumsum(np.flip(dark, axis=axis), axis=axis), axis=axis) - dark
        result |= core & (before > .70) & (seen_before > 0) & (seen_after > 0)
    return result


def measure_sensor_anchor(anchor, window, prepared, encoded, stored_size, logical_size):
    import numpy as np
    row = {"anchor_id": anchor["anchor_id"], "family": anchor["family"], "status": "UNKNOWN",
        "reason": None, "logical_cells": 0, "dark_cells": 0, "paper_cells": 0, "edge_pairs": 0,
        "clear_dark_height_cells": None, "absolute_contrast": None, "detail_retention": None,
        "separation_cells": 0, "separation_contrast": None, "violations": []}
    def unknown(reason):
        return {**row, "reason": reason}
    if prepared is None or prepared["result"]["status"] != "QUALIFIED":
        return unknown("UNKNOWN_LEGACY_SOURCE_SUPPORT")
    left, top, right, bottom = window["target_box_px"]
    wx = _axis_weights(left, right, stored_size[0], logical_size[0])
    wy = _axis_weights(top, bottom, stored_size[1], logical_size[1])
    if wx is None or wy is None:
        return unknown("UNKNOWN_LOGICAL_WINDOW")
    integrate = lambda value: wy @ value.astype(np.float64) @ wx.T
    before = integrate(prepared["before"])
    after = integrate(linear_rgb(encoded).mean(axis=2, dtype=np.float64))
    core = integrate(prepared["core"]) >= .5
    dark, paper = core & (before < .45), before > .75
    row.update(logical_cells=int(before.size), dark_cells=int(dark.sum()), paper_cells=int(paper.sum()))
    ys = np.flatnonzero(dark.any(axis=1))
    height = float(ys[-1] - ys[0] + 1) if ys.size else 0.
    row["clear_dark_height_cells"] = height
    if height < MINIMUM_HEIGHT[anchor["family"]]:
        return unknown("UNKNOWN_MINIMUM_HEIGHT")
    if dark.sum() < LIMITS["minimum_dark_cells"] or paper.sum() < LIMITS["minimum_paper_cells"]:
        return unknown("UNKNOWN_LOGICAL_DARK_OR_PAPER")
    clear_contrast = float(np.median(before[paper]) - np.median(before[dark]))
    contrast = float(np.median(after[paper]) - np.median(after[dark]))
    row["absolute_contrast"] = round(contrast, 8)
    numerator, denominator, pairs = 0., 0., 0
    for axis in (0, 1):
        old, new = np.diff(before, axis=axis), np.diff(after, axis=axis)
        a = (slice(None, -1), slice(None)) if axis == 0 else (slice(None), slice(None, -1))
        b = (slice(1, None), slice(None)) if axis == 0 else (slice(None), slice(1, None))
        select = core[a] & core[b] & (np.abs(old) >= .15)
        numerator += float(np.sum(old[select] * new[select]))
        denominator += float(np.sum(old[select] ** 2))
        pairs += int(select.sum())
    row["edge_pairs"] = pairs
    if pairs < LIMITS["minimum_edge_pairs"] or denominator <= .04:
        return unknown("UNKNOWN_LOGICAL_EDGE_SUPPORT")
    row["detail_retention"] = round(numerator / denominator / max(.01, contrast / clear_contrast), 8)
    separation = _separations(before, core)
    row["separation_cells"] = int(separation.sum())
    # A dot need not have an interior; lines/glyphs requiring internal separation
    # cannot be qualified from surrounding paper alone.
    if anchor["family"] in {"lyric", "tab_digit", "tuplet_digit", "beam_gap"} and not separation.any():
        return unknown("UNKNOWN_LOGICAL_SEPARATION")
    if separation.any():
        row["separation_contrast"] = round(float(np.median(after[separation]) - np.median(after[dark])), 8)
    row["status"] = "QUALIFIED"
    checks = {"absolute_contrast": "minimum_absolute_contrast", "detail_retention": "minimum_detail_retention",
        "separation_contrast": "minimum_separation_contrast"}
    row["violations"] = [key for key, limit in checks.items() if row[key] is not None and row[key] < LIMITS[limit]]
    return row


def augment_receipt(legacy, plan, rows, policy, sensor):
    policy = normalize_feature_quality(policy)
    logical = logical_sensor_size(legacy["target_frame_size"], sensor)
    families = {}
    for family in FAMILIES:
        chosen = [r for r in rows if r["family"] == family]
        qualified = sum(r["status"] == "QUALIFIED" and not r["violations"] for r in chosen)
        failures = sum(bool(r["violations"]) for r in chosen)
        unknown = Counter(r["reason"] for r in chosen if r["status"] == "UNKNOWN")
        if not chosen:
            unknown["UNKNOWN_UNSELECTED_OR_ABSENT_SOURCE_FAMILY"] += 1
        families[family] = {**plan["families"][family], "qualified": qualified, "failed": failures,
            "unknown_reasons": dict(sorted(unknown.items())), "required": family in policy["required_families"],
            "status": "FAILED" if failures else "QUALIFIED" if qualified else "UNKNOWN"}
    unmet = [family for family in policy["required_families"] if families[family]["status"] != "QUALIFIED"]
    failures = sum(f["failed"] for f in families.values())
    qualified = sum(f["qualified"] for f in families.values())
    status = ("REJECTED" if unmet else "OPTICAL_CHALLENGE" if legacy["stratum"] == "optical_challenge" else
        "REJECTED" if legacy["status"] == "REJECTED" or failures else "UNKNOWN_SENSOR_GRID" if not qualified else
        "PASSED_PARTIAL_FAMILIES" if any(f["status"] == "UNKNOWN" for f in families.values()) else "PASSED")
    return {**legacy, "policy": POLICY, "legacy_status": legacy["status"], "status": status,
        "sensor_grid": {"policy": policy, "logical_sensor_size": logical, "minimum_height_cells": dict(MINIMUM_HEIGHT),
            "limits": dict(LIMITS), "anchors": rows, "families": families, "unmet_required_families": unmet,
            "measurement": "globally_aligned_cell_area_projection_of_final_encoded_rgb8_not_original_pre_restore_signal",
            "source_reference": "independently_sampled_same_geometry_clear_pixels",
            "qualification_scope": "selected_source_owned_envelopes_only_not_all_glyphs_or_recognition"}}


def sensor_receipt(legacy, plan, transform, reference, output, policy, sensor):
    size = [transform.width, transform.height]
    logical = logical_sensor_size(size, sensor)
    rows = []
    for anchor, window, patch in zip(plan["anchors"], reference["windows"], reference["patches"], strict=True):
        left, top, right, bottom = window["target_box_px"]
        rows.append(measure_sensor_anchor(anchor, window, None if patch is None else patch["prepared"],
            output[top:bottom, left:right], size, logical))
    return augment_receipt(legacy, plan, rows, policy, sensor)


def validate_sensor_receipt(receipt, legacy, plan, policy, sensor):
    from score_data_generator.contracts import canonical_json_bytes
    rows = receipt.get("sensor_grid", {}).get("anchors")
    _require(type(rows) is list and len(rows) == len(plan["anchors"]), "FEATURE_SENSOR_ANCHORS")
    counts = ("logical_cells", "dark_cells", "paper_cells", "edge_pairs", "separation_cells")
    metrics = ("clear_dark_height_cells", "absolute_contrast", "detail_retention", "separation_contrast")
    keys = {"anchor_id", "family", "status", "reason", "violations", *counts, *metrics}
    for row, anchor, source_row in zip(rows, plan["anchors"], legacy["anchors"], strict=True):
        _require(type(row) is dict and set(row) == keys and row["anchor_id"] == anchor["anchor_id"]
            and row["family"] == anchor["family"], "FEATURE_SENSOR_ANCHOR_BINDING")
        _require(all(type(row[k]) is int and 0 <= row[k] <= 4096 for k in counts)
            and row["logical_cells"] <= 2048 and row["edge_pairs"] <= 2 * row["logical_cells"]
            and row["separation_cells"] <= row["logical_cells"]
            and row["dark_cells"] + row["paper_cells"] <= row["logical_cells"], "FEATURE_SENSOR_COUNTS")
        _require(all(row[k] is None or type(row[k]) in (int, float) and math.isfinite(row[k])
            and -1000 <= row[k] <= 1000 for k in metrics), "FEATURE_SENSOR_METRICS")
        _require(row["status"] in {"QUALIFIED", "UNKNOWN"} and (row["reason"] is None
            if row["status"] == "QUALIFIED" else row["reason"] in UNKNOWN), "FEATURE_SENSOR_STATUS")
        if row["status"] == "QUALIFIED":
            _require(source_row["status"] == "QUALIFIED"
                and row["clear_dark_height_cells"] is not None
                and row["clear_dark_height_cells"] >= MINIMUM_HEIGHT[anchor["family"]]
                and row["dark_cells"] >= LIMITS["minimum_dark_cells"]
                and row["paper_cells"] >= LIMITS["minimum_paper_cells"]
                and row["edge_pairs"] >= LIMITS["minimum_edge_pairs"]
                and row["absolute_contrast"] is not None and row["detail_retention"] is not None,
                "FEATURE_SENSOR_QUALIFICATION")
            if anchor["family"] in {"lyric", "tab_digit", "tuplet_digit", "beam_gap"}:
                _require(row["separation_cells"] > 0 and row["separation_contrast"] is not None,
                    "FEATURE_SENSOR_SEPARATION_QUALIFICATION")
        checks = {"absolute_contrast": "minimum_absolute_contrast", "detail_retention": "minimum_detail_retention",
            "separation_contrast": "minimum_separation_contrast"}
        violations = [key for key, limit in checks.items() if row[key] is not None and row[key] < LIMITS[limit]]
        _require(row["violations"] == (violations if row["status"] == "QUALIFIED" else []), "FEATURE_SENSOR_VIOLATIONS")
    _require(canonical_json_bytes(receipt) == canonical_json_bytes(augment_receipt(legacy, plan, rows, policy, sensor)),
        "FEATURE_SENSOR_RECEIPT_BINDING")
