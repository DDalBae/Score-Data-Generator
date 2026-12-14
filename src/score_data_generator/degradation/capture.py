"""Capture-aware procedural appearance, separate from transported geometry.

Lens contamination is a smooth local blur/contrast/haze approximation, not a
printed fingerprint or a physically calibrated optics simulation. Shadow is
illumination, not occlusion. The exported fields describe effect strength;
they are neither visible staff nor semantic foreground masks.
"""

from __future__ import annotations
import io, math
from dataclasses import dataclass
from typing import Any
from score_data_generator.degradation.capture_raster import warp_capture_images
from score_data_generator.degradation.capture_spec import (ALGORITHM_ID,
    MAX_BATCH_ROWS,
    CaptureSpec,
    compile_capture as _compile_v3_capture)


def compile_capture(preset, severity, seed, width, height, staff_space_px, strength=1., *, view=None,
                    liquids=None, ink_attenuation=None, material_policy=None, sheet=None, material=None,
                    profile=None, optics=None, stratum=None, radial=None, context=None):
    """Additive Core-v5 dispatch; old profile parameters and seeds unchanged."""
    from .strong_spec import STRONG_CAPTURE_PRESETS, compile_strong_capture
    from .paper_spec import PAPER_PRESETS, PaperCaptureSpec

    if profile is not None:
        if any(v is not None for v in (liquids, ink_attenuation, material_policy, material)) or strength != 1.:
            raise ValueError("SINGLE_PAGE_INCOMPATIBLE_LEGACY_MATERIAL")
        from .optical_capture import compile_optical_capture
        return compile_optical_capture(preset, severity, seed, width, height,
            profile=profile, optics=optics, sheet=sheet, view=view, stratum=stratum, radial=radial, context=context)
    if optics is not None or stratum is not None or radial is not None:
        raise ValueError("OPTICS_REQUIRES_EXPLICIT_SINGLE_PAGE_PROFILE")

    if preset in {"thick_book_leaf", "macro_crumple"}:
        if any(v is not None for v in (liquids, ink_attenuation, material_policy)) or view not in {None, "raw_camera"} or strength != 1.:
            raise ValueError("SHEET_CAPTURE_EXPLICIT_POLICY")
        from .sheet_spec import compile_sheet_capture
        return compile_sheet_capture(width, height, preset=preset, severity=severity,
            seed=seed, sheet=sheet, material=material)
    if sheet is not None or material is not None:
        raise ValueError("SHEET_FIELDS_REQUIRE_WORLD_SHEET_PRESET")

    if material_policy is not None:
        from .paper_material_spec import MATERIAL_POLICY, PaperMaterialCaptureSpec
        from .deep_residual import DEEP_POLICY, DeepResidualCaptureSpec
        if material_policy not in {MATERIAL_POLICY, DEEP_POLICY} or preset not in PAPER_PRESETS:
            raise ValueError("UNSUPPORTED_PAPER_MATERIAL_POLICY")
        spec_type = DeepResidualCaptureSpec if material_policy == DEEP_POLICY else PaperMaterialCaptureSpec
        return spec_type(preset, severity, seed, width, height, staff_space_px, strength,
            ("raw_camera" if preset == "crumpled_flattened" else "rectified_residual") if view is None else view,
            () if liquids is None else liquids, 0. if ink_attenuation is None else ink_attenuation)
    if preset in PAPER_PRESETS:
        return PaperCaptureSpec(preset, severity, seed, width, height, staff_space_px, strength,
            ("raw_camera" if preset == "crumpled_flattened" else "rectified_residual") if view is None else view,
            () if liquids is None else liquids, 0. if ink_attenuation is None else ink_attenuation)
    if liquids is not None or ink_attenuation is not None:
        raise ValueError("paper liquid fields require explicit paper capture policy")

    if preset in STRONG_CAPTURE_PRESETS:
        return compile_strong_capture(preset, severity, seed, width, height, staff_space_px, strength,
            view="raw_camera" if view is None else view)
    if view is not None:
        raise ValueError("capture view is supported only by versioned strong profiles")
    return _compile_v3_capture(preset, severity, seed, width, height, staff_space_px, strength)


