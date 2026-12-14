"""Local conservative minification for the deep sheet, with unchanged UV map.

Each cell uses every relevant control first difference, not point Jacobians.
The bound includes all cells intersecting the inverse target-pixel footprint
using the global inverse Lipschitz radius. Filtering rounds upward to a finite
Gaussian level; gentle faces do not inherit the deepest crease's blur.
"""
from __future__ import annotations
import math

POLICY = "cell_control_hull_with_global_inverse_pixel_footprint_halo_upward_gaussian_levels_v1"


def local_minimum_scales(transform):
    import numpy as np
    mesh = transform.surface
    controls = np.pad(np.asarray(mesh.heights), 1, mode="edge")
    blocks = np.lib.stride_tricks.sliding_window_view(controls, (4, 4))
    sx = np.max(np.abs(np.diff(blocks, axis=-1)), axis=(-2, -1)) / mesh.dx
    sy = np.max(np.abs(np.diff(blocks, axis=-2)), axis=(-2, -1)) / mesh.dy
    local = math.hypot(*transform.projection_xy) * np.hypot(sx, sy)
    # Any point in one target pixel is <=sqrt(.5) from its center.
    # The global singular lower bound bounds its source displacement.
    radius = math.sqrt(.5) / transform.minimum_scale_bound
    rx, ry = math.ceil(radius / mesh.dx), math.ceil(radius / mesh.dy)
    padded = np.pad(local, ((ry, ry), (rx, rx)), mode="constant")
    nearby = np.zeros_like(local)
    for j in range(2*ry+1):
        for i in range(2*rx+1):
            np.maximum(nearby, padded[j:j+mesh.rows, i:i+mesh.cols], out=nearby)
    return transform.camera.minimum_scale_bound * (1-nearby)


def sample_deep_material(arrays, transform, *, rgb_count=2, context=None):
    """Encode the historical filter using one reusable exact-map selected plan."""
    import numpy as np
    from PIL import Image
    from .capture_spec import MAX_BATCH_ROWS
    from .dried_pigment import linear_to_srgb
    from .material_raster import _lowpass, _lowpass_region, sample_linear_material
    from .sampling_context import CaptureSamplingContext
    w, h = transform.width, transform.height
    if (not 1 <= len(arrays) <= 5 or rgb_count not in (0, 2) or rgb_count > len(arrays)
            or any(a.shape != ((h, w, 3) if n < rgb_count else (h, w)) for n, a in enumerate(arrays))):
        raise ValueError("MATERIAL_LINEAR_ARRAY_GROUP")
    if transform.geometry_unchanged:
        if rgb_count == 2:
            return sample_linear_material(arrays, transform)
        return tuple(Image.fromarray(np.rint(a*255).clip(0, 255).astype(np.uint8)) for a in arrays), Image.new("L", (w, h), 255)
    context = context if context is not None else CaptureSamplingContext()
    plan = context.deep_plan(transform)
    context.count("sampling_field_groups")
    results = [np.full((h, w, 3) if n < rgb_count else (h, w), 255 if n < rgb_count else 0,
                      dtype=np.uint8) for n in range(len(arrays))]
    # One field's filtered values live at a time. The Gaussian accumulation and
    # bilinear operation order are exactly the historical arithmetic.
    for n, (array, result) in enumerate(zip(arrays, results, strict=True)):
        channels = 3 if n < rgb_count else 1
        flat_result = result.reshape((-1, 3) if n < rgb_count else (-1,))
        if n >= rgb_count and (np.all(array == 0) or np.all(array == 1)):
            # Both constants round to their exact uint8 endpoint at every level.
            result[plan.validity == 255] = 0 if array.flat[0] == 0 else 255
            context.count("constant_unit_fields")
            continue
        for level in plan.levels:
            groups=level.regions or ((0,0,w,h,None),)
            for x0,y0,x1,y1,indices in groups:
                with context.measure("linear_prefilter"):
                    filtered=(_lowpass(array,level.sigma) if indices is None else
                        _lowpass_region(array,level.sigma,(x0,y0,x1,y1)))
                    source=filtered.reshape((-1,3) if n<rgb_count else (-1,))
                context.count("linear_prefilter_fields")
                context.count("linear_prefilter_output_elements",filtered.size)
                context.count("linear_prefilter_region_calls" if indices is not None else "linear_prefilter_full_calls")
                with context.measure("selected_pixel_sampling"):
                    size=len(level.output) if indices is None else len(indices)
                    for start in range(0,size,MAX_BATCH_ROWS*w):
                        sl=slice(start,start+MAX_BATCH_ROWS*w) if indices is None else indices[start:start+MAX_BATCH_ROWS*w]
                        target, i00 = level.output[sl], level.i00[sl]
                        if indices is not None:
                            i00=(i00//w-y0)*(x1-x0)+(i00%w-x0)
                        i01 = i00 + level.right[sl]
                        i10 = i00 + level.down[sl]*(x1-x0)
                        i11 = i10 + level.right[sl]
                        tx, ty = level.tx[sl], level.ty[sl]
                        for channel in range(channels):
                            values = source[:, channel] if n < rgb_count else source
                            sampled = (values[i00]*(1-tx)+values[i01]*tx)*(1-ty)
                            sampled += (values[i10]*(1-tx)+values[i11]*tx)*ty
                            if n < rgb_count:
                                sampled = linear_to_srgb(sampled)
                            encoded = np.rint(sampled*255).clip(0, 255).astype(np.uint8)
                            if n < rgb_count:
                                flat_result[target, channel] = encoded
                            else:
                                flat_result[target] = encoded
                        context.count("sampled_scalar_pixels", len(target)*channels)
    return tuple(Image.fromarray(a) for a in results), Image.fromarray(plan.validity)
