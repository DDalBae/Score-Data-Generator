"""Bounded Core-v3 surface projection, with a global inverse justification.

The shallow surface is projected orthographically along a fixed view direction,
then through a flat homography. It is deliberately not a folded-paper renderer.
Its displacement has global Lipschitz constant < .25: the reverse triangle
inequality proves injectivity, and the inverse is a contraction. A positive
homography denominator on the entire enclosing rectangle proves the second
stage injective there. Local mesh samples are diagnostics, not that proof.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class Ridge:
    amplitude_px: float
    width_px: float
    normal_x: float
    normal_y: float
    center_x: float
    center_y: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in asdict(self).values()) or self.width_px <= 0:
            raise ValueError("invalid shallow ridge")
        if abs(math.hypot(self.normal_x, self.normal_y) - 1) > 1e-8:
            raise ValueError("ridge normal must be unit length")


@dataclass(frozen=True)
class ShallowSurface:
    bow_px: float = 0.0
    view_x: float = 0.0
    view_y: float = 0.0
    ridges: tuple[Ridge, ...] = ()

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in (self.bow_px, self.view_x, self.view_y)):
            raise ValueError("nonfinite shallow surface")
        if len(self.ridges) > 2 or math.hypot(self.view_x, self.view_y) > 1:
            raise ValueError("surface is outside the bounded two-ridge view family")

    def bounds(self, width: int, height: int) -> tuple[float, float, float]:
        height_bound = abs(self.bow_px) + sum(abs(r.amplitude_px) for r in self.ridges)
        gradient = abs(self.bow_px) * math.pi * math.hypot(1 / width, 1 / height)
        gradient += sum(abs(r.amplitude_px) * math.exp(-.5) / r.width_px for r in self.ridges)
        hessian = abs(self.bow_px) * math.pi**2 * (1 / width**2 + 1 / height**2)
        hessian += sum(abs(r.amplitude_px) / r.width_px**2 for r in self.ridges)
        return height_bound, gradient, hessian

    def height_gradient(self, x: float, y: float, width: int, height: int) -> tuple[float, float, float]:
        ax, ay = math.pi * x / width, math.pi * y / height
        z = self.bow_px * math.sin(ax) * math.sin(ay)
        dx = self.bow_px * math.pi / width * math.cos(ax) * math.sin(ay)
        dy = self.bow_px * math.pi / height * math.sin(ax) * math.cos(ay)
        for ridge in self.ridges:
            t = ((x - ridge.center_x) * ridge.normal_x + (y - ridge.center_y) * ridge.normal_y) / ridge.width_px
            value = ridge.amplitude_px * math.exp(-.5 * t * t)
            z += value
            dx -= value * t * ridge.normal_x / ridge.width_px
            dy -= value * t * ridge.normal_y / ridge.width_px
        return z, dx, dy

    def arrays(self, x: Any, y: Any, width: int, height: int) -> tuple[Any, Any, Any]:
        import numpy as np

        ax, ay = np.pi * x / width, np.pi * y / height
        z = self.bow_px * np.sin(ax) * np.sin(ay)
        dx = self.bow_px * np.pi / width * np.cos(ax) * np.sin(ay)
        dy = self.bow_px * np.pi / height * np.sin(ax) * np.cos(ay)
        for ridge in self.ridges:
            t = ((x - ridge.center_x) * ridge.normal_x + (y - ridge.center_y) * ridge.normal_y) / ridge.width_px
            value = ridge.amplitude_px * np.exp(-.5 * t * t)
            z = z + value
            dx = dx - value * t * ridge.normal_x / ridge.width_px
            dy = dy - value * t * ridge.normal_y / ridge.width_px
        return z, dx, dy


@dataclass(frozen=True)
class CaptureMap:
    width: int
    height: int
    perspective_x: float = 0.0
    perspective_y: float = 0.0
    surface: ShallowSurface = field(default_factory=ShallowSurface)
    fit_scale: float = field(init=False)
    fit_center: tuple[float, float] = field(init=False)
    scale_bound: float = field(init=False)
    minimum_scale_bound: float = field(init=False)
    curvature_bound: float = field(init=False)

    def __post_init__(self) -> None:
        if type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 2:
            raise ValueError("capture map needs positive integer raster dimensions")
        if not all(math.isfinite(v) for v in (self.perspective_x, self.perspective_y)):
            raise ValueError("nonfinite homography")
        if abs(self.perspective_x) + abs(self.perspective_y) > .35:
            raise ValueError("homography denominator/anisotropy outside bounded family")
        height_bound, gradient, hessian = self.surface.bounds(self.width, self.height)
        view_length = math.hypot(self.surface.view_x, self.surface.view_y)
        contraction = view_length * gradient
        if contraction >= .25 or height_bound > min(self.width, self.height) * .08:
            raise ValueError("surface fails global contraction/shallow-height bound")
        mx, my = abs(self.surface.view_x) * height_bound, abs(self.surface.view_y) * height_bound
        bounds = (-.5 - mx / self.width, .5 + mx / self.width,
                  -.5 - my / self.height, .5 + my / self.height)
        corners = [(u, v) for u in bounds[:2] for v in bounds[2:]]
        denominators = [1 + self.perspective_x * u + self.perspective_y * v for u, v in corners]
        denominator_min, denominator_max = min(denominators), max(denominators)
        if denominator_min < .75:
            raise ValueError("homography unstable on complete source surface domain")
        projected = [(self.width * u / d, self.height * v / d) for (u, v), d in zip(corners, denominators)]
        x0, x1 = min(p[0] for p in projected), max(p[0] for p in projected)
        y0, y1 = min(p[1] for p in projected), max(p[1] for p in projected)
        scale = min(self.width / (x1 - x0), self.height / (y1 - y0))
        object.__setattr__(self, "fit_scale", scale)
        object.__setattr__(self, "fit_center", ((x0 + x1) / 2, (y0 + y1) / 2))
        # Entrywise-absolute-matrix spectral bound on the complete Jacobian. Its
        # determinant is 1/d^3; sigma_min >= determinant / sigma_max.
        u_bound, v_bound = max(abs(bounds[0]), abs(bounds[1])), max(abs(bounds[2]), abs(bounds[3]))
        p, q, w, h = self.perspective_x, self.perspective_y, self.width, self.height
        aa, bb = 1 + abs(q) * v_bound, w / h * abs(q) * u_bound
        cc, dd = h / w * abs(p) * v_bound, 1 + abs(p) * u_bound
        norm2 = aa * aa + bb * bb + cc * cc + dd * dd
        j_bound = math.sqrt((norm2 + math.sqrt(max(0., norm2 * norm2 - 4 * (aa * dd - bb * cc)**2))) / 2) / denominator_min**2
        upper = scale * j_bound * (1 + contraction)
        lower = scale / denominator_max**3 / j_bound * (1 - contraction)
        if lower < .35 or upper / lower > 5:
            raise ValueError("capture minification/anisotropy exceeds full-supervision bounds")
        # For H(r)=r/d, ||D²H|| <= 2||grad d||/d² +
        # 2||r||||grad d||²/d³. Compose with S using the chain rule.
        grad_d = math.hypot(p / w, q / h)
        radius = math.hypot(w * u_bound, h * v_bound)
        hessian_h = 2 * grad_d / denominator_min**2 + 2 * radius * grad_d**2 / denominator_min**3
        object.__setattr__(self, "scale_bound", upper)
        object.__setattr__(self, "minimum_scale_bound", lower)
        object.__setattr__(self, "curvature_bound", scale * (hessian_h * (1 + contraction)**2 + j_bound * view_length * hessian))
        if self.geometry_unchanged:
            object.__setattr__(self, "scale_bound", 1.0)
            object.__setattr__(self, "minimum_scale_bound", 1.0)
            object.__setattr__(self, "curvature_bound", 0.0)

    @property
    def geometry_unchanged(self) -> bool:
        return self.perspective_x == self.perspective_y == 0 and (
            self.surface.view_x == self.surface.view_y == 0 or self.surface.bounds(self.width, self.height)[0] == 0
        )

    def forward(self, x: float, y: float) -> tuple[float, float]:
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("capture point must be finite")
        z, _, _ = self.surface.height_gradient(x, y, self.width, self.height)
        u = (x + self.surface.view_x * z) / self.width - .5
        v = (y + self.surface.view_y * z) / self.height - .5
        d = 1 + self.perspective_x * u + self.perspective_y * v
        if d <= .5:
            raise ValueError("point outside stable projected source domain")
        return (self.width / 2 + self.fit_scale * (self.width * u / d - self.fit_center[0]),
                self.height / 2 + self.fit_scale * (self.height * v / d - self.fit_center[1]))

    def inverse(self, x: float, y: float) -> tuple[float, float]:
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("capture point must be finite")
        u = ((x - self.width / 2) / self.fit_scale + self.fit_center[0]) / self.width
        v = ((y - self.height / 2) / self.fit_scale + self.fit_center[1]) / self.height
        d = 1 - self.perspective_x * u - self.perspective_y * v
        if d <= .5:
            raise ValueError("point outside stable inverse domain")
        sx, sy = self.width * (u / d + .5), self.height * (v / d + .5)
        px, py = sx, sy
        for _ in range(32):
            z, _, _ = self.surface.height_gradient(px, py, self.width, self.height)
            nx, ny = sx - self.surface.view_x * z, sy - self.surface.view_y * z
            if math.hypot(nx - px, ny - py) <= 1e-9:
                return nx, ny
            px, py = nx, ny
        raise ValueError("surface inverse did not converge")

    def inverse_arrays(self, x: Any, y: Any) -> tuple[Any, Any]:
        import numpy as np

        u = ((x - self.width / 2) / self.fit_scale + self.fit_center[0]) / self.width
        v = ((y - self.height / 2) / self.fit_scale + self.fit_center[1]) / self.height
        d = 1 - self.perspective_x * u - self.perspective_y * v
        if np.any(d <= .5):
            raise ValueError("raster outside stable inverse domain")
        sx, sy = self.width * (u / d + .5), self.height * (v / d + .5)
        if self.surface.bounds(self.width, self.height)[0] == 0:
            return np.broadcast_arrays(sx, sy)
        px, py = np.broadcast_arrays(sx, sy)
        for _ in range(32):
            z, _, _ = self.surface.arrays(px, py, self.width, self.height)
            nx, ny = sx - self.surface.view_x * z, sy - self.surface.view_y * z
            if max(float(np.max(np.abs(nx - px))), float(np.max(np.abs(ny - py)))) <= 1e-9:
                return nx, ny
            px, py = nx, ny
        raise ValueError("raster surface inverse did not converge")

    def jacobian(self, x: float, y: float) -> tuple[tuple[float, float], tuple[float, float]]:
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("capture point must be finite")
        z, zx, zy = self.surface.height_gradient(x, y, self.width, self.height)
        u, v = (x + self.surface.view_x * z) / self.width - .5, (y + self.surface.view_y * z) / self.height - .5
        p, q = self.perspective_x, self.perspective_y
        d = 1 + p * u + q * v
        a, b = self.fit_scale * (1 + q * v) / d**2, -self.fit_scale * self.width / self.height * u * q / d**2
        c, e = -self.fit_scale * self.height / self.width * v * p / d**2, self.fit_scale * (1 + p * u) / d**2
        sx, sy = self.surface.view_x, self.surface.view_y
        return ((a * (1 + sx * zx) + b * sy * zx, a * sx * zy + b * (1 + sy * zy)),
                (c * (1 + sx * zx) + e * sy * zx, c * sx * zy + e * (1 + sy * zy)))

    def source_valid(self, x: float, y: float) -> bool:
        sx, sy = self.inverse(x, y)
        return .5 <= sx <= self.width - .5 and .5 <= sy <= self.height - .5

    def as_mapping(self) -> dict[str, Any]:
        boundary = [(0., 0.), (float(self.width), 0.), (float(self.width), float(self.height)), (0., float(self.height)), (0., 0.)]
        polygon = []
        for a, b in zip(boundary, boundary[1:]):
            for i in range(32):
                polygon.append(self.forward(a[0] + (b[0] - a[0]) * i / 32, a[1] + (b[1] - a[1]) * i / 32))
        polygon.append(polygon[0])
        height_bound, gradient, _ = self.surface.bounds(self.width, self.height)
        return {"kind": "capture_surface_homography_v3", "width": self.width, "height": self.height,
                "perspective_x": self.perspective_x, "perspective_y": self.perspective_y,
                "surface": asdict(self.surface), "fit_scale": self.fit_scale, "fit_center": self.fit_center,
                "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL",
                "page_polygon_px": polygon, "page_polygon_scope": "sampled_boundary_not_exact_support",
                "sampling_domain": "inverse_source_centers_closed_[.5,width-.5]x[.5,height-.5]",
                "geometry_unchanged": self.geometry_unchanged, "globally_injective": True,
                "global_validity": "surface_displacement_global_contraction_then_positive_denominator_homography",
                "surface_displacement_lipschitz_bound": math.hypot(self.surface.view_x, self.surface.view_y) * gradient,
                "surface_height_bound_px": height_bound, "self_occlusion": "NOT_SUPPORTED",
                "scale_upper_bound": self.scale_bound, "scale_lower_bound": self.minimum_scale_bound,
                "curvature_upper_bound_px_inverse": self.curvature_bound,
                "roundtrip_max_error_px": max(math.dist((x, y), self.inverse(*self.forward(x, y)))
                                              for x in (0., self.width / 2, float(self.width))
                                              for y in (0., self.height / 2, float(self.height)))}


def capture_map_from_mapping(value: Mapping[str, Any]) -> CaptureMap:
    if value.get("kind") != "capture_surface_homography_v3":
        raise ValueError("unsupported capture mapping version")
    surface = dict(value["surface"])
    surface["ridges"] = tuple(Ridge(**row) for row in surface.get("ridges", ()))
    result = CaptureMap(value["width"], value["height"], value["perspective_x"], value["perspective_y"], ShallowSurface(**surface))
    # Derived guarantees cannot be overwritten by a serialized claim.
    for key in ("fit_scale", "scale_upper_bound", "scale_lower_bound"):
        if key in value and abs(float(value[key]) - float(result.as_mapping()[key])) > 1e-10:
            raise ValueError("capture mapping derived-bound mismatch")
    return result
