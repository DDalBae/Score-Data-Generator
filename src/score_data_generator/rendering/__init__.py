"""Rendering interfaces; native engines are loaded only when requested."""

from .projection import pixel_digest, structural_svg_digest

__all__ = ["pixel_digest", "structural_svg_digest"]
