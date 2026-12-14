"""Bounded actual filled-path geometry for confirmed readability failures.

This is not an SVG renderer or general collision engine. Native linear and
cubic/quadratic outlines are supported; unsupported commands fail explicitly.
"""
from __future__ import annotations

from functools import lru_cache
from collections import OrderedDict
from threading import RLock
import math
import re

from score_data_generator.geometry.affine import Affine2D, parse_transform
from score_data_generator.geometry.frames import PageFrames

FLATTEN_ERROR_PX = 0.002


def _paint(node, inherited):
    paint = dict(inherited)
    style = dict(item.split(":", 1) for item in node.get("style", "").split(";") if ":" in item)
    style = {key.strip(): value.strip() for key, value in style.items()}
    for key in ("fill", "fill-rule", "fill-opacity", "color"):
        value = style.get(key, node.get(key))
        if value is not None and value != "inherit":
            paint[key] = value
    opacity = style.get("opacity", node.get("opacity", "1"))
    paint["opacity"] *= float(opacity)
    return paint


def _effective_paint(index, node):
    chain = []
    while node is not None:
        chain.append(node); node = index.parents.get(node)
    paint = {"fill": "black", "fill-rule": "nonzero", "fill-opacity": "1", "opacity": 1., "color": "black"}
    for node in reversed(chain):
        paint = _paint(node, paint)
    return paint


def _filled(paint):
    fill = paint["color"] if paint["fill"] == "currentColor" else paint["fill"]
    opacity = paint["opacity"] * float(paint["fill-opacity"])
    if fill in {"none", "transparent"} or opacity == 0:
        return False
    if opacity != 1 or fill not in {"black", "#000", "#000000", "rgb(0,0,0)", "rgb(0, 0, 0)"}:
        raise ValueError("UNSUPPORTED_READABILITY_FILL_PAINT")
    if paint["fill-rule"] != "nonzero":
        raise ValueError("UNSUPPORTED_READABILITY_FILL_RULE")
    return True


def has_filled_ink(index, node):
    return _filled(_effective_paint(index, node))


def point_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = dx * dx + dy * dy
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / norm)) if norm else 0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


@lru_cache(maxsize=1024)
def path_segments(data):
    pattern = r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
    if re.sub(pattern, "", data).strip(" ,\r\n\t"):
        raise ValueError("UNSUPPORTED_READABILITY_PATH_SYNTAX")
    tokens, pos, command = re.findall(pattern, data), 0, None
    current, start, contours, segments = (0., 0.), None, [], []
    last_control, last_kind = None, None
    while pos < len(tokens):
        if tokens[pos].isalpha():
            command, pos = tokens[pos], pos + 1
        if command is None or command.lower() not in "mlhvcsqtz":
            raise ValueError("UNSUPPORTED_READABILITY_PATH_COMMAND")
        kind, relative = command.lower(), command.islower()
        if kind == "z":
            if start is None:
                raise ValueError("INVALID_READABILITY_PATH_CLOSE")
            if current != start:
                segments.append((current, start))
            current, command, last_kind = start, None, kind
            continue
        count = dict(m=2, l=2, h=1, v=1, c=6, s=4, q=4, t=2)[kind]
        raw = tokens[pos:pos + count]
        if len(raw) != count or any(x.isalpha() for x in raw):
            raise ValueError("INVALID_READABILITY_PATH_ARGUMENTS")
        values = tuple(map(float, raw)); pos += count
        if not all(math.isfinite(x) for x in values):
            raise ValueError("NONFINITE_READABILITY_PATH")
        def point(x, y):
            return (current[0] + x, current[1] + y) if relative else (x, y)
        if kind == "m":
            if segments:
                contours.append(tuple(segments)); segments = []
            current = start = point(*values)
            command = "l" if relative else "L"
        elif kind in "lhv":
            target = point(*values) if kind == "l" else (
                (current[0] + values[0] if relative else values[0], current[1]) if kind == "h" else
                (current[0], current[1] + values[0] if relative else values[0]))
            segments.append((current, target)); current = target
        else:
            points = [point(*values[i:i + 2]) for i in range(0, count, 2)]
            if kind in "st":
                reflected = tuple(2 * x - y for x, y in zip(current, last_control)) if (
                    last_control is not None and last_kind in ("cs" if kind == "s" else "qt")) else current
                points.insert(0, reflected)
            segments.append((current, *points))
            last_control, current = points[-2], points[-1]
        last_kind = kind
    if segments:
        contours.append(tuple(segments))
    return tuple(contours)


