"""Declared source-anchored optical proxies, separate from clean readability.

These finite image diagnostics do not prove recognition or exact glyph ink.
Clean composition/layout gates remain unchanged. Challenge data is explicit.
"""
STRATA = ("easy", "medium", "strong_usable", "optical_challenge")
POLICY = "source_anchored_optical_contrast_v1"
THRESHOLDS = {
    "easy": {"minimum_median_contrast_ratio": .65, "maximum_low_contrast_tile_fraction": .05},
    "medium": {"minimum_median_contrast_ratio": .40, "maximum_low_contrast_tile_fraction": .12},
    "strong_usable": {"minimum_median_contrast_ratio": .20, "maximum_low_contrast_tile_fraction": .25},
    "optical_challenge": None,
}


def observe(reference, output, valid, *, stratum):
    import numpy as np
    if stratum not in STRATA: raise ValueError("OPTICAL_QUALITY_STRATUM")
    # Reference and output are linear RGB on identical camera pixel centres.
    before, after = reference.mean(axis=2), output.mean(axis=2)
    ratios = []
    for y in range(0, before.shape[0], 64):
        for x in range(0, before.shape[1], 64):
            box = (slice(y, y + 64), slice(x, x + 64))
            source, changed, domain = before[box], after[box], valid[box]
            dark, paper = (source < .25) & domain, (source > .7) & domain
            if np.count_nonzero(dark) < 4 or np.count_nonzero(paper) < 12: continue
            original = float(source[paper].mean() - source[dark].mean())
            current = float(changed[paper].mean() - changed[dark].mean())
            ratios.append(current / original)
    if not ratios: raise ValueError("OPTICAL_QUALITY_SOURCE_ANCHORS_REQUIRED")
    median = float(np.median(ratios))
    lost = sum(value < .1 for value in ratios) / len(ratios)
    thresholds = THRESHOLDS[stratum]
    passed = thresholds is None or (median >= thresholds["minimum_median_contrast_ratio"]
        and lost <= thresholds["maximum_low_contrast_tile_fraction"])
    return {"policy": POLICY, "stratum": stratum, "thresholds": thresholds,
        "status": "OPTICAL_CHALLENGE" if thresholds is None else "PASSED" if passed else "REJECTED",
        "source_anchor_tiles": len(ratios), "median_contrast_ratio": median,
        "p10_contrast_ratio": float(np.percentile(ratios, 10)), "low_contrast_tile_fraction": lost,
        "measurement_frame": "same_geometry_camera_grid_linear_rgb_source_dark_and_paper_sets",
        "recognition_accuracy": "NOT_COMPUTED", "exact_visible_glyph_ink": "NOT_COMPUTED"}
