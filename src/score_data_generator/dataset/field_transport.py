"""Portable source-field transport for independent package pixel replay."""

def project_scalar(field, transform):
    return project_fields((field,), transform)[0][0]


def project_fields(fields, transform, *, tile_size=128):
    """Portable scalar transport with the existing directional footprint rule.

    This does not call the RGB/capture producer or inspect its receipt for an
    expected array. The map has already been independently rebuilt from its
    immutable request by the optical validator.
    """
    import math
    import numpy as np
    from score_data_generator.geometry.page_map import projected_face_bounds
    from score_data_generator.geometry.sheet_locations import sheet_raster_locations, sheet_locations_at
    from score_data_generator.geometry.sheet_sampling import (
        directional_counts, bilinear_plan, bilinear_gather_plan, bilinear_gather)

    if type(tile_size) is not int or not 1 <= tile_size <= 256 or not 1 <= len(fields) <= 8:
        raise ValueError('PORTABLE_FIELD_TRANSPORT_BOUND')
    shape = (transform.source_height, transform.source_width)
    for field in fields:
        if field.dtype != np.float32 or field.shape not in (shape, (*shape, 3)) or not np.isfinite(field).all():
            raise ValueError('PORTABLE_FIELD_TRANSPORT_FRAME')
    h, w = transform.height, transform.width
    sx0, sy0, _depth, triangle = sheet_raster_locations(transform)
    counts = np.asarray(directional_counts(transform), dtype=np.uint8)
    count_map = np.empty((h, w, 2), dtype=np.uint8)
    count_map[:] = tuple(int(x) for x in counts.max(axis=0))
    valid = triangle >= 0
    count_map[valid] = counts[triangle[valid]]
    for tid, (bx0, by0, bx1, by1) in enumerate(projected_face_bounds(transform)):
        x0, x1 = max(0, math.floor(bx0)), min(w, math.ceil(bx1))
        y0, y1 = max(0, math.floor(by0)), min(h, math.ceil(by1))
        if x0 < x1 and y0 < y1:
            np.maximum(count_map[y0:y1, x0:x1], counts[tid], out=count_map[y0:y1, x0:x1])
    results = tuple(np.zeros((h, w, *field.shape[2:]), dtype=np.float32) for field in fields)
    buffers = [(field.reshape((-1, 3) if field.ndim == 3 else -1),
                result.reshape((-1, 3) if field.ndim == 3 else -1))
               for field, result in zip(fields, results, strict=True)]
    coverage = np.zeros((h, w), dtype=np.float32)
    for row in range(0, h, tile_size):
        end = min(h, row + tile_size)
        for col in range(0, w, tile_size):
            right = min(w, col + tile_size)
            candidates = transform.projected_tile_candidates(col, row, right, end)
            if not candidates:
                continue
            codes = count_map[row:end, col:right]
            codes = codes[..., 0] * 9 + codes[..., 1]
            for code in np.unique(codes):
                nx, ny = divmod(int(code), 9)
                yy, xx = np.nonzero(codes == code)
                yy, xx = yy + row, xx + col
                weight = 1. / (nx * ny)
                for j in range(ny):
                    for i in range(nx):
                        ox, oy = (i + .5) / nx, (j + .5) / ny
                        if ox == .5 and oy == .5:
                            sx, sy, tid = sx0[yy, xx], sy0[yy, xx], triangle[yy, xx]
                        else:
                            sx, sy, _depth, tid = sheet_locations_at(transform, xx, yy,
                                candidate_ids=candidates, pixel_offset=(ox, oy))
                        selected = tid >= 0
                        if not selected.any():
                            continue
                        dest_y, dest_x = yy[selected], xx[selected]
                        coverage[dest_y, dest_x] += weight
                        plan = bilinear_plan(sx[selected], sy[selected], shape)
                        gather = bilinear_gather_plan(plan, shape[1])
                        for source, output in buffers:
                            values = bilinear_gather(source, gather)
                            output[dest_y * w + dest_x] += values.astype(np.float32) * weight
    return results, np.clip(coverage, 0, 1)
