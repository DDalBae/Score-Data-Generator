"""Bounded clear-reference queries using the shared pure projective sampler.

There is no image producer import or whole-page counterfactual render. The
selected pixel arithmetic, conservative directional counts and accumulation
order match the existing sheet sampler. NumPy remains lazy for metadata users.
"""
import math

from .feature_anchors import MAX_PAGE_PIXELS, _require
from score_data_generator.geometry.sheet_locations import sheet_locations_at
from score_data_generator.geometry.sheet_sampling import directional_counts, bilinear_plan, bilinear_samples


def linear_rgb(encoded):
    """The standard sRGB transfer, applied to a decoded RGB8 array."""
    import numpy as np
    _require(encoded.dtype == np.uint8 and encoded.ndim == 3 and encoded.shape[2] == 3, "FEATURE_RGB8_REQUIRED")
    value = encoded.astype(np.float64) / 255.
    return np.where(value <= .04045, value / 12.92, ((value + .055) / 1.055) ** 2.4).astype(np.float32)


def pixel_locations(transform, bounds):
    import numpy as np
    left, top, right, bottom = bounds
    yy, xx = np.mgrid[top:bottom, left:right]
    sx, sy, _, tid = sheet_locations_at(transform, xx, yy, pixel_offset=(.5, .5))
    return xx, yy, sx, sy, tid


def clear_reference_pixels(source_linear, transform, x, y, *, subdivisions=None, center=None):
    """Return exact float32 same-map clear RGB and centre validity at pixels."""
    import numpy as np
    x, y = np.broadcast_arrays(np.asarray(x), np.asarray(y))
    _require(x.size <= MAX_PAGE_PIXELS and x.shape == y.shape, "FEATURE_REFERENCE_PIXEL_BUDGET")
    _require(source_linear.dtype == np.float32 and source_linear.shape ==
        (transform.source_height, transform.source_width, 3), "FEATURE_REFERENCE_SOURCE_FRAME")
    _require(np.all((x == np.floor(x)) & (y == np.floor(y)) & (x >= 0) & (y >= 0)
        & (x < transform.width) & (y < transform.height)), "FEATURE_REFERENCE_PIXEL_DOMAIN")
    shape = x.shape
    x, y = x.ravel(), y.ravel()
    if center is None:
        sx, sy, _, tid = sheet_locations_at(transform, x, y, pixel_offset=(.5, .5))
    else:
        sx, sy, tid = (value.ravel() for value in center)
    valid = tid >= 0
    subdivisions = np.asarray(directional_counts(transform) if subdivisions is None else subdivisions, dtype=np.uint8)
    counts = np.empty((x.size, 2), dtype=np.uint8)
    counts[:] = subdivisions.max(axis=0)
    counts[valid] = subdivisions[tid[valid]]
    # Same floor/ceil triangle boxes as SheetSamplingContext's dense count map.
    for index, (x0, y0, x1, y1) in enumerate(transform.projected_triangle_bounds):
        selected = ((x >= max(0, math.floor(x0))) & (x < min(transform.width, math.ceil(x1)))
            & (y >= max(0, math.floor(y0))) & (y < min(transform.height, math.ceil(y1))))
        counts[selected] = np.maximum(counts[selected], subdivisions[index])
    result = np.zeros((x.size, 3), dtype=np.float32)
    coverage = np.zeros(x.size, dtype=np.float32)
    codes = counts[:, 0] * 9 + counts[:, 1]
    for code in np.unique(codes):
        nx, ny = divmod(int(code), 9)
        indices = np.flatnonzero(codes == code)
        weight = 1. / (nx * ny)
        for j in range(ny):
            for i in range(nx):
                ox, oy = (i + .5) / nx, (j + .5) / ny
                if ox == .5 and oy == .5:
                    ux, uy, ids = sx[indices], sy[indices], tid[indices]
                else:
                    ux, uy, _, ids = sheet_locations_at(transform, x[indices], y[indices], pixel_offset=(ox, oy))
                inside = ids >= 0
                dest = indices[inside]
                coverage[dest] += weight
                if dest.size:
                    plan = bilinear_plan(ux[inside], uy[inside], source_linear.shape[:2])
                    result[dest] += bilinear_samples(source_linear, plan).astype(np.float32) * weight
    coverage = np.clip(coverage, 0, 1)
    result += (1 - coverage)[:, None] * np.asarray((.20, .19, .17), dtype=np.float32)
    return result.reshape(shape + (3,)), valid.reshape(shape)
