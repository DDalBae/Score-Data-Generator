"""One in-memory general raster conversion with source/output byte evidence."""
from __future__ import annotations

import hashlib
import io

RASTER_SCHEMA = "omr-native-raster-evidence-v1"
RASTER_RENDERER = "resvg-py"


def _normalize_png(payload: bytes) -> tuple[bytes, tuple[int, int]]:
    from PIL import Image

    output = io.BytesIO()
    with Image.open(io.BytesIO(payload)) as image:
        normalized = image.convert("RGB")
        dimensions = normalized.size
        normalized.save(output, format="PNG")
    return output.getvalue(), dimensions


def rasterize_general(final_bytes: bytes) -> tuple[bytes, dict]:
    """Rasterize an already finalized, self-contained SVG exactly once.

    This helper does not invoke Verovio, read fonts or reopen a written PNG.
    The returned identity is computed before the caller writes any output. An
    explicit verify-existing operation may call it to recheck existing bytes;
    ordinary publication reuses this evidence without another raster pass.
    Native package versions are bound by the worker's verified runtime record.
    """
    import resvg_py

    native_payload = resvg_py.svg_to_bytes(svg_string=final_bytes.decode("utf-8"),
        background="#ffffff", dpi=180, skip_system_fonts=True)
    png_bytes, dimensions = _normalize_png(native_payload)
    evidence = {"schema_version": RASTER_SCHEMA, "renderer": RASTER_RENDERER,
        "final_svg_sha256": hashlib.sha256(final_bytes).hexdigest(),
        "png_sha256": hashlib.sha256(png_bytes).hexdigest(),
        "raster_size": list(dimensions), "pixel_mode": "RGB",
        "normalization": "Pillow_RGB_PNG_default_encoder", "background": "#ffffff",
        "dpi": 180, "system_fonts": "FORBID"}
    return png_bytes, evidence
