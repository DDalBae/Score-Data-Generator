"""Display-only simplification and exact inline-markup sharing for inspection.

Nothing here is used by generation, accepted truth, or quality validation.
"""
from __future__ import annotations

import math

from score_data_generator.filesystem.safety import require


DISPLAY_ERROR_PX = 0.02
# Reserve the diagonal rounding error of coordinates written to 3 decimals.
_SIMPLIFY_ERROR_PX = DISPLAY_ERROR_PX - math.sqrt(2) * 0.0005


def display_number(value):
    require(type(value) in (int, float) and math.isfinite(value), "inspection geometry must be finite")
    text = format(value, ".3f").rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def display_polyline(points):
    """RDP on display copies; retain endpoints and bound source-to-view error.

    Original segments are straight between stored samples. Distance to the
    displayed segment is convex along each original segment, so testing all
    intervening vertices bounds every point, not only the sample coordinates.
    A closed polygon keeps its explicit closure and non-collinear corners.
    """
    values = tuple(tuple(point) for point in points)
    for point in values:
        require(len(point) == 2 and all(type(x) in (int, float) and math.isfinite(x) for x in point),
                "inspection geometry must be finite two-dimensional points")
    if len(values) <= 2:
        return values
    keep, stack = {0, len(values) - 1}, [(0, len(values) - 1)]
    threshold = _SIMPLIFY_ERROR_PX ** 2
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        x, y = values[first]
        dx, dy = values[last][0] - x, values[last][1] - y
        norm = dx * dx + dy * dy
        farthest, distance = None, threshold
        for ordinal in range(first + 1, last):
            px, py = values[ordinal]
            t = max(0, min(1, ((px - x) * dx + (py - y) * dy) / norm)) if norm else 0
            error = (px - x - t * dx) ** 2 + (py - y - t * dy) ** 2
            if error > distance:
                farthest, distance = ordinal, error
        if farthest is not None:
            keep.add(farthest)
            stack.extend(((first, farthest), (farthest, last)))
    return tuple(values[ordinal] for ordinal in sorted(keep))


def display_points(points):
    return " ".join(f"{display_number(x)},{display_number(y)}" for x, y in display_polyline(points))


class SharedLayers:
    """Intern only byte-identical complete display markup, including titles.

    No scan/clean equivalence is assumed. A child with changed coordinates,
    frame, ownership, or tooltip content gets a different definition.
    """

    def __init__(self):
        self._layers = {}

    def layer(self, name, content):
        key = (name, content)
        if key not in self._layers:
            self._layers[key] = f"inspection-layer-{len(self._layers)}"
        return f'<g class="{name}"><use href="#{self._layers[key]}"/></g>'

    def definitions(self):
        rows = [f'<g id="{identity}" data-layer="{name}">{content}</g>\n'
                for (name, content), identity in self._layers.items()]
        return '<svg width="0" height="0" aria-hidden="true" style="position:absolute"><defs>' + ''.join(rows) + '</defs></svg>'
