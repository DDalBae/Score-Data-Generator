"""Pure metric paper fields, with bounded row scratch and no random draws.

A and each loss are rounded independently from float64 to float32. Source
pixel centres and left/right/top/bottom multiplication order never depend on
tile height. Imports remain lazy for metadata-only consumers.
"""
from .paper_aging_policy import EDGES, ROLES, TINT_SRGB8, frame, normalize_paper_aging, POLICY_V2, edge_seeds


def require_neutral_rgb8(value, source_size):
    import numpy as np
    rgb = np.asarray(value)
    if rgb.dtype != np.uint8 or rgb.shape != (source_size[1], source_size[0], 3) or not (
            np.array_equal(rgb[..., 0], rgb[..., 1]) and np.array_equal(rgb[..., 1], rgb[..., 2])):
        raise ValueError('PAPER_AGING_NEUTRAL_RGB8_SOURCE')
    return rgb


def source_fields(source_size, policy, paper_size_mm, *, tile_rows=128):
    import numpy as np
    policy = normalize_paper_aging(policy)
    width_mm, height_mm = frame(source_size, paper_size_mm)
    if type(tile_rows) is not int or not 1 <= tile_rows <= 256:
        raise ValueError('PAPER_AGING_TILE_BOUND')
    w, h = source_size
    tint = np.asarray(TINT_SRGB8, dtype=np.float64) / 255.
    tint = np.where(tint <= .04045, tint / 12.92, ((tint + .055) / 1.055) ** 2.4)
    result = {name: np.empty((h, w), dtype=np.float32) for name in ROLES}
    x = (np.arange(w, dtype=np.float64)[None, :] + .5) * width_mm / w
    modulated=policy['policy_id']==POLICY_V2 and bool(policy['strength_modulation'] or policy['width_modulation'])
    seeds=edge_seeds(policy) if modulated else None
    for start in range(0, h, tile_rows):
        end = min(h, start + tile_rows)
        y = (np.arange(start, end, dtype=np.float64)[:, None] + .5) * height_mm / h
        survival = np.ones((end - start, w), dtype=np.float64)
        for edge, distance, tangent in zip(EDGES, (x, width_mm - x, y, height_mm - y),
                                         (y,height_mm-y,width_mm-x,x), strict=True):
            amplitude,width=policy['edge_strengths'][edge],policy['edge_widths_mm'][edge]
            if modulated:
                from score_data_generator.materials.texture import correlated_field
                t=tangent/policy['correlation_length_mm']
                amplitude=amplitude*(1+policy['strength_modulation']*(2*correlated_field(t,0.,seeds[edge]['amount'],1.)-1))
                width=width*(1+policy['width_modulation']*(2*correlated_field(t,0.,seeds[edge]['width'],1.)-1))
            fraction = amplitude * np.exp(-(distance / width) ** policy['decay_exponent'])
            survival *= 1. - fraction
        amount = policy['strength'] * (1. - survival)
        result['paper_aging_amount'][start:end] = amount
        for channel, name in enumerate(tuple(ROLES)[1:]):
            result[name][start:end] = amount * (1. - tint[channel])
    return result


def apply_losses(image, fields):
    """Source-linear float32 multiplication; exact black/zero-strength identity."""
    import numpy as np
    result = np.array(image, dtype=np.float32, copy=True)
    if result.ndim != 3 or result.shape[-1] != 3 or not np.isfinite(result).all() or (
            np.any(result < 0) or np.any(result > 1)) or not (
            np.array_equal(result[..., 0], result[..., 1]) and np.array_equal(result[..., 1], result[..., 2])):
        raise ValueError('PAPER_AGING_NEUTRAL_LINEAR_SOURCE')
    if set(fields) != set(ROLES) or any(field.dtype != np.float32 or field.shape != result.shape[:2]
            or not np.isfinite(field).all() or np.any(field < 0) or np.any(field > 1) for field in fields.values()):
        raise ValueError('PAPER_AGING_FIELD_FRAME_VALUE')
    for channel, name in enumerate(tuple(ROLES)[1:]):
        result[..., channel] *= 1. - fields[name]
    return result


def source_hashes(fields):
    from hashlib import sha256
    return {name: sha256(fields[name].astype('<f4', copy=False).tobytes(order='C')).hexdigest()
            for name in ROLES}
