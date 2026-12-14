"""Small capture/staff product owner used by the common transactional worker."""
import hashlib
from copy import deepcopy
from pathlib import Path
from statistics import median

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.filesystem.records import write_json
from score_data_generator.planning.capture_plan import capture_seed, capture_slot_id
from score_data_generator.geometry.page_map import is_sheet_page_map

TARGET_NAMES = ("amodal_staff_coverage", "overlap_ignore", "sampling_valid_mask")


def clean_image_id(parent, font_id, page_no):
    view = "." + parent["score_view_id"] if parent.get("score_view_id") else ""
    return f'{parent["score_id"]}{view}.{font_id}.p{page_no:03d}'


def target_payloads(targets):
    return {name + ".png": getattr(targets, name + "_png") for name in TARGET_NAMES} | {
        "metadata.json": canonical_json_bytes(targets.metadata)}


def write_targets(directory, targets):
    directory.mkdir(parents=True)
    for name, data in target_payloads(targets).items():
        (directory / name).write_bytes(data)


def build_child(clean_png, staff, visual, targets, parent, slot, font_id, page_no, binding, document, *, context=None, max_working_bytes=None, geometry_source=None,
                donor_png=None, show_through_source_binding=None, source_frame_binding=None):
    if slot["preset"] == "local_corner_curl":
        from score_data_generator.dataset.local_corner import PAPER_MM
        from score_data_generator.dataset.contract import require
        # A direct common-builder caller must present the independently read
        # selected-view source/engraving binding before image or geometry work.
        require(type(source_frame_binding) is dict
            and source_frame_binding.get("paper_size_mm") == PAPER_MM
            and source_frame_binding.get("clean_image_sha256") == hashlib.sha256(clean_png).hexdigest()
            and source_frame_binding.get("source_raster_size") == visual.get("raster_size")
            and type(source_frame_binding.get("source_page_policy_sha256")) is str
            and len(source_frame_binding["source_page_policy_sha256"]) == 64,
            "LOCAL_CORNER_SOURCE_AUTHORITY_REQUIRED")
    from score_data_generator.degradation.capture import compile_capture, render_capture
    from score_data_generator.degradation.capture_geometry import warp_capture_modern_truth
    from score_data_generator.degradation.staff_v3 import warp_staff_truth_v3
    from score_data_generator.supervision.staff_targets import transform_staff_targets

    from score_data_generator.degradation.sampling_context import CaptureSamplingContext
    context = context if context is not None else CaptureSamplingContext()
    optical = slot.get("profile") == "single-page-optics-v1"
    if optical and geometry_source is not None:
        from .geometry_inputs import GeometryInputs
        if not isinstance(geometry_source, GeometryInputs):
            raise ValueError("GEOMETRY_INPUT_SOURCE")
        owned = geometry_source.inputs()
        staff, visual, document = owned["staff"], owned["visual"], owned["document"]
        targets = geometry_source.targets()
    if optical and slot.get("optics", {}).get("policy_id") == "single-page-optics-v2":
        from score_data_generator.optics.feature_anchors import build_anchor_plan
        clean_sha = hashlib.sha256(clean_png).hexdigest()
        feature_binding = (geometry_source.digest if geometry_source is not None else
            hashlib.sha256(canonical_json_bytes(visual)).hexdigest(), clean_sha)
        if getattr(context, "_optical_feature_anchor_binding", None) != feature_binding:
            context._optical_feature_anchor_plan = build_anchor_plan(visual, clean_image_sha256=clean_sha)
            context._optical_feature_anchor_binding = feature_binding
    space = median(value[1] for surface in staff["surfaces"] for value in surface["local_spacing_px"])
    width, height = visual["raster_size"]
    with context.measure("capture_spec_and_surface"):
        spec = compile_capture(slot["preset"], slot["severity"], capture_seed(parent, slot, font_id, page_no),
                               width, height, space, context=context,
                               **{key: slot[key] for key in ("view", "liquids", "ink_attenuation", "material_policy", "sheet", "material", "profile", "optics", "stratum", "radial") if key in slot})
        transform = spec.map()
    if optical and max_working_bytes is not None:
        from .quality_io import require
        require(spec.working_bytes_estimate <= max_working_bytes, "R5_WORKER_BUFFER_ESTIMATE_BUDGET")
    if optical:
        from score_data_generator.optics.capture_policy import MAX_WORKING_BYTES
        from score_data_generator.degradation.sheet_location_cache import MAX_LOCATION_CACHE_BYTES
        remaining = MAX_WORKING_BYTES if max_working_bytes is None else max_working_bytes
        source_bytes = geometry_source.retained_bytes if geometry_source is not None else 0
        context.sheet_location_cache_budget = max(0, min(MAX_LOCATION_CACHE_BYTES,
            remaining - spec.working_bytes_estimate - source_bytes))
    else:
        context.sheet_location_cache_budget = 0
        previous = getattr(context, "_plan", None)
        if hasattr(previous, "enable_location_cache"):
            previous.enable_location_cache(0)
    context.count("compiled_capture_specs")
    if is_sheet_page_map(transform):
        context.source(clean_png)
        if targets.nonstaff_foreground_coverage_png is None:
            raise ValueError("STAFF_TARGET_SOURCE_FOREGROUND_REQUIRED_FOR_GEOMETRIC_OVERLAP")
        context.sheet_plan(transform, reuse_locations=optical).register_targets(targets.amodal_staff_coverage_png,
            targets.nonstaff_foreground_coverage_png)
    with context.measure("rgb_material_and_sampling"):
        result = render_capture(clean_png, spec, context=context, donor_png=donor_png,
            show_through_source_binding=show_through_source_binding)
    if slot.get("profile") == "single-page-optics-v1":
        from .geometry_payloads import transported_payloads
        lineage = child_lineage(parent, font_id, page_no, binding, clean_png)
        geometry = transported_payloads(staff, visual, document, targets, transform, lineage,
            context=context, source=geometry_source)
        if geometry["staff_targets/sampling_valid_mask.png"] != result.valid_mask_png:
            raise ValueError("CAPTURE_STAFF_SAMPLING_FRAME_MISMATCH")
        payloads = {**geometry, "page.png": result.png_bytes,
            "transform.json": canonical_json_bytes({**result.metadata, **lineage}),
            **{"appearance/" + name + ".png": value for name, value in result.support_pngs.items()}}
        context.count("encoded_png_payloads", sum(name.endswith(".png") for name in payloads))
        return child_record(parent, slot, font_id, page_no, spec, result), payloads
    with context.measure("staff_target_sampling"):
        degraded_targets = transform_staff_targets(targets, transform, context=context)
    if degraded_targets.sampling_valid_mask_png != result.valid_mask_png:
        raise ValueError("CAPTURE_STAFF_SAMPLING_FRAME_MISMATCH")
    clean_id = clean_image_id(parent, font_id, page_no)
    lineage = child_lineage(parent, font_id, page_no, binding, clean_png)
    metadata = {**result.metadata, **lineage}
    with context.measure("vector_truth_transport"):
        transported_staff = warp_staff_truth_v3(staff, transform)
        modern = warp_capture_modern_truth(visual, transform)
    paper = {}
    if getattr(transform, "kind", None) in {"paper_uv_spline_capture_v1", "paper_uv_projected_spline_capture_v2", "paper_uv_deep_residual_spline_v1"}:
        from score_data_generator.degradation.paper_quality import measure_paper_capture
        with context.measure("paper_geometry_quality"):
            paper = measure_paper_capture(staff, transported_staff, visual, modern, transform, result)
        metadata["paper_geometry_quality"] = paper
    strong = {}
    strong_pixels = {}
    if getattr(transform, "kind", None) == "capture_injective_surface_v5" or transform.as_mapping().get("kind") == "capture_injective_surface_v5":
        from score_data_generator.degradation.strong_quality import measure_strong_capture
        strong = measure_strong_capture(staff, transported_staff, transform,
            severity=slot["severity"], transported_visual=modern)
        metadata["strong_geometry_quality"] = strong
        from score_data_generator.degradation.strong_pixels import measure_strong_pixels
        strong_pixels = measure_strong_pixels(clean_png, result.png_bytes, targets, degraded_targets,
            result.support_pngs, transported_visual=modern)
        metadata["strong_pixel_quality"] = strong_pixels
    fragments = [fragment for chain in document["chains"] for fragment in chain["fragments"]
                 if fragment["page_no"] == page_no]
    with context.measure("vector_truth_transport"):
        doc = warp_capture_modern_truth({"coordinate_space": "CLEAN_PX", "fragments": fragments}, transform)
    truth = {"schema_version": "omr_degraded_truth_core_v3", "staff_truth": transported_staff,
             "visual_truth": modern, "document_fragments": doc["fragments"], **lineage}
    with context.measure("truth_and_target_serialization"):
        payloads = {"page.png": result.png_bytes, "truth.json": canonical_json_bytes(truth),
                    "transform.json": canonical_json_bytes(metadata)}
        payloads.update({"staff_targets/" + name: value for name, value in target_payloads(degraded_targets).items()})
        payloads.update({"appearance/" + name + ".png": value for name, value in result.support_pngs.items()})
    context.count("encoded_png_payloads", sum(name.endswith(".png") for name in payloads))
    row = child_record(parent, slot, font_id, page_no, spec, result,
        paper=paper, strong=strong, strong_pixels=strong_pixels)
    return row, payloads


