"""One composite inverse at final pixel positions; never warp an image twice."""
import math


def radial_locations_at(transform, x, y, *, candidate_ids=None, counters=None, pixel_offset=None):
    import numpy as np
    from .sheet_locations import sheet_locations_at, _count
    x, y = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
    if np.any(~np.isfinite(x) | ~np.isfinite(y)): raise ValueError("RADIAL_TARGET_FINITE")
    if x.size > 16_000_000: raise ValueError("RADIAL_LOCATION_PIXEL_BUDGET")
    shape = x.shape
    x, y = x.ravel(), y.ravel()
    if pixel_offset is not None:
        if len(pixel_offset) != 2 or any(not math.isfinite(v) or not 0 <= v <= 1 for v in pixel_offset) or np.any((x != np.floor(x)) | (y != np.floor(y))):
            raise ValueError("RADIAL_PIXEL_QUERY")
        x, y = x+pixel_offset[0], y+pixel_offset[1]
    sx = np.full(x.shape, np.nan); sy = sx.copy()
    depth = np.full(x.shape, np.inf); tids = np.full(x.shape, -1, dtype=np.int32)
    _count(counters, "radial_selected_location_calls")
    _count(counters, "radial_queried_positions", x.size)
    if not x.size: return tuple(a.reshape(shape) for a in (sx, sy, depth, tids))
    if candidate_ids is None:
        candidate_ids = transform.projected_tile_candidates(float(x.min()), float(y.min()), float(x.max()), float(y.max()))
    candidates = tuple(sorted(set(candidate_ids)))
    if any(type(t) is not int or not 0 <= t < len(transform.surface.triangle_indices) for t in candidates):
        raise ValueError("RADIAL_QUERY_FACE_IDS")
    if not candidates: return tuple(a.reshape(shape) for a in (sx, sy, depth, tids))
    ix, iy, domain = transform.undistort_arrays(x, y)
    selected = np.flatnonzero(domain)
    if not selected.size: return tuple(a.reshape(shape) for a in (sx, sy, depth, tids))
    values = sheet_locations_at(transform.ideal, ix[selected], iy[selected], candidate_ids=candidates,
        counters=counters, _composite=(transform, x[selected], y[selected]))
    for target, value in zip((sx, sy, depth, tids), values): target[selected] = value
    # Both residuals were checked in the ideal traversal, on the exact source
    # coordinates returned above. No second triangle sort or full-query scan.
    return tuple(a.reshape(shape) for a in (sx, sy, depth, tids))


def radial_raster_locations(transform, offset_x=.5, offset_y=.5, *, counters=None):
    import numpy as np
    from .sheet_locations import _count
    w, h = transform.width, transform.height
    if w*h > 16_000_000: raise ValueError("RADIAL_LOCATION_PIXEL_BUDGET")
    result = (np.full((h, w), np.nan), np.full((h, w), np.nan),
              np.full((h, w), np.inf), np.full((h, w), -1, dtype=np.int32))
    _count(counters, "sheet_full_frame_location_passes")
    for row in range(0, h, 128):
        for col in range(0, w, 128):
            end, right = min(row+128, h), min(col+128, w)
            yy, xx = np.mgrid[row:end, col:right]
            values = radial_locations_at(transform, xx, yy, pixel_offset=(offset_x, offset_y), counters=counters)
            for target, value in zip(result, values): target[row:end, col:right] = value
    return result
