"""Exact scene leaf viewport and common source-material receipt bindings."""
from dataclasses import replace
import math

from score_data_generator.geometry.sheet_map import SheetMap
from .contract import canonical_digest, require
from .sheet_capture import SHEET_SAMPLING_POLICY, validate_sheet_material_receipt, validate_sheet_material_arrays


def validate_scene_material_receipt(receipt, page, plan, mapping, index, *, model=None):
    require(type(receipt) is dict and set(receipt) == {"clean_sample_id", "material", "viewport_to_scene_px",
        "viewport_size_px", "sampling"}, "SCENE_LEAF_RECEIPT_SCHEMA")
    points = mapping.projected_vertices
    size = (mapping.width, mapping.height)
    expected_box = [max(0, math.floor(min(p[k] for p in points)) - 2) for k in range(2)] + [
        min(size[k], math.ceil(max(p[k] for p in points)) + 2) for k in range(2)]
    box = page["crop"]["box_xyxy"]
    require(box == expected_box, "SCENE_ACTUAL_LEAF_CROP_BOUND")
    x0, y0, x1, y1 = box
    local_camera = replace(mapping.camera, width=x1 - x0, height=y1 - y0,
        principal_point_px=(mapping.camera.principal_point_px[0] - x0, mapping.camera.principal_point_px[1] - y0))
    local_map = SheetMap(mapping.surface, local_camera)
    require(receipt["clean_sample_id"] == page["clean_sample_id"] and receipt["viewport_to_scene_px"] == [x0, y0]
        and receipt["viewport_size_px"] == [x1 - x0, y1 - y0], "SCENE_MATERIAL_VIEWPORT_BINDING")
    sampling = receipt["sampling"]
    require(type(sampling) is dict and set(sampling) == {"schema_version", "sampling_policy", "sampling_context_key",
        "source_frame_size", "target_frame_size", "coverage_role", "triangle_id_role", "depth_role",
        "exact_visible_glyph_ink"}, "SCENE_SAMPLING_RECEIPT_SCHEMA")
    partial="capture_policy" in plan
    from score_data_generator.geometry.scene_sampling import SCENE_SAMPLING_POLICY
    selected_policy=SCENE_SAMPLING_POLICY if partial else SHEET_SAMPLING_POLICY
    require(not partial or model is not None,"SCENE_PARTIAL_SAMPLING_MODEL")
    expected_key=canonical_digest({"geometry":model,"sampling_policy":selected_policy}) if partial else canonical_digest(
        {"map":local_map.as_mapping(),"sampling_policy":selected_policy})
    require(sampling["schema_version"] == ("frontmost_scene_leaf_raster_v1" if partial else "world_triangle_sheet_raster_v1")
        and sampling["sampling_policy"] == selected_policy
        and sampling["sampling_context_key"] == expected_key
        and sampling["source_frame_size"] == [mapping.source_width, mapping.source_height]
        and sampling["target_frame_size"] == [x1 - x0, y1 - y0], "SCENE_MATERIAL_SAMPLING_BINDING")
    require(sampling["coverage_role"] == ("amodal_leaf_quadrature_separate_from_frontmost_visibility" if partial else "projected_leaf_subpixel_coverage_not_visible_ink")
        and sampling["triangle_id_role"] == "exact_center_triangle_or_minus_one"
        and sampling["depth_role"] == "exact_center_camera_depth_mm_background_infinite"
        and sampling["exact_visible_glyph_ink"] == "NOT_COMPUTED", "SCENE_MATERIAL_SAMPLING_MEANINGS")
    validate_sheet_material_receipt(receipt["material"], plan["material"], mapping.surface,
        seed=(plan["seed"] + index) % (2**63), camera=local_camera)


def validate_scene_material_arrays(appearance, policy, size, box):
    import numpy as np
    validate_sheet_material_arrays(policy, appearance, size)
    x0, y0, x1, y1 = box
    for array in appearance.values():
        require(not any(np.any(a) for a in (array[:y0], array[y1:], array[y0:y1, :x0], array[y0:y1, x1:])),
            "SCENE_MATERIAL_OUTSIDE_VIEWPORT")
