"""A common actual beam-ink component must physically meet every member stem.

Per-stem level counts alone cannot detect a missing bridge between stems.
This gate connects intersecting native beam polygons, then checks one common
component against every stem's centerline. The native supported profile
requires centerlines to reach actual beam fill, not merely overlapping paint
envelopes. It emits no alternate truth fields or visual spacing tolerances.
"""
from __future__ import annotations

import math

EPSILON = 1e-7  # SVG-coordinate floating arithmetic only, not a visual tolerance.


def _edges(points):
    return tuple(zip(points, points[1:] + points[:1]))


def _point_distance(point, first, second):
    dx, dy = second[0] - first[0], second[1] - first[1]
    length = dx * dx + dy * dy
    amount = 0 if not length else max(0, min(1, ((point[0] - first[0]) * dx + (point[1] - first[1]) * dy) / length))
    return math.hypot(point[0] - first[0] - amount * dx, point[1] - first[1] - amount * dy)


def _cross(first, second, point):
    return (second[0] - first[0]) * (point[1] - first[1]) - (second[1] - first[1]) * (point[0] - first[0])


def _segment_distance(first, second, third, fourth):
    boxes_overlap = all(max(min(first[i], second[i]), min(third[i], fourth[i]))
                        <= min(max(first[i], second[i]), max(third[i], fourth[i])) + EPSILON for i in (0, 1))
    if boxes_overlap and _cross(first, second, third) * _cross(first, second, fourth) <= 0 \
            and _cross(third, fourth, first) * _cross(third, fourth, second) <= 0:
        return 0.0
    return min(_point_distance(first, third, fourth), _point_distance(second, third, fourth),
               _point_distance(third, first, second), _point_distance(fourth, first, second))


def _inside(point, polygon):
    inside = False
    for first, second in _edges(polygon):
        if _point_distance(point, first, second) <= EPSILON:
            return True
        if (first[1] > point[1]) != (second[1] > point[1]):
            x = first[0] + (point[1] - first[1]) * (second[0] - first[0]) / (second[1] - first[1])
            if x > point[0]:
                inside = not inside
    return inside


def _polygons_touch(left, right):
    if _inside(left[0], right) or _inside(right[0], left):
        return True
    return any(_segment_distance(a, b, c, d) <= EPSILON for a, b in _edges(left) for c, d in _edges(right))


def validate_primary_beam_connectivity(polygons, stems):
    unseen = set(range(len(polygons)))
    components = []
    while unseen:
        component = {min(unseen)}
        unseen -= component
        frontier = list(component)
        while frontier:
            current = frontier.pop()
            touching = {other for other in unseen if _polygons_touch(polygons[current].points, polygons[other].points)}
            unseen -= touching
            component |= touching
            frontier.extend(sorted(touching))
        components.append(component)

    def meets(stem, polygon):
        if any(_inside(point, polygon.points) for point in stem.points):
            return True
        return any(_segment_distance(a, b, c, d) <= EPSILON
                   for a, b in zip(stem.points, stem.points[1:]) for c, d in _edges(polygon.points))

    if not any(all(any(meets(stem, polygons[ordinal]) for ordinal in component) for stem in stems)
               for component in components):
        raise ValueError("RENDERED_PRIMARY_BEAM_DISCONNECTED")