@dataclass(frozen=True)
class CaptureResult:
    png_bytes: bytes
    valid_mask_png: bytes
    support_pngs: dict[str, bytes]
    metadata: dict[str, Any]


def _png(image: Any) -> bytes:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def _surface_illumination(image: Any, spec: CaptureSpec) -> tuple[Any, Any, dict[str, Any]]:
    import numpy as np
    from PIL import Image

    transform = spec.map()
    surface = transform.surface
    rng = spec.rng("surface_light")
    angle = rng.uniform(-math.pi, math.pi)
    lx, ly, lz = .8 * math.cos(angle), .8 * math.sin(angle), .5
    data = np.asarray(image).copy()
    support = np.zeros((image.height, image.width), dtype=np.uint8)
    x = np.arange(image.width, dtype=np.float64)[None, :] + .5
    for row in range(0, image.height, MAX_BATCH_ROWS):
        end = min(image.height, row + MAX_BATCH_ROWS)
        y = np.arange(row, end, dtype=np.float64)[:, None] + .5
        _, dx, dy = surface.arrays(x, y, image.width, image.height)
        gain = np.clip((lz - lx * dx - ly * dy) / (lz * np.sqrt(1 + dx * dx + dy * dy)), .72, 1.08)
        data[row:end] = np.rint(data[row:end] * gain[..., None]).clip(0, 255).astype(np.uint8)
        support[row:end] = np.rint(np.minimum(1, np.abs(gain - 1) / .28) * 255).astype(np.uint8)
    return Image.fromarray(data), Image.fromarray(support), {
        "kind": "paper_wrinkle_2_5d_no_self_occlusion", "light_direction": [lx, ly, lz],
        "illumination": "normal_dot_light_flat_exposure_normalized_clamped_[.72,1.08]",
        "frame": "PAGE_SURFACE", "not_arbitrary_dark_crease_lines": True,
    }


def _soft_field(spec: CaptureSpec, component: str) -> tuple[Any, dict[str, Any]]:
    import numpy as np

    rng = spec.rng(component)
    # Positions are independent of music classes and split; caller derives a
    # page/child seed, sharing it only for an intentional font-paired scene.
    cx, cy = rng.uniform(.15, .85) * spec.width, rng.uniform(.12, .88) * spec.height
    rx, ry = rng.uniform(.13, .26) * spec.width, rng.uniform(.10, .23) * spec.height
    angle = rng.uniform(-math.pi, math.pi)
    x = np.arange(spec.width, dtype=np.float64)[None, :] + .5 - cx
    field = np.empty((spec.height, spec.width), dtype=np.uint8)
    for row in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, row + MAX_BATCH_ROWS)
        y = np.arange(row, end, dtype=np.float64)[:, None] + .5 - cy
        u, v = (math.cos(angle) * x + math.sin(angle) * y) / rx, (-math.sin(angle) * x + math.cos(angle) * y) / ry
        field[row:end] = np.rint(np.exp(-.5 * (u * u + v * v)) * 255).astype(np.uint8)
    return field, {"center_px": [cx, cy], "sigma_px": [rx, ry], "angle_radians": angle,
                   "mask": "smooth_elliptical_gaussian_quantized_uint8", "frame": "CAMERA_SENSOR_PIXEL"}


def _shadow(image: Any, spec: CaptureSpec) -> tuple[Any, Any, dict[str, Any]]:
    import numpy as np
    from PIL import Image

    field, params = _soft_field(spec, "shadow")
    rng = spec.rng("shadow_gradient")
    direction = rng.uniform(-math.pi, math.pi)
    depth = .32 * spec.amount
    gradient_strength = .05 * spec.amount
    output = np.asarray(image).copy()
    support = np.empty(field.shape, dtype=np.uint8)
    x = (np.arange(spec.width, dtype=np.float64)[None, :] + .5) / spec.width
    for row in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, row + MAX_BATCH_ROWS)
        y = (np.arange(row, end, dtype=np.float64)[:, None] + .5) / spec.height
        gradient = .5 + .5 * (math.cos(direction) * (x - .5) + math.sin(direction) * (y - .5))
        attenuation = depth * field[row:end] / 255 + gradient_strength * gradient
        output[row:end] = np.rint(output[row:end] * (1 - attenuation[..., None])).clip(0, 255).astype(np.uint8)
        support[row:end] = np.rint(attenuation * 255).astype(np.uint8)
    params.update({"peak_local_attenuation": depth, "gradient_attenuation": gradient_strength,
                   "gradient_direction_radians": direction, "geometry_unchanged": True,
                   "support_quantity": "multiplicative_illumination_attenuation_not_occlusion"})
    return Image.fromarray(output), Image.fromarray(support), params


