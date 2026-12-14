"""Tiled source ink transfer; all stochastic coordinates are global paper mm.

Only a bounded tile has ink, morphology and dropout scratch. The retained
outputs are RGB plus two float32 scalar diagnostics. No input is mutated.
"""
from score_data_generator.optics.print_policy import (
    POLICY, ROLES, ORDER, SCOPE, GRID, STENCIL, MAX_TILE,
    normalize_print, frame, effective)


def _cell_selected(x, y, seed, fraction):
    import numpy as np
    # Unsigned array operations deliberately wrap modulo 2**32.
    value = (x.astype(np.uint32) * np.uint32(0x9E3779B1)
        ^ y.astype(np.uint32) * np.uint32(0x85EBCA77)
        ^ np.uint32(seed & 0xFFFFFFFF) ^ np.uint32(seed >> 32))
    value = (value ^ (value >> 16)) * np.uint32(0x7FEB352D)
    value = (value ^ (value >> 15)) * np.uint32(0x846CA68B)
    value ^= value >> 16
    return value.astype(np.float64) < fraction * 2**32


def _shifted_ink(image, x, y):
    """Bilinear source center coordinates, with white taps outside the image."""
    import numpy as np
    h, w = image.shape[:2]
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - ix).astype(np.float32), (y - iy).astype(np.float32)
    out = np.zeros((len(y), len(x), 3), np.float32)
    for dy, wy in ((0, 1 - fy), (1, fy)):
        for dx, wx in ((0, 1 - fx), (1, fx)):
            xx, yy = ix + dx, iy + dy
            valid = ((yy >= 0) & (yy < h))[:, None] & ((xx >= 0) & (xx < w))[None, :]
            tap = 1 - image[yy.clip(0, h - 1)[:, None], xx.clip(0, w - 1)[None, :]]
            out += tap * (wy[:, None] * wx[None, :] * valid)[..., None]
    return out


def apply_print(image, policy, *, seed, paper_size_mm, tile_size=MAX_TILE, counters=None):
    import numpy as np
    from score_data_generator.optics.radiance import count
    from score_data_generator.optics.validation import seed as valid_seed
    policy = normalize_print(policy); valid_seed(seed)
    if (not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3
            or image.dtype != np.float32):
        raise ValueError("PRINT_LINEAR_RGB_FRAME_DTYPE")
    h, w = image.shape[:2]
    paper, radius = frame([w, h], paper_size_mm, policy)
    if type(tile_size) is not int or not 1 <= tile_size <= MAX_TILE:
        raise ValueError("PRINT_TILE_BOUND")
    # Validation also uses tiles: no retained full-page boolean/ink temporary.
    for y in range(0, h, tile_size):
        for x in range(0, w, tile_size):
            tile = image[y:y + tile_size, x:x + tile_size]
            if not np.isfinite(tile).all() or np.any(tile < 0) or np.any(tile > 1):
                raise ValueError("PRINT_LINEAR_RGB_RANGE")
    active = effective(policy)
    drop = active and bool(policy["dropout_fraction"] * policy["dropout_loss"])
    edge = active and bool(policy["edge_mm"])
    fields = {name: np.zeros((h, w), np.float32) for name in ROLES}
    receipt = dict(schema_version=POLICY, policy=policy, seed=seed, frame="SOURCE_PAPER_UV",
        roles=dict(ROLES), source_raster_size=[w, h], paper_size_mm=paper,
        edge_radius_source_px=radius, processing_order=list(ORDER), stencil=STENCIL,
        dropout_grid=GRID, scope=SCOPE, geometric_displacement="NONE",
        visible_glyph_ink="NOT_COMPUTED", pixel_values_replayed=False,
        evaluated_source_pixels=w * h if active else 0,
        edge_sample_positions=4 * w * h if edge else 0,
        dropout_sample_positions=4 * w * h if drop else 0,
        changed_pixels_gt_1_over_255=0, observed_retention_range=[1., 1.],
        observed_lost_ink_max=0., observed_added_ink_max=0.)
    if not active:
        return image, fields, receipt
    result = np.empty_like(image)
    minimum, maximum, changed = 1., 0., 0
    for y0 in range(0, h, tile_size):
        for x0 in range(0, w, tile_size):
            y1, x1 = min(h, y0 + tile_size), min(w, x0 + tile_size)
            ys, xs = np.arange(y0, y1, dtype=np.float64), np.arange(x0, x1, dtype=np.float64)
            original = image[y0:y1, x0:x1]
            ink = 1 - original
            altered = ink.copy() if edge else ink
            if edge:
                operation = np.maximum if policy["edge_mm"] > 0 else np.minimum
                for dx, dy in ((radius[0], 0), (-radius[0], 0), (0, radius[1]), (0, -radius[1])):
                    operation(altered, _shifted_ink(image, xs + dx, ys + dy), out=altered)
            missing = np.zeros((len(ys), len(xs)), np.float32)
            if drop:
                for py in (.25, .75):
                    for px in (.25, .75):
                        cx = np.floor(((xs + px) / w * paper[0]) / policy["cell_mm"])[None, :]
                        cy = np.floor(((ys + py) / h * paper[1]) / policy["cell_mm"])[:, None]
                        missing += _cell_selected(cx, cy, seed, policy["dropout_fraction"]) * np.float32(.25)
            retention = np.float32(1 - policy["density_loss"]) * (1 - np.float32(policy["dropout_loss"]) * missing)
            minimum, maximum = min(minimum, float(retention.min())), max(maximum, float(retention.max()))
            # Reconstructing 1-(1-RGB) drifts for float32 grey. A zero ink
            # difference must add exactly zero to the original pixel instead.
            delta = np.float32(policy["strength"]) * (ink - altered * retention[..., None])
            output = np.clip(original + delta, 0, 1)
            result[y0:y1, x0:x1] = output
            difference = output - original
            lost = np.maximum(difference.max(axis=2), 0)
            added = np.maximum(-difference.min(axis=2), 0)
            fields["print_lost_ink"][y0:y1, x0:x1] = lost
            fields["print_added_ink"][y0:y1, x0:x1] = added
            changed += int(np.count_nonzero(np.maximum(lost, added).astype(np.float64) > 1 / 255))
    receipt.update(observed_retention_range=[minimum, maximum], changed_pixels_gt_1_over_255=changed,
        observed_lost_ink_max=float(fields["print_lost_ink"].max()),
        observed_added_ink_max=float(fields["print_added_ink"].max()))
    for key in ("evaluated_source_pixels", "edge_sample_positions", "dropout_sample_positions"):
        count(counters, "print_" + key, receipt[key])
    return result, fields, receipt
