"""Pure source-paper backside ink proxy shared by capture and independent replay.

All coordinates are pixel centres on the donor's physical sheet. This module
reads no files and imports NumPy only while evaluating pixels. The result is a
scalar attenuation, not an OCR mask, exact glyph ink, or a second truth layer.
"""

import math

from .show_through_policy import (
    FILTER, MAX_RADIUS_SOURCE_PX, MAX_SIGMA_SOURCE_PX, MAX_SOURCE_PIXELS,
    MAX_TILE_ROWS, ORDER, POLICY, SAMPLE, SOURCE_INK_PROXY,
    bounded_number, normalize_show_through,
)

_TILE_COLUMNS = 2048


def _frame(donor_rgb8, policy, paper_size_mm, tile_rows):
    import numpy as np

    if (not isinstance(donor_rgb8, np.ndarray) or donor_rgb8.dtype != np.uint8
            or donor_rgb8.ndim != 3 or donor_rgb8.shape[2] != 3):
        raise ValueError("SHOW_THROUGH_DONOR_RGB8")
    height, width = donor_rgb8.shape[:2]
    if min(height, width) < 2 or height * width > MAX_SOURCE_PIXELS:
        raise ValueError("SHOW_THROUGH_DONOR_RASTER_BOUND")
    if type(tile_rows) is not int or not 1 <= tile_rows <= MAX_TILE_ROWS:
        raise ValueError("SHOW_THROUGH_TILE_ROWS")
    if type(paper_size_mm) not in (list, tuple) or len(paper_size_mm) != 2:
        raise ValueError("SHOW_THROUGH_PAPER_SIZE_MM")
    paper = [bounded_number(n, 1, 2000, "PAPER_SIZE_MM") for n in paper_size_mm]
    sigma = [policy["blur_sigma_mm"] * n / mm for n, mm in zip((width, height), paper)]
    if any(s > MAX_SIGMA_SOURCE_PX for s in sigma):
        raise ValueError("SHOW_THROUGH_SIGMA_SOURCE_PX_BOUND")
    radii = [math.ceil(3 * s) for s in sigma]
    if any(radius > MAX_RADIUS_SOURCE_PX for radius in radii):
        raise ValueError("SHOW_THROUGH_RADIUS_SOURCE_PX_BOUND")
    return height, width, paper, sigma, radii


def _kernel(sigma, radius):
    import numpy as np

    if radius == 0:
        return np.asarray([1], dtype=np.float32)
    locations = np.arange(-radius, radius + 1, dtype=np.float64)
    weights = np.exp(-.5 * (locations / sigma) ** 2)
    return (weights / weights.sum(dtype=np.float64)).astype(np.float32)


def _ink_proxy(donor, tile_rows):
    import numpy as np

    # This lookup uses the exact dried_pigment.srgb_to_linear transfer,
    # rounded once to float32. Keeping it here lets a package reader import
    # the shared primitive without importing the degradation producer.
    encoded = np.arange(256, dtype=np.float64) / 255.
    lut = np.where(encoded <= .04045, encoded / 12.92,
                   ((encoded + .055) / 1.055) ** 2.4).astype(np.float32)
    h, w = donor.shape[:2]
    ink = np.empty((h, w), dtype=np.float32)
    for y0 in range(0, h, tile_rows):
        y1 = min(h, y0 + tile_rows)
        for x0 in range(0, w, _TILE_COLUMNS):
            x1 = min(w, x0 + _TILE_COLUMNS)
            ink[y0:y1, x0:x1] = 1 - lut[donor[y0:y1, x0:x1]].mean(axis=2, dtype=np.float32)
    return ink


def _blur_axis(source, kernel, axis, tile_rows):
    import numpy as np

    if len(kernel) == 1:
        return source
    h, w = source.shape
    radius = len(kernel) // 2
    dest = np.zeros_like(source)
    for y0 in range(0, h, tile_rows):
        y1 = min(h, y0 + tile_rows)
        for x0 in range(0, w, _TILE_COLUMNS):
            x1 = min(w, x0 + _TILE_COLUMNS)
            for delta, weight in zip(range(-radius, radius + 1), kernel):
                if axis == 1:
                    start, end = max(x0, -delta), min(x1, w - delta)
                    if start < end:
                        dest[y0:y1, start:end] += weight * source[y0:y1, start + delta:end + delta]
                else:
                    start, end = max(y0, -delta), min(y1, h - delta)
                    if start < end:
                        dest[start:end, x0:x1] += weight * source[start + delta:end + delta, x0:x1]
    return dest


