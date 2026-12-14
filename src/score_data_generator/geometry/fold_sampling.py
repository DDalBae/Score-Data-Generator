"""Frozen, bounded directional quadrature for folded material layers.

Geometry-only construction stays portable. Image arrays and NumPy are lazy.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import math
import hashlib
import json

POLICY = "fold_directional_midpoint_quadrature_v1"
A2_POLICY = "fold_subcell_midpoint_quadrature_v1"
TILE_SIZE = 64
MAX_DIRECTIONAL_SAMPLES = 8
MAX_SOURCE_PIXELS = 16000000
MAX_TARGET_PIXELS = 16000000
MAX_WORKING_BYTES = 2000000000
MAX_EFFECTIVE_SAMPLES = 16
MAX_CAMERA_SAMPLE_POSITIONS = 64000000
MAX_RAY_TRIANGLE_TESTS = 512000000


class FoldWorkCounter:
    """Per replay work admission, with optional cumulative observations.

    Query owners charge before result/candidate allocations. The caller's
    cumulative ledger is updated only after a proposed charge is admitted.
    """
    def __init__(self, counters=None):
        if counters is not None and type(counters) is not dict:
            raise ValueError("FOLD_WORK_COUNTER_TYPE")
        self.counters = {} if counters is None else counters
        self.start = {key: self.counters.get(key, 0) for key in
            ("fold_camera_sample_positions", "fold_triangle_point_tests")}
        if any(type(value) is not int or value < 0 for value in self.start.values()):
            raise ValueError("FOLD_WORK_COUNTER_VALUE")
        self.maximum_query_batch = 0

    def get(self, key, default=None):
        if key == "fold_maximum_query_batch":
            return self.maximum_query_batch
        return self.counters.get(key, default)

    def __setitem__(self, key, value):
        if key in self.start:
            cap = (MAX_CAMERA_SAMPLE_POSITIONS if key == "fold_camera_sample_positions"
                else MAX_RAY_TRIANGLE_TESTS)
            if type(value) is not int or value < self.start[key] or value-self.start[key] > cap:
                raise ValueError("FOLD_ACTUAL_WORK_BUDGET")
        if key == "fold_maximum_query_batch":
            if type(value) is not int or value < 0:
                raise ValueError("FOLD_WORK_COUNTER_VALUE")
            self.maximum_query_batch = max(self.maximum_query_batch, value)
            value = max(value, self.counters.get(key, 0))
        self.counters[key] = value

    def observations(self):
        return dict(camera_sample_positions=self.counters.get("fold_camera_sample_positions", 0)
            -self.start["fold_camera_sample_positions"],
            ray_triangle_tests=self.counters.get("fold_triangle_point_tests", 0)
            -self.start["fold_triangle_point_tests"], maximum_query_batch=self.maximum_query_batch)


def _edge_spans(row, bounds):
    """Portable conservative finite-edge pixel spans, no image allocation."""
    x0, y0, x1, y1 = bounds
    triangle = row["screen"]
    for a, b in zip(triangle, (*triangle[1:], triangle[0]), strict=True):
        ex, ey = b[0]-a[0], b[1]-a[1]
        left = max(x0, math.ceil(min(a[0], b[0])-1.))
        right = min(x1, math.floor(max(a[0], b[0]))+1)
        top = max(y0, math.ceil(min(a[1], b[1])-1.))
        bottom = min(y1, math.floor(max(a[1], b[1]))+1)
        for y in range(top, bottom):
            value = ex*(y-a[1])
            low, high = value+min(0., ex)+min(0., -ey), value+max(0., ex)+max(0., -ey)
            if ey:
                roots = (a[0]+(low-1e-10)/ey, a[0]+(high+1e-10)/ey)
                lo = max(left, math.ceil(math.nextafter(min(roots), -math.inf)))
                hi = min(right, math.floor(math.nextafter(max(roots), math.inf))+1)
            elif low <= 1e-10 and high >= -1e-10:
                lo, hi = left, right
            else:
                continue
            if lo < hi:
                yield y, lo, hi


def quantize_partition(front, back):
    """Largest remainder preserves front+back=page; front wins exact ties."""
    import numpy as np
    front, back = np.asarray(front, dtype=np.float64), np.asarray(back, dtype=np.float64)
    if (front.shape != back.shape or not np.isfinite(front).all() or not np.isfinite(back).all()
            or (front < -1e-12).any() or (back < -1e-12).any() or (front+back > 1+1e-12).any()):
        raise ValueError("FOLD_COVERAGE_PARTITION")
    f, b = np.clip(front, 0, 1)*255., np.clip(back, 0, 1)*255.
    page = np.rint(np.clip(front+back, 0, 1)*255.).astype(np.int16)
    fq, bq = np.floor(f).astype(np.int16), np.floor(b).astype(np.int16)
    remaining = page-fq-bq
    front_first = f-fq >= b-bq
    fq += ((remaining >= 1) & front_first) | (remaining >= 2)
    bq += ((remaining >= 1) & ~front_first) | (remaining >= 2)
    return page.astype(np.uint8), fq.astype(np.uint8), bq.astype(np.uint8)


@dataclass(frozen=True)
class FoldSamplingPlan:
    query: object
    sampling_policy: str = POLICY

    def __post_init__(self):
        if type(self.sampling_policy) is not str or self.sampling_policy not in (POLICY, A2_POLICY):
            raise ValueError("FOLD_SAMPLING_POLICY")
        surface = self.query.surface
        source = surface.source_width*surface.source_height
        target = self.query.width*self.query.height
        if (source > MAX_SOURCE_PIXELS or target > MAX_TARGET_PIXELS
                or self.estimated_working_bytes > MAX_WORKING_BYTES):
            raise ValueError("FOLD_SOURCE_TARGET_OR_WORKING_BUDGET")
        self.directional_counts
        if self.sampling_policy == A2_POLICY:
            self.planned_work

    @property
    def estimated_working_bytes(self):
        # Retained candidate vectors are tile-bounded, including their object
        # overhead and arithmetic temporaries; no all-triangle page allocation.
        return (160*self.query.width*self.query.height
            + 64*self.query.surface.source_width*self.query.surface.source_height
            + 64*1024*1024 + 4096*len(self.query.rows)*128)

    @cached_property
    def footprint_bounds(self):
        """Affine numerator hull over positive reciprocal-depth extrema.

        Source texel footprint bounds are reconstructed per rigid triangle.
        A two-by-two minimum explicitly resolves material and silhouette edges.
        """
        result = {}
        for row in self.query.rows:
            if any(not math.isfinite(depth) or depth <= 0 for depth in row["depth"]):
                raise ValueError("FOLD_SAMPLING_POSITIVE_DEPTH")
            if row["gradients"] is None:
                result[row["triangle_id"]] = (0., 0.)
                continue
            g0, g1 = row["gradients"]
            gradients = (g0, g1, (-g0[0]-g1[0], -g0[1]-g1[1]))
            reciprocal = tuple(1./depth for depth in row["depth"])
            denominator = min(reciprocal)**2
            if not math.isfinite(denominator) or denominator <= 0:
                raise ValueError("FOLD_DIRECTIONAL_FOOTPRINT_FINITE")
            q_grad = tuple(sum(gradients[i][axis]*reciprocal[i] for i in range(3)) for axis in range(2))
            bounds = []
            for coordinate, scale in ((0, self.query.surface.source_width), (1, self.query.surface.source_height)):
                numerator = tuple(row["uv"][i][coordinate]*scale*reciprocal[i] for i in range(3))
                n_grad = tuple(sum(gradients[i][axis]*numerator[i] for i in range(3)) for axis in range(2))
                bounds.append(tuple(max(abs(n_grad[axis]*reciprocal[i]-numerator[i]*q_grad[axis])
                    for i in range(3))/denominator for axis in range(2)))
            footprint = tuple(math.hypot(bounds[0][axis], bounds[1][axis]) for axis in range(2))
            if any(not math.isfinite(value) or value < 0 for value in footprint):
                raise ValueError("FOLD_DIRECTIONAL_FOOTPRINT_FINITE")
            result[row["triangle_id"]] = footprint
        return result

    @cached_property
    def triangle_subdivisions(self):
        result = {}
        for row in self.query.rows:
            bounds = self.footprint_bounds[row["triangle_id"]]
            legacy = tuple(max(2, math.ceil(value-1e-10)) for value in bounds)
            if self.sampling_policy == POLICY:
                if max(legacy) > MAX_DIRECTIONAL_SAMPLES:
                    raise ValueError("FOLD_DIRECTIONAL_FOOTPRINT_BUDGET")
                result[row["triangle_id"]] = dict(subdivisions=(1, 1), inner=legacy,
                    effective=legacy, edge=(8, 8))
                continue
            if max(bounds) > MAX_EFFECTIVE_SAMPLES:
                raise ValueError("FOLD_DIRECTIONAL_FOOTPRINT_BUDGET")
            subdivisions = tuple(1 if value <= 8 else 2 for value in bounds)
            # Historical admitted axes retain their exact midpoint positions.
            # Newly extended axes use the separately versioned subcell ceil.
            inner = tuple(legacy[axis] if m == 1 else max(2, math.ceil(bounds[axis]/m))
                for axis, m in enumerate(subdivisions))
            if max(inner) > 8:
                raise ValueError("FOLD_DIRECTIONAL_FOOTPRINT_BUDGET")
            result[row["triangle_id"]] = dict(subdivisions=subdivisions, inner=inner,
                effective=tuple(m*n for m, n in zip(subdivisions, inner, strict=True)),
                edge=tuple(8*m for m in subdivisions))
        return result

    @cached_property
    def directional_counts(self):
        return {key: value["effective"] for key, value in self.triangle_subdivisions.items()}

    @cached_property
    def planned_work(self):
        """Metadata-only upper bound including both historical center queries.

        A bounded bytearray tile carries independent axis maxima. Finite-edge
        spans may add a rounding boundary pixel. Every actual vector candidate
        is contained in the enclosing tile's candidate set, including back and
        hidden layers; no visibility-based work discount is taken.
        """
        positions = rays = quadrature = 0
        for y0 in range(0, self.query.height, TILE_SIZE):
            y1 = min(y0+TILE_SIZE, self.query.height)
            for x0 in range(0, self.query.width, TILE_SIZE):
                x1 = min(x0+TILE_SIZE, self.query.width)
                width, area = x1-x0, (x1-x0)*(y1-y0)
                nx, ny, active = bytearray([2])*area, bytearray([2])*area, bytearray(area)
                mx, my, edges = bytearray([1])*area, bytearray([1])*area, bytearray(area)
                candidates = self.query.candidates((x0, y0, x1, y1))
                for row in candidates:
                    left, top, right, bottom = row["bounds"]
                    ax, bx = max(x0, math.floor(left)), min(x1, math.ceil(right))
                    ay, by = max(y0, math.floor(top)), min(y1, math.ceil(bottom))
                    if ax >= bx or ay >= by:
                        continue
                    sx, sy = self.directional_counts[row["triangle_id"]]
                    rx, ry = self.triangle_subdivisions[row["triangle_id"]]["subdivisions"]
                    for y in range(ay, by):
                        start = (y-y0)*width+ax-x0
                        active[start:start+bx-ax] = b"\1"*(bx-ax)
                        if sx == sy == 2 and rx == ry == 1:
                            continue
                        for x in range(ax, bx):
                            index = (y-y0)*width+x-x0
                            nx[index], ny[index] = max(nx[index], sx), max(ny[index], sy)
                            mx[index], my[index] = max(mx[index], rx), max(my[index], ry)
                    for y, lo, hi in _edge_spans(row, (ax, ay, bx, by)):
                        start = (y-y0)*width+lo-x0
                        edges[start:start+hi-lo] = b"\1"*(hi-lo)
                tile_quadrature = sum((64*mx[i]*my[i] if edges[i] else nx[i]*ny[i])
                    for i in range(area) if active[i])
                tile_positions = tile_quadrature+2*area
                quadrature += tile_quadrature
                positions += tile_positions
                rays += tile_positions*len(candidates)
                if positions > MAX_CAMERA_SAMPLE_POSITIONS or rays > MAX_RAY_TRIANGLE_TESTS:
                    raise ValueError("FOLD_PLANNED_WORK_BUDGET")
        return dict(camera_sample_positions_upper_bound=positions,
            quadrature_positions_upper_bound=quadrature,
            center_positions_upper_bound=2*self.query.width*self.query.height,
            ray_triangle_tests_upper_bound=rays,
            formula="sum_tile((quadrature_axis_maxima+2*tile_pixels)*all_tile_candidate_triangles)")

    def as_mapping(self):
        result = dict(policy_id=self.sampling_policy, tile_size=TILE_SIZE,
            positions="(i+0.5)/nx,(j+0.5)/ny within each camera pixel",
            directional_minimum=2, directional_maximum=MAX_DIRECTIONAL_SAMPLES,
            projected_edge_quadrature="8x8_for_each_pixel_intersecting_a_finite_projected_triangle_edge",
            footprint="affine_inverse_derivative_numerator_hull_over_positive_reciprocal_depth_min_squared",
            layer_aggregation="per_subpixel_max_each_amodal_source_field_then_weighted_mean",
            legacy_sampling_valid="binary_any_layer_source_defined_membership_at_camera_pixel_center_not_occlusion",
            legacy_staff_domain="quantized_amodal_staff_zero_outside_center_source_defined_domain",
            working_memory=dict(maximum_bytes=MAX_WORKING_BYTES, estimate_bytes=self.estimated_working_bytes,
                formula="160*target_pixels+64*source_pixels+64MiB+4096*triangle_count*128"),
            coverage_quantization="uint8_largest_remainder_front_tie_page_round_to_even",
            visible_staff_quantization="minimum_of_round_to_even_staff_coverage_and_quantized_visible_front",
            shared_edge_tie="minimum_stable_facet_id_then_triangle_id",
            invalid_center="UV_and_depth_zero_separate_valid_mask",
            triangle_counts=[dict(triangle_id=row["triangle_id"], counts=list(self.directional_counts[row["triangle_id"]]))
                for row in self.query.rows])
        if self.sampling_policy == A2_POLICY:
            result.update(directional_maximum=MAX_EFFECTIVE_SAMPLES, inner_directional_maximum=8,
                subdivisions_allowed=[1, 2], maximum_positions_per_pixel=256,
                positions="x+(kx+0.5)/(mx*nx),y+(ky+0.5)/(my*ny); ky_then_kx; weight=1/(Nx*Ny)",
                projected_edge_quadrature="any_finite_layer_edge_uses_inner8_times_pixel_axis_maximum_subdivision_over_all_candidates",
                historical_axis_roundoff="m1_reuses_strict_v1_ceil_bound_minus_1e-10_positions",
                triangle_subdivisions=[dict(triangle_id=row["triangle_id"],
                    footprint_bounds=list(self.footprint_bounds[row["triangle_id"]]),
                    **{key: list(value) for key, value in self.triangle_subdivisions[row["triangle_id"]].items()})
                    for row in self.query.rows],
                planned_work=self.planned_work, work_limits=dict(camera_sample_positions=MAX_CAMERA_SAMPLE_POSITIONS,
                    ray_triangle_tests=MAX_RAY_TRIANGLE_TESTS), maximum_query_batch=4096)
            result["policy_digest"] = hashlib.sha256(json.dumps(result, sort_keys=True,
                separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        return result

    @property
    def receipt(self):
        return self.as_mapping()

    def batches(self, counters=None):
        """At most 4,096 pixel coordinates plus one triangle at a time."""
        import numpy as np
        for y0 in range(0, self.query.height, TILE_SIZE):
            y1 = min(y0+TILE_SIZE, self.query.height)
            for x0 in range(0, self.query.width, TILE_SIZE):
                x1 = min(x0+TILE_SIZE, self.query.width)
                counts = np.full((y1-y0, x1-x0, 2), 2, dtype=np.uint8)
                active = np.zeros(counts.shape[:2], dtype=bool)
                if self.sampling_policy == A2_POLICY:
                    subdivisions = np.ones(counts.shape, dtype=np.uint8)
                    all_edges = np.zeros(counts.shape[:2], dtype=bool)
                for row in self.query.candidates((x0, y0, x1, y1)):
                    left, top, right, bottom = row["bounds"]
                    ax, bx = max(x0, math.floor(left)), min(x1, math.ceil(right))
                    ay, by = max(y0, math.floor(top)), min(y1, math.ceil(bottom))
                    if ax >= bx or ay >= by:
                        continue
                    active[ay-y0:by-y0, ax-x0:bx-x0] = True
                    np.maximum(counts[ay-y0:by-y0, ax-x0:bx-x0],
                        np.asarray(self.directional_counts[row["triangle_id"]], dtype=np.uint8),
                        out=counts[ay-y0:by-y0, ax-x0:bx-x0])
                    if self.sampling_policy == A2_POLICY:
                        view_subdivisions = subdivisions[ay-y0:by-y0, ax-x0:bx-x0]
                        np.maximum(view_subdivisions, np.asarray(
                            self.triangle_subdivisions[row["triangle_id"]]["subdivisions"], dtype=np.uint8),
                            out=view_subdivisions)
                    # A sharp finite facet boundary uses the existing maximum
                    # quadrature. Perpendicular half-plane extrema on a unit
                    # pixel plus finite segment bounds locate every crossing.
                    cy, cx = np.mgrid[ay:by, ax:bx]
                    edge_pixels = np.zeros(cx.shape, dtype=bool)
                    triangle = row["screen"]
                    for a, b in zip(triangle, (*triangle[1:], triangle[0]), strict=True):
                        ex, ey = b[0]-a[0], b[1]-a[1]
                        value = ex*(cy-a[1])-ey*(cx-a[0])
                        low = value+min(0., ex)+min(0., -ey)
                        high = value+max(0., ex)+max(0., -ey)
                        edge_pixels |= ((low <= 1e-10) & (high >= -1e-10)
                            & (cx <= max(a[0], b[0])) & (cx+1 >= min(a[0], b[0]))
                            & (cy <= max(a[1], b[1])) & (cy+1 >= min(a[1], b[1])))
                    view = counts[ay-y0:by-y0, ax-x0:bx-x0]
                    # Axis maxima across every candidate persist when an edge
                    # of another triangle crosses this pixel; no layer is lost.
                    if self.sampling_policy == POLICY:
                        view[edge_pixels] = MAX_DIRECTIONAL_SAMPLES
                    else:
                        all_edges[ay-y0:by-y0, ax-x0:bx-x0] |= edge_pixels
                if self.sampling_policy == A2_POLICY:
                    # Any finite layer edge uses the maximum subdivision of
                    # every candidate material layer in the pixel, including
                    # a hidden high-footprint layer without its own edge here.
                    counts[all_edges] = subdivisions[all_edges]*8
                for nx, ny in np.unique(counts[active], axis=0):
                    selected = active & (counts[..., 0] == nx) & (counts[..., 1] == ny)
                    yy, xx = np.nonzero(selected)
                    yy, xx = yy+y0, xx+x0
                    weight = 1./(int(nx)*int(ny))
                    for j in range(int(ny)):
                        for i in range(int(nx)):
                            hit = self.query.camera_samples(xx+(i+.5)/nx, yy+(j+.5)/ny,
                                return_layers=True, counters=counters)
                            if counters is not None:
                                counters["fold_subpixel_evaluations"] = counters.get("fold_subpixel_evaluations", 0)+len(xx)
                            yield yy, xx, weight, hit

    def centers(self, counters=None):
        import numpy as np
        shape = (self.query.height, self.query.width)
        output = dict(facet_id=np.zeros(shape, dtype=np.uint16), side=np.zeros(shape, dtype=np.uint8),
            source_uv=np.zeros((*shape, 2), dtype=np.float32), depth_mm=np.zeros(shape, dtype=np.float32),
            center_valid=np.zeros(shape, dtype=np.uint8), ambiguous_edge_ignore=np.zeros(shape, dtype=np.uint8))
        for y0 in range(0, self.query.height, TILE_SIZE):
            for x0 in range(0, self.query.width, TILE_SIZE):
                yy, xx = np.mgrid[y0:min(y0+TILE_SIZE, shape[0]), x0:min(x0+TILE_SIZE, shape[1])]
                hit = self.query.camera_samples(xx+.5, yy+.5, counters=counters)
                for name in ("facet_id", "side", "source_uv", "depth_mm"):
                    output[name][yy, xx] = hit[name]
                output["center_valid"][yy, xx] = hit["valid"].astype(np.uint8)*255
                output["ambiguous_edge_ignore"][yy, xx] = hit["edge_ambiguity"].astype(np.uint8)*255
        # A one-pixel four-neighbor band includes owner/side/silhouette changes;
        # comparisons outside it still require exact IDs and bounded floats.
        ids, side = output["facet_id"], output["side"]
        edge = output["ambiguous_edge_ignore"] != 0
        for values in (ids, side):
            changed = values[1:] != values[:-1]
            edge[1:] |= changed
            edge[:-1] |= changed
            changed = values[:, 1:] != values[:, :-1]
            edge[:, 1:] |= changed
            edge[:, :-1] |= changed
        output["ambiguous_edge_ignore"] = edge.astype(np.uint8)*255
        return output
