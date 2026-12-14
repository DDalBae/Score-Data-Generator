"""Core-v1 versioned image profiles with bounded NumPy inverse resampling.

Coordinates are pixel-edge coordinates: pixel (row, col) is sampled at
(col+0.5,row+0.5). Bilinear interpolation uses source sample centers, rounds
channels to nearest-even uint8, and fills white outside their closed support
[0.5,width-0.5] x [0.5,height-0.5]. The binary sampling mask is not an ink,
visibility, or occlusion target. Historical aligned.py bicubic output is intact.
"""

from __future__ import annotations

import copy
import io
import math
import random
from statistics import median
from typing import TYPE_CHECKING, Any, Mapping

from score_data_generator.degradation.aligned import DegradedPage, SmoothPageWarp
from score_data_generator.degradation.geometry_v1 import warp_modern_truth
from score_data_generator.degradation.staff_v1 import warp_staff_truth

if TYPE_CHECKING:
    from PIL import Image

ALGORITHM_ID = "omr_degradation_core_v1_numpy_bilinear_v1"
MAX_BATCH_ROWS = 128
MAX_IMAGE_PIXELS = 16_000_000


def _png(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def warp_image_v1(image: Image.Image, warp: SmoothPageWarp, *, batch_rows: int = MAX_BATCH_ROWS) -> tuple[Image.Image, Image.Image]:
    """Vectorize samples in bounded row batches; no Python per-pixel/column loop."""
    import numpy as np
    from PIL import Image

    if image.size != (warp.width, warp.height):
        raise ValueError("warp/image frame mismatch")
    if not 1 <= batch_rows <= MAX_BATCH_ROWS or warp.width * warp.height > MAX_IMAGE_PIXELS:
        raise ValueError("image batch exceeds bounded remapping budget")
    source = np.asarray(image.convert("RGB"), dtype=np.uint8)
    result = np.full_like(source, 255)
    mask = np.zeros((warp.height, warp.width), dtype=np.uint8)
    columns = np.arange(warp.width)
    xs = columns.astype(np.float64) + 0.5
    displacement = warp.amplitude_px * np.sin(2 * math.pi * xs / warp.width + warp.phase_radians)
    for start in range(0, warp.height, batch_rows):
        end = min(start + batch_rows, warp.height)
        source_y = np.arange(start, end, dtype=np.float64)[:, None] - displacement[None, :]
        valid = (source_y >= 0) & (source_y <= warp.height - 1)
        lower = np.floor(source_y).astype(np.int64)
        weight = (source_y - lower)[..., None]
        low = source[np.clip(lower, 0, warp.height - 1), columns]
        high = source[np.clip(lower + 1, 0, warp.height - 1), columns]
        values = np.rint(low * (1 - weight) + high * weight).astype(np.uint8)
        result[start:end] = np.where(valid[..., None], values, 255)
        mask[start:end] = valid.astype(np.uint8) * 255
    return Image.fromarray(result), Image.fromarray(mask)


def new_degradation(
    image: Image.Image | bytes, clean_staff_truth: Mapping[str, Any], *,
    modern_truth: Mapping[str, Any], preset: str, seed: int, parent_id: str,
    split_family: str, split: str,
) -> DegradedPage:
    """Return in-memory image/staff/modern-truth children; caller owns publication."""
    from PIL import Image, ImageEnhance, ImageFilter

    if preset not in {"mild_scan", "smooth_page_warp"}:
        raise ValueError(f"UNSUPPORTED_DEGRADATION_PRESET: {preset}")
    if type(seed) is not int or not parent_id or not split_family or split not in {"train", "validation", "test"}:
        raise ValueError("degradation requires explicit deterministic lineage")
    if clean_staff_truth.get("coordinate_space") != "RASTER_PIXEL" or clean_staff_truth.get("latent_geometry_status") != "FINAL_SVG_DERIVED":
        raise ValueError("degradation requires actual final-SVG clean staff truth")
    if isinstance(image, bytes):
        with Image.open(io.BytesIO(image)) as opened:
            if opened.format != "PNG":
                raise ValueError("degradation input must be PNG")
            source = opened.convert("RGB")
    else:
        source = image.convert("RGB")
    if source.size != tuple(clean_staff_truth["frames"]["raster_size"]):
        raise ValueError("image/staff frame mismatch")
    if (modern_truth.get("source") != "actual_final_svg" or modern_truth.get("coordinate_space") != "CLEAN_PX"
        or tuple(modern_truth.get("raster_size", ())) != source.size
        or modern_truth.get("page_id") != clean_staff_truth.get("page_id")):
        raise ValueError("modern/staff/image identity or frame mismatch")
    if source.width * source.height > MAX_IMAGE_PIXELS:
        raise ValueError("image exceeds bounded degradation budget")
    spacings = [float(value) for surface in clean_staff_truth["surfaces"] for _, value in surface["local_spacing_px"]]
    if not spacings or any(not math.isfinite(value) or value <= 0 for value in spacings):
        raise ValueError("degradation requires measured positive staff spacing")
    spacing = median(spacings)
    metadata: dict[str, Any] = {
        "algorithm_id": ALGORITHM_ID, "preset": preset, "component_seed": seed,
        "clean_parent_id": parent_id, "split_family": split_family, "split": split,
        "staff_space_px": spacing, "development_only": True,
        "visible_staff_ink_status": "NOT_COMPUTED",
        "sampling_validity_is_not_ink_or_occlusion": True,
    }
    if preset == "mild_scan":
        radius = 0.045 * spacing
        result = ImageEnhance.Contrast(source.filter(ImageFilter.GaussianBlur(radius))).enhance(0.95)
        staff = copy.deepcopy(dict(clean_staff_truth))
        visual = copy.deepcopy(dict(modern_truth))
        mask = Image.new("L", source.size, 255)
        metadata.update({"blur_sigma_staff_spaces": 0.045, "blur_radius_px": radius,
                         "contrast_factor": 0.95, "geometry_unchanged": True,
                         "transform": {"kind": "identity", "geometry_unchanged": True}})
    else:
        warp = SmoothPageWarp(source.width, source.height, 0.6 * spacing, random.Random(seed).uniform(0, 2 * math.pi))
        result, mask = warp_image_v1(source, warp)
        max_step = min(2.0, spacing / 2)
        staff = warp_staff_truth(clean_staff_truth, warp, max_step=max_step)
        visual = warp_modern_truth(modern_truth, warp, max_step=max_step)
        metadata.update({"amplitude_staff_spaces": 0.6, "transform": warp.as_mapping(),
                         "geometry_unchanged": False, "interpolation": "bilinear_vertical_float64_nearest_even_uint8",
                         "pixel_center": "(column+0.5,row+0.5)", "edge_fill": "white_outside_closed_source_sample_center_support",
                         "valid_mask": "all_nonzero_interpolation_samples_inside_source",
                         "max_batch_rows": MAX_BATCH_ROWS})
    metadata["valid_pixel_count"] = mask.histogram()[255]
    metadata["invalid_sampling_pixel_count"] = source.width * source.height - metadata["valid_pixel_count"]
    truth = {"schema_version": "omr_degraded_truth_core_v1", "staff_truth": staff,
             "visual_truth": visual, "development_lineage": metadata}
    return DegradedPage(_png(result), truth, _png(mask), metadata)
