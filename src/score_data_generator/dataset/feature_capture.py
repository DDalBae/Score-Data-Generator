"""Bind v2 optical feature receipts to actual clean rows and decoded pixels."""
from score_data_generator.geometry.page_map import page_map_from_mapping
from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.optics.feature_anchors import validate_anchor_plan
from score_data_generator.optics.feature_quality import validate_small_feature_receipt, validate_small_feature_pixels
from score_data_generator.optics.policy import OPTICS_POLICY_V2
from .contract import require


def requires_features(capture):
    return capture is not None and capture.get("optics", {}).get("policy_id") == OPTICS_POLICY_V2


def validate_feature_source(capture, clean_visual, *, clean_image_sha256, _transform=None):
    require(requires_features(capture), "FEATURE_CAPTURE_POLICY_REQUIRED")
    require(type(clean_visual) is dict, "FEATURE_CAPTURE_SOURCE_VISUAL_REQUIRED")
    require(capture.get("clean_image_sha256") == clean_image_sha256, "FEATURE_CAPTURE_CLEAN_IMAGE_BINDING")
    plan = capture.get("small_feature_anchor_plan")
    validate_anchor_plan(plan, clean_visual.get("visual_truth", clean_visual), clean_image_sha256=clean_image_sha256)
    transform = page_map_from_mapping(capture["transform"]) if _transform is None else _transform
    require(canonical_json_bytes(transform.as_mapping()) == canonical_json_bytes(capture["transform"]),
        "FEATURE_CAPTURE_MAP_BINDING")
    validate_small_feature_receipt(capture.get("small_feature_quality"), plan, transform, stratum=capture["stratum"],
        quality_policy=capture["optics"].get("feature_quality"), sensor=capture["optics"].get("sensor"))
    return transform


def validate_feature_pixels(capture, clean_rgb, output_rgb, transform):
    validate_small_feature_pixels(capture["small_feature_quality"], clean_rgb, output_rgb, transform,
        capture["small_feature_anchor_plan"], stratum=capture["stratum"],
        quality_policy=capture["optics"].get("feature_quality"), sensor=capture["optics"].get("sensor"))


def load_feature_capture(dataset, row, capture, json, *, output_rgb=None, _transform=None):
    """Use the dataset's actual clean row; callers cannot supply an ROI plan."""
    if not requires_features(capture):
        return None
    clean = dataset.by_id[row["clean_parent_id"]]
    require(clean["sample_id"] == row["clean_parent_id"] and clean["parent_id"] == row["parent_id"]
        and clean["font_id"] == row["font_id"] and clean["page_no"] == row["page_no"]
        and clean.get("view_id") == row.get("view_id") and clean["roles"]["transform"] is None,
        "FEATURE_CAPTURE_CLEAN_ROW_BINDING")
    visual = json(clean["roles"]["visual"])
    image_path = clean["roles"]["image"]
    transform = validate_feature_source(capture, visual, clean_image_sha256=dataset.files[image_path]["sha256"],
        _transform=_transform)
    if output_rgb is not None:
        from .feature_reference import independent_reference
        reference = independent_reference(dataset, image_path, clean["raster_size"], transform,
            capture["small_feature_anchor_plan"])
        validate_small_feature_pixels(capture["small_feature_quality"], None, output_rgb, transform,
            capture["small_feature_anchor_plan"], stratum=capture["stratum"], _reference=reference,
            quality_policy=capture["optics"].get("feature_quality"), sensor=capture["optics"].get("sensor"))
    return {"anchor_plan": capture["small_feature_anchor_plan"], "quality": capture["small_feature_quality"],
        "source_binding": "INDEPENDENTLY_VALIDATED",
        "actual_pixel_replay": "PASSED" if output_rgb is not None else "NOT_COMPUTED_METADATA_ONLY"}
