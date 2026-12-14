"""A certified radial camera composed with an unchanged world-sheet chart.

The ideal sheet has a degree-one projective map. Radial tangential/radial
eigenvalues are positive on a complete enclosing disk. Their composition with
a positive affine fit is injective. Curved face bounds use a global analytic
second-derivative remainder along ideal straight edges; corners alone are not
the containment authority. NumPy is lazy and used only for point-array queries.
"""
from dataclasses import dataclass
from functools import cached_property
import math

from .sheet_map import SheetMap, INVERSE_RESIDUAL_PX
from .radial_policy import normalize_radial, quadratic_range, RADIAL_POLICY
from .page_map import RADIAL_MAP_KIND

BOUNDARY_ERROR_PX = .01
MAX_TRANSPORT_POINTS = 32768


@dataclass(frozen=True)
class RadialSheetMap:
    ideal: SheetMap
    k1: float
    k2: float
    principal_point_uv: tuple = (.5, .5)
    kind = RADIAL_MAP_KIND
    curvature_bound = math.inf
    geometry_unchanged = False
    transport_method = "mesh_boundary_split_radial_curve_with_analytic_chord_remainder"

    def __post_init__(self):
        policy = normalize_radial(self.policy)
        if not isinstance(self.ideal, SheetMap) or not (self.k1 or self.k2):
            raise ValueError("RADIAL_REQUIRES_NONIDENTITY_IDEAL_SHEET")
        object.__setattr__(self, "k1", policy["k1"])
        object.__setattr__(self, "k2", policy["k2"])
        object.__setattr__(self, "principal_point_uv", tuple(policy["principal_point_uv"]))
        self.certificate

    @property
    def policy(self):
        return {"policy_id": RADIAL_POLICY, "k1": self.k1, "k2": self.k2,
                "principal_point_uv": list(self.principal_point_uv)}

    @property
    def surface(self): return self.ideal.surface
    @property
    def camera(self): return self.ideal.camera
    @property
    def source_width(self): return self.ideal.source_width
    @property
    def source_height(self): return self.ideal.source_height
    @property
    def width(self): return self.ideal.width
    @property
    def height(self): return self.ideal.height
    @cached_property
    def radius_scale_px(self): return max(self.width, self.height) / 2.
    @cached_property
    def principal_point_px(self):
        return self.width * self.principal_point_uv[0], self.height * self.principal_point_uv[1]

    @cached_property
    def radial_certificate(self):
        cx, cy = self.principal_point_px
        scale = self.radius_scale_px
        radius2 = max(((x-cx)/scale)**2 + ((y-cy)/scale)**2
                      for x in (0, self.width) for y in (0, self.height))
        f = quadratic_range(1., self.k1, self.k2, radius2)
        g = quadratic_range(1., 3*self.k1, 5*self.k2, radius2)
        if min(f[0], g[0]) < .5 or max(f[1], g[1]) > 2.:
            raise ValueError("RADIAL_GLOBAL_INJECTIVITY_MARGIN")
        # Every ideal face lies in the existing convex canvas and hence disk.
        if any(not (0 <= x <= self.width and 0 <= y <= self.height)
               for x, y in self.ideal.projected_vertices):
            raise ValueError("RADIAL_IDEAL_WHOLE_PAGE_DOMAIN")
        return {"squared_radius_interval": [0., radius2], "tangential_eigenvalue_range": list(f),
            "radial_eigenvalue_range": list(g), "minimum_margin": .5,
            "method": "quadratic_interval_endpoints_and_every_interior_stationary_point",
            "sampled_jacobians_are_admission_authority": False}

    @cached_property
    def radial_second_derivative_bound(self):
        r = math.sqrt(self.radial_certificate["squared_radius_interval"][1])
        # ||D''[v,v]|| <= (6|k1|R + 20|k2|R^3)||v||^2 in normalized units.
        return (6*abs(self.k1)*r + 20*abs(self.k2)*r**3) / self.radius_scale_px

    def _distort(self, x, y):
        cx, cy = self.principal_point_px
        qx, qy = (x-cx)/self.radius_scale_px, (y-cy)/self.radius_scale_px
        t = qx*qx + qy*qy
        f = 1 + self.k1*t + self.k2*t*t
        return cx + self.radius_scale_px*qx*f, cy + self.radius_scale_px*qy*f

    def _edge_bound(self, a, b):
        """Complete nonlinear edge hull from linear-interpolation remainder."""
        length = math.dist(a, b)
        n = max(1, math.ceil(math.sqrt(self.radial_second_derivative_bound * length**2 / (8*BOUNDARY_ERROR_PX))))
        if n > MAX_TRANSPORT_POINTS:
            raise ValueError("RADIAL_BOUNDARY_POINT_BUDGET")
        points = [self._distort(a[0]+(b[0]-a[0])*i/n, a[1]+(b[1]-a[1])*i/n) for i in range(n+1)]
        error = self.radial_second_derivative_bound * (length/n)**2 / 8
        return (min(p[0] for p in points)-error, min(p[1] for p in points)-error,
                max(p[0] for p in points)+error, max(p[1] for p in points)+error)

    @cached_property
    def raw_boundary_bounds(self):
        points = [self.ideal.projected_vertices[i] for i in self.surface.boundary_indices]
        bounds = [self._edge_bound(a, b) for a, b in zip(points, points[1:]+points[:1])]
        return min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds)

    @cached_property
    def fit(self):
        x0, y0, x1, y1 = self.raw_boundary_bounds
        margin = min(48., .1*min(self.width, self.height))
        scale = min(1., (self.width-2*margin)/(x1-x0), (self.height-2*margin)/(y1-y0))
        return scale, (self.width-scale*(x0+x1))/2, (self.height-scale*(y0+y1))/2

    @property
    def fit_scale(self): return self.fit[0]

    @cached_property
    def certificate(self):
        radial = self.radial_certificate
        lower = self.ideal.minimum_scale_bound * min(radial["tangential_eigenvalue_range"][0], radial["radial_eigenvalue_range"][0]) * self.fit_scale
        upper = self.ideal.scale_bound * max(radial["tangential_eigenvalue_range"][1], radial["radial_eigenvalue_range"][1]) * self.fit_scale
        if lower < .08 or upper > 12:
            raise ValueError("RADIAL_COMPOSITE_SCALE_BUDGET")
        return {"method": "positive_fit_of_disk_monotone_radial_after_certified_injective_sheet",
            "ideal_proof": dict(self.ideal.certificate), "radial_proof": dict(radial),
            "scale_lower_bound": lower, "scale_upper_bound": upper,
            "whole_boundary_method": "every_ideal_mesh_boundary_edge_with_analytic_second_derivative_chord_remainder",
            "maximum_boundary_remainder_px": BOUNDARY_ERROR_PX*self.fit_scale,
            "raw_boundary_bounds_px": list(self.raw_boundary_bounds),
            "whole_page_contained": True, "self_occlusion": "EXCLUDED_BY_COMPOSITE_GLOBAL_INJECTIVITY"}

    @property
    def scale_bound(self): return self.certificate["scale_upper_bound"]
    @property
    def minimum_scale_bound(self): return self.certificate["scale_lower_bound"]

    def project_ideal(self, x, y):
        x, y = self._distort(x, y)
        scale, tx, ty = self.fit
        return scale*x+tx, scale*y+ty

    def forward(self, x, y): return self.project_ideal(*self.ideal.forward(x, y))

    def jacobian(self, x, y):
        px, py = self.ideal.forward(x, y)
        cx, cy = self.principal_point_px
        qx, qy = (px-cx)/self.radius_scale_px, (py-cy)/self.radius_scale_px
        t = qx*qx+qy*qy
        f, h = 1+self.k1*t+self.k2*t*t, 2*self.k1+4*self.k2*t
        d = ((f+h*qx*qx, h*qx*qy), (h*qx*qy, f+h*qy*qy))
        p = self.ideal.jacobian(x, y)
        return tuple(tuple(self.fit_scale*sum(d[r][k]*p[k][c] for k in range(2)) for c in range(2)) for r in range(2))

    @cached_property
    def projected_triangle_bounds(self):
        result = []
        scale, tx, ty = self.fit
        for a, b, c in self.ideal.projected_triangles:
            bounds = [self._edge_bound(p, q) for p, q in ((a, b), (b, c), (c, a))]
            # Each coordinate has no interior critical point under a nonsingular
            # map; extrema lie on the fully bounded curved face boundary.
            result.append((scale*min(b[0] for b in bounds)+tx, scale*min(b[1] for b in bounds)+ty,
                           scale*max(b[2] for b in bounds)+tx, scale*max(b[3] for b in bounds)+ty))
        return tuple(result)

    @cached_property
    def projected_bounds(self):
        scale, tx, ty = self.fit
        a, b, c, d = self.raw_boundary_bounds
        return scale*a+tx, scale*b+ty, scale*c+tx, scale*d+ty

    @cached_property
    def spatial_bins(self):
        result = {}
        for tid, (x0, y0, x1, y1) in enumerate(self.projected_triangle_bounds):
            for row in range(math.floor(y0/64), math.floor(y1/64)+1):
                for col in range(math.floor(x0/64), math.floor(x1/64)+1):
                    result.setdefault((col, row), []).append(tid)
        return {key: tuple(value) for key, value in result.items()}

    def projected_tile_candidates(self, x0, y0, x1, y1):
        if any(not math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 < x0 or y1 < y0:
            raise ValueError("RADIAL_QUERY_RECTANGLE")
        a, b, c, d = self.projected_bounds
        x0, y0, x1, y1 = max(x0, a-1e-10), max(y0, b-1e-10), min(x1, c+1e-10), min(y1, d+1e-10)
        if x1 < x0 or y1 < y0: return ()
        ids = set()
        for row in range(math.floor((y0-1e-10)/64), math.floor((y1+1e-10)/64)+1):
            for col in range(math.floor((x0-1e-10)/64), math.floor((x1+1e-10)/64)+1):
                ids.update(self.spatial_bins.get((col, row), ()))
        return tuple(i for i in sorted(ids) if self.projected_triangle_bounds[i][0] <= x1+1e-10
            and self.projected_triangle_bounds[i][2] >= x0-1e-10 and self.projected_triangle_bounds[i][1] <= y1+1e-10
            and self.projected_triangle_bounds[i][3] >= y0-1e-10)

    def undistort_arrays(self, x, y):
        """Safeguarded monotone disk solve; outside disk is explicit background."""
        import numpy as np
        x, y = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
        if np.any(~np.isfinite(x) | ~np.isfinite(y)): raise ValueError("RADIAL_TARGET_FINITE")
        scale, tx, ty = self.fit
        cx, cy = self.principal_point_px
        qx, qy = ((x-tx)/scale-cx)/self.radius_scale_px, ((y-ty)/scale-cy)/self.radius_scale_px
        rd = np.hypot(qx, qy)
        radius = math.sqrt(self.radial_certificate["squared_radius_interval"][1])
        maximum = radius*(1+self.k1*radius**2+self.k2*radius**4)
        domain = rd <= maximum + 1e-13
        wanted = np.minimum(rd, maximum)
        lo, hi = np.zeros(rd.shape), np.full(rd.shape, radius)
        r = np.asarray(np.minimum(wanted, radius))
        tolerance = 1e-12 / (self.radius_scale_px*scale)
        converged = ~domain
        # Update bracket/state buffers in place only after computing the same
        # original expressions. This avoids allocating three full replacement
        # arrays per iteration without changing point order or arithmetic.
        for _ in range(64):
            t = r*r
            residual = r*(1+self.k1*t+self.k2*t*t)-wanted
            converged |= np.abs(residual) <= tolerance
            if np.all(converged): break
            np.copyto(lo, r, where=(residual < 0) & ~converged)
            np.copyto(hi, r, where=(residual >= 0) & ~converged)
            candidate = r-residual/(1+3*self.k1*t+5*self.k2*t*t)
            candidate = np.where((candidate > lo) & (candidate < hi), candidate, (lo+hi)/2)
            np.copyto(r, candidate, where=~converged)
        if not np.all(converged): raise ValueError("RADIAL_INVERSE_ITERATION_BOUND")
        ratio = np.divide(r, rd, out=np.ones(rd.shape), where=rd != 0)
        px, py = cx+self.radius_scale_px*qx*ratio, cy+self.radius_scale_px*qy*ratio
        return px, py, domain

    def inverse_details_arrays(self, x, y):
        from .radial_locations import radial_locations_at
        return radial_locations_at(self, x, y)

    def inverse_arrays(self, x, y): return self.inverse_details_arrays(x, y)[:2]

    def inverse_details(self, x, y):
        # Scalar geometry stays stdlib-only; no NumPy import for portable truth.
        if not math.isfinite(x) or not math.isfinite(y): raise ValueError("RADIAL_TARGET_FINITE")
        scale, tx, ty = self.fit
        cx, cy = self.principal_point_px
        qx, qy = ((x-tx)/scale-cx)/self.radius_scale_px, ((y-ty)/scale-cy)/self.radius_scale_px
        rd = math.hypot(qx, qy)
        radius = math.sqrt(self.radial_certificate["squared_radius_interval"][1])
        if rd > radius*(1+self.k1*radius**2+self.k2*radius**4)+1e-13:
            return math.nan, math.nan, math.inf, -1
        lo, hi, r = 0., radius, min(rd, radius)
        for _ in range(64):
            t = r*r
            delta = r*(1+self.k1*t+self.k2*t*t)-rd
            if abs(delta)*self.radius_scale_px*scale <= 1e-12: break
            if delta < 0: lo = r
            else: hi = r
            candidate = r-delta/(1+3*self.k1*t+5*self.k2*t*t)
            r = candidate if lo < candidate < hi else (lo+hi)/2
        else: raise ValueError("RADIAL_INVERSE_ITERATION_BOUND")
        ratio = r/rd if rd else 1.
        result = self.ideal.inverse_details(cx+self.radius_scale_px*qx*ratio, cy+self.radius_scale_px*qy*ratio)
        if result[3] >= 0 and math.dist(self.forward(*result[:2]), (x, y)) > INVERSE_RESIDUAL_PX:
            raise ValueError("RADIAL_COMPOSITE_INVERSE_RESIDUAL")
        return result

    def inverse(self, x, y): return self.inverse_details(x, y)[:2]

    def source_valid(self, x, y):
        """Whether this target point has an exact inverse in the clean sheet.

        A curved outline or its bounding box is not a membership test. Keep the
        same target-to-source convention as SheetMap and the staff transport.
        """
        sx, sy = self.inverse(x, y)
        return 0 <= sx <= self.source_width and 0 <= sy <= self.source_height

    def sample_source_polyline(self, points, *, max_step=2., error_px=.05):
        split = self.ideal.sample_source_polyline(points, max_step=max_step, error_px=error_px)
        result = [split[0]]
        tolerance = min(error_px, BOUNDARY_ERROR_PX)
        if len(split)>1:
            p=self.ideal.forward(*split[0])
            da=self.camera.depth(self.surface.position_uv(split[0][0]/self.source_width,split[0][1]/self.source_height))
        for a, b in zip(split, split[1:]):
            q = self.ideal.forward(*b)
            n = max(1, math.ceil(math.sqrt(self.fit_scale*self.radial_second_derivative_bound*math.dist(p, q)**2/(8*tolerance))))
            db = self.camera.depth(self.surface.position_uv(b[0]/self.source_width, b[1]/self.source_height))
            for i in range(1, n+1):
                lam = i/n
                t = lam*da/((1-lam)*db+lam*da)
                result.append((a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t))
            if len(result) > MAX_TRANSPORT_POINTS: raise ValueError("RADIAL_TRANSPORT_POINT_BUDGET")
            p,da=q,db
        return tuple(result)

    @staticmethod
    def transport_error_bound(max_step=2.):
        if not 0 < max_step <= 4: raise ValueError("RADIAL_TRANSPORT_STEP")
        return BOUNDARY_ERROR_PX

    @cached_property
    def boundary_points(self):
        boundary = [(self.source_width*u, self.source_height*v) for u, v in
                    (self.surface.vertex_uv[i] for i in self.surface.boundary_indices)]
        boundary.append(boundary[0])
        return tuple(self.forward(*p) for p in self.sample_source_polyline(boundary))

    def as_mapping(self):
        sampled = [list(p) for p in self.boundary_points]
        return {"kind": self.kind, "ideal_map": self.ideal.as_mapping(), "radial": self.policy,
            "source_width": self.source_width, "source_height": self.source_height, "width": self.width, "height": self.height,
            "source_frame": "RASTER_PIXEL", "target_frame": "DEGRADED_RASTER_PIXEL", "geometry_unchanged": False,
            "normalization": {"radius_scale_px": self.radius_scale_px, "principal_point_px": list(self.principal_point_px),
                "coordinates": "ideal_camera_pixels_relative_to_principal_point_divided_by_common_radius_scale"},
            "forward_order": ["ideal_sheet_camera", "radial", "positive_uniform_fit"],
            "coefficient_sign": "negative_k1_barrel_positive_k1_pincushion_ideal_to_distorted",
            "canvas_fit": {"scale": self.fit[0], "translation_px": list(self.fit[1:]), "canvas": "unchanged_ideal_canvas_size"},
            "fit_scale": self.fit_scale, "scale_lower_bound": self.minimum_scale_bound, "scale_upper_bound": self.scale_bound,
            "curvature_upper_bound": None, "curvature_scope": "piecewise_projective_sheet_gradient_jumps_plus_smooth_radial",
            "piecewise_line_transport": {"method": self.transport_method, "max_error_px": BOUNDARY_ERROR_PX},
            "globally_injective": True, "proof": dict(self.certificate), "inverse_residual_px": INVERSE_RESIDUAL_PX,
            "inverse": "inverse_fit_then_bracketed_radial_then_certified_ideal_sheet_with_composite_residual_check",
            "valid_domain_boundary_px": sampled, "boundary_scope": "bounded_curved_outline_not_pixel_membership_authority",
            "center_domain_authority": "exact_composite_inverse_at_column_plus_half_row_plus_half",
            "normal_definition": "unchanged_actual_world_triangle_tangents_radial_does_not_modify_surface_normals",
            "self_occlusion": "NOT_SUPPORTED"}

    @classmethod
    def from_mapping(cls, value):
        from score_data_generator.contracts import canonical_json_bytes
        if type(value) is not dict or value.get("kind") != RADIAL_MAP_KIND:
            raise ValueError("RADIAL_MAP_WIRE")
        result = apply_radial(SheetMap.from_mapping(value["ideal_map"]), value["radial"])
        if canonical_json_bytes(result.as_mapping()) != canonical_json_bytes(value):
            raise ValueError("RADIAL_MAP_DERIVED_DECLARATIONS")
        return result


def apply_radial(ideal, policy):
    value = normalize_radial(policy)
    if value is None or value["k1"] == value["k2"] == 0:
        return ideal
    return RadialSheetMap(ideal, value["k1"], value["k2"], tuple(value["principal_point_uv"]))