def _transport(blurred, *, strength, offset_mm, paper, tile_rows):
    import numpy as np

    h, w = blurred.shape
    result = np.zeros((h, w), dtype=np.float32)
    offset_x = offset_mm[0] * w / paper[0]
    offset_y = offset_mm[1] * h / paper[1]
    for y0 in range(0, h, tile_rows):
        y1 = min(h, y0 + tile_rows)
        y = np.arange(y0, y1, dtype=np.float64)
        # Forward: front_y = donor_y + dy; source index uses centre y+.5.
        v = y - offset_y
        iy = np.floor(v).astype(np.int64)
        fy = (v - iy).astype(np.float32)
        for x0 in range(0, w, _TILE_COLUMNS):
            x1 = min(w, x0 + _TILE_COLUMNS)
            x = np.arange(x0, x1, dtype=np.float64)
            # Inverse of front_x = paper_width - donor_x + dx. At zero
            # offset this is the exact integer x -> width-1-x mirror.
            u = (w - 1 - x) + offset_x
            ix = np.floor(u).astype(np.int64)
            fx = (u - ix).astype(np.float32)
            tile = result[y0:y1, x0:x1]
            for dy, wy in ((0, 1 - fy), (1, fy)):
                yy = iy + dy
                valid_y = (0 <= yy) & (yy < h)
                if not valid_y.any():
                    continue
                for dx, wx in ((0, 1 - fx), (1, fx)):
                    xx = ix + dx
                    valid_x = (0 <= xx) & (xx < w)
                    if not valid_x.any():
                        continue
                    taps = blurred[yy.clip(0, h - 1)[:, None], xx.clip(0, w - 1)[None, :]]
                    weights = (wy[:, None] * wx[None, :]) * (valid_y[:, None] & valid_x[None, :])
                    tile += taps * weights
            tile *= np.float32(strength)
    # Float32 finite-kernel rounding may differ from one by a few ulps.
    np.clip(result, 0, np.float32(strength), out=result)
    return result


def source_attenuation(donor_rgb8, policy, paper_size_mm, *, tile_rows=MAX_TILE_ROWS):
    """Return deterministic float32 H×W source-paper attenuation and settings.

    The caller must independently bind donor identity/hash, clean lineage,
    physical frame and split. A zero strength still validates those inputs.
    """
    import numpy as np

    selected = normalize_show_through(policy)
    h, w, paper, sigma, radii = _frame(donor_rgb8, selected, paper_size_mm, tile_rows)
    kernels = [_kernel(s, r) for s, r in zip(sigma, radii)]
    settings = {
        "policy_id": POLICY,
        "source_raster_size": [w, h],
        "paper_size_mm": paper,
        "sigma_source_px": sigma,
        "radius_source_px": radii,
        "gaussian_kernel_x": kernels[0].tolist(),
        "gaussian_kernel_y": kernels[1].tolist(),
        "source_ink_proxy": SOURCE_INK_PROXY,
        "filter": FILTER,
        "sampling": SAMPLE,
        "processing_order": list(ORDER),
        "orientation": selected["orientation"],
        "offset_mm": list(selected["offset_mm"]),
        "strength": selected["strength"],
        "evaluated_source_pixels": w * h,
        "bilinear_sample_positions": 4 * w * h if selected["strength"] else 0,
        "retained_field_bytes": 4 * h * w,
    }
    if selected["strength"] == 0:
        return np.zeros((h, w), np.float32), settings
    ink = _ink_proxy(donor_rgb8, tile_rows)
    if not ink.any():
        return np.zeros((h, w), np.float32), settings
    horizontal = _blur_axis(ink, kernels[0], 1, tile_rows)
    if horizontal is not ink:
        del ink
    blurred = _blur_axis(horizontal, kernels[1], 0, tile_rows)
    if blurred is not horizontal:
        del horizontal
    return _transport(blurred, strength=selected["strength"],
                      offset_mm=selected["offset_mm"], paper=paper,
                      tile_rows=tile_rows), settings


def apply_to_front(front_linear_rgb, field):
    """Attenuate existing front radiance without changing either input."""
    import numpy as np

    if (not isinstance(front_linear_rgb, np.ndarray) or front_linear_rgb.dtype != np.float32
            or front_linear_rgb.ndim != 3 or front_linear_rgb.shape[2] != 3
            or not isinstance(field, np.ndarray) or field.dtype != np.float32
            or field.shape != front_linear_rgb.shape[:2]):
        raise ValueError("SHOW_THROUGH_FRONT_FIELD_FRAME")
    h, w = field.shape
    if min(h, w) < 2 or h * w > MAX_SOURCE_PIXELS:
        raise ValueError("SHOW_THROUGH_FRONT_FIELD_RASTER_BOUND")
    for y0 in range(0, h, MAX_TILE_ROWS):
        for x0 in range(0, w, _TILE_COLUMNS):
            front = front_linear_rgb[y0:y0 + MAX_TILE_ROWS, x0:x0 + _TILE_COLUMNS]
            attenuation = field[y0:y0 + MAX_TILE_ROWS, x0:x0 + _TILE_COLUMNS]
            if (not np.isfinite(front).all() or np.any(front < 0) or np.any(front > 1)
                    or not np.isfinite(attenuation).all() or np.any(attenuation < 0)
                    or np.any(attenuation > .20 + 1e-7)):
                raise ValueError("SHOW_THROUGH_FRONT_FIELD_RANGE")
    if not field.any():
        return front_linear_rgb
    output = np.empty_like(front_linear_rgb)
    for y0 in range(0, h, MAX_TILE_ROWS):
        for x0 in range(0, w, _TILE_COLUMNS):
            front = front_linear_rgb[y0:y0 + MAX_TILE_ROWS, x0:x0 + _TILE_COLUMNS]
            out = output[y0:y0 + MAX_TILE_ROWS, x0:x0 + _TILE_COLUMNS]
            attenuation = field[y0:y0 + MAX_TILE_ROWS, x0:x0 + _TILE_COLUMNS]
            np.multiply(front, attenuation[..., None], out=out)
            np.subtract(front, out, out=out)
    return output
