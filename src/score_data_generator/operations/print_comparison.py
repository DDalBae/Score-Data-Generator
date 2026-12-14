"""Source-bound comparisons of public, independently decoded optical samples.

No producer or image dependency is imported until an array operation is called.
The input contract is Dataset.load_sample(decode_images=True), not arbitrary
unverified files. A saved report is checked against fresh decoded inputs.
"""
from copy import deepcopy
from hashlib import sha256
import math

from score_data_generator.contracts import canonical_json_bytes

SCHEMA = "source-print-comparison-v1"
REPORT_THRESHOLD_U8 = 1
INK_PROXY_MAX_CHANNEL_U8 = 250
ROI_FAMILIES = ("notehead", "stem", "beam", "dot", "accidental", "text")
ROI_SCOPE = "source_owned_envelope_proxy_not_glyph_segmentation_or_physical_stroke_width"


def _require(ok, reason):
    if not ok:
        raise ValueError("PRINT_COMPARISON_" + reason)


def _digest(value):
    return sha256(canonical_json_bytes(value)).hexdigest()


def _same(first, second, reason):
    _require(canonical_json_bytes(first) == canonical_json_bytes(second), reason)


def _rgb(sample):
    import numpy as np
    value = sample.get("image")
    _require(isinstance(value, np.ndarray) and value.dtype == np.uint8 and value.ndim == 3
        and value.shape[2] == 3 and 0 < value.shape[0] * value.shape[1] <= 16_000_000,
        "DECODED_RGB_REQUIRED")
    return value


def _mask(value, shape, *, binary=False):
    import numpy as np
    _require(isinstance(value, np.ndarray) and value.shape == shape
        and value.dtype == (np.bool_ if binary else np.uint8), "DECODED_MASK_REQUIRED")
    return value


def _distribution(values):
    import numpy as np
    # Fixed integer bins retain small changes without per-sample normalization.
    bins = [0, 1, 2, 4, 8, 16, 32, 64, 128, 256]
    return {"pixels": int(values.size), "min_u8": int(values.min()) if values.size else None,
        "max_u8": int(values.max()) if values.size else None,
        "mean_u8": float(values.mean()) if values.size else None,
        "nonzero_pixels": int(np.count_nonzero(values)),
        "above_threshold_pixels": int(np.count_nonzero(values > REPORT_THRESHOLD_U8)),
        "histogram_edges_u8": bins, "histogram_counts": np.histogram(values, bins=bins)[0].tolist()}


def _status(policy, nonzero, above):
    from score_data_generator.optics.print_policy import effective
    if policy is None:
        return "NOT_REQUESTED"
    if not effective(policy):
        return "REQUESTED_ZERO"
    if not nonzero:
        return "NOT_OBSERVED_AT_STORED_GRID"
    return "OBSERVED" if above else "BELOW_REPORTING_THRESHOLD"


