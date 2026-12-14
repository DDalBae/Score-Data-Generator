"""Bounded actual-PNG/target measurements; no visible-staff inference."""
from __future__ import annotations

import io
import math

from .capture_spec import MAX_BATCH_ROWS, MAX_IMAGE_PIXELS

MAX_GLYPH_ROIS = 2048
MAX_GLYPH_ROI_PIXELS = 65536


def _array(payload, expected=None):
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(payload)) as opened:
        if opened.width * opened.height > MAX_IMAGE_PIXELS or (expected is not None and opened.size != expected):
            raise ValueError("strong pixel measurement image budget/frame mismatch")
        return np.array(opened.convert("L")), opened.size


def _glyph_contrast(image, visual, np):
    values, small, skipped, selected = [], [], 0, 0
    glyphs = [row for row in (visual or {}).get("objects", ()) if row.get("class_key", "").startswith("notehead")]
    for obj in glyphs[:MAX_GLYPH_ROIS]:
        box = obj.get("geometry", {}).get("bbox_xyxy")
        if not box or len(box) != 4 or not all(math.isfinite(v) for v in box):
            skipped += 1
            continue
        x0, y0, x1, y1 = math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3])
        pad = max(3, math.ceil((y1 - y0) * .75))
        left, top, right, bottom = max(0, x0 - pad), max(0, y0 - pad), min(image.shape[1], x1 + pad), min(image.shape[0], y1 + pad)
        if not 0 <= x0 < x1 <= image.shape[1] or not 0 <= y0 < y1 <= image.shape[0] or (right - left) * (bottom - top) > MAX_GLYPH_ROI_PIXELS:
            skipped += 1
            continue
        crop = image[top:bottom, left:right]
        exterior = np.ones(crop.shape, dtype=bool)
        exterior[y0 - top:y1 - top, x0 - left:x1 - left] = False
        if not exterior.any():
            skipped += 1
            continue
        ink_level = float(np.percentile(image[y0:y1, x0:x1], 10))
        paper_level = float(np.percentile(crop[exterior], 90))
        contrast = paper_level - ink_level
        values.append(contrast)
        selected += 1
        small.append({"visual_id": obj["visual_id"], "notehead_bbox_pixel_span": [x1 - x0, y1 - y0],
            "local_contrast_rgb8": contrast})
    return {"status": "MEASURED" if values else "NOT_COMPUTED", "available_noteheads": len(glyphs),
        "evaluated_notehead_rois": selected, "skipped_invalid_or_over_budget_rois": skipped,
        "not_sampled_after_roi_limit": max(0, len(glyphs) - MAX_GLYPH_ROIS),
        "minimum_local_contrast_rgb8": min(values, default=None),
        "median_local_contrast_rgb8": float(np.median(values)) if values else None,
        "lowest_contrast_examples": sorted(small, key=lambda row: (row["local_contrast_rgb8"], row["visual_id"]))[:6],
        "definition": "p90_bbox_exterior_paper_minus_p10_forward_notehead_bbox_pixels",
        "sampling": "first_actual_visual_order_up_to_2048_notehead_rois_at_most_65536_pixels_each",
        "not_silhouette_visibility_or_readability_gate": True}


def measure_strong_pixels(clean_png, degraded_png, clean_targets, degraded_targets, support_pngs, *, transported_visual=None):
    """All arrays are uint8 pages; temporary arithmetic is row-slab bounded.

    A warped target's mass need not equal clean mass after projection. Its
    reported ratio is not a visibility/contribution percentage. Appearance
    fields are independently overlapped with actual PNG ink and ideal staff.
    """
    import numpy as np

    clean, size = _array(clean_png)
    degraded, _ = _array(degraded_png, size)
    clean_staff, _ = _array(clean_targets.amodal_staff_coverage_png, size)
    staff, _ = _array(degraded_targets.amodal_staff_coverage_png, size)
    valid, _ = _array(degraded_targets.sampling_valid_mask_png, size)
    ignore, _ = _array(degraded_targets.overlap_ignore_png, size)
    if not set(np.unique(valid)) <= {0, 255} or not set(np.unique(ignore)) <= {0, 255}:
        raise ValueError("strong pixel measurement requires binary valid/ignore masks")
    if np.any((staff > 0) & (valid == 0)) or np.any((ignore > 0) & (staff == 0)):
        raise ValueError("strong pixel measurement inconsistent target support")
    clean_mass, child_mass, disagreement = 0, 0, 0
    clean_support, child_support, dark_staff, usable_staff, dark_source, dark_result = 0, 0, 0, 0, 0, 0
    for row in range(0, size[1], MAX_BATCH_ROWS):
        stop = row + MAX_BATCH_ROWS
        a, b = clean_staff[row:stop], staff[row:stop]
        clean_mass += int(a.sum(dtype=np.uint64))
        child_mass += int(b.sum(dtype=np.uint64))
        disagreement += int(np.abs(a.astype(np.int16) - b.astype(np.int16)).sum(dtype=np.uint64))
        clean_support += int(np.count_nonzero(a))
        child_support += int(np.count_nonzero(b))
        usable = (b > 32) & (ignore[row:stop] == 0)
        usable_staff += int(np.count_nonzero(usable))
        dark_staff += int(np.count_nonzero(usable & (degraded[row:stop] < 224)))
        dark_source += int(np.count_nonzero(clean[row:stop] < 192))
        dark_result += int(np.count_nonzero((degraded[row:stop] < 224) & (valid[row:stop] > 0)))
    fields = {}
    for name, payload in sorted(support_pngs.items()):
        field, _ = _array(payload, size)
        ink, on_staff, count = 0, 0, 0
        for row in range(0, size[1], MAX_BATCH_ROWS):
            stop = row + MAX_BATCH_ROWS
            affected = (field[row:stop] > 0) & (valid[row:stop] > 0)
            count += int(np.count_nonzero(affected))
            ink += int(np.count_nonzero(affected & (degraded[row:stop] < 224)))
            on_staff += int(np.count_nonzero(affected & (staff[row:stop] > 0)))
        fields[name] = {"nonzero_valid_field_pixels": count, "field_on_actual_png_dark_pixels_lt224": ink,
            "field_on_amodal_staff_support_pixels": on_staff,
            "scope": "appearance_field_intersection_not_causal_visible_ink_attribution"}
    return {"schema_version": "strong_capture_actual_pixel_metrics_v5", "status": "MEASURED",
        "raster_size": list(size), "sampling_valid_fraction": int(np.count_nonzero(valid)) / (size[0] * size[1]),
        "clean_amodal_staff_support_pixels": clean_support, "degraded_amodal_staff_support_pixels": child_support,
        "clean_amodal_staff_coverage_mass_u8": clean_mass, "degraded_amodal_staff_coverage_mass_u8": child_mass,
        "amodal_mass_ratio_after_projection": child_mass / clean_mass if clean_mass else None,
        "amodal_frame_change_l1_u8": disagreement, "clean_png_dark_pixels_lt192": dark_source,
        "degraded_valid_png_dark_pixels_lt224": dark_result, "nonignored_staff_target_pixels_above32": usable_staff,
        "actual_png_dark_pixels_on_nonignored_staff_target": dark_staff,
        "appearance_fields": fields, "notehead_local_contrast": _glyph_contrast(degraded, transported_visual, np),
        "mass_and_dark_overlap_are_not_visible_staff_or_contribution": True,
        "visible_staff_ink": "NOT_COMPUTED", "rendered_staff_contribution": "NOT_COMPUTED",
        "not_human_readability_or_model_accuracy": True}
