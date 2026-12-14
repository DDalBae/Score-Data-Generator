"""Portable source partition and ordered rigid hinges for one A4 leaf.

UV grows right/down and the unfolded front normal is +Z. All crease lines are
inserted before rotation. Material vertices are welded using exact rational UV
coordinates; numerical predicates never move a layer to resolve a collision.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
import math

from score_data_generator.contracts.json_codec import canonical_json_bytes
from .fold_policy import POLICY, FoldOperation, operations
from .sheet_surface import cross, dot, unit

SURFACE_SCHEMA = "fold_piecewise_rigid_surface_v1"
MAX_TRIANGLES = 512
GEOMETRY_ABS_TOL_MM = 1e-9
UV_TOL = 1e-12
_PAPER = (210., 297.)


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b, strict=True))


def _scale(a, value):
    return tuple(x * value for x in a)


def _length(value):
    return math.sqrt(dot(value, value))


def _area2(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _polygon_area2(points):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, (*points[1:], points[0]), strict=True))


def _fraction(value):
    return Fraction(str(value))


def _corner(corner):
    return (-1 if corner.endswith("right") else 1, -1 if corner.startswith("bottom") else 1)


def _line(operation, width, height):
    a, b = map(_fraction, operation.edge_intercepts_mm)
    sx, sy = _corner(operation.corner)
    return sx * width / a, sy * height / b, (width / a if sx < 0 else 0) + (height / b if sy < 0 else 0) - 1


def _value(line, point):
    return line[0] * point[0] + line[1] * point[1] + line[2]


def _endpoint_uv(operation, width, height):
    a, b = map(_fraction, operation.edge_intercepts_mm)
    sx, sy = _corner(operation.corner)
    def material(s, t):
        return (s / width if sx > 0 else 1 - s / width,
            t / height if sy > 0 else 1 - t / height)
    return material(a, Fraction(0)), material(Fraction(0), b)


def _clip(points, line, keep_tip):
    """Exact convex half-plane clipping, retaining all boundary vertices."""
    result = []
    for a, b in zip(points, (*points[1:], points[0]), strict=True):
        va, vb = _value(line, a), _value(line, b)
        inside_a = va <= 0 if keep_tip else va >= 0
        inside_b = vb <= 0 if keep_tip else vb >= 0
        if inside_a:
            result.append(a)
        if inside_a != inside_b:
            factor = va / (va - vb)
            result.append((a[0] + factor * (b[0] - a[0]), a[1] + factor * (b[1] - a[1])))
    clean = []
    for point in result:
        if not clean or point != clean[-1]:
            clean.append(point)
    if len(clean) > 1 and clean[0] == clean[-1]:
        clean.pop()
    return tuple(clean)


def _canonical_polygon(points):
    if _polygon_area2(points) < 0:
        points = tuple(reversed(points))
    start = min(range(len(points)), key=lambda i: (points[i][1], points[i][0]))
    return (*points[start:], *points[:start])


def _rotate(point, origin, axis, angle):
    if angle == 0.:
        return point
    value = _sub(point, origin)
    cosine, sine = math.cos(angle), math.sin(angle)
    return _add(origin, _add(_add(_scale(value, cosine), _scale(cross(axis, value), sine)),
        _scale(axis, dot(axis, value) * (1. - cosine))))


def _barycentric_2d(point, triangle):
    a, b, c = triangle
    determinant = _area2(a, b, c)
    if abs(determinant) <= 1e-18:
        raise ValueError("FOLD_DEGENERATE_UV_TRIANGLE")
    second = _area2(a, point, c) / determinant
    third = _area2(a, b, point) / determinant
    return 1. - second - third, second, third


def _plane_segment(points, distances, tolerance):
    result = [p for p, d in zip(points, distances, strict=True) if abs(d) <= tolerance]
    for i in range(3):
        j = (i + 1) % 3
        if distances[i] * distances[j] < 0 and abs(distances[i]) > tolerance and abs(distances[j]) > tolerance:
            fraction = distances[i] / (distances[i] - distances[j])
            result.append(_add(points[i], _scale(_sub(points[j], points[i]), fraction)))
    unique = []
    for point in result:
        if not any(_length(_sub(point, other)) <= tolerance for other in unique):
            unique.append(point)
    return unique


def _coplanar_intersection(first, second, normal, tolerance):
    axis = max(range(3), key=lambda k: abs(normal[k]))
    project = lambda p: tuple(p[k] for k in range(3) if k != axis)
    clip = tuple(project(p) for p in second)
    orientation = 1. if _area2(*clip) > 0 else -1.
    points = list(first)
    for edge_a, edge_b in zip(clip, (*clip[1:], clip[0]), strict=True):
        if not points:
            break
        output = []
        for a, b in zip(points, (*points[1:], points[0]), strict=True):
            da = orientation * _area2(edge_a, edge_b, project(a))
            db = orientation * _area2(edge_a, edge_b, project(b))
            edge_length = math.hypot(edge_b[0] - edge_a[0], edge_b[1] - edge_a[1])
            margin = tolerance * max(1., edge_length)
            inside_a, inside_b = da >= -margin, db >= -margin
            if inside_a:
                output.append(a)
            if inside_a != inside_b:
                # A near boundary classified within roundoff is already kept;
                # the exact plane/edge intersection remains on the real layer.
                denominator = da - db
                if denominator:
                    fraction = min(1., max(0., da / denominator))
                    output.append(_add(a, _scale(_sub(b, a), fraction)))
        points = output
    return points


def _allowed_contact(point, common, vertices, tolerance):
    if not common:
        return False
    if len(common) == 1:
        return _length(_sub(point, vertices[common[0]])) <= tolerance
    a, b = (vertices[i] for i in common[:2])
    edge = _sub(b, a)
    squared = dot(edge, edge)
    if squared <= tolerance ** 2:
        return _length(_sub(point, a)) <= tolerance
    coordinate = dot(_sub(point, a), edge) / squared
    closest = _add(a, _scale(edge, min(1., max(0., coordinate))))
    return _length(_sub(point, closest)) <= tolerance


def validate_world_intersections(vertices, triangle_indices):
    """Continuous triangle/triangle admission, including ambiguous contact.

    Plane intervals test complete non-coplanar triangles; convex clipping tests
    complete coplanar triangles. Only an actually shared material vertex/edge
    may touch. Projection overlap is never used as a world collision test.
    """
    if not 1 <= len(triangle_indices) <= MAX_TRIANGLES or not 3 <= len(vertices) <= 3 * MAX_TRIANGLES:
        raise ValueError("FOLD_COLLISION_MESH_BOUND")
    if any(len(point) != 3 or any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 1e6 for x in point)
        for point in vertices) or any(len(indices) != 3 or len(set(indices)) != 3
            or any(type(i) is not int or not 0 <= i < len(vertices) for i in indices) for indices in triangle_indices):
        raise ValueError("FOLD_COLLISION_FINITE_OR_INDICES")
    bound = max((abs(x) for point in vertices for x in point), default=1.)
    tolerance = max(GEOMETRY_ABS_TOL_MM, 256. * math.ulp(max(1., bound)))
    triangles = [tuple(vertices[i] for i in indices) for indices in triangle_indices]
    normals = [unit(cross(_sub(t[1], t[0]), _sub(t[2], t[0]))) for t in triangles]
    boxes = [(tuple(min(p[k] for p in t) for k in range(3)), tuple(max(p[k] for p in t) for k in range(3))) for t in triangles]
    pairs = 0
    for first_index, first in enumerate(triangles):
        for second_index in range(first_index + 1, len(triangles)):
            if any(boxes[first_index][1][k] + tolerance < boxes[second_index][0][k]
                or boxes[second_index][1][k] + tolerance < boxes[first_index][0][k] for k in range(3)):
                continue
            pairs += 1
            second = triangles[second_index]
            na, nb = normals[first_index], normals[second_index]
            da = tuple(dot(nb, _sub(p, second[0])) for p in first)
            db = tuple(dot(na, _sub(p, first[0])) for p in second)
            if any(all(d > tolerance for d in distances) or all(d < -tolerance for d in distances) for distances in (da, db)):
                continue
            common = sorted(set(triangle_indices[first_index]) & set(triangle_indices[second_index]))
            direction = cross(na, nb)
            if _length(direction) <= 1e-12:
                if max(abs(d) for d in (*da, *db)) > tolerance:
                    continue
                contacts = _coplanar_intersection(first, second, na, tolerance)
            else:
                direction = unit(direction)
                sa, sb = _plane_segment(first, da, tolerance), _plane_segment(second, db, tolerance)
                if not sa or not sb:
                    continue
                amin, amax = min(dot(p, direction) for p in sa), max(dot(p, direction) for p in sa)
                bmin, bmax = min(dot(p, direction) for p in sb), max(dot(p, direction) for p in sb)
                low, high = max(amin, bmin), min(amax, bmax)
                if high < low - tolerance:
                    continue
                reference = sa[0]
                origin_coordinate = dot(reference, direction)
                contacts = [_add(reference, _scale(direction, coordinate - origin_coordinate)) for coordinate in (low, high)]
            if any(not _allowed_contact(point, common, vertices, tolerance * 4.) for point in contacts):
                raise ValueError("FOLD_WORLD_INTERSECTION_OR_CONTACT")
    return {"continuous_triangle_pairs_checked": pairs, "predicate_tolerance_mm": tolerance,
        "method": "triangle-plane-interval-and-coplanar-convex-clipping-v1"}


def _projected_clip(first, second):
    """Exact convex intersection of the represented projected coordinates.

    Shared vertices are projected once, then converted from their actual binary
    float values to rational numbers. Genuine welded contacts consequently use
    identical operands; no positive-area overlap is hidden by an epsilon.
    """
    points = list(first)
    for edge_a, edge_b in zip(second, (*second[1:], second[0]), strict=True):
        if not points:
            break
        output = []
        for a, b in zip(points, (*points[1:], points[0]), strict=True):
            da, db = _area2(edge_a, edge_b, a), _area2(edge_a, edge_b, b)
            inside_a, inside_b = da >= 0, db >= 0
            if inside_a:
                output.append(a)
            if inside_a != inside_b:
                factor = da / (da - db)
                output.append(tuple(x + factor * (y - x) for x, y in zip(a, b, strict=True)))
        clean = []
        for point in output:
            if not clean or point != clean[-1]:
                clean.append(point)
        if len(clean) > 1 and clean[0] == clean[-1]:
            clean.pop()
        points = clean
    return points


def _projected_allowed_contact(point, common, vertices):
    if not common:
        return False
    if len(common) == 1:
        return point == vertices[common[0]]
    if len(common) != 2:
        return False
    a, b = (vertices[index] for index in common)
    if _area2(a, b, point) != 0:
        return False
    edge, offset = _sub(b, a), _sub(point, a)
    return 0 <= dot(offset, edge) <= dot(edge, edge)


def validate_projected_intersections(vertices_px, triangle_indices):
    """Reject all represented continuous projection overlap or unwelded touch.

    This is a visibility admission, separate from world self-intersection.
    Only an actually shared material vertex or full shared triangle edge may
    occur in the projected convex intersection. Complete interiors and edges
    are checked, rather than selected rays or triangle vertices.
    """
    if not 1 <= len(triangle_indices) <= MAX_TRIANGLES or not 3 <= len(vertices_px) <= 3 * MAX_TRIANGLES:
        raise ValueError("SMALL_FOLD_PROJECTED_MESH_BOUND")
    if any(len(point) != 2 or any(type(x) not in (int, float) or not math.isfinite(x) for x in point)
        for point in vertices_px) or any(len(indices) != 3 or len(set(indices)) != 3
            or any(type(i) is not int or not 0 <= i < len(vertices_px) for i in indices) for indices in triangle_indices):
        raise ValueError("SMALL_FOLD_PROJECTED_FINITE_OR_INDICES")
    vertices = tuple(tuple(Fraction.from_float(float(x)) for x in point) for point in vertices_px)
    triangles = tuple(tuple(vertices[i] for i in ids) for ids in triangle_indices)
    if any(_area2(*triangle) <= 0 for triangle in triangles):
        raise ValueError("SMALL_FOLD_PROJECTED_DEGENERATE_OR_WINDING")
    boxes = tuple((tuple(min(p[k] for p in triangle) for k in range(2)),
        tuple(max(p[k] for p in triangle) for k in range(2))) for triangle in triangles)
    clipped_pairs, allowed_contacts = 0, 0
    for first_index, first in enumerate(triangles):
        for second_index in range(first_index + 1, len(triangles)):
            if any(boxes[first_index][1][k] < boxes[second_index][0][k]
                or boxes[second_index][1][k] < boxes[first_index][0][k] for k in range(2)):
                continue
            clipped_pairs += 1
            contact = _projected_clip(first, triangles[second_index])
            common = sorted(set(triangle_indices[first_index]) & set(triangle_indices[second_index]))
            if any(not _projected_allowed_contact(point, common, vertices) for point in contact):
                raise ValueError("SMALL_FOLD_PROJECTED_OVERLAP_OR_CONTACT")
            allowed_contacts += bool(contact)
    return {"triangle_pairs_considered": len(triangles) * (len(triangles) - 1) // 2,
        "continuous_projected_pairs_checked": clipped_pairs,
        "genuine_shared_contacts": allowed_contacts, "forbidden_projected_contacts": 0,
        "method": "exact-rational-projected-convex-intersection-v1"}


@dataclass(frozen=True, slots=True)
class FoldCrease:
    fold_id: str
    corner: str
    endpoint_uv: tuple[tuple[float, float], tuple[float, float]]
    endpoint_vertex_ids: tuple[int, int]
    adjacent_facet_ids: tuple[int, int]
    angle_degrees: float

    def as_mapping(self):
        return {"fold_id": self.fold_id, "corner": self.corner,
            "endpoint_uv": [list(p) for p in self.endpoint_uv],
            "endpoint_vertex_ids": list(self.endpoint_vertex_ids),
            "adjacent_facet_ids": list(self.adjacent_facet_ids), "angle_degrees": self.angle_degrees}


@dataclass(frozen=True)
class FoldSurface:
    source_width: int
    source_height: int
    width_mm: float
    height_mm: float
    folds: tuple[FoldOperation, ...]
    vertex_uv: tuple[tuple[float, float], ...]
    vertices_mm: tuple[tuple[float, float, float], ...]
    triangle_indices: tuple[tuple[int, int, int], ...]
    triangle_ids: tuple[int, ...]
    triangle_facet_ids: tuple[int, ...]
    creases: tuple[FoldCrease, ...]
    geometry_policy: str = POLICY

    def __post_init__(self):
        if any(type(n) is not int or not 2 <= n <= 16384 for n in (self.source_width, self.source_height)) \
                or self.source_width * self.source_height > 16_000_000:
            raise ValueError("FOLD_SOURCE_PIXEL_BOUND")
        if (self.width_mm, self.height_mm) != _PAPER:
            raise ValueError("FOLD_A4_REQUIRED")
        normalized = operations({"policy_id": self.geometry_policy, "folds": [o.as_mapping() for o in self.folds]})
        if normalized != self.folds:
            raise ValueError("FOLD_OPERATION_CANONICAL")
        if not 1 <= len(self.triangle_indices) <= MAX_TRIANGLES or len(self.vertex_uv) != len(self.vertices_mm):
            raise ValueError("FOLD_MESH_BOUND")
        if len(self.vertex_uv) > 3 * MAX_TRIANGLES or len(set(self.vertex_uv)) != len(self.vertex_uv):
            raise ValueError("FOLD_WELDED_UV_VERTICES")
        if any(len(uv) != 2 or any(not math.isfinite(x) or not 0. <= x <= 1. for x in uv) for uv in self.vertex_uv) \
                or any(len(p) != 3 or any(not math.isfinite(x) or abs(x) > 1e6 for x in p) for p in self.vertices_mm):
            raise ValueError("FOLD_FINITE_UV_WORLD")
        if len(self.triangle_ids) != len(self.triangle_indices) or set(self.triangle_ids) != set(range(1, len(self.triangle_indices) + 1)) \
                or any(type(i) is not int for i in self.triangle_ids):
            raise ValueError("FOLD_TRIANGLE_IDENTITIES")
        if len(self.triangle_facet_ids) != len(self.triangle_indices) or any(type(i) is not int or not 1 <= i <= 65535 for i in self.triangle_facet_ids):
            raise ValueError("FOLD_FACET_IDENTITIES")
        uv_area = 0.
        for indices in self.triangle_indices:
            if len(indices) != 3 or len(set(indices)) != 3 or any(type(i) is not int or not 0 <= i < len(self.vertex_uv) for i in indices):
                raise ValueError("FOLD_TRIANGLE_VERTEX_IDS")
            uv, points = tuple(self.vertex_uv[i] for i in indices), tuple(self.vertices_mm[i] for i in indices)
            area2 = _area2(*uv)
            if area2 <= 1e-16:
                raise ValueError("FOLD_UV_WINDING_OR_DEGENERATE")
            uv_area += area2 / 2.
            world_area2 = _length(cross(_sub(points[1], points[0]), _sub(points[2], points[0])))
            expected_area2 = area2 * self.width_mm * self.height_mm
            if world_area2 <= 1e-12 or abs(world_area2 - expected_area2) > max(1e-8, expected_area2 * 1e-10):
                raise ValueError("FOLD_RIGID_TRIANGLE_AREA")
            for i in range(3):
                j = (i + 1) % 3
                expected = math.hypot((uv[j][0] - uv[i][0]) * self.width_mm, (uv[j][1] - uv[i][1]) * self.height_mm)
                if abs(_length(_sub(points[j], points[i])) - expected) > max(1e-9, expected * 1e-10):
                    raise ValueError("FOLD_RIGID_EDGE_LENGTH")
        if abs(uv_area - 1.) > 1e-12:
            raise ValueError("FOLD_SOURCE_PARTITION_AREA")
        validate_world_intersections(self.vertices_mm, self.triangle_indices)

    @property
    def geometry(self):
        return {"policy_id": self.geometry_policy, "folds": [o.as_mapping() for o in self.folds]}

    @property
    def moved_root_triangles_uv(self):
        """Full declared corner patches, including exact-zero root controls.

        This conservative support is not restricted to vertices whose final
        position happens to differ. Nested hinge reversals and zero commands
        therefore cannot conceal a declared corner patch from preservation.
        """
        roots = tuple(operation for operation in self.folds if operation.parent_fold_id is None)
        output = []
        for operation in roots:
            corner = (1. if operation.corner.endswith("right") else 0.,
                1. if operation.corner.startswith("bottom") else 0.)
            endpoints = _endpoint_uv(operation, _fraction(self.width_mm), _fraction(self.height_mm))
            triangle = (corner, *tuple(tuple(float(x) for x in point) for point in endpoints))
            output.append(triangle if _area2(*triangle) > 0 else (triangle[0], triangle[2], triangle[1]))
        return tuple(output)

    @property
    def counts(self):
        return {"fold_operation_count": len(self.folds),
            "nonzero_fold_operation_count": sum(o.angle_degrees != 0. for o in self.folds),
            "distinct_crease_count": len(self.creases),
            "corner_count": len({o.corner for o in self.folds if o.angle_degrees != 0.})}

    @cached_property
    def triangle_normals(self):
        return tuple(unit(cross(_sub(self.vertices_mm[b], self.vertices_mm[a]),
            _sub(self.vertices_mm[c], self.vertices_mm[a]))) for a, b, c in self.triangle_indices)

    @cached_property
    def triangle_affines(self):
        from .sheet_surface import _triangle_affine
        return tuple(_triangle_affine([self.vertex_uv[i] for i in indices],
            [self.vertices_mm[i] for i in indices]) for indices in self.triangle_indices)

    def triangle_at_uv(self, u, v):
        if type(u) not in (int, float) or type(v) not in (int, float) or not math.isfinite(u) or not math.isfinite(v) \
                or not -UV_TOL <= u <= 1. + UV_TOL or not -UV_TOL <= v <= 1. + UV_TOL:
            raise ValueError("FOLD_SOURCE_DOMAIN")
        selected = []
        for index, indices in enumerate(self.triangle_indices):
            barycentric = _barycentric_2d((u, v), [self.vertex_uv[i] for i in indices])
            if min(barycentric) >= -UV_TOL:
                selected.append(index)
        if not selected:
            raise ValueError("FOLD_SOURCE_PARTITION_GAP")
        return min(selected, key=lambda i: (self.triangle_facet_ids[i], self.triangle_ids[i]))

    def position_uv(self, u, v):
        index = self.triangle_at_uv(u, v)
        barycentric = _barycentric_2d((u, v), [self.vertex_uv[i] for i in self.triangle_indices[index]])
        points = [self.vertices_mm[i] for i in self.triangle_indices[index]]
        return tuple(sum(weight * point[k] for weight, point in zip(barycentric, points, strict=True)) for k in range(3))

    forward_uv = position_uv

    def normal_uv(self, u, v):
        return self.triangle_normals[self.triangle_at_uv(u, v)]

    def normal_facet(self, facet_id):
        try:
            index = self.triangle_facet_ids.index(facet_id)
        except ValueError:
            raise ValueError("FOLD_UNKNOWN_FACET") from None
        normal = self.triangle_normals[index]
        if any(_length(_sub(normal, self.triangle_normals[i])) > 1e-9
            for i, identity in enumerate(self.triangle_facet_ids) if identity == facet_id):
            raise ValueError("FOLD_NONPLANAR_FACET")
        return normal

    def validate_camera(self, camera):
        for point in self.vertices_mm:
            projected, depth = camera.project(point), camera.depth(point)
            if not math.isfinite(depth) or depth <= 0. or any(not math.isfinite(x) for x in projected):
                raise ValueError("FOLD_CAMERA_FINITE_DEPTH")
            if not 0. <= projected[0] <= camera.width or not 0. <= projected[1] <= camera.height:
                raise ValueError("FOLD_FIXED_FRAME_CONTAINMENT")
        return {"vertices_checked": len(self.vertices_mm), "frame_containment": "ALL_TRIANGLE_VERTICES"}

    def validate_no_occlusion(self, camera):
        """Whole-surface front visibility and continuous fixed-frame admission.

        A plane normal's camera-side sign is affine (constant on its facet),
        and projected triangle/frame boundaries are straight for positive
        perspective depths. Complete vertices plus complete convex pair
        intersections consequently cover triangle interiors too.
        """
        camera_position = camera.position_mm()
        if any(not math.isfinite(x) for x in camera_position):
            raise ValueError("SMALL_FOLD_CAMERA_FINITE")
        depths = tuple(camera.depth(point) for point in self.vertices_mm)
        if any(not math.isfinite(depth) or depth <= 0 for depth in depths):
            raise ValueError("SMALL_FOLD_POSITIVE_DEPTH")
        for indices, normal in zip(self.triangle_indices, self.triangle_normals, strict=True):
            if any(dot(normal, _sub(camera_position, self.vertices_mm[index])) <= 0 for index in indices):
                raise ValueError("SMALL_FOLD_FRONT_FACING")
        projected = tuple(camera.project(point) for point in self.vertices_mm)
        if any(any(not math.isfinite(x) for x in point) for point in projected):
            raise ValueError("SMALL_FOLD_CAMERA_FINITE")
        margin = min(min(x, y, camera.width - x, camera.height - y) for x, y in projected)
        if margin < 2.:
            raise ValueError("SMALL_FOLD_FIXED_FRAME_MARGIN")
        intersections = validate_projected_intersections(projected, self.triangle_indices)
        return {"policy_id": "whole_surface_front_nonoccluding_fixed_frame_v1",
            "geometry_policy_id": self.geometry_policy, "camera": camera.as_mapping(),
            "triangles_checked": len(self.triangle_indices), "vertices_checked": len(self.vertices_mm),
            "minimum_depth_mm": min(depths), "all_triangles_front_facing": True,
            "minimum_frame_margin_px": margin, "required_frame_margin_px": 2.,
            "continuous_projection": intersections}

    def as_mapping(self):
        return {"schema_version": SURFACE_SCHEMA, "source_width": self.source_width, "source_height": self.source_height,
            "width_mm": self.width_mm, "height_mm": self.height_mm, "geometry": self.geometry,
            "vertex_uv": [list(p) for p in self.vertex_uv], "vertices_mm": [list(p) for p in self.vertices_mm],
            "triangle_indices": [list(t) for t in self.triangle_indices], "triangle_ids": list(self.triangle_ids),
            "triangle_facet_ids": list(self.triangle_facet_ids), "creases": [c.as_mapping() for c in self.creases]}

    @classmethod
    def from_mapping(cls, value):
        fields = {"schema_version", "source_width", "source_height", "width_mm", "height_mm", "geometry",
            "vertex_uv", "vertices_mm", "triangle_indices", "triangle_ids", "triangle_facet_ids", "creases"}
        if type(value) is not dict or set(value) != fields or value["schema_version"] != SURFACE_SCHEMA:
            raise ValueError("FOLD_SURFACE_WIRE")
        expected = build_surface(value["geometry"], value["source_width"], value["source_height"],
            paper_size_mm=(value["width_mm"], value["height_mm"]))
        if canonical_json_bytes(value) != canonical_json_bytes(expected.as_mapping()):
            raise ValueError("FOLD_SURFACE_RECONSTRUCTION")
        return expected


def build_surface(geometry, source_width, source_height, *, paper_size_mm=_PAPER):
    """Insert complete source creases, then rotate current material hinges."""
    if type(paper_size_mm) not in (tuple, list) or len(paper_size_mm) != 2 or any(type(v) not in (int, float) for v in paper_size_mm) \
            or tuple(paper_size_mm) != _PAPER:
        raise ValueError("FOLD_A4_REQUIRED")
    width, height = map(_fraction, paper_size_mm)
    folds = operations(geometry)
    active = tuple(o for o in folds if o.angle_degrees != 0.)
    polygons = [((), ((Fraction(0), Fraction(0)), (Fraction(1), Fraction(0)),
        (Fraction(1), Fraction(1)), (Fraction(0), Fraction(1))))]
    lines = tuple(_line(o, width, height) for o in active)
    for line in lines:
        pieces = []
        for membership, polygon in polygons:
            for tip in (False, True):
                clipped = _clip(polygon, line, tip)
                if len(clipped) >= 3 and _polygon_area2(clipped) > 0:
                    pieces.append(((*membership, tip), _canonical_polygon(clipped)))
        polygons = pieces
    if sum((_polygon_area2(p) for _, p in polygons), Fraction(0)) != 2:
        raise ValueError("FOLD_EXACT_SOURCE_PARTITION")
    polygons = sorted(polygons, key=lambda p: (p[0], p[1]))
    raw_triangles = []
    for facet_id, (_, polygon) in enumerate(polygons, 1):
        if not active:
            raw_triangles.extend(((facet_id, (polygon[0], polygon[1], polygon[2])),
                (facet_id, (polygon[0], polygon[2], polygon[3]))))
        elif len(polygon) == 3:
            raw_triangles.append((facet_id, polygon))
        else:
            # Interior centroid fans retain every boundary vertex. Removing
            # collinear crease endpoints would create unwelded T junctions.
            center = tuple(sum(p[k] for p in polygon) / len(polygon) for k in range(2))
            raw_triangles.extend((facet_id, (center, a, b)) for a, b in zip(polygon, (*polygon[1:], polygon[0]), strict=True))
    if len(raw_triangles) > MAX_TRIANGLES:
        raise ValueError("FOLD_TRIANGLE_BOUND")
    material = sorted({p for _, triangle in raw_triangles for p in triangle}, key=lambda p: (p[1], p[0]))
    indices = {p: i for i, p in enumerate(material)}
    triangle_indices = tuple(tuple(indices[p] for p in triangle) for _, triangle in raw_triangles)
    facet_ids = tuple(facet_id for facet_id, _ in raw_triangles)
    vertices = [tuple(float(x) for x in (p[0] * width, p[1] * height, Fraction(0))) for p in material]
    crease_rows = []
    for operation, line in zip(active, lines, strict=True):
        endpoints = _endpoint_uv(operation, width, height)
        if any(p not in indices for p in endpoints):
            raise ValueError("FOLD_HINGE_ENDPOINT_NOT_WELDED")
        vertex_ids = tuple(indices[p] for p in endpoints)
        origin, second = (vertices[i] for i in vertex_ids)
        axis = unit(_sub(second, origin))
        sx, sy = _corner(operation.corner)
        angle = math.radians(operation.angle_degrees * sx * sy)
        for index, point in enumerate(material):
            if _value(line, point) < 0:
                vertices[index] = _rotate(vertices[index], origin, axis, angle)
        # Hinge vertices keep their exact existing world position. They inherit
        # all preceding parent transforms and are never recomputed from flat.
        touched = set()
        for facet_id, triangle in raw_triangles:
            if any(_value(line, a) == 0 and _value(line, b) == 0
                for a, b in zip(triangle, (*triangle[1:], triangle[0]), strict=True)):
                touched.add(facet_id)
        if len(touched) != 2:
            raise ValueError("FOLD_HINGE_FACET_OWNERSHIP")
        crease_rows.append(FoldCrease(operation.fold_id, operation.corner,
            tuple(tuple(float(x) for x in p) for p in endpoints), vertex_ids, tuple(sorted(touched)), operation.angle_degrees))
    surface = FoldSurface(source_width, source_height, float(width), float(height), folds,
        tuple(tuple(float(x) for x in p) for p in material), tuple(vertices), triangle_indices,
        tuple(range(1, len(triangle_indices) + 1)), facet_ids, tuple(crease_rows), geometry["policy_id"])
    for facet_id in sorted(set(facet_ids)):
        surface.normal_facet(facet_id)
    return surface
