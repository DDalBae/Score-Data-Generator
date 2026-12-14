"""Strict, portable controls for a single clean backside source.

The backside reference is an identity, never a path or encoded image. Resolving
and verifying that identity against the clean source catalog belongs to the
capture and dataset owners. This module has no image or filesystem dependency.
"""

import math
import re


POLICY = "source-paper-show-through-v1"
ROLE = "show_through_attenuation"
ROLE_MEANING = "source_paper_scalar_strength_times_mirrored_blurred_donor_ink_proxy_not_visible_ink"
SOURCE_INK_PROXY = "one_minus_mean_linear_rgb"
FILTER = "separable_gaussian_x_then_y_constant_zero_float32"
SAMPLE = "pixel_center_inverse_mirror_x_translation_bilinear_zero_outside"
ORDER = ["linearize_donor_rgb8", "mean_rgb_ink_proxy", "gaussian_x", "gaussian_y",
         "inverse_mirror_x_translation_bilinear", "strength_attenuation"]
MAX_SOURCE_PIXELS = 16_000_000
MAX_SIGMA_SOURCE_PX = 4.
MAX_RADIUS_SOURCE_PX = 12
MAX_TILE_ROWS = 256

_FIELDS = frozenset({"policy_id", "strength", "blur_sigma_mm", "offset_mm",
                     "orientation", "backside"})
_BACKSIDE_FIELDS = frozenset({"clean_sample_id", "clean_image_sha256"})
_SAMPLE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}\Z", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}\Z", re.ASCII)


def bounded_number(value, low, high, name):
    """Reject huge integers before math.isfinite tries float conversion."""
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("SHOW_THROUGH_" + name)
    return float(value)


def normalize_show_through(value):
    """Canonicalize an explicitly selected, bounded P3 policy without I/O."""
    if type(value) is not dict or set(value) - _FIELDS or set(value) & {"policy_id", "backside"} != {"policy_id", "backside"}:
        raise ValueError("SHOW_THROUGH_POLICY_FIELDS")
    if type(value["policy_id"]) is not str or value["policy_id"] != POLICY:
        raise ValueError("SHOW_THROUGH_POLICY_ID")
    backside = value["backside"]
    if type(backside) is not dict or set(backside) != _BACKSIDE_FIELDS:
        raise ValueError("SHOW_THROUGH_BACKSIDE_FIELDS")
    sample_id = backside["clean_sample_id"]
    digest = backside["clean_image_sha256"]
    if type(sample_id) is not str or _SAMPLE_ID.fullmatch(sample_id) is None:
        raise ValueError("SHOW_THROUGH_CLEAN_SAMPLE_ID")
    if type(digest) is not str or _DIGEST.fullmatch(digest) is None:
        raise ValueError("SHOW_THROUGH_CLEAN_IMAGE_SHA256")
    orientation = value.get("orientation", "mirror_x")
    if type(orientation) is not str or orientation != "mirror_x":
        raise ValueError("SHOW_THROUGH_ORIENTATION")
    offset = value.get("offset_mm", [0, 0])
    if type(offset) not in (list, tuple) or len(offset) != 2:
        raise ValueError("SHOW_THROUGH_OFFSET_MM")
    return {
        "policy_id": POLICY,
        "strength": bounded_number(value.get("strength", .10), 0, .20, "STRENGTH"),
        "blur_sigma_mm": bounded_number(value.get("blur_sigma_mm", .30), 0, .60, "BLUR_SIGMA_MM"),
        "offset_mm": [bounded_number(n, -5, 5, "OFFSET_MM") for n in offset],
        "orientation": orientation,
        "backside": {"clean_sample_id": sample_id, "clean_image_sha256": digest},
    }
