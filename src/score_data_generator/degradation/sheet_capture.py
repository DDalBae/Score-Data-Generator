"""Render a new world-sheet leaf through one declared material and sampler."""
from __future__ import annotations

from .sheet_raster import SheetSamplingContext, sample_sheet_arrays, SHEET_SAMPLING_POLICY


def render_sheet_leaf(image,spec,*,context=None,light_direction=None,background=(.20,.19,.17),source_targets=None,return_linear=False):
    import numpy as np
    from PIL import Image
    from .sheet_material import build_sheet_material
    from score_data_generator.materials.policy import normalize_sheet_material
    from .dried_pigment import linear_to_srgb
    rgb=np.asarray(image.convert("RGB"),dtype=np.uint8)
    if rgb.shape[:2]!=(spec.transform.source_height,spec.transform.source_width):
        raise ValueError("SHEET_CAPTURE_SOURCE_SIZE")
    if context is None: context=SheetSamplingContext(spec.transform)
    context.require_map(spec.transform)
    if source_targets is not None:
        if len(source_targets)!=2: raise ValueError("SHEET_SOURCE_TARGET_PAIR")
        context.register_targets(*source_targets)
    if light_direction is not None and normalize_sheet_material({**spec.material,"light_direction_world":list(light_direction)}) != spec.material:
        raise ValueError("SHEET_CAPTURE_LIGHT_REQUIRES_DECLARED_MATERIAL_POLICY")
    source,fields,material_metadata=build_sheet_material(rgb,spec.material,spec.transform.surface,seed=spec.seed,
            light_direction=light_direction,camera_position_mm=spec.transform.camera.position_mm())
    names=tuple(fields)
    targets=context.pending_target_arrays
    sampled,coverage=sample_sheet_arrays((source,*(fields[k] for k in names),*targets),context,
            roles=("linear_rgb",*("continuous" for _ in names),*("ideal_ink" for _ in targets)))
    if targets:
        context.store_sampled_targets(sampled[-2:])
    if return_linear:
        output=sampled[0]
    else:
        composite=sampled[0]+(1-coverage)[...,None]*np.asarray(background,dtype=np.float32)
        encoded=np.rint(linear_to_srgb(np.clip(composite,0,1))*255).astype(np.uint8)
        output=Image.fromarray(encoded)
    metadata={"schema_version":"world_triangle_sheet_raster_v1","sampling_policy":SHEET_SAMPLING_POLICY,
              "sampling_context_key":context.key,"source_frame_size":[spec.transform.source_width,spec.transform.source_height],
              "target_frame_size":[spec.transform.width,spec.transform.height],"material_parameters":material_metadata,
              "coverage_role":"projected_leaf_subpixel_coverage_not_visible_ink","triangle_id_role":"exact_center_triangle_or_minus_one",
              "depth_role":"exact_center_camera_depth_mm_background_infinite","exact_visible_glyph_ink":"NOT_COMPUTED"}
    return output,{**dict(zip(names,sampled[1:1+len(names)],strict=True)),"leaf_coverage":coverage},metadata,context


def render_sheet_capture(image,spec,*,context=None):
    """Common product adapter; rich geometric arrays remain in the shared plan."""
    import io
    import numpy as np
    from PIL import Image
    from .capture import CaptureResult,_png
    from score_data_generator.materials.policy import SHEET_CAPTURE_ROLES
    if context is not None and hasattr(context,"source"):
        source,_=context.source(image)
        sheet_context=context.sheet_plan(spec.transform)
    else:
        if isinstance(image,bytes):
            with Image.open(io.BytesIO(image)) as opened: source=opened.convert("RGB")
        else: source=image.convert("RGB")
        sheet_context=context
    result,fields,metadata,sheet_context=render_sheet_leaf(source,spec,context=sheet_context)
    valid=Image.fromarray(sheet_context.source_valid.astype(np.uint8)*255)
    roles=dict(SHEET_CAPTURE_ROLES)
    metadata={**spec.as_mapping(),**metadata,"transform":spec.transform.as_mapping(),
              "observed_effects":list(spec.effects),"appearance_support":roles,
              "sampling_valid_mask":"inverse_source_sampling_defined_at_pixel_center_not_ink_not_occlusion",
              "valid_pixel_count":int(sheet_context.source_valid.sum()),
              "clipped_pixel_count":spec.transform.width*spec.transform.height-int(sheet_context.source_valid.sum()),
              "pixel_centers":"pixel_edge_coordinates_(column+.5,row+.5)",
              "interpolation":SHEET_SAMPLING_POLICY,"actual_occlusion":"NONE_GLOBALLY_INJECTIVE_SINGLE_LEAF",
              "semantic_graph":"UNCHANGED_AMODAL_SOURCE","visible_staff_ink_status":"NOT_COMPUTED",
              "rendered_staff_contribution":"NOT_COMPUTED","supervision_disposition":"AMODAL_WITH_APPEARANCE_EFFECTS"}
    return CaptureResult(_png(result),_png(valid),{name:_png(Image.fromarray(np.rint(field*255).clip(0,255).astype(np.uint8))) for name,field in fields.items()},metadata)
