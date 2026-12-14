"""Lazy, bounded inverse sampling shared by score RGB and ideal staff targets."""

from __future__ import annotations
import math
from typing import Any
from score_data_generator.degradation.capture_map import CaptureMap
from score_data_generator.degradation.capture_spec import MAX_BATCH_ROWS, MAX_IMAGE_PIXELS


def warp_capture_image(image: Any, transform: CaptureMap, *, coverage: bool = False,
                       batch_rows: int = MAX_BATCH_ROWS) -> tuple[Any, Any]:
    """Sample one image through the common bounded multi-image implementation."""
    images, validity = warp_capture_images(((image, coverage),), transform, batch_rows=batch_rows)
    return images[0], validity


def warp_capture_images(images: tuple[tuple[Any, bool], ...], transform: CaptureMap, *,
                        batch_rows: int = MAX_BATCH_ROWS, max_images: int = 3,
                        max_channels: int = 7) -> tuple[tuple[Any, ...], Any]:
    """Pixel-edge coordinates; sample centers at (column+.5,row+.5).

    Each input is (image, coverage). By default three inputs and seven channels
    share the exact inverse grid within one row slab; the grid is discarded
    before the next slab. This bounds the group to the current two RGB plus
    one L strong-capture case. New policies may explicitly budget up to eight
    inputs/twelve channels and must include their resident source/result arrays
    in their own memory admission. No full-page inverse grid is retained.
    RGB exterior is white, coverage exterior is zero. The returned mask is
    binary *sampling validity*, never ink or occlusion. L targets use exactly
    the same transform, prefilter and bilinear locations, without appearance.
    A conservative singular-value bound selects a Gaussian low-pass before
    minification; this is a bounded antialias approximation, not exact EWA.
    """
    import numpy as np
    from PIL import Image, ImageFilter

    if (type(max_images) is not int or not 1 <= max_images <= 8
            or type(max_channels) is not int or not 1 <= max_channels <= 12):
        raise ValueError("capture raster group budget is invalid")
    if not 1 <= len(images) <= max_images or sum(1 if coverage else 3 for _, coverage in images) > max_channels:
        raise ValueError("capture raster input budget exceeded")
    if any(image.size != (transform.width, transform.height) for image, _ in images):
        raise ValueError("capture/image frame mismatch")
    width, height = transform.width, transform.height
    if width * height > MAX_IMAGE_PIXELS or not 1 <= batch_rows <= MAX_BATCH_ROWS:
        raise ValueError("capture raster budget exceeded")
    if transform.geometry_unchanged:
        return tuple(image.convert("L" if coverage else "RGB").copy()
            for image, coverage in images), Image.new("L", (width, height), 255)
    sigma = .35 * math.sqrt(max(0., transform.minimum_scale_bound**-2 - 1))
    sources, results = [], []
    for image, coverage in images:
        source = image.convert("L" if coverage else "RGB").filter(ImageFilter.GaussianBlur(sigma))
        pixels = np.asarray(source)
        # Planar contiguous gathers avoid expanding every coordinate/weight
        # into RGB temporaries. Only uint8 source layout changes; arithmetic
        # below retains the historical float64 operation and rounding order.
        sources.append((pixels.reshape(-1),) if coverage else tuple(pixels[..., c].ravel() for c in range(3)))
        shape = (height, width) if coverage else (height, width, 3)
        results.append(np.full(shape, 0 if coverage else 255, dtype=np.uint8))
    validity = np.zeros((height, width), dtype=np.uint8)
    xs = np.arange(width, dtype=np.float64)[None, :] + .5
    for row in range(0, height, batch_rows):
        end = min(height, row + batch_rows)
        ys = np.arange(row, end, dtype=np.float64)[:, None] + .5
        sx, sy = transform.inverse_arrays(xs, ys)
        valid = (sx >= .5) & (sx <= width - .5) & (sy >= .5) & (sy <= height - .5)
        xx, yy = np.clip(sx - .5, 0, width - 1), np.clip(sy - .5, 0, height - 1)
        x0, y0 = np.floor(xx).astype(np.int32), np.floor(yy).astype(np.int32)
        x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
        tx, ty = xx - x0, yy - y0
        wx0, wy0 = 1 - tx, 1 - ty
        i00, i01 = y0 * width + x0, y0 * width + x1
        i10, i11 = y1 * width + x0, y1 * width + x1
        for (_, coverage), pixels, result in zip(images, sources, results, strict=True):
            for channel, values in enumerate(pixels):
                output = result[row:end] if coverage else result[row:end, :, channel]
                sampled = values[i00] * wx0
                sampled += values[i01] * tx
                sampled *= wy0
                lower = values[i10] * wx0
                lower += values[i11] * tx
                lower *= ty
                sampled += lower
                np.rint(sampled, out=sampled)
                np.clip(sampled, 0, 255, out=sampled)
                rounded = sampled.astype(np.uint8)
                np.copyto(output, rounded, where=valid)
                del sampled, lower, rounded
        validity[row:end] = valid.astype(np.uint8) * 255
    return tuple(Image.fromarray(result) for result in results), Image.fromarray(validity)
