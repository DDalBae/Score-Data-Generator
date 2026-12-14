"""Real paper-UV effects and shared inverse capture, with explicit array roles."""
from __future__ import annotations
import io

PAPER_ARRAY_ROLES = {
    "surface_illumination_support": "uint8_abs_gain_minus_one_over_point42_diagnostic",
    "liquid_effect_support": "uint8_union_of_source_uv_liquid_opacity_same_inverse_resampling",
    "ink_transmittance_support": "uint8_fraction_of_source_ink_contrast_retained_by_print_material_before_illumination_zero_outside_domain",
}


def render_paper_capture(image, spec, *, context=None):
    from PIL import Image
    from .capture import CaptureResult, _png, _local_contrast_quality
    from .capture_raster import warp_capture_images
    from .paper_liquids import apply_paper_appearance

    reference_linear = None
    if context is not None:
        source, reference_linear = context.source(image)
    elif isinstance(image, bytes):
        with Image.open(io.BytesIO(image)) as opened: source = opened.convert("RGB")
    else: source = image.convert("RGB")
    if source.size != (spec.width, spec.height): raise ValueError("PAPER_CAPTURE_SOURCE_FRAME_MISMATCH")
    transform = spec.map()
    from .paper_material_spec import PaperMaterialCaptureSpec
    if isinstance(spec, PaperMaterialCaptureSpec):
        import numpy as np
        from .dried_pigment import material_arrays, srgb_to_linear
        from .material_raster import sample_linear_material
        from .deep_residual import DeepResidualCaptureSpec
        if isinstance(spec, DeepResidualCaptureSpec):
            from .deep_raster import sample_deep_material
            sample_linear_material = sample_deep_material
        working, fields, parameters = material_arrays(source, spec, transform)
        if reference_linear is None:
            reference_linear = srgb_to_linear(np.asarray(source)).astype(np.float32)
        sampled, validity = sample_linear_material((working, reference_linear, *fields), transform,
            **({"context": context} if isinstance(spec, DeepResidualCaptureSpec) else {}))
    else:
        working, fields, parameters = apply_paper_appearance(source, spec, transform)
        sampled, validity = warp_capture_images(((working, False), (source, False),
            *((field, True) for field in fields)), transform, max_images=5, max_channels=9)
    result, reference, *fields = sampled
    valid_count = validity.histogram()[255]
    if valid_count < spec.width * spec.height * .55:
        raise ValueError("CAPTURE_SOURCE_DOMAIN_LOSS: paper retained sampling area below bound")
    quality = _local_contrast_quality(reference, result, spec)
    quality["local_reference"] = "same_geometry_clean_ink_and_paper_before_all_paper_effects"
    disposition = "AMODAL_CHALLENGE" if spec.ink_attenuation >= .35 else "AMODAL_WITH_APPEARANCE_EFFECTS"
    metadata = {**spec.as_mapping(), "transform": transform.as_mapping(),
        "observed_effects": (["crumpled_flattened"] if not transform.surface.is_flat else [])
            + [name for name, row in parameters["source_uv_observations"].items() if row["support_pixels"] > 0],
        "geometry_unchanged": transform.geometry_unchanged, "parameters": {"paper_surface_and_liquid": parameters},
        "sampling_valid_mask": "inverse_source_sampling_defined_not_ink_not_occlusion",
        "valid_pixel_count": valid_count, "clipped_pixel_count": spec.width * spec.height - valid_count,
        "pixel_centers": "pixel_edge_coordinates_(column+.5,row+.5)",
        "interpolation": "single_geometric_bilinear_after_conservative_gaussian_antialias_prefilter",
        "edge_policy": "white_RGB_zero_coverage_outside_source_center_domain",
        "appearance_support": dict(PAPER_ARRAY_ROLES),
        "appearance_quality": {"status": "BOUNDED_PROXY_PASS", "local_foreground_contrast": quality,
            "not_human_readability_or_model_accuracy": True},
        "supervision_disposition": disposition, "actual_occlusion": "NONE_NON_SELF_OCCLUDING_SURFACE_AND_TRANSLUCENT_LIQUID",
        "semantic_graph": "UNCHANGED_AMODAL_SOURCE", "visible_staff_ink_status": "NOT_COMPUTED",
        "rendered_staff_contribution": "NOT_COMPUTED"}
    if isinstance(spec, PaperMaterialCaptureSpec):
        metadata["interpolation"] = "single_geometric_linear_light_bilinear_after_linear_gaussian_antialias_prefilter"
        if isinstance(spec, DeepResidualCaptureSpec):
            metadata["interpolation"] = "single_inverse_linear_light_bilinear_after_cell_certified_local_gaussian_antialias"
    return CaptureResult(_png(result), _png(validity),
        {name: _png(field) for name, field in zip(PAPER_ARRAY_ROLES, fields, strict=True)}, metadata)
