"""Explicit SVG-viewBox and raster-pixel frames."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .affine import Affine2D


@dataclass(frozen=True)
class PageFrames:
    viewbox: tuple[float, float, float, float]
    raster_size: tuple[int, int]

    def __post_init__(self) -> None:
        if (len(self.viewbox) != 4 or len(self.raster_size) != 2
                or not all(math.isfinite(value) for value in (*self.viewbox, *self.raster_size))
                or min(self.viewbox[2:]) <= 0 or min(self.raster_size) <= 0):
            raise ValueError("page frame dimensions must be positive")

    @property
    def svg_to_raster(self) -> Affine2D:
        x, y, width, height = self.viewbox
        rw, rh = self.raster_size
        return Affine2D(a=rw / width, d=rh / height) @ Affine2D(e=-x, f=-y)

    def as_mapping(self) -> dict[str, object]:
        transform = self.svg_to_raster
        return {
            "source_space": "SVG_VIEWBOX",
            "target_space": "RASTER_PIXEL",
            "pixel_convention": "pixel_edges_integer_centers_half_integer",
            "svg_viewbox": list(self.viewbox),
            "raster_size": list(self.raster_size),
            "forward_affine": list(transform.as_tuple()),
            "inverse_affine": list(transform.inverse().as_tuple()),
        }