def observe_print_sample(sample):
    """Separate requested axes, stored print-stage net maps and quality status."""
    from score_data_generator.optics.policy import normalize_optics
    from score_data_generator.optics.print_policy import effective, frame
    capture = sample.get("transform")
    if not capture or capture.get("algorithm_id") != "single_page_optical_capture_v1":
        return None
    optics = capture["optics"]
    _same(optics, normalize_optics(optics), "NORMALIZED_OPTICS_REQUIRED")
    policy = optics["appearance"].get("print")
    rgb = _rgb(sample)
    valid = _mask(sample.get("sampling_valid_mask"), rgb.shape[:2], binary=True)
    arrays = sample["paper_appearance"]
    leaf = _mask(arrays.get("leaf_coverage"), rgb.shape[:2])
    domain = valid & (leaf > 0)
    maps = {}
    if policy is not None:
        for role in ("print_lost_ink", "print_added_ink"):
            maps[role] = _distribution(_mask(arrays.get(role), rgb.shape[:2])[domain])
    else:
        _require(not {"print_lost_ink", "print_added_ink"} & set(arrays), "UNREQUESTED_MAPS")
    axes = ([] if policy is None or not effective(policy) else
        [name for name, active in (("density", policy["density_loss"]),
            ("dropout", policy["dropout_fraction"] * policy["dropout_loss"]),
            ("spread", policy["edge_mm"] > 0), ("thin", policy["edge_mm"] < 0)) if active])
    receipt = capture.get("appearance_parameters", {}).get("components", {}).get("print")
    physical = None
    if policy is not None:
        _require(type(receipt) is dict and receipt.get("pixel_values_replayed") is False,
            "PRINT_RECEIPT_REQUIRED")
        paper, radius = frame(capture["source_frame_size"], receipt["paper_size_mm"], policy)
        physical = {"paper_size_mm": paper, "source_frame_size": capture["source_frame_size"],
            "source_pixels_per_mm_xy": [n / mm for n, mm in zip(capture["source_frame_size"], paper)],
            "edge_mm": policy["edge_mm"], "edge_radius_source_px_xy": radius,
            "cell_mm": policy["cell_mm"],
            "cell_source_px_xy": [policy["cell_mm"] * n / mm for n, mm in zip(capture["source_frame_size"], paper)],
            "camera_pixel_radius": "NOT_COMPUTED_NONUNIFORM_MAP",
            "stencil": receipt["stencil"],
            "scope": "source_plane_units_not_calibrated_printer_or_uniform_camera_pixels"}
    nonzero = sum(row["nonzero_pixels"] for row in maps.values())
    above = sum(row["above_threshold_pixels"] for row in maps.values())
    features = sample.get("small_features")
    if optics["policy_id"] == "single-page-optics-v2":
        _require(type(features) is dict and features.get("actual_pixel_replay") == "PASSED"
            and features.get("source_binding") == "INDEPENDENTLY_VALIDATED", "FEATURE_REPLAY_REQUIRED")
    return {"requested_recipe": deepcopy(optics.get("recipe")), "normalized_print_policy": deepcopy(policy),
        "active_axes": axes, "physical": physical,
        "stored_print_stage": {"status": _status(policy, nonzero, above), "maps": maps,
            "reporting_threshold_u8": REPORT_THRESHOLD_U8, "comparison": ">",
            "domain": "valid_and_positive_leaf_coverage", "domain_pixels": int(domain.sum()),
            "scope": "transported_net_pre_camera_print_loss_gain_not_final_rgb_or_axis_contributions"},
        "quality": {"optical": deepcopy(capture["optical_quality"]),
            "small_features": deepcopy(features["quality"]) if features else None},
        "pixel_values_replayed": False, "visible_glyph_ink": "NOT_COMPUTED"}


def _nonprint(optics):
    result = deepcopy(optics)
    result.pop("recipe", None)
    result["appearance"].pop("print", None)
    return result


