"""Exact child lineage, geometry, raster and sampling-mask gates before publish."""

from __future__ import annotations

import io
from pathlib import Path

from score_data_generator.degradation.core_v1 import ALGORITHM_ID, new_degradation
from score_data_generator.execution.quality_io import png, record, require, same


def validate_child(stage: Path, row: dict, *, parent: dict, font_id: str, page_no: int,
                   preset: str, clean_png: Path, staff: dict, visual: dict) -> set[str]:
    from PIL import Image

    clean_id = f'{parent["score_id"]}.{font_id}.p{page_no:03d}'
    directory = f"fonts/{font_id}/{preset}/page_{page_no:03d}"
    expected_row = {"child_id": clean_id + "." + preset, "clean_parent_id": clean_id,
        "composition_id": parent["score_id"], "split": parent["split"], "font_id": font_id,
        "page_no": page_no, "preset": preset, "directory": directory}
    same(row, expected_row, "CHILD_LINEAGE_OR_PLANNED_ROLE_MISMATCH")
    root = stage / directory
    paths = {directory + "/" + name for name in ("page.png", "valid_mask.png", "truth.json", "transform.json")}
    child_truth, transform = record(root / "truth.json"), record(root / "transform.json")
    require(transform.get("algorithm_id") == ALGORITHM_ID, "CHILD_ALGORITHM_BINDING_MISMATCH")
    clean = png(clean_png, visual["raster_size"])
    child = png(root / "page.png", clean.size)
    mask = png(root / "valid_mask.png", clean.size, mode="L")
    histogram = mask.histogram()
    require(sum(histogram[1:255]) == 0, "SAMPLING_MASK_IS_NOT_BINARY")
    # This is an explicit per-sample quality operation, not another corpus run:
    # recompute the bounded pure image/geometry mapping in memory, publish none.
    expected = new_degradation(clean, staff, modern_truth=visual, preset=preset,
        seed=parent["variant_seeds"][preset], parent_id=clean_id,
        split_family=parent["score_id"], split=parent["split"])
    same(transform, expected.metadata, "CHILD_TRANSFORM_OR_LINEAGE_MISMATCH")
    same(child_truth, expected.truth, "CHILD_GEOMETRY_OR_LINEAGE_MISMATCH")
    with Image.open(io.BytesIO(expected.png_bytes)) as image:
        require(child.tobytes() == image.tobytes(), "CHILD_IMAGE_MAPPING_MISMATCH")
    with Image.open(io.BytesIO(expected.valid_mask_png)) as image:
        require(mask.tobytes() == image.tobytes(), "CHILD_SAMPLING_MASK_MISMATCH")
    return paths
