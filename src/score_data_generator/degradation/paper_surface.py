"""Smooth residual-paper surface with global vertical-fiber injectivity.

The tensor cubic B-spline has nonnegative partition-of-unity bases. Its first
derivatives are convex combinations of adjacent control differences. Bounding
every such difference therefore bounds the derivative everywhere, including
between sample points. Projection (u, v + k*z(u,v)) is strictly monotone in v.
Two zero control rings fix the rectangle and its first derivatives; extending
flat outside is C1. These sufficient conditions prove global non-overlap.
"""
from __future__ import annotations
import bisect
import math
from dataclasses import dataclass, field
from typing import ClassVar
from .capture_map import CaptureMap

PAPER_MAP_KIND = "paper_uv_spline_capture_v1"


def basis(t):
    return ((1 - t)**3 / 6, (3 * t**3 - 6 * t*t + 4) / 6,
        (-3 * t**3 + 3 * t*t + 3 * t + 1) / 6, t**3 / 6)


def derivative_basis(t):
    return (-.5 * (1 - t)**2, 1.5 * t*t - 2 * t, -1.5 * t*t + t + .5, .5 * t*t)


def cubic_coefficients(c):
    a, b, c, d = c
    return ((a + 4 * b + c) / 6, (c - a) / 2, (a - 2 * b + c) / 2, (-a + 3 * b - 3 * c + d) / 6)