def _binding(clean, control, effect):
    from score_data_generator.optics.feature_anchors import validate_anchor_plan
    from score_data_generator.optics.print_policy import effective
    from score_data_generator.optics.capture_policy import component_seeds
    from score_data_generator.optics.policy import normalize_optics
    for sample in (clean, control, effect):
        _require(type(sample) is dict, "SAMPLE_REQUIRED")
        _rgb(sample)
        _require(type(sample.get("image_sha256")) is str and len(sample["image_sha256"]) == 64
            and all(c in "0123456789abcdef" for c in sample["image_sha256"]), "IMAGE_SHA_REQUIRED")
    _require(clean.get("transform") is None and clean["sample_id"] == clean["clean_parent_id"]
        and clean.get("coordinate_frame") == "CLEAN_PX", "CLEAN_REQUIRED")
    for sample in (control, effect):
        _require(sample["sample_id"] != clean["sample_id"] and sample.get("coordinate_frame") == "DEGRADED_PX",
            "CAPTURE_CHILD_REQUIRED")
        capture = sample.get("transform")
        _require(type(capture) is dict and capture.get("algorithm_id") == "single_page_optical_capture_v1"
            and capture.get("optics", {}).get("policy_id") == "single-page-optics-v2", "V2_CAPTURE_REQUIRED")
        _same(capture["optics"], normalize_optics(capture["optics"]), "NORMALIZED_OPTICS_REQUIRED")
        _same(capture["component_seeds"], component_seeds(capture["seed"],
            print_transfer="print" in capture["optics"]["appearance"]), "COMPONENT_SEEDS")
        _same(capture["sampling_context_key"], _digest({"map": capture["transform"],
            "sampling_policy": capture["sampling_policy"]}), "SAMPLING_KEY")
        _require(sample["clean_parent_id"] == clean["sample_id"]
            and capture.get("clean_parent_id") == clean["sample_id"]
            and capture.get("clean_image_sha256") == clean["image_sha256"], "CLEAN_IMAGE_BINDING")
        for key in ("parent_id", "font_id", "page_id", "page_no", "split_family", "split"):
            _same(sample[key], clean[key], "SOURCE_" + key.upper())
        _same(sample.get("view_id"), clean.get("view_id"), "SOURCE_VIEW")
        for key in ("font_id", "page_no", "split_family", "split"):
            _same(capture.get(key), sample.get(key), "CAPTURE_" + key.upper())
        # The public row names full_score; its historical capture wire omits
        # view_id. Written-part captures retain the exact explicit view ID.
        view = sample.get("view_id")
        _same(capture.get("view_id"), None if view == "full_score" else view, "CAPTURE_VIEW_ID")
        for key in ("semantic", "alignment", "document"):
            _same(sample[key], clean[key], "SOURCE_" + key.upper())
        _same(capture["source_frame_size"], [clean["image"].shape[1], clean["image"].shape[0]], "SOURCE_FRAME")
        _same(capture["target_frame_size"], [sample["image"].shape[1], sample["image"].shape[0]], "TARGET_FRAME")
        validate_anchor_plan(capture["small_feature_anchor_plan"], clean["visual"],
            clean_image_sha256=clean["image_sha256"])
        _same(sample["small_features"]["anchor_plan"], capture["small_feature_anchor_plan"], "ANCHOR_JOIN")
    first, last = control["transform"], effect["transform"]
    policy = first["optics"]["appearance"].get("print")
    _require(policy is None or not effective(policy), "CONTROL_HAS_PRINT_EFFECT")
    for key in ("transform", "sampling_context_key", "sampling_policy", "seed", "preset", "severity",
            "stratum", "sheet", "source_frame_size", "target_frame_size", "small_feature_anchor_plan"):
        _same(first[key], last[key], "PAIR_" + key.upper())
    _same(first.get("radial"), last.get("radial"), "PAIR_RADIAL")
    for key in ("resource_binding", "paired_font_nuisance_seed"):
        _same(first.get(key), last.get(key), "PAIR_" + key.upper())
    _same(_nonprint(first["optics"]), _nonprint(last["optics"]), "PAIR_NONPRINT_OPTICS")
    _same({k: v for k, v in first["component_seeds"].items() if k != "print"},
        {k: v for k, v in last["component_seeds"].items() if k != "print"}, "PAIR_NONPRINT_SEEDS")
    for key in ("visual", "staff_truth", "staff_metadata"):
        _same(control[key], effect[key], "PAIR_" + key.upper())
    import numpy as np
    for key in ("amodal_staff_coverage", "overlap_ignore", "sampling_valid_mask"):
        left = _mask(control[key], control["image"].shape[:2], binary=key != "amodal_staff_coverage")
        right = _mask(effect[key], effect["image"].shape[:2], binary=key != "amodal_staff_coverage")
        _require(np.array_equal(left, right), "PAIR_" + key.upper())
    _require(np.array_equal(control["paper_appearance"]["leaf_coverage"],
        effect["paper_appearance"]["leaf_coverage"]), "PAIR_LEAF_COVERAGE")
    return {"parent_id": clean["parent_id"], "clean_image_sha256": clean["image_sha256"],
        "font_id": clean["font_id"], "view_id": clean.get("view_id"), "page_id": clean["page_id"],
        "page_no": clean["page_no"], "seed": first["seed"],
        "source_frame_size": first["source_frame_size"], "target_frame_size": first["target_frame_size"],
        "map_sha256": _digest(first["transform"]), "sampling_context_key": first["sampling_context_key"],
        "nonprint_optics_sha256": _digest(_nonprint(first["optics"])),
        "source_visual_sha256": _digest(clean["visual"]),
        "image_payload_sha256": {name: sample["image_sha256"] for name, sample in
            (("clean", clean), ("control", control), ("effect", effect))},
        "decoded_rgb_sha256": {name: sha256(sample["image"].tobytes()).hexdigest() for name, sample in
            (("clean", clean), ("control", control), ("effect", effect))},
        "truth_and_three_masks": "EXACT_PAIR_EQUALITY"}


