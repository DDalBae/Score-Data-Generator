"""Analytically invertible cylinder and oriented smooth-crease primitives.

The cylinder's projected x is strictly monotone (cos(angle)>0). Each crease
is a shear p -> p + t*h(n.p), with n.t=0; n.p is invariant, so subtracting
the same displacement is its exact inverse. Composition is globally one-to-
one regardless of displacement slope. Bounds control sampling quality, not
injectivity. A continuous 3-D parametric height is carried through the same
composition; its actual tangent cross product supplies illumination normals.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass


def shear_norm(slope: float) -> float:
    return (math.sqrt(slope * slope + 4) + abs(slope)) / 2


@dataclass(frozen=True)
class SmoothCrease:
    amplitude_px: float
    width_px: float
    angle: float
    center_x: float
    center_y: float

    def __post_init__(self):
        if not all(type(v) in (int, float) and math.isfinite(v) for v in asdict(self).values()) or self.width_px <= 0:
            raise ValueError("strong crease requires finite values and positive width")

    def values(self, x, y, xp=math):
        nx, ny = math.cos(self.angle), math.sin(self.angle)
        q = ((x - self.center_x) * nx + (y - self.center_y) * ny) / self.width_px
        z = self.amplitude_px * xp.exp(-.5 * q * q)
        derivative = -q * z / self.width_px
        return z, derivative * nx, derivative * ny

    @property
    def tangent(self):
        return -math.sin(self.angle), math.cos(self.angle)


@dataclass(frozen=True)
class InjectiveSurface:
    width: int
    height: int
    cylinder_angle: float
    bow_px: float
    creases: tuple[SmoothCrease, ...] = ()

    def __post_init__(self):
        if type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 2:
            raise ValueError("strong surface dimensions must be positive integers")
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (self.cylinder_angle, self.bow_px)):
            raise ValueError("strong surface parameters must be finite")
        if type(self.creases) is not tuple or any(not isinstance(c, SmoothCrease) for c in self.creases):
            raise ValueError("strong surface requires immutable typed crease primitives")
        if not 0 <= self.cylinder_angle <= 1.1 or len(self.creases) > 3:
            raise ValueError("strong surface outside bounded cylinder/three-crease family")
        if self.cylinder_angle == 0 and self.bow_px != 0:
            raise ValueError("zero cylinder angle cannot carry bow")
        if abs(self.bow_px) + sum(abs(c.amplitude_px) for c in self.creases) > .28 * min(self.width, self.height):
            raise ValueError("strong surface displacement exceeds page-relative quality budget")
        if any(c.width_px < .04 * min(self.width, self.height) for c in self.creases):
            raise ValueError("strong crease narrower than declared smooth family")

    def cylinder(self, x, xp=math):
        """C1 linear extension makes inverse sampler queries outside paper safe."""
        angle = self.cylinder_angle
        if angle == 0:
            return x, x * 0, x * 0 + 1, x * 0, x * 0, x * 0
        if xp is math:
            bounded = min(float(self.width), max(0., x))
        else:
            bounded = xp.clip(x, 0., self.width)
        theta = angle * (2 * bounded / self.width - 1)
        radius = self.width / (2 * angle)
        physical_sag = radius * (1 - math.cos(angle))
        z = radius * (1 - xp.cos(theta))
        zx = xp.sin(theta)
        xx = self.width / 2 + radius * xp.sin(theta)
        xx_derivative = xp.cos(theta)
        extension = x - bounded
        xx = xx + extension * xx_derivative
        z = z + extension * zx
        factor = self.bow_px / physical_sag
        return xx, factor * z, xx_derivative, factor * zx, z, zx

    def forward(self, x, y, xp=math):
        xx, offset, *_ = self.cylinder(x, xp)
        yy = y + offset
        for crease in self.creases:
            value, _, _ = crease.values(xx, yy, xp)
            tx, ty = crease.tangent
            xx, yy = xx + tx * value, yy + ty * value
        return xx, yy

    def inverse(self, x, y, xp=math):
        for crease in reversed(self.creases):
            value, _, _ = crease.values(x, y, xp)
            tx, ty = crease.tangent
            x, y = x - tx * value, y - ty * value
        angle = self.cylinder_angle
        if angle == 0:
            return x, y
        radius = self.width / (2 * angle)
        left, right = self.width / 2 - radius * math.sin(angle), self.width / 2 + radius * math.sin(angle)
        bounded = min(right, max(left, x)) if xp is math else xp.clip(x, left, right)
        asin = math.asin if xp is math else xp.arcsin
        theta = asin((bounded - self.width / 2) / radius)
        sx = self.width / 2 * (theta / angle + 1) + (x - bounded) / math.cos(angle)
        _, offset, *_ = self.cylinder(sx, xp)
        return sx, y - offset

    def differential(self, x, y, xp=math):
        xx, offset, a, c, z, zx = self.cylinder(x, xp)
        yy, b, d, zy = y + offset, x * 0, x * 0 + 1, x * 0
        for crease in self.creases:
            value, gx, gy = crease.values(xx, yy, xp)
            hx, hy = gx * a + gy * c, gx * b + gy * d
            tx, ty = crease.tangent
            xx, yy, z = xx + tx * value, yy + ty * value, z + value
            a, b, c, d = a + tx * hx, b + tx * hy, c + ty * hx, d + ty * hy
            zx, zy = zx + hx, zy + hy
        return xx, yy, a, b, c, d, z, zx, zy

    def normal_arrays(self, x, y):
        import numpy as np

        _, _, a, b, c, d, _, zx, zy = self.differential(x, y, np)
        nx, ny, nz = c * zy - zx * d, zx * b - a * zy, a * d - b * c
        length = np.sqrt(nx * nx + ny * ny + nz * nz)
        return nx / length, ny / length, nz / length

    def bounds(self):
        angle = self.cylinder_angle
        edge, sag, _, _, _, _ = self.cylinder(0.)
        x0, x1, y0, y1 = edge, self.width - edge, min(0., sag), self.height + max(0., sag)
        slope = abs(self.bow_px) * (2 * angle / self.width) * math.sin(angle) / (1 - math.cos(angle)) if angle else 0.
        upper = shear_norm(slope)
        lower = math.cos(angle) / upper
        curvature = math.hypot(2 * angle / self.width,
            abs(self.bow_px) * (2 * angle / self.width)**2 / (1 - math.cos(angle))) if angle else 0.
        for crease in self.creases:
            tx, ty = crease.tangent
            dx, dy = tx * crease.amplitude_px, ty * crease.amplitude_px
            x0, x1, y0, y1 = x0 + min(0., dx), x1 + max(0., dx), y0 + min(0., dy), y1 + max(0., dy)
            norm = shear_norm(abs(crease.amplitude_px) * math.exp(-.5) / crease.width_px)
            curvature = norm * curvature + abs(crease.amplitude_px) / crease.width_px**2 * upper**2
            upper, lower = upper * norm, lower / norm
        return (x0, y0, x1, y1), upper, lower, curvature

    def as_mapping(self):
        return asdict(self)
