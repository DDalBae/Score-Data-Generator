"""Two-axis projection of the shared continuous cubic paper surface.

For F(u)=u+p*z(u), L=|p|*sup|grad z|<1 gives a global bi-Lipschitz
map, not a sampled-Jacobian claim. The flat C1 extension is the identity
outside the sheet; the fixed boundary therefore maps the rectangle onto itself.
The inverse solves one strictly monotone scalar equation along p.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from .capture_map import CaptureMap
from .paper_surface import PaperSurface, PaperCaptureMap

MATERIAL_MAP_KIND = "paper_uv_projected_spline_capture_v2"


class MaterialSurface(PaperSurface):
    """New policy's finite grid ceiling; historical PaperSurface remains 97."""
    max_control_nodes = 193


@dataclass(frozen=True)
class ProjectedPaperMap:
    kind = MATERIAL_MAP_KIND
    maximum_displacement_lipschitz = .32
    surface: PaperSurface
    projection_xy: tuple[float, float] = (.24, .31)
    perspective_x: float = 0.
    perspective_y: float = 0.
    view: str = "raw_camera"
    camera: CaptureMap = field(init=False)
    displacement_lipschitz: float = field(init=False)
    height_bound: float = field(init=False)

    def __post_init__(self):
        p = self.projection_xy
        if (self.surface.projection != 0 or type(p) is not tuple or len(p) != 2
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in p)
                or not 0 < math.hypot(*p) <= .5):
            raise ValueError("MATERIAL_PROJECTION_BOUND")
        bound = math.hypot(*p) * math.hypot(self.surface.slope_x, self.surface.slope_y)
        if bound > self.maximum_displacement_lipschitz: raise ValueError("MATERIAL_GLOBAL_CONTRACTION_BOUND")
        if self.view not in {"raw_camera", "rectified_residual"} or self.view == "rectified_residual" and (self.perspective_x or self.perspective_y):
            raise ValueError("MATERIAL_CAMERA_VIEW")
        object.__setattr__(self, "camera", CaptureMap(self.width, self.height, self.perspective_x, self.perspective_y))
        object.__setattr__(self, "displacement_lipschitz", bound)
        object.__setattr__(self, "height_bound", max(abs(z) for row in self.surface.heights for z in row))

    @property
    def width(self): return self.surface.width
    @property
    def height(self): return self.surface.height
    @property
    def geometry_unchanged(self): return self.surface.is_flat and self.camera.geometry_unchanged
    @property
    def fit_scale(self): return self.camera.fit_scale
    @property
    def scale_bound(self): return self.camera.scale_bound * (1 + self.displacement_lipschitz)
    @property
    def minimum_scale_bound(self): return self.camera.minimum_scale_bound * (1 - self.displacement_lipschitz)
    @property
    def curvature_bound(self):
        return self.camera.curvature_bound * (1 + self.displacement_lipschitz)**2 + self.camera.scale_bound * math.hypot(*self.projection_xy) * self.surface.hessian_bound

    def forward(self, x, y):
        z = self.surface.height_at(x, y)
        px, py = self.projection_xy
        return self.camera.forward(x + px * z, y + py * z)

    def inverse(self, x, y):
        x, y = self.camera.inverse(x, y)
        if self.surface.is_flat or not (0 <= x <= self.width and 0 <= y <= self.height): return x, y
        px, py = self.projection_xy
        t, lo, hi = 0., -self.height_bound, self.height_bound
        for _ in range(48):
            z, gx, gy = self.surface.values(x - px * t, y - py * t)
            residual = t - z
            if abs(residual) <= 1e-10: return x - px * t, y - py * t
            if residual < 0: lo = t
            else: hi = t
            candidate = t - residual / (1 + px * gx + py * gy)
            t = candidate if lo < candidate < hi else (lo + hi) / 2
        raise ValueError("MATERIAL_SCALAR_INVERSE_RESIDUAL")

    def inverse_arrays(self, x, y, *, counters=None):
        import numpy as np
        x, y = np.broadcast_arrays(*self.camera.inverse_arrays(x, y))
        if self.surface.is_flat: return x, y
        px, py = self.projection_xy
        shape = x.shape
        xx, yy = x.ravel(), y.ravel()
        active = np.flatnonzero((xx >= 0) & (xx <= self.width) & (yy >= 0) & (yy <= self.height))
        t = np.zeros(xx.shape)
        lo, hi = np.full(active.size, -self.height_bound), np.full(active.size, self.height_bound)
        if counters is not None:
            counters["material_inverse_initial_points"] = counters.get("material_inverse_initial_points", 0) + active.size
        for _ in range(48):
            if not active.size:
                return x - px * t.reshape(shape), y - py * t.reshape(shape)
            current = t[active]
            z, gx, gy = self.surface.values_arrays(xx[active] - px * current, yy[active] - py * current)
            residual = current - z
            done = np.abs(residual) <= 1e-10
            if counters is not None:
                counters["material_inverse_point_evaluations"] = counters.get("material_inverse_point_evaluations", 0) + active.size
                counters["material_inverse_iterations"] = counters.get("material_inverse_iterations", 0) + 1
            if np.all(done):
                return x - px * t.reshape(shape), y - py * t.reshape(shape)
            # Completed points already keep this exact t in the historical
            # solver. Excluding their unused later evaluations cannot change
            # another point's independent bracket/Newton arithmetic.
            lo, hi = np.where(residual < 0, current, lo), np.where(residual >= 0, current, hi)
            candidate = current - residual / (1 + px * gx + py * gy)
            remaining = ~done
            t[active[remaining]] = np.where((candidate > lo) & (candidate < hi), candidate, (lo + hi) / 2)[remaining]
            active, lo, hi = active[remaining], lo[remaining], hi[remaining]
        raise ValueError("MATERIAL_ARRAY_INVERSE_RESIDUAL")

    def jacobian(self, x, y):
        z, gx, gy = self.surface.values(x, y)
        px, py = self.projection_xy
        (a, b), (c, d) = self.camera.jacobian(x + px * z, y + py * z)
        return ((a * (1 + px * gx) + b * py * gx, a * px * gy + b * (1 + py * gy)),
                (c * (1 + px * gx) + d * py * gx, c * px * gy + d * (1 + py * gy)))

    def normal_arrays(self, x, y):
        import numpy as np
        _, gx, gy = self.surface.values_arrays(x, y)
        nz = 1 + self.projection_xy[0] * gx + self.projection_xy[1] * gy
        length = np.sqrt(gx * gx + gy * gy + nz * nz)
        return -gx / length, -gy / length, nz / length

    source_valid = PaperCaptureMap.source_valid
    sample_source_polyline = PaperCaptureMap.sample_source_polyline

    def as_mapping(self):
        return {"kind": self.kind, "surface": self.surface.as_mapping(),
            "projection_xy": list(self.projection_xy), "perspective_x": self.perspective_x,
            "perspective_y": self.perspective_y, "view": self.view, "width": self.width, "height": self.height,
            "fit_scale": self.fit_scale, "scale_upper_bound": self.scale_bound,
            "scale_lower_bound": self.minimum_scale_bound, "curvature_upper_bound": self.curvature_bound,
            "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL",
            "geometry_unchanged": self.geometry_unchanged, "globally_injective": True,
            "proof": {"fixed_rectangle_boundary_and_C1_extension": True,
                "displacement_lipschitz_upper_bound": self.displacement_lipschitz,
                "global_nonoverlap": "identity_plus_strict_contraction_flat_extension_fixed_rectangle_boundary",
                "derivative_authority": "nonnegative_bspline_basis_convex_hull_of_all_control_first_differences",
                "camera": "positive_denominator_homography_of_entire_paper_rectangle",
                "sampled_jacobians_are_admission_authority": False},
            "surface_basis": "uniform_tensor_cubic_bspline_two_zero_boundary_control_rings",
            "inverse": "inverse_camera_then_monotone_rank_one_scalar_solve_residual_1e-10px",
            "vector_policy": "global_control_second_difference_hessian_camera_composition_remainder_bound",
            "self_occlusion": "NOT_SUPPORTED", "normal_definition": "cross_product_of_actual_projected_xyz_spline_tangents"}


def material_map_from_mapping(value):
    from score_data_generator.contracts import canonical_json_bytes
    mesh = dict(value["surface"])
    mesh["heights"] = tuple(tuple(row) for row in mesh["heights"])
    result = ProjectedPaperMap(MaterialSurface(**mesh), tuple(value["projection_xy"]), value["perspective_x"], value["perspective_y"], value["view"])
    if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(dict(value)):
        raise ValueError("MATERIAL_DERIVED_MAP_MISMATCH")
    return result