_CURVE_CACHE = OrderedDict()
_CURVE_CACHE_LOCK = RLock()
_CURVE_CACHE_ENTRIES = 256
_CURVE_CACHE_POINTS = 256


def _flatten(control, output, depth=0):
    # Cache only an exact immutable pixel-space curve and tolerance. Paint,
    # literal bindings and source ownership are still checked by every caller.
    # Large results and failures are never retained; the bound is 65,536 points.
    if depth or len(control) == 2:
        return _flatten_curve(control, output, depth)
    key = (tuple(tuple((type(v), repr(v)) for v in p) for p in control), FLATTEN_ERROR_PX)
    with _CURVE_CACHE_LOCK:
        cached = _CURVE_CACHE.get(key)
        if cached is not None:
            _CURVE_CACHE.move_to_end(key)
    if cached is None:
        points = []
        _flatten_curve(control, points, depth)
        cached = tuple(points)
        if len(cached) <= _CURVE_CACHE_POINTS:
            with _CURVE_CACHE_LOCK:
                _CURVE_CACHE[key] = cached
                _CURVE_CACHE.move_to_end(key)
                while len(_CURVE_CACHE) > _CURVE_CACHE_ENTRIES:
                    _CURVE_CACHE.popitem(last=False)
    output.extend(cached)


def _flatten_curve(control, output, depth=0):
    if len(control) == 2 or max(point_distance(p, control[0], control[-1]) for p in control[1:-1]) <= FLATTEN_ERROR_PX:
        output.append(control[-1]); return
    if depth >= 20:
        raise ValueError("READABILITY_CURVE_SUBDIVISION_LIMIT")
    levels = [control]
    while len(levels[-1]) > 1:
        levels.append(tuple(tuple((a + b) / 2 for a, b in zip(x, y))
                            for x, y in zip(levels[-1], levels[-1][1:])))
    _flatten(tuple(level[0] for level in levels), output, depth + 1)
    _flatten(tuple(level[-1] for level in reversed(levels)), output, depth + 1)


def transformed_contours(data, matrix):
    result = []
    for segments in path_segments(data):
        points = [matrix.apply(*segments[0][0])]
        for segment in segments:
            _flatten(tuple(matrix.apply(*p) for p in segment), points)
        if points[0] == points[-1]:
            points.pop()
        if len(points) >= 3:
            signed_area = sum(a[0] * b[1] - b[0] * a[1]
                              for a, b in zip(points, points[1:] + points[:1])) / 2
            if abs(signed_area) <= 1e-10:
                # A native cubic may retrace a line and end at its start.
                # Distance to that bounded endpoint segment is not a test of
                # collinearity: its endpoints can coincide or lie inside the
                # traced extent. Test the supporting line instead. A genuinely
                # noncollinear zero-area contour still fails closed.
                origin = points[0]
                far = max(points, key=lambda p: math.hypot(p[0]-origin[0], p[1]-origin[1]))
                dx, dy = far[0]-origin[0], far[1]-origin[1]
                length = math.hypot(dx, dy)
                if length and any(abs(dx*(p[1]-origin[1])-dy*(p[0]-origin[0])) / length
                                  > FLATTEN_ERROR_PX for p in points[1:]):
                    raise ValueError("UNSUPPORTED_READABILITY_ZERO_SIGNED_AREA_PATH")
                continue  # Collinear fill has no painted area; stroke is outside this gate.
            result.append(tuple(points))
    return tuple(result)