def _rgb_stats(delta, domain, policy):
    import numpy as np
    pixels = delta[domain]
    if not len(pixels):
        return {"status": "NOT_COMPUTED_EMPTY_REGION", "pixels": 0}
    maximum = np.abs(pixels).max(axis=1)
    changed, above = int(np.count_nonzero(maximum)), int(np.count_nonzero(maximum > REPORT_THRESHOLD_U8))
    return {"status": _status(policy, changed, above), "pixels": len(pixels), "changed_pixels": changed,
        "above_threshold_pixels": above, "brightened_pixels": int(np.any(pixels > 0, axis=1).sum()),
        "darkened_pixels": int(np.any(pixels < 0, axis=1).sum()),
        "max_brightening_u8": max(0, int(pixels.max())),
        "max_darkening_u8": max(0, -int(pixels.min())),
        "mean_signed_channel_delta_u8": float(pixels.mean()),
        "mean_absolute_channel_delta_u8": float(np.abs(pixels).mean()),
        "max_absolute_channel_delta_distribution": _distribution(maximum)}


def _box(row, size):
    box = row.get("geometry", {}).get("bbox_xyxy")
    if (type(box) is not list or len(box) != 4 or not all(type(v) in (int, float)
            and math.isfinite(v) for v in box) or not (0 <= box[0] < box[2] <= size[0]
            and 0 <= box[1] < box[3] <= size[1])):
        return None
    return box


def _crop(box, size):
    return [max(0, math.floor(box[0]) - 8), max(0, math.floor(box[1]) - 8),
        min(size[0], math.ceil(box[2]) + 8), min(size[1], math.ceil(box[3]) + 8)]