def _smudge(image: Any, spec: CaptureSpec) -> tuple[Any, Any, dict[str, Any]]:
    import numpy as np
    from PIL import Image, ImageFilter

    field, params = _soft_field(spec, "smudge")
    # Sigma is explicitly sensor pixels derived from conservative projected
    # staff scale, not an unrecorded physical lens radius.
    scale = min(1., max(.5, spec.map().minimum_scale_bound))
    sigma = spec.staff_space_px * scale * (.20 + .32 * spec.amount)
    blurred = np.asarray(image.filter(ImageFilter.GaussianBlur(sigma)))
    source = np.asarray(image)
    output = source.copy()
    peak_mix = .68 * spec.amount
    for row in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, row + MAX_BATCH_ROWS)
        weight = field[row:end, :, None].astype(np.float64) / 255 * peak_mix
        mixed = source[row:end] * (1 - weight) + blurred[row:end] * weight
        contrast = 1 - .18 * weight
        haze = .06 * weight
        mixed = ((mixed - 127.5) * contrast + 127.5) * (1 - haze) + 255 * haze
        output[row:end] = np.rint(mixed).clip(0, 255).astype(np.uint8)
    support = np.rint(field * peak_mix).astype(np.uint8)
    params.update({"kind": "sensor_lens_smudge_like_approximation", "gaussian_sigma_sensor_px": sigma,
                   "sigma_scale_basis": "clean_staff_space_times_conservative_projected_scale",
                   "peak_blur_mix": peak_mix, "contrast_attenuation_per_mix": .18,
                   "veiling_haze_per_mix": .06, "geometry_unchanged": True,
                   "support_quantity": "blur_mixture_weight_not_ink_or_visibility"})
    return Image.fromarray(output), Image.fromarray(support), params


def _scan(image: Any, spec: CaptureSpec) -> tuple[Any, Any, dict[str, Any]]:
    import numpy as np
    from PIL import Image, ImageFilter

    rng = spec.rng("scan")
    amount = spec.amount
    sigma = spec.staff_space_px * rng.uniform(.025, .09) * amount
    contrast = 1 - rng.uniform(.035, .12) * amount
    gamma = 1 + rng.uniform(-.15, .15) * amount
    noise_sigma = rng.uniform(.5, 2.4) * amount
    resize_scale = 1 - rng.uniform(.08, .22) * amount
    quality = round(97 - rng.uniform(10, 27) * amount)
    array = np.asarray(image.filter(ImageFilter.GaussianBlur(sigma))).copy()
    # One RNG per image; draws in canonical row-major order are independent
    # of batching and worker completion order.
    noise_seed = spec.rng("sensor_noise").getrandbits(64)
    noise_rng = np.random.default_rng(noise_seed)
    for row in range(0, spec.height, MAX_BATCH_ROWS):
        end = min(spec.height, row + MAX_BATCH_ROWS)
        values = np.clip((array[row:end].astype(np.float64) - 127.5) * contrast + 127.5, 0, 255) / 255
        values = values**gamma * 255 + noise_rng.normal(0., noise_sigma, values.shape)
        array[row:end] = np.rint(values).clip(0, 255).astype(np.uint8)
    output = Image.fromarray(array)
    reduced_size = (max(2, round(spec.width * resize_scale)), max(2, round(spec.height * resize_scale)))
    output = output.resize(reduced_size, Image.Resampling.LANCZOS).resize(image.size, Image.Resampling.LANCZOS)
    encoded = io.BytesIO()
    output.save(encoded, format="JPEG", quality=quality, subsampling=0, optimize=False, progressive=False)
    output = Image.open(io.BytesIO(encoded.getvalue())).convert("RGB")
    params = {"ordered_operations": ["gaussian_blur", "contrast", "gamma", "gaussian_sensor_noise",
                                      "lanczos_downsample", "lanczos_restore_sensor_grid", "jpeg_roundtrip"],
              "blur_sigma_sensor_px": sigma, "contrast": contrast, "gamma": gamma,
              "noise_sigma_rgb8": noise_sigma, "resize_scale": resize_scale, "reduced_size": reduced_size,
              "numpy_sensor_noise_seed": noise_seed, "noise_generator": "numpy_default_rng_PCG64_row_major",
              "jpeg_quality": quality, "jpeg_subsampling": 0, "geometry_unchanged": True,
              "pixel_grid": "restored_original_sensor_pixel_centers", "support_quantity": "global_scan_effect_strength"}
    return output, Image.new("L", image.size, round(255 * amount)), params


