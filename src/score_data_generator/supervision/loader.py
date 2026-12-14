"""Small actual image/target development loader with no producer/native imports."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path, PurePosixPath

from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.dataset.sheet_capture import SHEET_ALGORITHM
from score_data_generator.materials.policy import SHEET_CAPTURE_ROLES

TARGET_ROLES = ("amodal_staff_coverage", "overlap_ignore", "sampling_valid_mask")


def _path(root: Path, value: str) -> Path:
    if not isinstance(value, str) or "\\" in value:
        raise ValueError("STAFF_VIEW_REQUIRES_PORTABLE_RELATIVE_PATH")
    relative = PurePosixPath(value)
    if relative.is_absolute() or not relative.parts or any(part in {".", ".."} or ":" in part for part in relative.parts):
        raise ValueError("STAFF_VIEW_PATH_ESCAPES_ROOT")
    candidate = (root / Path(*relative.parts)).resolve(strict=True)
    if not candidate.is_relative_to(root):
        raise ValueError("STAFF_VIEW_PATH_ESCAPES_ROOT")
    return candidate


def _array(path: Path, *, mode: str, size=None, digest=None):
    import numpy as np
    from PIL import Image

    payload = path.read_bytes()
    if digest is not None and hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError("STAFF_VIEW_TARGET_CONTENT_MISMATCH")
    with Image.open(io.BytesIO(payload)) as image:
        if image.format != "PNG" or image.mode != mode or (size is not None and list(image.size) != size):
            raise ValueError("STAFF_VIEW_RASTER_FRAME_OR_MODE_MISMATCH")
        return np.array(image, dtype=np.uint8, copy=True)


def load_staff_sample(root: Path | str, row: dict) -> dict:
    """Load image, actual target arrays, latent curves/instances and split together.

    This input index is a development view of already validated factory output,
    not a dataset-release manifest. No model, prediction, optimizer or resource
    access is created by the loader. uint8 coverage has scale 0..255; masks are
    returned as boolean arrays, with separate names and definitions.
    """
    if "capture_kind" in row:
        raise ValueError("STAFF_VIEW_UNSUPPORTED_CAPTURE_KIND")
    import numpy as np

    root = Path(root).resolve(strict=True)
    for key in ("sample_id", "clean_parent_id", "split_family"):
        if not isinstance(row.get(key), str) or not row[key]:
            raise ValueError("STAFF_VIEW_MISSING_SAMPLE_LINEAGE")
    if row.get("split") not in {"train", "validation", "test"}:
        raise ValueError("STAFF_VIEW_INVALID_SPLIT")
    from score_data_generator.notation.repeat_display import repeat_control_index
    from score_data_generator.notation.ossia import view_index as ossia_view_index
    from score_data_generator.notation.ensemble_display import is_view as ensemble_view
    if "view_id" in row and ((row["view_id"] not in {"compact_satb", "part_002_uncompressed",
            *(f"{kind}_{n:03d}" for kind in ("part", "tab") for n in range(1, 13)),
            *(f"part_{n:03d}_cue" for n in range(1, 5))}
            and repeat_control_index(row['view_id']) is None and ossia_view_index(row['view_id']) is None and not ensemble_view(row['view_id']))
            or not row["clean_parent_id"].startswith(row["split_family"] + "." + row["view_id"] + ".")):
        raise ValueError("STAFF_VIEW_PROJECTION_LINEAGE")
    targets = row.get("targets")
    if not isinstance(targets, dict) or set(targets) != {*TARGET_ROLES, "metadata"}:
        raise ValueError("STAFF_VIEW_MISSING_OR_EXTRA_TARGET_ROLE")
    metadata = parse_json_strict(_path(root, targets["metadata"]).read_bytes())
    if metadata.get("schema_version") != "omr_staff_targets_v3":
        raise ValueError("STAFF_VIEW_UNSUPPORTED_TARGET_SCHEMA")
    if metadata.get("coordinate_space") not in {"CLEAN_PX", "DEGRADED_PX"}:
        raise ValueError("STAFF_VIEW_UNSUPPORTED_TARGET_FRAME")
    if metadata.get("training_admitted") is not False or metadata.get("recognition_prediction") is not False:
        raise ValueError("STAFF_VIEW_INVALID_DEVELOPMENT_BOUNDARY")
    size = metadata["raster_size"]
    image = _array(_path(root, row["image"]), mode="RGB", size=size, digest=row.get("image_sha256"))
    arrays = {role: _array(_path(root, targets[role]), mode="L", size=size,
        digest=metadata["payload_sha256"][role]) for role in TARGET_ROLES}
    for role in TARGET_ROLES[1:]:
        if np.any((arrays[role] != 0) & (arrays[role] != 255)):
            raise ValueError("STAFF_VIEW_NONBINARY_MASK")
        arrays[role] = arrays[role] != 0
    if np.any(arrays["overlap_ignore"] & (arrays["amodal_staff_coverage"] == 0)):
        raise ValueError("STAFF_VIEW_IGNORE_OUTSIDE_STAFF_SUPPORT")
    if not np.any(arrays["amodal_staff_coverage"]) or np.any((arrays["amodal_staff_coverage"] != 0) & ~arrays["sampling_valid_mask"]):
        raise ValueError("STAFF_VIEW_EMPTY_OR_UNDEFINED_STAFF_SUPPORT")
    truth = parse_json_strict(_path(root, row["staff_truth"]).read_bytes())
    # A child truth file may contain the shared modern/staff pair.
    if "staff_truth" in truth:
        truth = truth["staff_truth"]
    expected_frame = "DEGRADED_RASTER_PIXEL" if metadata["coordinate_space"] == "DEGRADED_PX" else "RASTER_PIXEL"
    if truth.get("page_id") != metadata["page_id"] or truth.get("coordinate_space") != expected_frame:
        raise ValueError("STAFF_VIEW_LATENT_TARGET_FRAME_MISMATCH")
    if not truth.get("surfaces") or len(truth["surfaces"]) != metadata["staff_instance_count"]:
        raise ValueError("STAFF_VIEW_INSTANCE_MEMBERSHIP_MISMATCH")
    transform = parse_json_strict(_path(root, row["transform"]).read_bytes()) if row.get("transform") else None
    if metadata["coordinate_space"] == "DEGRADED_PX" and transform is None:
        raise ValueError("STAFF_VIEW_CHILD_TRANSFORM_REQUIRED")
    if transform is not None and metadata["coordinate_space"] == "DEGRADED_PX":
        if transform.get("view_id") != row.get("view_id"):
            raise ValueError("STAFF_VIEW_CHILD_PROJECTION_BINDING")
        if any(transform.get(key) != row[key] for key in ("split", "split_family", "clean_parent_id")):
            raise ValueError("STAFF_VIEW_CHILD_LINEAGE_BINDING_MISMATCH")
        if canonical_json_bytes(transform.get("transform")) != canonical_json_bytes(metadata["clean_to_degraded_frame"]):
            raise ValueError("STAFF_VIEW_TRANSFORM_TARGET_BINDING_MISMATCH")
        if canonical_json_bytes(truth.get("clean_to_degraded_frame")) != canonical_json_bytes(metadata["clean_to_degraded_frame"]):
            raise ValueError("STAFF_VIEW_TRANSFORM_LATENT_BINDING_MISMATCH")
    appearance = {name: _array(_path(root, path), mode="L", size=size)
        for name, path in row.get("appearance_support", {}).items()}
    if transform and transform.get("algorithm_id") == "single_page_optical_capture_v1":
        from score_data_generator.dataset.optical_capture import validate_optical_capture, validate_optical_arrays
        validate_optical_capture(transform, truth)
        validate_optical_arrays(transform, appearance, arrays["sampling_valid_mask"])
        from score_data_generator.dataset.feature_capture import requires_features, validate_feature_source, validate_feature_pixels
        if requires_features(transform):
            source = row.get("quality_source")
            if (type(source) is not dict or set(source) != {"sample_id", "image", "image_sha256", "visual", "visual_sha256"}
                    or source["sample_id"] != row["clean_parent_id"]):
                raise ValueError("STAFF_VIEW_FEATURE_SOURCE_REQUIRED")
            visual_bytes = _path(root, source["visual"]).read_bytes()
            if hashlib.sha256(visual_bytes).hexdigest() != source["visual_sha256"]:
                raise ValueError("STAFF_VIEW_FEATURE_SOURCE_VISUAL_DIGEST")
            visual = parse_json_strict(visual_bytes)
            feature_map = validate_feature_source(transform, visual, clean_image_sha256=source["image_sha256"])
            clean_rgb = _array(_path(root, source["image"]), mode="RGB", size=transform["source_frame_size"], digest=source["image_sha256"])
            validate_feature_pixels(transform, clean_rgb, image, feature_map)
    elif transform and transform.get("algorithm_id") == SHEET_ALGORITHM:
        if set(appearance) != set(SHEET_CAPTURE_ROLES):
            raise ValueError("STAFF_VIEW_SHEET_APPEARANCE_ROLES")
        from score_data_generator.dataset.sheet_capture import validate_sheet_capture, validate_sheet_arrays
        validate_sheet_capture(transform, truth)
        validate_sheet_arrays(transform, appearance, arrays["sampling_valid_mask"])
    elif any(not isinstance(name, str) or not name.endswith("_support") for name in appearance):
        raise ValueError("STAFF_VIEW_INVALID_APPEARANCE_DIAGNOSTIC_NAME")
    if transform and transform.get("algorithm_id") in {"paper_uv_crumple_dried_liquid_v1", "paper_uv_dried_fiber_material_v2", "paper_uv_deep_residual_material_v1"}:
        from score_data_generator.dataset.paper_capture import validate_paper_capture
        validate_paper_capture(transform, truth, appearance, arrays["sampling_valid_mask"])
    return {"sample_id": row["sample_id"], "clean_parent_id": row["clean_parent_id"],
        "split_family": row["split_family"], "split": row["split"], "image": image, **arrays,
        "curves": [surface["ordered_line_curves_px"] for surface in truth["surfaces"]],
        "instances": truth["surfaces"], "notehead_staff_alignment": truth.get("notehead_staff_alignment", []),
        "staff_truth": truth, "target_metadata": metadata, "transform": transform,
        "appearance_support": appearance, "appearance_support_scope": "effect_strength_diagnostic_not_semantic_target",
        "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "recognition_prediction": False, "training_admitted": False,
        **({"small_features": {"anchor_plan": transform["small_feature_anchor_plan"],
            "quality": transform["small_feature_quality"], "source_binding": "INDEPENDENTLY_VALIDATED",
            "actual_pixel_replay": "PASSED"}} if transform and "small_feature_quality" in transform else {}),
        **({"view_id": row["view_id"]} if "view_id" in row else {})}


def iter_staff_samples(root: Path | str, index_path: Path | str):
    """Read a portable JSONL index lazily; duplicate/mixed-split families fail."""
    seen, families = set(), {}
    with Path(index_path).open("r", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                raise ValueError("STAFF_VIEW_EMPTY_INDEX_RECORD")
            row = parse_json_strict(line)
            sample_id, family, split = row.get("sample_id"), row.get("split_family"), row.get("split")
            if sample_id in seen or family in families and families[family] != split:
                raise ValueError("STAFF_VIEW_DUPLICATE_OR_SPLIT_LEAKAGE")
            sample = load_staff_sample(root, row)
            seen.add(sample_id)
            families[family] = split
            yield sample
