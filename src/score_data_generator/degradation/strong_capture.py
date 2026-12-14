"""Strong surface illumination and real inverse-sampled RGB, in bounded slabs."""
from __future__ import annotations
import io, math
from .capture_raster import warp_capture_images
from .capture_spec import MAX_BATCH_ROWS


def _illuminate(source, spec, transform):
    import numpy as np
    from PIL import Image

    pixels = np.asarray(source)
    result = pixels.copy()
    support = np.zeros((spec.height, spec.width), dtype=np.uint8)
    light_angle = spec.rng("surface_light").uniform(-math.pi, math.pi)
    lx, ly, lz = .55 * math.cos(light_angle), .55 * math.sin(light_angle), .85
    xs = np.arange(spec.width, dtype=np.float64)[None, :] + .5
    ink_changed, source_ink, minimum, maximum = 0, 0, 1., 1.
    for row in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, row + MAX_BATCH_ROWS)
        ys = np.arange(row, end, dtype=np.float64)[:, None] + .5
        nx, ny, nz = transform.surface.normal_arrays(xs, ys)
        gain = np.clip(1 + spec.strength * ((nx * lx + ny * ly + nz * lz) / lz - 1), .58, 1.10)
        result[row:end] = np.rint(pixels[row:end] * gain[..., None]).clip(0, 255).astype(np.uint8)
        field = np.rint(np.abs(gain - 1) / .42 * 255).clip(0, 255).astype(np.uint8)
        support[row:end] = field
        ink = pixels[row:end].min(axis=2) < 192
        source_ink += int(np.count_nonzero(ink))
        ink_changed += int(np.count_nonzero(ink & (field > 0)))
        minimum, maximum = min(minimum, float(gain.min())), max(maximum, float(gain.max()))
    return Image.fromarray(result), Image.fromarray(support), {
        "kind": "normal_coherent_composed_surface_illumination_v5", "light_vector": [lx, ly, lz],
        "normal_definition": "unit_cross_product_of_actual_composed_3d_surface_tangents",
        "gain_definition": "bounded_lambertian_ratio_to_flat_paper_with_uniform_ambient_floor",
        "gain_bounds": [.58, 1.10], "observed_gain_range": [minimum, maximum],
        "frame": "SOURCE_PARAMETRIC_SURFACE_THEN_SAME_CAMERA_MAPPING",
        "source_ink_pixels_lt192": source_ink, "illumination_support_on_actual_ink_pixels": ink_changed,
        "support_is_visible_staff_or_occlusion": False, "cast_shadow_or_self_occlusion": "NOT_COMPUTED"}


def render_strong_capture(image, spec):
    import numpy as np
    from PIL import Image
    from .capture import CaptureResult, _local_contrast_quality, _png

    if isinstance(image, bytes):
        with Image.open(io.BytesIO(image)) as opened:
            if opened.size != (spec.width, spec.height):
                raise ValueError("strong capture specification/image frame mismatch")
            source = opened.convert("RGB")
    else:
        if image.size != (spec.width, spec.height):
            raise ValueError("strong capture specification/image frame mismatch")
        source = image.convert("RGB")
    transform = spec.map()
    illuminated, support, illumination = _illuminate(source, spec, transform)
    # This diagnostic comparison reuses the exact geometry; it never supplies
    # truth and does not invoke native rendering or introduce a second warp.
    (result, geometric_reference, support), validity = warp_capture_images(
        ((illuminated, False), (source, False), (support, True)), transform)
    valid_count = validity.histogram()[255]
    if valid_count < spec.width * spec.height * .55:
        raise ValueError("CAPTURE_SOURCE_DOMAIN_LOSS: strong retained sampling area below bound")
    dark_source = sum(source.convert("L").histogram()[:192])
    dark_result = sum(result.convert("L").histogram()[:224])
    if dark_source and dark_result < dark_source * .05:
        raise ValueError("CAPTURE_TARGET_CONTRAST_LOSS: strong foreground almost vanished")
    local = _local_contrast_quality(geometric_reference, result, spec)
    metadata = {**spec.as_mapping(), "transform": transform.as_mapping(),
        "geometry_unchanged": transform.geometry_unchanged, "parameters": {"paper_surface": illumination},
        "sampling_valid_mask": "inverse_source_sampling_defined_not_ink_not_occlusion",
        "valid_pixel_count": valid_count, "clipped_pixel_count": spec.width * spec.height - valid_count,
        "pixel_centers": "pixel_edge_coordinates_(column+.5,row+.5)",
        "interpolation": "single_geometric_bilinear_after_conservative_gaussian_antialias_prefilter",
        "edge_policy": "white_RGB_zero_coverage_outside_source_center_domain",
        "visible_staff_ink_status": "NOT_COMPUTED", "rendered_staff_contribution": "NOT_COMPUTED",
        "appearance_quality": {"status": "BOUNDED_PROXY_PASS", "source_dark_pixels_lt192": dark_source,
            "result_dark_pixels_lt224": dark_result, "local_foreground_contrast": local,
            "bounded_surface_gain_min": .58, "not_human_readability_or_model_accuracy": True},
        "appearance_support": {"surface_illumination_support": "uint8_effect_strength_diagnostic_not_semantic_target"}}
    if np.asarray(result).dtype != np.uint8:
        raise ValueError("strong capture output must be uint8")
    return CaptureResult(_png(result), _png(validity), {"surface_illumination_support": _png(support)}, metadata)
