"""Perspective frontmost queries for a two-sided, possibly overlapping sheet.

Scalar rays remain image/NumPy free. Array queries process one triangle at a
time; stable IDs, rather than triangle storage order, own shared-edge ties.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import math

POLICY = "fold_perspective_frontmost_v1"
BARYCENTRIC_EPSILON = 2e-12
EDGE_EPSILON = 2e-10
MAX_QUERY_POINTS = 262144
MAX_LAYER_POINTS = 4096


def _charge_positions(counters, count):
    if counters is not None:
        counters["fold_camera_sample_positions"] = counters.get("fold_camera_sample_positions", 0)+count
        counters["fold_maximum_query_batch"] = max(counters.get("fold_maximum_query_batch", 0), count)


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b, strict=True))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def _cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _normal(points):
    value = _cross(_sub(points[1], points[0]), _sub(points[2], points[0]))
    length = math.hypot(*value)
    if length <= 1e-14:
        raise ValueError("FOLD_QUERY_DEGENERATE_WORLD_TRIANGLE")
    return tuple(x/length for x in value)


def _empty():
    return dict(facet_id=0, triangle_id=0, side=0, valid=False,
        source_uv=(0., 0.), depth_mm=0., edge_ambiguity=False)


@dataclass(frozen=True)
class FoldQuery:
    surface: object
    camera: object

    def __post_init__(self):
        surface = self.surface
        count = len(surface.triangle_indices)
        if (not 1 <= count <= 512 or len(surface.triangle_ids) != count
                or len(surface.triangle_facet_ids) != count
                or len(set(surface.triangle_ids)) != count
                or any(type(n) is not int or not 1 <= n <= 2147483647 for n in surface.triangle_ids)
                or any(type(n) is not int or not 1 <= n <= 65535 for n in surface.triangle_facet_ids)):
            raise ValueError("FOLD_QUERY_TRIANGLE_ID_BUDGET")
        # Reconstruct all immutable coefficients before accepting an array call.
        self.rows

    @property
    def width(self):
        return self.camera.width

    @property
    def height(self):
        return self.camera.height

    @property
    def depth_tie_mm(self):
        return 64 * math.ulp(max(1., self.camera.distance_mm))

    @cached_property
    def projected_vertices(self):
        return tuple(self.camera.project(p) for p in self.surface.vertices_mm)

    @cached_property
    def vertex_depths(self):
        values = tuple(self.camera.depth(p) for p in self.surface.vertices_mm)
        if any(not math.isfinite(x) or x <= 0. for x in values):
            raise ValueError("FOLD_QUERY_POSITIVE_DEPTH")
        return values

    @cached_property
    def projected_triangles(self):
        return tuple(tuple(self.projected_vertices[i] for i in ids)
            for ids in self.surface.triangle_indices)

    @cached_property
    def projected_triangle_bounds(self):
        return tuple((min(p[0] for p in tri), min(p[1] for p in tri),
            max(p[0] for p in tri), max(p[1] for p in tri)) for tri in self.projected_triangles)

    @cached_property
    def rows(self):
        rows = []
        for index, ids in enumerate(self.surface.triangle_indices):
            world = tuple(self.surface.vertices_mm[i] for i in ids)
            uv = tuple(self.surface.vertex_uv[i] for i in ids)
            screen = self.projected_triangles[index]
            depth = tuple(self.vertex_depths[i] for i in ids)
            a, b, c = screen
            determinant = (b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
            gradients = None if abs(determinant) <= 1e-14 else (
                ((b[1]-c[1])/determinant, (c[0]-b[0])/determinant),
                ((c[1]-a[1])/determinant, (a[0]-c[0])/determinant))
            rows.append(dict(index=index, triangle_id=self.surface.triangle_ids[index],
                facet_id=self.surface.triangle_facet_ids[index], world=world, uv=uv,
                screen=screen, depth=depth, normal=_normal(world), gradients=gradients,
                bounds=self.projected_triangle_bounds[index]))
        return tuple(sorted(rows, key=lambda row: (row["facet_id"], row["triangle_id"])))

    def candidates(self, bounds):
        x0, y0, x1, y1 = bounds
        return tuple(row for row in self.rows if row["bounds"][0] <= x1
            and row["bounds"][2] >= x0 and row["bounds"][1] <= y1 and row["bounds"][3] >= y0)

    def scalar_layers(self, x, y):
        """Actual ray/triangle intersections, with camera-depth parameter t."""
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (x, y)):
            raise ValueError("FOLD_QUERY_FINITE_POINTS")
        f = self.camera.pixels_per_mm*self.camera.distance_mm
        camera_direction = ((x-self.camera.principal_point_px[0])/f,
            (y-self.camera.principal_point_px[1])/f, -1.)
        direction = tuple(sum(self.camera.rotation[j][k]*camera_direction[j]
            for j in range(3)) for k in range(3))
        origin = self.camera.position_mm()
        result = []
        for row in self.rows:
            a, b, c = row["world"]
            first, second = _sub(b, a), _sub(c, a)
            h = _cross(direction, second)
            determinant = _dot(first, h)
            if abs(determinant) <= 1e-14:
                continue
            relative = _sub(origin, a)
            u = _dot(relative, h)/determinant
            q = _cross(relative, first)
            v = _dot(direction, q)/determinant
            depth = _dot(second, q)/determinant
            weights = (1-u-v, u, v)
            if min(weights) < -BARYCENTRIC_EPSILON or depth <= 0:
                continue
            uv = tuple(sum(weights[i]*row["uv"][i][k] for i in range(3)) for k in range(2))
            normal = row["normal"]
            front = _dot(normal, direction) < 0
            result.append(dict(facet_id=row["facet_id"], triangle_id=row["triangle_id"],
                side=1 if front else 2, valid=True, source_uv=uv, depth_mm=depth,
                edge_ambiguity=min(weights) <= EDGE_EPSILON, normal=normal))
        return tuple(sorted(result, key=lambda hit: (hit["depth_mm"], hit["facet_id"], hit["triangle_id"])))

    layers = scalar_layers

    def hit(self, x, y):
        layers = self.scalar_layers(x, y)
        if not layers:
            return _empty()
        near = layers[0]["depth_mm"]
        tied = tuple(hit for hit in layers if hit["depth_mm"] <= near+self.depth_tie_mm)
        if any(max(abs(a-b) for a, b in zip(hit["source_uv"], tied[0]["source_uv"])) > 1e-9 for hit in tied):
            raise ValueError("FOLD_QUERY_AMBIGUOUS_COINCIDENT_LAYERS")
        winner = dict(min(tied, key=lambda hit: (hit["facet_id"], hit["triangle_id"])))
        winner["edge_ambiguity"] |= len(tied) > 1
        return winner

    def _array_layer(self, row, x, y):
        import numpy as np
        if row["gradients"] is None:
            return None
        c = row["screen"][2]
        g0, g1 = row["gradients"]
        first = g0[0]*(x-c[0])+g0[1]*(y-c[1])
        second = g1[0]*(x-c[0])+g1[1]*(y-c[1])
        third = 1-first-second
        weights = (first, second, third)
        valid = np.minimum(np.minimum(first, second), third) >= -BARYCENTRIC_EPSILON
        reciprocal = sum(weights[i]/row["depth"][i] for i in range(3))
        valid &= reciprocal > 0
        depth = np.divide(1., reciprocal, out=np.zeros(x.shape), where=valid)
        uv = np.stack([np.divide(sum(weights[i]*row["uv"][i][k]/row["depth"][i]
            for i in range(3)), reciprocal, out=np.zeros(x.shape), where=valid) for k in range(2)], axis=-1)
        # The ray's camera z coefficient is -1, so side is determined at the
        # actual perspective ray rather than from a constant +z view direction.
        camera_normal = tuple(_dot(axis, row["normal"]) for axis in self.camera.rotation)
        f = self.camera.pixels_per_mm*self.camera.distance_mm
        facing = (camera_normal[0]*(x-self.camera.principal_point_px[0])/f
            + camera_normal[1]*(y-self.camera.principal_point_px[1])/f-camera_normal[2]) < 0
        return dict(facet_id=np.where(valid, row["facet_id"], 0).astype(np.uint16),
            triangle_id=np.where(valid, row["triangle_id"], 0).astype(np.int32),
            side=np.where(valid, np.where(facing, 1, 2), 0).astype(np.uint8), valid=valid,
            source_uv=uv, depth_mm=depth,
            edge_ambiguity=valid & (np.minimum(np.minimum(first, second), third) <= EDGE_EPSILON),
            normal=row["normal"])

    def layer_samples(self, x, y, *, counters=None, _positions_charged=False):
        import numpy as np
        x, y = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
        if x.size > MAX_QUERY_POINTS or not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("FOLD_QUERY_POINT_BUDGET_OR_FINITE")
        if not x.size:
            return
        if not _positions_charged:
            _charge_positions(counters, x.size)
        bounds = (float(x.min()), float(y.min()), float(x.max()), float(y.max()))
        for row in self.candidates(bounds):
            if counters is not None:
                counters["fold_triangle_point_tests"] = counters.get("fold_triangle_point_tests", 0)+x.size
            hit = self._array_layer(row, x, y)
            if hit is not None and hit["valid"].any():
                yield hit

    def camera_samples(self, x, y, *, return_layers=False, counters=None):
        import numpy as np
        x, y = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))
        if x.size > MAX_QUERY_POINTS or not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("FOLD_QUERY_POINT_BUDGET_OR_FINITE")
        if return_layers and x.size > MAX_LAYER_POINTS:
            raise ValueError("FOLD_QUERY_LAYER_MEMORY_BUDGET")
        _charge_positions(counters, x.size)
        result = dict(facet_id=np.zeros(x.shape, dtype=np.uint16),
            triangle_id=np.zeros(x.shape, dtype=np.int32), side=np.zeros(x.shape, dtype=np.uint8),
            valid=np.zeros(x.shape, dtype=bool), source_uv=np.zeros((*x.shape, 2)),
            depth_mm=np.zeros(x.shape), edge_ambiguity=np.zeros(x.shape, dtype=bool))
        layers = []
        for hit in self.layer_samples(x, y, counters=counters, _positions_charged=True):
            tied = hit["valid"] & result["valid"] & (np.abs(hit["depth_mm"]-result["depth_mm"]) <= self.depth_tie_mm)
            if (tied & (np.max(np.abs(hit["source_uv"]-result["source_uv"]), axis=-1) > 1e-9)).any():
                raise ValueError("FOLD_QUERY_AMBIGUOUS_COINCIDENT_LAYERS")
            chosen = hit["valid"] & (~result["valid"] | (hit["depth_mm"] < result["depth_mm"]-self.depth_tie_mm))
            result["edge_ambiguity"][tied] = True
            for name in ("facet_id", "triangle_id", "side", "valid", "source_uv", "depth_mm", "edge_ambiguity"):
                result[name][chosen] = hit[name][chosen]
            if return_layers:
                layers.append(hit)
        if return_layers:
            result["layers"] = tuple(layers)
        return result

    def source_visibility(self, u, v):
        """One material point's causes; back facing is distinct from occlusion."""
        if any(type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= 1 for x in (u, v)):
            raise ValueError("FOLD_SOURCE_UV_DOMAIN")
        index = self.surface.triangle_at_uv(u, v)
        row = next(row for row in self.rows if row["index"] == index)
        world = self.surface.position_uv(u, v)
        screen = self.camera.project(world)
        depth = self.camera.depth(world)
        front = _dot(row["normal"], _sub(self.camera.position_mm(), world)) > 0
        in_frame = 0 <= screen[0] < self.width and 0 <= screen[1] < self.height
        winner = self.hit(*screen)
        occluded = bool(winner["valid"] and winner["facet_id"] != row["facet_id"]
            and winner["depth_mm"] < depth-self.depth_tie_mm)
        return dict(source_uv=(u, v), world_mm=world, camera_xy=screen,
            facet_id=row["facet_id"], triangle_id=row["triangle_id"], depth_mm=depth,
            front_facing=front, in_frame=in_frame, occluded_by_other_facet=occluded,
            visible_front=front and in_frame and not occluded, frontmost=winner)

    def crease_visibility(self):
        """Finite exposed hinge intervals, split at exact projection/depth events.

        Reciprocal depth on a projected straight segment is affine. Together
        with projected triangle edges and frame edges these roots partition
        the whole hinge into intervals with constant frontmost ownership.
        """
        records = []
        for crease in self.surface.creases:
            world = tuple(self.surface.vertices_mm[i] for i in crease.endpoint_vertex_ids)
            screen = tuple(self.camera.project(p) for p in world)
            depths = tuple(self.camera.depth(p) for p in world)
            length = math.hypot(*_sub(world[1], world[0]))
            dx, dy = _sub(screen[1], screen[0])
            cuts = {0., 1.}
            for row in self.rows:
                triangle = row["screen"]
                for a, b in zip(triangle, (*triangle[1:], triangle[0]), strict=True):
                    ex, ey = _sub(b, a)
                    determinant = dx*ey-dy*ex
                    if abs(determinant) > 1e-14:
                        ax, ay = _sub(a, screen[0])
                        t, edge = (ax*ey-ay*ex)/determinant, (ax*dy-ay*dx)/determinant
                        if 0 < t < 1 and -EDGE_EPSILON <= edge <= 1+EDGE_EPSILON:
                            cuts.add(t)
                if row["gradients"] is not None:
                    def reciprocal(point):
                        c = row["screen"][2]
                        g0, g1 = row["gradients"]
                        first = g0[0]*(point[0]-c[0])+g0[1]*(point[1]-c[1])
                        second = g1[0]*(point[0]-c[0])+g1[1]*(point[1]-c[1])
                        return first/row["depth"][0]+second/row["depth"][1]+(1-first-second)/row["depth"][2]
                    first = reciprocal(screen[0])-1/depths[0]
                    last = reciprocal(screen[1])-1/depths[1]
                    if abs(last-first) > 1e-18:
                        crossing = -first/(last-first)
                        if 0 < crossing < 1:
                            cuts.add(crossing)
            for axis, delta, bounds in ((0, dx, (0., float(self.width))), (1, dy, (0., float(self.height)))):
                if delta:
                    for boundary in bounds:
                        crossing = (boundary-screen[0][axis])/delta
                        if 0 < crossing < 1:
                            cuts.add(crossing)
            ordered = []
            for cut in sorted(cuts):
                if not ordered or cut-ordered[-1] > 1e-12:
                    ordered.append(cut)
            intervals = []
            for first, last in zip(ordered[:-1], ordered[1:], strict=True):
                middle = (first+last)/2
                xy = (screen[0][0]+middle*dx, screen[0][1]+middle*dy)
                if not 0 <= xy[0] < self.width or not 0 <= xy[1] < self.height:
                    continue
                depth = 1/((1-middle)/depths[0]+middle/depths[1])
                layers = self.scalar_layers(*xy)
                if not layers or layers[0]["depth_mm"] < depth-self.depth_tie_mm:
                    continue
                adjacent_sides = sorted({hit["side"] for hit in layers if hit["facet_id"] in crease.adjacent_facet_ids
                    and abs(hit["depth_mm"]-depth) <= self.depth_tie_mm})
                if not adjacent_sides or math.hypot(dx, dy) <= 1e-12:
                    continue
                def material_parameter(t):
                    return (t/depths[1])/((1-t)/depths[0]+t/depths[1])
                start, stop = material_parameter(first), material_parameter(last)
                interval_length = length*(stop-start)
                if interval_length > 1e-9:
                    intervals.append(dict(screen_parameter=[first, last], material_parameter=[start, stop],
                        length_mm=interval_length, visible_adjacent_sides=adjacent_sides))
            exposed_length = sum(interval["length_mm"] for interval in intervals)
            records.append(dict(fold_id=crease.fold_id, finite_length_mm=length,
                exposed_length_mm=exposed_length, exposed=exposed_length > 1e-9, intervals=intervals))
        return dict(geometrically_exposed_crease_count=sum(record["exposed"] for record in records),
            creases=records, method="projected_triangle_edges_frame_and_affine_reciprocal_depth_roots_v1")