def _local_contrast_quality(reference: Any, result: Any, spec: CaptureSpec) -> dict[str, Any]:
    """Reject disappearance of sampled local printed ink, not human unreadability.

    Both arrays are in the same sensor frame. Local reference-dark and
    reference-paper pixel sets are kept fixed; this is an observed contrast
    retention proxy, not a recovered glyph/visibility or recognition label.
    """
    import numpy as np

    before = np.asarray(reference.convert("L"))
    after = np.asarray(result.convert("L"))
    tile_size = min(128, max(24, round(8 * spec.staff_space_px)))
    contrasts, ratios = [], []
    for row in range(0, spec.height, tile_size):
        for column in range(0, spec.width, tile_size):
            original = before[row:row + tile_size, column:column + tile_size]
            changed = after[row:row + tile_size, column:column + tile_size]
            paper_level = float(np.percentile(original, 90))
            ink, paper = original < paper_level - 48, original >= paper_level - 8
            if int(ink.sum()) < 3 or int(paper.sum()) < 8:
                continue
            source_contrast = float(original[paper].mean() - original[ink].mean())
            target_contrast = float(changed[paper].mean() - changed[ink].mean())
            ratio = target_contrast / source_contrast
            contrasts.append(target_contrast)
            ratios.append(ratio)
            if target_contrast < 8 or ratio < .08:
                raise ValueError("CAPTURE_LOCAL_TARGET_CONTRAST_LOSS: bounded tile foreground disappeared")
    return {"local_reference": "geometric_sensor_image_after_bounded_surface_illumination_before_sensor_effects",
            "tile_size_px": tile_size, "evaluated_foreground_tiles": len(contrasts),
            "minimum_contrast_rgb8": min(contrasts, default=None), "minimum_contrast_retention": min(ratios, default=None),
            "thresholds": {"minimum_contrast_rgb8": 8, "minimum_contrast_retention": .08},
            "scope": "fixed_reference_ink_vs_paper_tile_mean_not_universal_readability"}