@dataclass(frozen=True)
class PaperSurface:
    max_control_nodes: ClassVar[int] = 97
    width: int
    height: int
    heights: tuple[tuple[float, ...], ...]
    projection: float = .42
    slope_x: float = field(init=False)
    slope_y: float = field(init=False)
    hessian_bound: float = field(init=False)
    is_flat: bool = field(init=False)

    def __post_init__(self):
        if (type(self.width) is not int or type(self.height) is not int or min(self.width, self.height) < 2
                or type(self.heights) is not tuple or not 4 <= len(self.heights) <= self.max_control_nodes
                or any(type(row) is not tuple or len(row) != len(self.heights[0]) for row in self.heights)
                or not 4 <= len(self.heights[0]) <= self.max_control_nodes
                or any(type(z) not in (int, float) or not math.isfinite(z) for row in self.heights for z in row)
                or type(self.projection) not in (float, int) or not 0 <= self.projection <= .5):
            raise ValueError("PAPER_SURFACE_INVALID_BOUNDED_CONTROL_GRID")
        if any(self.heights[j][i] != 0 for j in range(self.rows + 1) for i in range(self.cols + 1)
                if j in (0, 1, self.rows - 1, self.rows) or i in (0, 1, self.cols - 1, self.cols)):
            raise ValueError("PAPER_SURFACE_BOUNDARY_REQUIRES_TWO_ZERO_CONTROL_RINGS")
        sx = max(abs(row[i + 1] - row[i]) / self.dx for row in self.heights for i in range(self.cols))
        sy = max(abs(self.heights[j + 1][i] - self.heights[j][i]) / self.dy for j in range(self.rows) for i in range(self.cols + 1))
        if self.projection * sy > .36 or self.projection * sx > .50:
            raise ValueError("PAPER_SURFACE_GLOBAL_MONOTONICITY_OR_SCALE_BOUND")
        xx = max(abs(row[i + 2] - 2 * row[i + 1] + row[i]) / self.dx**2 for row in self.heights for i in range(self.cols - 1))
        yy = max(abs(self.heights[j + 2][i] - 2 * self.heights[j + 1][i] + self.heights[j][i]) / self.dy**2 for j in range(self.rows - 1) for i in range(self.cols + 1))
        xy = max(abs(self.heights[j + 1][i + 1] - self.heights[j + 1][i] - self.heights[j][i + 1] + self.heights[j][i]) / (self.dx * self.dy) for j in range(self.rows) for i in range(self.cols))
        object.__setattr__(self, "slope_x", sx)
        object.__setattr__(self, "slope_y", sy)
        object.__setattr__(self, "hessian_bound", math.sqrt(xx*xx + 2*xy*xy + yy*yy))
        object.__setattr__(self, "is_flat", not any(z for row in self.heights for z in row))

    @property
    def rows(self): return len(self.heights) - 1
    @property
    def cols(self): return len(self.heights[0]) - 1
    @property
    def dx(self): return self.width / self.cols
    @property
    def dy(self): return self.height / self.rows

    def values(self, x, y):
        if not (0 <= x <= self.width and 0 <= y <= self.height) or self.is_flat:
            return 0., 0., 0.
        cols, rows, dx, dy = self.cols, self.rows, self.dx, self.dy
        i, j = min(cols - 1, int(x / dx)), min(rows - 1, int(y / dy))
        a, b = x / dx - i, y / dy - j
        bx, by, dbx, dby = basis(a), basis(b), derivative_basis(a), derivative_basis(b)
        columns = tuple(min(cols, max(0, i + col - 1)) for col in range(4))
        z = gx = gy = 0.
        for row in range(4):
            line = self.heights[min(rows, max(0, j + row - 1))]
            for col in range(4):
                value = line[columns[col]]
                z += value * bx[col] * by[row]
                gx += value * dbx[col] * by[row] / dx
                gy += value * bx[col] * dby[row] / dy
        return z, gx, gy

    def height_at(self, x, y):
        """Same scalar height arithmetic without unused tangent evaluation."""
        if not (0 <= x <= self.width and 0 <= y <= self.height) or self.is_flat: return 0.
        cols, rows, dx, dy = self.cols, self.rows, self.dx, self.dy
        i, j = min(cols - 1, int(x / dx)), min(rows - 1, int(y / dy))
        bx, by = basis(x / dx - i), basis(y / dy - j)
        columns = tuple(min(cols, max(0, i + col - 1)) for col in range(4))
        z = 0.
        for row in range(4):
            line = self.heights[min(rows, max(0, j + row - 1))]
            for col in range(4):
                z += line[columns[col]] * bx[col] * by[row]
        return z

    def values_arrays(self, x, y):
        import numpy as np
        x, y = np.broadcast_arrays(x, y)
        if self.is_flat: return tuple(np.zeros(x.shape) for _ in range(3))
        valid = (x >= 0) & (x <= self.width) & (y >= 0) & (y <= self.height)
        xx, yy = np.clip(x / self.dx, 0, self.cols), np.clip(y / self.dy, 0, self.rows)
        i, j = np.minimum(xx.astype(np.int32), self.cols - 1), np.minimum(yy.astype(np.int32), self.rows - 1)
        a, b = xx - i, yy - j
        bx, by, dbx, dby = basis(a), basis(b), derivative_basis(a), derivative_basis(b)
        zs = np.asarray(self.heights)
        # Four clamped indices per axis serve all sixteen coefficients. The
        # floating-point accumulation/division order stays byte-reproducible.
        columns = [np.clip(i + col - 1, 0, self.cols) for col in range(4)]
        z, gx, gy = (np.zeros(x.shape) for _ in range(3))
        for row in range(4):
            row_indices = np.clip(j + row - 1, 0, self.rows)
            for col in range(4):
                value = zs[row_indices, columns[col]]
                z += value * bx[col] * by[row]
                gx += value * dbx[col] * by[row] / self.dx
                gy += value * bx[col] * dby[row] / self.dy
        return tuple(np.where(valid, v, 0.) for v in (z, gx, gy))

    def inverse(self, x, y):
        if not (0 <= x <= self.width and 0 <= y <= self.height) or self.is_flat: return x, y
        i = min(self.cols - 1, int(x / self.dx))
        bx = basis(x / self.dx - i)
        controls = [sum(bx[k] * row[min(self.cols, max(0, i + k - 1))] for k in range(4)) for row in self.heights]
        knots = [j * self.dy + self.projection * (controls[max(0, j - 1)] + 4 * controls[j] + controls[min(self.rows, j + 1)]) / 6 for j in range(self.rows + 1)]
        j = min(self.rows - 1, max(0, bisect.bisect_right(knots, y) - 1))
        c0, c1, c2, c3 = cubic_coefficients([controls[min(self.rows, max(0, j + k - 1))] for k in range(4)])
        t, lo, hi = (y - knots[j]) / (knots[j + 1] - knots[j]), 0., 1.
        for _ in range(48):
            residual = j * self.dy + t * self.dy + self.projection * (c0 + t * (c1 + t * (c2 + t * c3))) - y
            if abs(residual) <= 1e-10: return x, (j + t) * self.dy
            if residual < 0: lo = t
            else: hi = t
            candidate = t - residual / (self.dy + self.projection * (c1 + t * (2 * c2 + 3 * t * c3)))
            t = candidate if lo < candidate < hi else (lo + hi) / 2
        raise ValueError("PAPER_SURFACE_SCALAR_INVERSE_RESIDUAL")

    def inverse_arrays(self, x, y):
        import numpy as np
        x, y = np.broadcast_arrays(x, y)
        if self.is_flat: return x, y
        valid = (x >= 0) & (x <= self.width) & (y >= 0) & (y <= self.height)
        xx, yy = np.clip(x / self.dx, 0, self.cols), np.clip(y, 0, self.height)
        i = np.minimum(xx.astype(np.int32), self.cols - 1)
        bx, zs = basis(xx - i), np.asarray(self.heights)
        columns = [np.clip(i + k - 1, 0, self.cols) for k in range(4)]
        def control(row):
            return sum(weight * zs[np.clip(row, 0, self.rows), col] for weight, col in zip(bx, columns))
        def knot(row):
            return row * self.dy + self.projection * (control(row - 1) + 4 * control(row) + control(row + 1)) / 6
        lo, hi = np.zeros(x.shape, dtype=np.int32), np.full(x.shape, self.rows, dtype=np.int32)
        for _ in range(self.rows.bit_length()):
            mid = (lo + hi + 1) // 2
            lower = knot(mid) <= yy
            lo, hi = np.where(lower, mid, lo), np.where(lower, hi, mid - 1)
        j = np.minimum(lo, self.rows - 1)
        c0, c1, c2, c3 = cubic_coefficients([control(j + k - 1) for k in range(4)])
        low_y = j * self.dy + self.projection * c0
        high_y = (j + 1) * self.dy + self.projection * (c0 + c1 + c2 + c3)
        t, lower, upper = (yy - low_y) / (high_y - low_y), np.zeros(x.shape), np.ones(x.shape)
        for _ in range(48):
            residual = j * self.dy + t * self.dy + self.projection * (c0 + t * (c1 + t * (c2 + t * c3))) - yy
            done = np.abs(residual) <= 1e-10
            if np.all(done): return x, np.where(valid, (j + t) * self.dy, y)
            lower, upper = np.where(residual < 0, t, lower), np.where(residual >= 0, t, upper)
            candidate = t - residual / (self.dy + self.projection * (c1 + t * (2 * c2 + 3 * t * c3)))
            t = np.where(done, t, np.where((candidate > lower) & (candidate < upper), candidate, (lower + upper) / 2))
        raise ValueError("PAPER_SURFACE_ARRAY_INVERSE_RESIDUAL")

    def normal_arrays(self, x, y):
        import numpy as np
        _, gx, gy = self.values_arrays(x, y)
        nz = 1 + self.projection * gy
        length = np.sqrt(gx*gx + gy*gy + nz*nz)
        return -gx / length, -gy / length, nz / length

    def as_mapping(self):
        return {"width": self.width, "height": self.height, "heights": self.heights, "projection": self.projection}