def actual_contours(index, shape):
    """Expand actual local glyph outlines with the same SVG transform chain."""
    element = shape.element
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[element]
    paint = _effective_paint(index, element)
    if element.tag.rsplit("}", 1)[-1] == "path":
        return transformed_contours(element.get("d", ""), matrix) if _filled(paint) else ()
    href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
    if not href.startswith("#") or href[1:] not in index.by_id:
        raise ValueError("UNRESOLVED_READABILITY_GLYPH")
    matrix = matrix @ Affine2D(e=float(element.get("x", 0)), f=float(element.get("y", 0)))
    result = []
    def walk(node, parent_matrix, inherited_paint):
        actual = parent_matrix @ parse_transform(node.get("transform"))
        node_paint = _paint(node, inherited_paint)
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "path":
            if _filled(node_paint):
                result.extend(transformed_contours(node.get("d", ""), actual))
        elif tag not in {"g", "defs"}:
            raise ValueError("UNSUPPORTED_READABILITY_GLYPH_PRIMITIVE")
        for child in node:
            walk(child, actual, node_paint)
    walk(index.by_id[href[1:]], matrix, paint)
    return tuple(result)


def edges(contours):
    return tuple((a, b) for contour in contours for a, b in zip(contour, contour[1:] + contour[:1]))


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def inside(point, contours):
    return _inside_edges(point, edges(contours))


def _inside_edges(point, contour_edges):
    winding = 0
    for a, b in contour_edges:
        upward = a[1] <= point[1] < b[1]
        downward = b[1] <= point[1] < a[1]
        if not upward and not downward:
            continue
        side = cross((b[0] - a[0], b[1] - a[1]), (point[0] - a[0], point[1] - a[1]))
        if upward and side > 0:
            winding += 1
        elif downward and side < 0:
            winding -= 1
    return winding != 0


def penetration_witness(source, target, margin):
    """Find source-boundary ink strictly inside target fill, not its envelope."""
    target_edges = edges(target)
    if not source or not target_edges:
        return None
    # Closed edge bounds only exclude impossible intersections. The surviving
    # cuts, winding, contour distance and first witness retain their order and
    # arithmetic; envelopes never count as filled ink or reject a page.
    bounded = [(c, d, (d[0] - c[0], d[1] - c[1]), min(c[0], d[0]), min(c[1], d[1]),
        max(c[0], d[0]), max(c[1], d[1])) for c, d in target_edges]
    x1, y1 = min(row[3] for row in bounded), min(row[4] for row in bounded)
    x2, y2 = max(row[5] for row in bounded), max(row[6] for row in bounded)
    for a, b in edges(source):
        low_x, low_y, high_x, high_y = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
        if high_x < x1 or high_y < y1 or low_x > x2 or low_y > y2:
            continue
        direction = (b[0] - a[0], b[1] - a[1])
        cuts = [0., 1.]
        for c, d, edge, left, top, right, bottom in bounded:
            if high_x < left or high_y < top or low_x > right or low_y > bottom:
                continue
            delta = (c[0] - a[0], c[1] - a[1])
            denominator = cross(direction, edge)
            if abs(denominator) <= 1e-12:
                continue
            t, u = cross(delta, edge) / denominator, cross(delta, direction) / denominator
            if 0 < t < 1 and 0 <= u <= 1:
                cuts.append(t)
        cuts.sort()
        for low, high in zip(cuts, cuts[1:]):
            t = (low + high) / 2
            point = (a[0] + t * direction[0], a[1] + t * direction[1])
            if _inside_edges(point, target_edges):
                distance = min(point_distance(point, c, d) for c, d in target_edges)
                if distance >= margin + 2 * FLATTEN_ERROR_PX:
                    return {"point_px": list(point), "interior_depth_px": distance - 2 * FLATTEN_ERROR_PX}
    return None


def convex_overlap_area(subject, clipper):
    """Exact straight native convex polygon clipping; contact has zero area."""
    area = lambda p: sum(cross(a, b) for a, b in zip(p, p[1:] + p[:1])) / 2 if p else 0.
    orientation = 1 if area(clipper) > 0 else -1
    output = list(subject)
    for a, b in zip(clipper, clipper[1:] + clipper[:1]):
        if not output:
            break
        prior, result = output[-1], []
        for point in output:
            edge = (b[0] - a[0], b[1] - a[1])
            d0 = orientation * cross(edge, (prior[0] - a[0], prior[1] - a[1]))
            d1 = orientation * cross(edge, (point[0] - a[0], point[1] - a[1]))
            if (d0 >= 0) != (d1 >= 0):
                t = d0 / (d0 - d1)
                result.append(tuple(x + t * (y - x) for x, y in zip(prior, point)))
            if d1 >= 0:
                result.append(point)
            prior = point
        output = result
    return abs(area(output))