def render_capture(image: Any, spec: CaptureSpec, *, context=None, donor_png=None,
                   show_through_source_binding=None) -> CaptureResult:
    from .optical_capture import OpticalCaptureSpec, render_optical_capture
    if isinstance(spec, OpticalCaptureSpec):
        return render_optical_capture(image, spec, context=context, donor_png=donor_png,
            show_through_source_binding=show_through_source_binding)
    if donor_png is not None or show_through_source_binding is not None:
        raise ValueError('SHOW_THROUGH_OPTICAL_CAPTURE_REQUIRED')
    """Render a planned child, without reading/writing resources or score truth."""
    from .strong_spec import StrongCaptureSpec
    from .paper_spec import PaperCaptureSpec
    from .sheet_spec import SheetCaptureSpec
    if isinstance(spec, SheetCaptureSpec):
        from .sheet_capture import render_sheet_capture
        return render_sheet_capture(image, spec, context=context)

    from .paper_material_spec import PaperMaterialCaptureSpec
    if isinstance(spec, (PaperCaptureSpec, PaperMaterialCaptureSpec)):
        from .paper_capture import render_paper_capture
        return render_paper_capture(image, spec, context=context)

    if isinstance(spec, StrongCaptureSpec):
        from .strong_capture import render_strong_capture
        return render_strong_capture(image, spec)
    import numpy as np
    from PIL import Image

    source = Image.open(io.BytesIO(image)).convert("RGB") if isinstance(image, bytes) else image.convert("RGB")
    if source.size != (spec.width, spec.height):
        raise ValueError("capture specification/image frame mismatch")
    transform = spec.map()
    support_pngs: dict[str, bytes] = {}
    parameters: dict[str, Any] = {}
    working = source
    surface_support = None
    if "paper_wrinkle" in spec.effects and spec.amount:
        working, surface_support, parameters["paper_surface"] = _surface_illumination(working, spec)
    images = ((working, False),) if surface_support is None else ((working, False), (surface_support, True))
    sampled, validity = warp_capture_images(images, transform)
    working = geometric_reference = sampled[0]
    if surface_support is not None:
        support_pngs["surface_illumination_support"] = _png(sampled[1])
    functions = (("local_shadow", _shadow), ("local_smudge", _smudge), ("varied_scan", _scan))
    for name, function in functions:
        if name in spec.effects and spec.amount:
            working, support, params = function(working, spec)
            support_pngs[name + "_support"] = _png(support)
            parameters[name] = params
    # A geometric-only child still has an explicit appearance diagnostic: no
    # photometric effect was applied. It must not be mistaken for valid/ink.
    if not support_pngs:
        support_pngs["appearance_effect_support"] = _png(Image.new("L", source.size, 0))
    histogram = working.convert("L").histogram()
    source_dark = sum(source.convert("L").histogram()[:192])
    result_dark = sum(histogram[:224])
    if source_dark and result_dark < source_dark * .05:
        raise ValueError("CAPTURE_TARGET_CONTRAST_LOSS: foreground support almost vanished")
    valid_pixels = validity.histogram()[255]
    if valid_pixels < spec.width * spec.height * .55:
        raise ValueError("CAPTURE_SOURCE_DOMAIN_LOSS: retained sampling area below bound")
    local_quality = _local_contrast_quality(geometric_reference, working, spec)
    metadata = spec.as_mapping()
    metadata.update({"algorithm_id": ALGORITHM_ID, "transform": transform.as_mapping(),
                     "geometry_unchanged": transform.geometry_unchanged, "parameters": parameters,
                     "sampling_valid_mask": "inverse_source_sampling_defined_not_ink_not_occlusion",
                     "valid_pixel_count": valid_pixels, "clipped_pixel_count": spec.width * spec.height - valid_pixels,
                     "pixel_centers": "pixel_edge_coordinates_(column+.5,row+.5)",
                     "interpolation": "single_geometric_bilinear_after_conservative_gaussian_antialias_prefilter",
                     "edge_policy": "white_RGB_zero_coverage_outside_source_center_domain",
                     "visible_staff_ink_status": "NOT_COMPUTED", "rendered_staff_contribution": "NOT_COMPUTED",
                     "appearance_quality": {"status": "BOUNDED_PROXY_PASS", "source_dark_pixels_lt192": source_dark,
                                            "result_dark_pixels_lt224": result_dark,
                                            "local_foreground_contrast": local_quality,
                                            "bounded_surface_gain_min": .72,
                                            "bounded_shadow_gain_min": 1 - .37 * spec.amount,
                                            "smudge_direct_contrast_gain_min": (1 - .68 * spec.amount) * (1 - .18 * .68 * spec.amount) * (1 - .06 * .68 * spec.amount),
                                            "gain_bounds_scope": "per_component_not_scan_or_JPEG_or_human_readability",
                                            "not_human_readability_or_model_accuracy": True},
                     "appearance_support": {name: "uint8_effect_strength_diagnostic_not_semantic_target"
                                            for name in support_pngs}})
    # Materialize arrays once here to ensure image dependencies really handled
    # finite uint8 payloads; no pseudo-image success with an unavailable backend.
    if np.asarray(working).dtype != np.uint8:
        raise ValueError("capture output is not uint8 RGB")
    return CaptureResult(_png(working), _png(validity), support_pngs, metadata)


__all__ = ["CaptureResult", "CaptureSpec", "compile_capture", "render_capture"]