def _rois(clean, control, delta, domain, policy):
    import numpy as np
    source_size = [clean["image"].shape[1], clean["image"].shape[0]]
    target_size = [control["image"].shape[1], control["image"].shape[0]]
    source, child = clean["visual"], control["visual"]
    candidates = {name: [] for name in ROI_FAMILIES}
    child_objects = {row["visual_id"]: row for row in child.get("objects", [])}
    child_text = {row["region_id"]: row for row in child.get("text_regions", [])}
    for row in source.get("objects", []):
        cls = row.get("class_key", "")
        family = ("notehead" if cls.startswith("notehead_") else "stem" if cls == "stem" else
            "beam" if cls == "beam" else "dot" if cls == "augmentation_dot" or "staccato" in cls else
            "accidental" if cls.startswith("accidental_") else None)
        if not family or row.get("visibility") != "VISIBLE":
            continue
        if (row.get("source_svg_id") and type(row.get("source_shape_number")) is int
                and row["source_shape_number"] > 0
                and (row.get("semantic_event_ids") or row.get("tone_ids") or row.get("relation_ids"))):
            candidates[family].append((row["visual_id"], row, child_objects.get(row["visual_id"])))
    for row in source.get("text_regions", []):
        if (row.get("source_svg_id") and row.get("source_shape_numbers")
                and row.get("source_alignment") == "PASSED"):
            candidates["text"].append((row["region_id"], row, child_text.get(row["region_id"])))
    result = []
    for family, rows in candidates.items():
        usable = [(identity, row, match) for identity, row, match in rows
            if match and _box(row, source_size) and _box(match, target_size)]
        entry = {"family": family, "source_candidates": len(rows), "usable_candidates": len(usable),
            "selection": "first_source_top_left_then_id_one_per_family_v1", "scope": ROI_SCOPE,
            "source_object_ids": [], "source_bbox_xyxy": None, "camera_bbox_xyxy": None,
            "status": "NOT_COMPUTED", "stats": None}
        if usable:
            identity, row, match = min(usable, key=lambda item:
                (item[1]["geometry"]["bbox_xyxy"][1], item[1]["geometry"]["bbox_xyxy"][0], item[0]))
            box = _crop(_box(match, target_size), target_size)
            x0, y0, x1, y1 = box
            selected = np.zeros(domain.shape, dtype=bool)
            selected[y0:y1, x0:x1] = domain[y0:y1, x0:x1]
            entry.update(source_object_ids=[identity], source_bbox_xyxy=_crop(_box(row, source_size), source_size),
                camera_bbox_xyxy=box, status="SOURCE_OWNED_ENVELOPE_PROXY",
                stats=_rgb_stats(delta, selected, policy))
        result.append(entry)
    return result


def compare_print_pair(clean, control, effect):
    """Compare one same-map pair, rejecting non-print and source mismatches."""
    try:
        binding = _binding(clean, control, effect)
        control_print, effect_print = observe_print_sample(control), observe_print_sample(effect)
        import numpy as np
        delta = effect["image"].astype(np.int16) - control["image"].astype(np.int16)
        valid = control["sampling_valid_mask"]
        leaf = control["paper_appearance"]["leaf_coverage"]
        domain = valid & (leaf > 0)
        ink = domain & (control["image"].max(axis=2) < INK_PROXY_MAX_CHANNEL_U8)
        policy = effect_print["normalized_print_policy"]
        report = {"schema_version": SCHEMA, "clean_sample_id": clean["sample_id"],
            "control_sample_id": control["sample_id"], "effect_sample_id": effect["sample_id"],
            "binding": binding, "control_print": control_print, "effect_print": effect_print,
            "final_rgb": {"frame": "stored_camera_grid", "delta": "effect_minus_same_map_control_srgb_u8",
                "reporting_threshold_u8": REPORT_THRESHOLD_U8, "comparison": ">",
                "valid_region": _rgb_stats(delta, valid, policy),
                "valid_leaf_region": _rgb_stats(delta, domain, policy),
                "control_ink_proxy": {"definition": "valid_positive_leaf_and_control_max_rgb_below_threshold",
                    "max_channel_threshold_u8": INK_PROXY_MAX_CHANNEL_U8,
                    "stats": _rgb_stats(delta, ink, policy)},
                "scope": "final_encoded_rgb_difference_not_individual_mixed_axis_contribution_or_exact_ink"},
            "rois": _rois(clean, control, delta, domain, policy),
            "scope": "source_bound_camera_grid_comparison_not_source_array_calibration_or_recognition",
            "training_admitted": False, "pixel_values_replayed": False}
        return report
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("PRINT_COMPARISON_MALFORMED_SAMPLE") from error


def validate_print_comparison(report, clean, control, effect):
    """Reject altered JSON, including counts/recipes/ROIs, using fresh samples."""
    _same(report, compare_print_pair(clean, control, effect), "REPORT_SOURCE_BINDING")
    return {"status": "SOURCE_BOUND_REPORT_VALIDATED", "pixel_values_replayed": False}
