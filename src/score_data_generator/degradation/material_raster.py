"""Bounded linear-light sampling for the explicitly new paper material policy."""
from __future__ import annotations
import math


def _lowpass(array, sigma):
    """Finite normalized Gaussian on linear values; reflected source edges."""
    import numpy as np
    if sigma < .02: return array
    radius = min(8, max(1, math.ceil(3 * sigma)))
    offsets = np.arange(-radius, radius + 1)
    weights = np.exp(-.5 * (offsets / sigma)**2)
    weights /= weights.sum()
    result = array
    for axis in (0, 1):
        pad = [(0, 0)] * result.ndim
        pad[axis] = (radius, radius)
        padded = np.pad(result, pad, mode="reflect")
        output = np.zeros_like(result)
        for index, weight in enumerate(weights):
            sl = [slice(None)] * result.ndim
            sl[axis] = slice(index, index + result.shape[axis])
            output += padded[tuple(sl)] * weight
        result = output
    return result


def _lowpass_region(array, sigma, bounds):
    """The unchanged finite filter on one interior and its global reflect halo.

    The halo is at least the original radius in both axes. Hence local padding
    is never read by any retained output, including at the source's real edges.
    Each retained tap, axis, dtype and accumulation is identical to _lowpass.
    """
    import numpy as np
    x0,y0,x1,y1=bounds
    if sigma<.02:
        return array[y0:y1,x0:x1]
    radius=min(8,max(1,math.ceil(3*sigma)))
    def reflected(start,end,size):
        points=np.arange(start-radius,end+radius)
        if size==1:
            return np.zeros_like(points)
        period=2*(size-1)
        points=points%period
        return np.minimum(points,period-points)
    yy=reflected(y0,y1,array.shape[0])
    xx=reflected(x0,x1,array.shape[1])
    window=array[yy[:,None],xx[None,:]]
    return _lowpass(window,sigma)[radius:-radius,radius:-radius]


def sample_linear_material(arrays, transform, *, rgb_count=2):
    """One inverse slab for linear RGB and support/transmittance float arrays.

    This new-policy path preserves linear irradiance until sensor encoding.
    Historical RGB8 sampling remains untouched in capture_raster.py.
    """
    import numpy as np
    from PIL import Image
    from .capture_spec import MAX_BATCH_ROWS
    from .dried_pigment import linear_to_srgb
    w, h = transform.width, transform.height
    if len(arrays) != 5 or rgb_count != 2 or any(a.shape[:2] != (h, w) for a in arrays): raise ValueError("MATERIAL_LINEAR_ARRAY_GROUP")
    if transform.geometry_unchanged:
        return tuple(Image.fromarray(np.rint((linear_to_srgb(a) if n < rgb_count else a) * 255).clip(0,255).astype(np.uint8))
            for n,a in enumerate(arrays)), Image.new("L", (w,h), 255)
    sigma = .35 * math.sqrt(max(0., transform.minimum_scale_bound**-2 - 1))
    sources = [_lowpass(array, sigma).reshape((-1, 3) if n < rgb_count else (-1,)) for n, array in enumerate(arrays)]
    results = [np.full((h, w, 3) if n < rgb_count else (h, w), 255 if n < rgb_count else 0, dtype=np.uint8) for n in range(len(arrays))]
    validity = np.zeros((h, w), dtype=np.uint8)
    xs = np.arange(w, dtype=np.float64)[None, :] + .5
    for row in range(0, h, MAX_BATCH_ROWS):
        end = min(h, row + MAX_BATCH_ROWS)
        ys = np.arange(row, end, dtype=np.float64)[:, None] + .5
        sx, sy = transform.inverse_arrays(xs, ys)
        valid = (sx >= .5) & (sx <= w - .5) & (sy >= .5) & (sy <= h - .5)
        xx, yy = np.clip(sx - .5, 0, w - 1), np.clip(sy - .5, 0, h - 1)
        x0, y0 = np.floor(xx).astype(np.int32), np.floor(yy).astype(np.int32)
        x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
        tx, ty = xx - x0, yy - y0
        i00, i01, i10, i11 = y0*w+x0, y0*w+x1, y1*w+x0, y1*w+x1
        for index, (source, result) in enumerate(zip(sources, results, strict=True)):
            for channel in range(3 if index < rgb_count else 1):
                values = source[:, channel] if index < rgb_count else source
                sampled = (values[i00] * (1 - tx) + values[i01] * tx) * (1 - ty)
                sampled += (values[i10] * (1 - tx) + values[i11] * tx) * ty
                if index < rgb_count: sampled = linear_to_srgb(sampled)
                encoded = np.rint(sampled * 255).clip(0, 255).astype(np.uint8)
                np.copyto(result[row:end, :, channel] if index < rgb_count else result[row:end], encoded, where=valid)
        validity[row:end] = valid.astype(np.uint8) * 255
    return tuple(Image.fromarray(a) for a in results), Image.fromarray(validity)
