"""Actual staff-only anti-aliased targets, distinct from sampling and visibility."""
from __future__ import annotations
import copy, hashlib, io
from dataclasses import dataclass
from .staff_sources import isolated_staff_svg, staff_stroke_sources
from score_data_generator.geometry.page_map import is_sheet_page_map

STAFF_TARGET_ALGORITHM = "final-svg-isolated-staff-alpha-overlap-v3"


@dataclass(frozen=True)
class StaffTargets:
    amodal_staff_coverage_png: bytes
    overlap_ignore_png: bytes
    sampling_valid_mask_png: bytes
    metadata: dict
    # Reused internally across children; not a required published target role.
    nonstaff_foreground_coverage_png: bytes | None = None


def _png(image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def _isolated_coverage(svg: bytes, size: tuple[int, int], *, staff: bool):
    import numpy as np
    from PIL import Image
    import resvg_py

    payload = resvg_py.svg_to_bytes(svg_string=svg.decode("utf-8"), dpi=180, skip_system_fonts=True)
    with Image.open(io.BytesIO(payload)) as opened:
        if opened.size != size:
            raise ValueError("STAFF_TARGET_ISOLATED_RASTER_SIZE_MISMATCH")
        rgba = np.asarray(opened.convert("RGBA"), dtype=np.uint16)
    # Staff is geometric source-paint coverage. Non-staff support includes the
    # actual non-white foreground paint, not transparent or paper-white space.
    coverage = rgba[:, :, 3] if staff else (
        (255 - rgba[:, :, :3].min(axis=2)) * rgba[:, :, 3] + 127) // 255
    return Image.fromarray(coverage.astype(np.uint8))


def _package(coverage, overlap, valid, metadata, *, foreground=None) -> StaffTargets:
    import numpy as np

    arrays = [np.asarray(value, dtype=np.uint8) for value in (coverage, overlap, valid)]
    if len({array.shape for array in arrays}) != 1:
        raise ValueError("STAFF_TARGET_FRAME_MISMATCH")
    if not np.any(arrays[0]) or np.any((arrays[1] != 0) & (arrays[0] == 0)):
        raise ValueError("STAFF_TARGET_EMPTY_OR_IGNORE_OUTSIDE_SUPPORT")
    if np.any((arrays[0] != 0) & (arrays[2] == 0)):
        raise ValueError("STAFF_TARGET_OUTSIDE_DEFINED_SAMPLING")
    if any(np.any((array != 0) & (array != 255)) for array in arrays[1:]):
        raise ValueError("STAFF_TARGET_BINARY_MASK_REQUIRED")
    payloads = tuple(_png(value) for value in (coverage, overlap, valid))
    metadata = {**metadata, "raster_size": list(coverage.size),
        "pixel_counts": {"amodal_staff_support": int(np.count_nonzero(arrays[0])),
            "overlap_ignore": int(np.count_nonzero(arrays[1])),
            "sampling_valid": int(np.count_nonzero(arrays[2]))},
        "payload_sha256": dict(zip(("amodal_staff_coverage", "overlap_ignore", "sampling_valid_mask"),
            (hashlib.sha256(payload).hexdigest() for payload in payloads)))}
    return StaffTargets(*payloads, metadata, _png(foreground) if foreground is not None else None)


def clean_staff_targets(index, clean_staff_truth: dict) -> StaffTargets:
    """Two in-memory isolated resvg passes per clean, reused for every child.

    Neither Verovio nor a font load is invoked. Main score bytes remain intact.
    Overlap-ignore is a conservative anti-aliased support intersection, not
    occlusion, visibility, or exclusive staff/non-staff segmentation.
    """
    import numpy as np
    from PIL import Image

    sources = staff_stroke_sources(index, clean_staff_truth)
    coverage = _isolated_coverage(isolated_staff_svg(index, sources, staff_only=True), index.raster_size, staff=True)
    foreground = _isolated_coverage(isolated_staff_svg(index, sources, staff_only=False), index.raster_size, staff=False)
    overlap = Image.fromarray(((np.asarray(coverage) > 0) & (np.asarray(foreground) > 0)).astype(np.uint8) * 255)
    valid = Image.new("L", index.raster_size, 255)
    metadata = {"schema_version": "omr_staff_targets_v3", "algorithm_id": STAFF_TARGET_ALGORITHM,
        "page_id": clean_staff_truth["page_id"], "coordinate_space": "CLEAN_PX",
        "final_svg_sha256": index.payload_sha256, "source_strokes": sources,
        "staff_instance_count": len(clean_staff_truth["surfaces"]),
        "line_instance_count": len({row["line_id"] for row in sources}),
        "definitions": {
            "amodal_staff_coverage": "uint8_0_255_actual_staff_only_resvg_source_paint_alpha",
            "overlap_ignore": "binary_intersection_of_nonzero_staff_alpha_and_nonstaff_foreground_ink_support",
            "sampling_valid_mask": "binary_defined_source_sampling_not_ink_or_occlusion",
            "line_identity": "compact_native_stroke_inverse_pullback_query_multilabel_not_exclusive_segmentation",
            "appearance_support": "SEPARATE_CAPTURE_DIAGNOSTIC_FIELDS_NOT_STAFF_LABELS"},
        "antialiasing": "same_resvg_native_raster_grid_as_main_score",
        "source_stroke_policy": "native_width_cap_inherited_paint_and_nested_transforms_preserved",
        "isolated_pass_count": 2, "visible_staff_ink": {"status": "NOT_COMPUTED"},
        "rendered_staff_contribution": {"status": "NOT_COMPUTED"},
        "training_admitted": False, "recognition_prediction": False}
    if index.root.get('data-omr-shared-tab-tie-repairs') is not None:
        from score_data_generator.rendering.tab_tie import repair_inventory
        metadata['tab_tie_repair_markers'] = repair_inventory(index)
    return _package(coverage, overlap, valid, metadata, foreground=foreground)


def transform_staff_targets(clean: StaffTargets, capture_map, *, context=None) -> StaffTargets:
    """Transport ideal support only, using the image's identical inverse sampler.

    Lens blur/shadow/noise do not alter latent target values. Transform each
    coverage separately before intersecting: filtering can create new overlap
    even where the two original clean supports were disjoint.
    """
    import numpy as np
    from PIL import Image
    from score_data_generator.degradation.capture_raster import warp_capture_images

    with Image.open(io.BytesIO(clean.amodal_staff_coverage_png)) as image:
        coverage_source = image.convert("L")
    if clean.nonstaff_foreground_coverage_png is None and not capture_map.geometry_unchanged:
        raise ValueError("STAFF_TARGET_SOURCE_FOREGROUND_REQUIRED_FOR_GEOMETRIC_OVERLAP")
    source_support = clean.nonstaff_foreground_coverage_png or clean.overlap_ignore_png
    with Image.open(io.BytesIO(source_support)) as image:
        foreground_source = image.convert("L")
    if is_sheet_page_map(capture_map):
        from score_data_generator.degradation.sampling_context import CaptureSamplingContext
        from score_data_generator.degradation.sheet_raster import SheetSamplingContext, sample_sheet_arrays
        context = context if context is not None else CaptureSamplingContext()
        sheet = context if isinstance(context, SheetSamplingContext) else context.sheet_plan(capture_map)
        sampled = sheet.sampled_targets(clean.amodal_staff_coverage_png, source_support)
        if sampled is None:
            arrays = (context.targets(clean.amodal_staff_coverage_png, source_support) if hasattr(context, "targets") else
                tuple(np.asarray(image, dtype=np.float32)/255 for image in (coverage_source, foreground_source)))
            sampled, _ = sample_sheet_arrays(arrays, sheet, roles=("ideal_ink", "ideal_ink"))
        coverage, ignore_coverage = (Image.fromarray(np.rint(a*255).clip(0, 255).astype(np.uint8)) for a in sampled)
        valid = Image.fromarray(sheet.source_valid.astype(np.uint8)*255)
    elif getattr(capture_map, "kind", None) == "paper_uv_deep_residual_spline_v1":
        from score_data_generator.degradation.deep_raster import sample_deep_material
        arrays = (context.targets(clean.amodal_staff_coverage_png, source_support) if context is not None else
            tuple(np.asarray(image,dtype=np.float32)/255 for image in (coverage_source,foreground_source)))
        (coverage, ignore_coverage), valid = sample_deep_material(arrays, capture_map, rgb_count=0, context=context)
    else:
        (coverage, ignore_coverage), valid = warp_capture_images(
            ((coverage_source, True), (foreground_source, True)), capture_map)
    overlap = Image.fromarray(((np.asarray(ignore_coverage) > 0) & (np.asarray(coverage) > 0)).astype(np.uint8) * 255)
    metadata = copy.deepcopy(clean.metadata)
    metadata.pop('tab_tie_repair_markers', None)  # Clean target owns the original paths.
    metadata.update(coordinate_space="DEGRADED_PX", clean_to_degraded_frame=capture_map.as_mapping(),
        clean_target_sha256=clean.metadata["payload_sha256"],
        antialiasing="clean_native_resvg_coverage_then_same_geometric_inverse_sampler_as_image_no_appearance",
        isolated_pass_count=0, source_isolated_passes_reused=True)
    metadata["definitions"]["overlap_ignore"] = "binary_intersection_of_separately_geometrically_sampled_staff_and_nonstaff_ink_supports"
    return _package(coverage, overlap, valid, metadata)