def child_lineage(parent, font_id, page_no, binding, clean_png):
    return {"clean_parent_id": clean_image_id(parent, font_id, page_no), "composition_id": parent["score_id"],
        "split_family": parent["score_id"], "split": parent["split"], "font_id": font_id,
        "page_no": page_no, "paired_font_nuisance_seed": parent["paired_capture_seeds"],
        "resource_binding": binding, "clean_image_sha256": hashlib.sha256(clean_png).hexdigest(),
        **({"view_id": parent["score_view_id"]} if parent.get("score_view_id") else {})}


def child_record(parent, slot, font_id, page_no, spec, result, *, paper=None, strong=None, strong_pixels=None):
    paper, strong, strong_pixels = paper or {}, strong or {}, strong_pixels or {}
    clean_id = clean_image_id(parent, font_id, page_no)
    transform = spec.map()
    slot_id = capture_slot_id(slot)
    row = {"child_id": clean_id + "." + slot_id, "clean_parent_id": clean_id,
        "composition_id": parent["score_id"], "split": parent["split"], "font_id": font_id,
        "page_no": page_no, "preset": slot["preset"], "severity": slot["severity"],
        "effects": result.metadata.get("observed_effects", list(spec.effects)), "directory": f"fonts/{font_id}/{slot_id}/page_{page_no:03d}",
        **({"capture_id": slot_id} if "capture_id" in slot else {}),
        "appearance_maps": sorted(result.support_pngs), "staff_targets": "staff_targets",
        **({"view": slot.get("view", "raw_camera"), "paper_geometry_quality": paper,
            "supervision_disposition": result.metadata["supervision_disposition"]} if paper else {}),
        **({"view": slot.get("view", "raw_camera"), "strong_geometry_quality": strong,
            "strong_pixel_quality": strong_pixels} if strong else {})}
    if is_sheet_page_map(transform):
        row.update(raster_size=[transform.width, transform.height], sheet_geometry=True)
    return row