@dataclass(frozen=True)
class PaperCaptureMap:
    kind = PAPER_MAP_KIND
    surface: PaperSurface
    perspective_x: float = 0.
    perspective_y: float = 0.
    view: str = "raw_camera"
    camera: CaptureMap = field(init=False)

    def __post_init__(self):
        if self.view not in {"raw_camera", "rectified_residual"} or self.view == "rectified_residual" and (self.perspective_x or self.perspective_y):
            raise ValueError("PAPER_CAPTURE_CAMERA_VIEW")
        object.__setattr__(self, "camera", CaptureMap(self.width, self.height, self.perspective_x, self.perspective_y))
    @property
    def width(self): return self.surface.width
    @property
    def height(self): return self.surface.height
    @property
    def geometry_unchanged(self): return self.surface.is_flat and self.camera.geometry_unchanged
    @property
    def fit_scale(self): return self.camera.fit_scale
    @property
    def scale_bound(self): return self.camera.scale_bound * (1 + self.surface.projection * math.hypot(self.surface.slope_x, self.surface.slope_y))
    @property
    def minimum_scale_bound(self):
        return self.camera.minimum_scale_bound * (1 - self.surface.projection * self.surface.slope_y) / (1 + self.surface.projection * math.hypot(self.surface.slope_x, self.surface.slope_y))
    @property
    def curvature_bound(self):
        upper = 1 + self.surface.projection * math.hypot(self.surface.slope_x, self.surface.slope_y)
        return self.camera.curvature_bound * upper**2 + self.camera.scale_bound * self.surface.projection * self.surface.hessian_bound

    def forward(self, x, y):
        z = self.surface.height_at(x, y)
        return self.camera.forward(x, y + self.surface.projection * z)
    def inverse(self, x, y): return self.surface.inverse(*self.camera.inverse(x, y))
    def inverse_arrays(self, x, y): return self.surface.inverse_arrays(*self.camera.inverse_arrays(x, y))
    def jacobian(self, x, y):
        z, gx, gy = self.surface.values(x, y)
        (a, b), (c, d) = self.camera.jacobian(x, y + self.surface.projection * z)
        dx, dy = self.surface.projection * gx, 1 + self.surface.projection * gy
        return ((a + b * dx, b * dy), (c + d * dx, d * dy))
    def source_valid(self, x, y):
        sx, sy = self.inverse(x, y)
        return .5 <= sx <= self.width - .5 and .5 <= sy <= self.height - .5

    def sample_source_polyline(self, points, *, max_step=2., error_px=.05):
        if not 0 < max_step <= 4 or not 0 < error_px <= .25 or len(points) < 2:
            raise ValueError("PAPER_CAPTURE_VECTOR_SAMPLING_BUDGET")
        step = min(max_step, math.sqrt(8 * error_px / self.curvature_bound)) if self.curvature_bound else max_step
        result = [tuple(points[0])]
        for a, b in zip(points, points[1:]):
            n = max(1, math.ceil(math.dist(a, b) / step))
            if len(result) + n > 32768: raise ValueError("PAPER_CAPTURE_VECTOR_POINT_BUDGET")
            result.extend((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1))
        return tuple(result)

    def as_mapping(self):
        return {"kind": PAPER_MAP_KIND, "surface": self.surface.as_mapping(),
            "perspective_x": self.perspective_x, "perspective_y": self.perspective_y, "view": self.view,
            "width": self.width, "height": self.height, "fit_scale": self.fit_scale,
            "scale_upper_bound": self.scale_bound, "scale_lower_bound": self.minimum_scale_bound,
            "curvature_upper_bound": self.curvature_bound,
            "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL",
            "geometry_unchanged": self.geometry_unchanged, "globally_injective": True,
            "proof": {"fixed_projected_x": True, "fixed_rectangle_boundary_and_C1_extension": True,
                "vertical_derivative_lower_bound": 1 - self.surface.projection * self.surface.slope_y,
                "global_nonoverlap": "continuous_strictly_monotone_vertical_fibers_with_fixed_endpoints",
                "derivative_authority": "nonnegative_bspline_basis_convex_hull_of_all_control_first_differences",
                "camera": "positive_denominator_homography_of_entire_paper_rectangle",
                "sampled_jacobians_are_admission_authority": False},
            "surface_basis": "uniform_tensor_cubic_bspline_two_zero_boundary_control_rings",
            "inverse": "inverse_camera_then_monotone_spline_interval_and_safeguarded_cubic_solve_residual_1e-10px",
            "vector_policy": "global_control_second_difference_hessian_camera_composition_remainder_bound",
            "self_occlusion": "NOT_SUPPORTED", "normal_definition": "cross_product_of_actual_projected_xyz_spline_tangents"}


def paper_map_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    surface = dict(value["surface"])
    surface["heights"] = tuple(tuple(row) for row in surface["heights"])
    result = PaperCaptureMap(PaperSurface(**surface), value["perspective_x"], value["perspective_y"], value["view"])
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("PAPER_CAPTURE_DERIVED_MAP_MISMATCH")
    return result
