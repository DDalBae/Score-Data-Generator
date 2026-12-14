"""Versioned strong surface -> bounded camera map, with closed-form inverse."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping

from .capture_map import CaptureMap
from .strong_surface import InjectiveSurface, SmoothCrease

STRONG_MAP_KIND = "capture_injective_surface_v5"


@dataclass(frozen=True)
class StrongCaptureMap:
    surface: InjectiveSurface
    perspective_x: float = 0.
    perspective_y: float = 0.
    view: str = "raw_camera"
    camera: CaptureMap = field(init=False)
    surface_fit_scale: float = field(init=False)
    surface_fit_center: tuple = field(init=False)
    scale_bound: float = field(init=False)
    minimum_scale_bound: float = field(init=False)
    curvature_bound: float = field(init=False)

    def __post_init__(self):
        if self.view not in {"raw_camera", "rectified_residual"}:
            raise ValueError("unsupported strong capture view")
        if self.view == "rectified_residual" and (self.perspective_x or self.perspective_y):
            raise ValueError("rectified residual cannot retain camera homography")
        camera = CaptureMap(self.width, self.height, self.perspective_x, self.perspective_y)
        (x0, y0, x1, y1), upper, lower, curvature = self.surface.bounds()
        scale = min(self.width / (x1 - x0), self.height / (y1 - y0))
        object.__setattr__(self, "camera", camera)
        object.__setattr__(self, "surface_fit_scale", scale)
        object.__setattr__(self, "surface_fit_center", ((x0 + x1) / 2, (y0 + y1) / 2))
        object.__setattr__(self, "scale_bound", camera.scale_bound * scale * upper)
        object.__setattr__(self, "minimum_scale_bound", camera.minimum_scale_bound * scale * lower)
        object.__setattr__(self, "curvature_bound", camera.curvature_bound * (scale * upper)**2 + camera.scale_bound * scale * curvature)
        if self.minimum_scale_bound < .20 or self.scale_bound / self.minimum_scale_bound > 14:
            raise ValueError("strong capture exceeds explicit sampling-quality scale budget")

    @property
    def width(self):
        return self.surface.width

    @property
    def height(self):
        return self.surface.height

    @property
    def geometry_unchanged(self):
        return self.surface.cylinder_angle == self.surface.bow_px == 0 and not self.surface.creases and self.camera.geometry_unchanged

    @property
    def fit_scale(self):
        return self.surface_fit_scale * self.camera.fit_scale

    @staticmethod
    def _finite(x, y):
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("strong capture point must be finite")

    def forward(self, x, y):
        self._finite(x, y)
        x, y = self.surface.forward(x, y)
        return self.camera.forward(self.width / 2 + self.surface_fit_scale * (x - self.surface_fit_center[0]),
            self.height / 2 + self.surface_fit_scale * (y - self.surface_fit_center[1]))

    def inverse(self, x, y):
        self._finite(x, y)
        x, y = self.camera.inverse(x, y)
        return self.surface.inverse((x - self.width / 2) / self.surface_fit_scale + self.surface_fit_center[0],
            (y - self.height / 2) / self.surface_fit_scale + self.surface_fit_center[1])

    def inverse_arrays(self, x, y):
        import numpy as np

        x, y = self.camera.inverse_arrays(x, y)
        return self.surface.inverse((x - self.width / 2) / self.surface_fit_scale + self.surface_fit_center[0],
            (y - self.height / 2) / self.surface_fit_scale + self.surface_fit_center[1], np)

    def jacobian(self, x, y):
        self._finite(x, y)
        xx, yy, a, b, c, d, *_ = self.surface.differential(x, y)
        scale = self.surface_fit_scale
        (e, f), (g, h) = self.camera.jacobian(self.width / 2 + scale * (xx - self.surface_fit_center[0]),
            self.height / 2 + scale * (yy - self.surface_fit_center[1]))
        return ((scale * (e * a + f * c), scale * (e * b + f * d)),
            (scale * (g * a + h * c), scale * (g * b + h * d)))

    def source_valid(self, x, y):
        sx, sy = self.inverse(x, y)
        return .5 <= sx <= self.width - .5 and .5 <= sy <= self.height - .5

    def sample_source_polyline(self, points, *, max_step=2., error_px=.05):
        """Adaptive bisection admitted by a global interpolation-error bound.

        Midpoint evidence alone is insufficient (a ridge could lie between
        probes). Every accepted segment also satisfies ||D²F||*length²/8.
        The explicit point budget bounds tiny-glyph and long-spanner payloads.
        """
        if not 0 < max_step <= 4 or not 0 < error_px <= .25 or len(points) < 2:
            raise ValueError("invalid strong adaptive sampling request")
        result = [tuple(points[0])]
        for first, second in zip(points, points[1:]):
            stack = [(tuple(first), tuple(second), 0)]
            while stack:
                a, b, depth = stack.pop()
                length = math.dist(a, b)
                if length <= max_step and self.curvature_bound * length**2 / 8 <= error_px:
                    result.append(b)
                else:
                    if depth >= 24:
                        raise ValueError("strong adaptive sampling depth budget exceeded")
                    middle = tuple((p + q) / 2 for p, q in zip(a, b))
                    stack.extend(((middle, b, depth + 1), (a, middle, depth + 1)))
                if len(result) + len(stack) > 32768:
                    raise ValueError("strong adaptive sampling point budget exceeded")
        return tuple(result)

    def as_mapping(self):
        boundary = ((0., 0.), (self.width, 0.), (self.width, self.height), (0., self.height), (0., 0.))
        # Compact boundary is a diagnostic; the analytic enclosing rectangle,
        # not polygon samples, is the source-domain/injectivity authority.
        polygon = [self.forward(a[0] + (b[0] - a[0]) * i / 32, a[1] + (b[1] - a[1]) * i / 32)
            for a, b in zip(boundary, boundary[1:]) for i in range(32)]
        polygon.append(polygon[0])
        return {"kind": STRONG_MAP_KIND, "width": self.width, "height": self.height,
            "surface": self.surface.as_mapping(), "perspective_x": self.perspective_x,
            "perspective_y": self.perspective_y, "view": self.view,
            "surface_fit_scale": self.surface_fit_scale, "surface_fit_center": self.surface_fit_center,
            "fit_scale": self.fit_scale, "scale_upper_bound": self.scale_bound,
            "scale_lower_bound": self.minimum_scale_bound, "curvature_upper_bound": self.curvature_bound,
            "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL",
            "geometry_unchanged": self.geometry_unchanged, "globally_injective": True,
            "global_validity": "strict_monotone_cylinder_then_invariant_coordinate_shears_then_positive_denominator_camera",
            "inverse": "inverse_camera_then_inverse_fit_then_reverse_analytic_shears_then_arcsine_with_monotone_linear_extension",
            "proof": {"cylinder_dx_lower": math.cos(self.surface.cylinder_angle),
                "each_crease_determinant": 1., "shear_invariant": "normal_dot_point",
                "camera_enclosure": "entire_surface_interval_rectangle_fitted_inside_source_canvas",
                "sampled_jacobians_are_admission_authority": False},
            "valid_domain_boundary_px": polygon, "boundary_scope": "sampled_diagnostic_not_exact_mask",
            "self_occlusion": "NOT_SUPPORTED", "normal_definition": "unit_cross_product_of_composed_3d_surface_tangents"}


def strong_map_from_mapping(value: Mapping):
    if value.get("kind") != STRONG_MAP_KIND:
        raise ValueError("strong capture map kind mismatch")
    surface = dict(value["surface"])
    surface["creases"] = tuple(SmoothCrease(**row) for row in surface["creases"])
    result = StrongCaptureMap(InjectiveSurface(**surface), value["perspective_x"], value["perspective_y"], value["view"])
    # All declarations, including proof/frames/boundaries, must be generated
    # from these exact primitives; no self-authored bounds are trusted.
    from score_data_generator.contracts import canonical_json_bytes
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("strong capture derived mapping mismatch")
    return result