def produce_children(root, page, staff, visual, targets, parent, font_id, binding, document, checked, *, max_working_bytes=None):
    rows = []
    clean = page.png.read_bytes()
    from score_data_generator.degradation.sampling_context import CaptureSamplingContext
    context = CaptureSamplingContext()
    geometry_source = None
    if any(slot.get("profile") == "single-page-optics-v1" for slot in parent["capture_specs"]):
        from .geometry_inputs import GeometryInputs
        geometry_source = GeometryInputs.from_inputs(staff, visual, document, targets)
    for slot in parent["capture_specs"]:
        row, payloads = build_child(clean, staff, visual, targets, parent, slot, font_id, page.page_no, binding, document,
            context=context, geometry_source=geometry_source,
            **({"max_working_bytes": max_working_bytes} if max_working_bytes is not None else {}))
        directory = root / row["directory"]
        for name, data in payloads.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        checked[(font_id, page.page_no, capture_slot_id(slot))] = (deepcopy(row), {
            name: hashlib.sha256(data).hexdigest() for name, data in payloads.items()})
        rows.append(row)
    return rows


def staff_view_rows(stage, metadata, parent):
    rows = []
    for render in metadata["renders"]:
        font = render["font_id"]
        for page in render["pages"]:
            number = page["page_no"]
            clean_id = clean_image_id(parent, font, number)
            prefix = f"fonts/{font}/page_{number:03d}"
            rows.append(_view_row(stage, clean_id, clean_id, parent,
                f"fonts/{font}/raster/page_{number:03d}.png", prefix + ".staff.json", prefix + ".staff_targets"))
    for child in metadata["children"]:
        prefix = child["directory"]
        rows.append(_view_row(stage, child["child_id"], child["clean_parent_id"], parent,
            prefix + "/page.png", prefix + "/truth.json", prefix + "/staff_targets", prefix + "/transform.json"))
        rows[-1]["appearance_support"] = {name: prefix + "/appearance/" + name + ".png" for name in child["appearance_maps"]}
        import json
        transform = json.loads((stage / prefix / "transform.json").read_bytes())
        if transform.get("optics", {}).get("policy_id") == "single-page-optics-v2":
            clean = next(row for row in rows if row["sample_id"] == child["clean_parent_id"])
            visual = f'fonts/{child["font_id"]}/page_{child["page_no"]:03d}.visual.json'
            rows[-1]["quality_source"] = {"sample_id": child["clean_parent_id"],
                "image": clean["image"], "image_sha256": clean["image_sha256"],
                "visual": visual, "visual_sha256": hashlib.sha256((stage / visual).read_bytes()).hexdigest()}
    return rows


def _view_row(stage, sample_id, clean_parent_id, parent, image, truth, targets, transform=None):
    return {"sample_id": sample_id, "clean_parent_id": clean_parent_id, "split_family": parent["score_id"],
        "split": parent["split"], "image": image, "image_sha256": hashlib.sha256((stage / image).read_bytes()).hexdigest(),
        "staff_truth": truth, "targets": {name: targets + "/" + name + ".png" for name in TARGET_NAMES} |
        {"metadata": targets + "/metadata.json"}, "transform": transform,
        **({"view_id": parent["score_view_id"]} if parent.get("score_view_id") else {})}


def write_staff_view(stage, metadata, parent):
    rows = staff_view_rows(stage, metadata, parent)
    (stage / "staff_view.jsonl").write_bytes(b"".join(canonical_json_bytes(row) + b"\n" for row in rows))
    return rows
