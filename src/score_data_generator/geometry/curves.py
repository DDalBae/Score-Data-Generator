"""Sampled curve operations with explicit finite coordinate domains."""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Callable, Sequence
from operator import itemgetter

Point = tuple[float, float]


def sample_polyline(points: Sequence[Point], max_step: float) -> tuple[Point, ...]:
    if len(points) < 2 or max_step <= 0:
        raise ValueError("curve sampling requires two points and positive step")
    sampled: list[Point] = []
    for first, second in zip(points, points[1:]):
        count = max(1, math.ceil(math.dist(first, second) / max_step))
        for index in range(count):
            fraction = index / count
            sampled.append((
                first[0] + (second[0] - first[0]) * fraction,
                first[1] + (second[1] - first[1]) * fraction,
            ))
    sampled.append(tuple(points[-1]))
    return tuple(sampled)


def transform_polyline(
    points: Sequence[Point], forward: Callable[[float, float], Point], *, max_step: float
) -> tuple[Point, ...]:
    return tuple(forward(*point) for point in sample_polyline(points, max_step))


def _segment_at_x(points: Sequence[Point], x: float) -> tuple[Point, Point]:
    """Find a segment in an already monotone curve in logarithmic time.

    Curve producers validate monotonicity once. The local check also prevents
    division by zero for malformed caller-supplied segments. The epsilon and
    left-segment tie choice preserve the historical interpolation convention.
    """
    if len(points) < 2 or not math.isfinite(x):
        raise ValueError("curve lookup needs two points and a finite coordinate")
    if not points[0][0] - 1e-8 <= x <= points[-1][0] + 1e-8:
        raise ValueError("point outside staff curve horizontal domain")
    index = max(1, min(len(points) - 1, bisect_left(points, x - 1e-8, key=itemgetter(0))))
    first, second = points[index - 1], points[index]
    if second[0] <= first[0]:
        raise ValueError("non-monotonic staff curve")
    return first, second


def y_at_x(points: Sequence[Point], x: float) -> float:
    first, second = _segment_at_x(points, x)
    return first[1] + (second[1] - first[1]) * ((x - first[0]) / (second[0] - first[0]))


def tangent_at_x(points: Sequence[Point], x: float) -> Point:
    first, second = _segment_at_x(points, x)
    dx, dy = second[0] - first[0], second[1] - first[1]
    length = math.hypot(dx, dy)
    if length <= 0:
        raise ValueError("non-monotonic staff curve")
    return dx / length, dy / length


def nearest_curve_frame(
    points: Sequence[Point], point: Point, *, stationary_endpoints_only: bool = False,
) -> dict[str, object]:
    """Nearest polyline frame; reject equally near distinct curve locations.

    Core-v2 excludes a shared endpoint when the next incident segment has a
    strictly descending squared-distance derivative. Such an endpoint is not
    a local minimum, even when its distance rounds almost equal to the true
    perpendicular projection. Distinct local minima still use the unchanged
    conservative ambiguity tolerance. The default preserves historical output.
    """
    candidates = []
    length_so_far = 0.0
    total_length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    if total_length <= 0:
        raise ValueError("zero-length staff curve")
    for ordinal, (first, second) in enumerate(zip(points, points[1:])):
        dx, dy = second[0] - first[0], second[1] - first[1]
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        parameter = max(0.0, min(1.0, ((point[0] - first[0]) * dx + (point[1] - first[1]) * dy) / length**2))
        location = (first[0] + parameter * dx, first[1] + parameter * dy)
        adjacent = None
        if stationary_endpoints_only:
            if parameter == 0 and ordinal > 0:
                adjacent = points[ordinal - 1]
            elif parameter == 1 and ordinal + 2 < len(points):
                adjacent = points[ordinal + 2]
        descends = adjacent is not None and sum(
            (query - vertex) * (neighbor - vertex)
            for query, vertex, neighbor in zip(point, location, adjacent)
        ) > 0
        if not descends:
            candidates.append((math.dist(location, point), location, (dx / length, dy / length), length_so_far + parameter * length))
        length_so_far += length
    candidates.sort(key=lambda row: row[0])
    distance, location, tangent, arc_length = candidates[0]
    ambiguous = any(
        abs(other[0] - distance) <= 1e-7 and math.dist(other[1], location) > 1e-5
        for other in candidates[1:]
    )
    normal = (tangent[1], -tangent[0])
    displacement = (point[0] - location[0]) * normal[0] + (point[1] - location[1]) * normal[1]
    return {
        "status": "AMBIGUOUS" if ambiguous else "VALID",
        "nearest_point": location,
        "tangent": tangent,
        "normal_above": normal,
        "signed_distance_px": displacement,
        "longitudinal_fraction": arc_length / total_length,
    }
