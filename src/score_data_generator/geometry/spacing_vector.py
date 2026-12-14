"""Bounded, conservative x-local envelopes for source-owned spacing geometry.

This is portable literal-vector replay, not an SVG renderer or exact-ink claim.
Filled contours are clipped to vertical slabs at their vertices, subdivided to
``strip_width_px``. Separate contours remain separate; holes are conservatively
filled. Curves flatten after the complete affine transform at the existing
0.002 px tolerance. Stroke pieces enclose the actual transformed stroke; dash
gaps are deliberately filled, with conservative cap and join envelopes.

Source/primitive membership, evidence hashes and final-frame joins belong to
the caller. No persisted assertion of previous validation is consumed here.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from hashlib import sha256
import math
from xml.etree import ElementTree as ET

from .affine import Affine2D, numbers
from .piano_vector import _BLACK, _CHAIN_ATTRIBUTES, _terminal, contours_from_evidence, evidence_matrix
from .readability_paths import FLATTEN_ERROR_PX, _filled, _flatten, _paint, path_segments

CHAIN_ATTRIBUTES = _CHAIN_ATTRIBUTES | {'stroke-miterlimit', 'stroke-dashoffset'}
STROKE_METHOD = 'CONSERVATIVE_SOLID_STROKE_ENVELOPE'
FILL_METHOD = 'CONSERVATIVE_FILLED_X_SLAB'
MAX_COMPONENTS = 64
MAX_CHAIN = 64
MAX_PATH_CHARS = 262144
MAX_SEGMENTS = 8192
MAX_POINTS = 262144
MAX_PIECES = 32768
MAX_CLIP_WORK = 4194304


def _require(value, code):
    if not value:
        raise ValueError('SPACING_VECTOR_' + code)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= 1e7


def _scalar(value):
    parsed = numbers(value)
    _require(len(parsed) == 1 and _number(parsed[0]), 'LITERAL_SCALAR')
    return parsed[0]


def _inherited(chain, name, default):
    for row in reversed(chain):
        attributes = row['attributes']
        style = dict(item.split(':', 1) for item in attributes.get('style', '').split(';') if ':' in item)
        style = {key.strip(): value.strip() for key, value in style.items()}
        value = style.get(name, attributes.get(name))
        if value is not None and value != 'inherit':
            return value
    return default


def _compat(record):
    """Keep the existing piano matrix owner unchanged while binding two extras."""
    chain = record.get('ancestor_chain')
    _require(type(chain) is list and 1 <= len(chain) <= MAX_CHAIN, 'ANCESTOR_BOUND')
    for row in chain:
        attrs = row['attributes']
        _require(type(attrs) is dict and all(type(k) is str and type(v) is str for k, v in attrs.items()),
            'LITERAL_ATTRIBUTES')
        style_keys = {item.split(':', 1)[0].strip() for item in attrs.get('style', '').split(';') if ':' in item}
        _require(not style_keys.intersection({'d', 'points', 'x1', 'y1', 'x2', 'y2',
            'transform', 'transform-origin', 'transform-box'}), 'UNSUPPORTED_CSS_GEOMETRY')
    terminal = record['element']
    _require(chain[-1]['attributes'] == {key: value for key, value in terminal['attributes'].items()
        if key in CHAIN_ATTRIBUTES}, 'LITERAL_TERMINAL_ATTRIBUTES')
    return {**record, 'ancestor_chain': [{**row, 'attributes': {
        key: value for key, value in row['attributes'].items() if key not in
        {'stroke-miterlimit', 'stroke-dashoffset'}}} for row in chain]}


def _paint_chain(chain):
    paint = {'fill': 'black', 'fill-rule': 'nonzero', 'fill-opacity': '1', 'opacity': 1., 'color': 'black'}
    for row in chain:
        paint = _paint(ET.Element(row['tag'], row['attributes']), paint)
    return paint


def _stroke_style(chain, paint):
    stroke = _inherited(chain, 'stroke', 'none')
    color = paint['color'] if stroke == 'currentColor' else stroke
    width = _scalar(_inherited(chain, 'stroke-width', '1'))
    opacity = _scalar(_inherited(chain, 'stroke-opacity', '1'))
    cap = _inherited(chain, 'stroke-linecap', 'butt')
    join = _inherited(chain, 'stroke-linejoin', 'miter')
    miter = _scalar(_inherited(chain, 'stroke-miterlimit', '4'))
    raw_dash = _inherited(chain, 'stroke-dasharray', 'none')
    dash = 'none' if raw_dash == 'none' else list(numbers(raw_dash))
    offset = _scalar(_inherited(chain, 'stroke-dashoffset', '0'))
    _require(width >= 0 and 0 <= opacity <= 1 and miter >= 1, 'STROKE_SCALARS')
    _require(cap in {'butt', 'round', 'square'} and join in {'miter', 'round', 'bevel'}, 'STROKE_CAP_JOIN')
    _require(dash == 'none' or 1 <= len(dash) <= 256 and all(_number(v) and v >= 0 for v in dash),
        'STROKE_DASHARRAY')
    visible = color not in {'none', 'transparent'} and width > 0 and opacity * paint['opacity'] != 0
    _require(not visible or color in _BLACK and opacity * paint['opacity'] == 1, 'STROKE_PAINT')
    return {'stroke': color, 'stroke_width': width, 'stroke_opacity': opacity,
        'stroke_linecap': cap, 'stroke_linejoin': join, 'stroke_miterlimit': miter,
        'stroke_dasharray': dash, 'stroke_dashoffset': offset}, visible


def _geometry(element):
    tag = element['tag'].rsplit('}', 1)[-1]
    attrs = element['attributes']
    if tag == 'path':
        data = attrs.get('d', '')
        _require(type(data) is str and 0 < len(data) <= MAX_PATH_CHARS, 'PATH_BOUND')
        return {'tag': tag, 'd': data}
    if tag == 'line':
        points = [[_scalar(attrs.get(x, '0')), _scalar(attrs.get(y, '0'))]
            for x, y in (('x1', 'y1'), ('x2', 'y2'))]
    else:
        _require(tag == 'polyline', 'STROKE_ELEMENT')
        values = numbers(attrs.get('points', ''))
        _require(4 <= len(values) <= 2 * (MAX_SEGMENTS + 1) and len(values) % 2 == 0,
            'POLYLINE_BOUND')
        points = [list(point) for point in zip(values[::2], values[1::2])]
    _require(all(_number(v) for point in points for v in point), 'POINT_BOUND')
    return {'tag': tag, 'points': points}


def _segments(geometry):
    if geometry['tag'] == 'path':
        result = path_segments(geometry['d'])
    else:
        points = geometry['points']
        result = (tuple((tuple(a), tuple(b)) for a, b in zip(points, points[1:])),)
    _require(result and sum(len(path) for path in result) <= MAX_SEGMENTS
        and all(_number(v) for path in result for segment in path for point in segment for v in point),
        'SEGMENT_BOUND')
    _require(any(any(point != segment[0] for point in segment[1:])
        for path in result for segment in path), 'EMPTY_STROKE_PATH')
    return result


def bounded_stroke_component(record):
    """Construct the exact conservative stroke component from literal evidence.

    The extractor must retain ``CHAIN_ATTRIBUTES`` in every ancestor row. The
    returned component replaces ``vector_components`` for a direct path, line
    or polyline; visible path/polyline fill is included by the piece reader too.
    Existing glyph/use evidence continues through the piano vector owner.
    """
    matrix = evidence_matrix(_compat(record))
    _require(abs(matrix.a * matrix.d - matrix.b * matrix.c) >= 1e-15, 'SINGULAR_MATRIX')
    paint = _paint_chain(record['ancestor_chain'])
    style, visible = _stroke_style(record['ancestor_chain'], paint)
    _require(visible, 'REQUIRED_STROKE_PAINT')
    geometry = _geometry(record['element'])
    _segments(geometry)
    return {'kind': 'bounded_path_stroke', 'geometry': geometry,
        'matrix': list(matrix.as_tuple()), 'paint': paint, **style, 'envelope_policy': STROKE_METHOD}


class _Points(list):
    def __init__(self, budget, initial=()):
        super().__init__()
        self.budget = budget
        for point in initial:
            self.append(point)

    def append(self, point):
        self.budget[0] += 1
        _require(self.budget[0] <= MAX_POINTS and all(_number(v) for v in point), 'FLATTEN_POINT_BOUND')
        super().append(point)


def _flatten_segment(segment, matrix, budget):
    control = tuple(matrix.apply(*point) for point in segment)
    _require(all(_number(v) for point in control for v in point), 'TRANSFORMED_POINT_BOUND')
    points = _Points(budget, [control[0]])
    _flatten(control, points)
    return points


def _append(result, box, method):
    _require(len(result) < MAX_PIECES and all(_number(v) for v in box), 'PIECE_BOUND')
    result.append({'bbox_xyxy': list(box), 'method': method, 'max_error_px': FLATTEN_ERROR_PX})


def _count(width, strip):
    ratio = width / strip
    _require(math.isfinite(ratio) and ratio <= MAX_PIECES, 'STRIP_BOUND')
    return max(1, math.ceil(ratio))


def _fill_pieces(contours, strip, result, work, pad=(FLATTEN_ERROR_PX, FLATTEN_ERROR_PX)):
    for contour in contours:
        _require(3 <= len(contour) <= MAX_POINTS
            and all(_number(v) for point in contour for v in point), 'FILLED_CONTOUR_BOUND')
        vertices = sorted({point[0] for point in contour})
        _require(len(vertices) >= 2, 'DEGENERATE_FILL')
        cuts = [vertices[0]]
        for left, right in zip(vertices, vertices[1:]):
            count = _count(right - left, strip)
            _require(len(cuts) + count <= MAX_PIECES + 1, 'STRIP_BOUND')
            cuts.extend(left + (right - left) * n / count for n in range(1, count + 1))
        cuts = sorted(set(cuts))
        bounds = [[math.inf, -math.inf] for _ in cuts[1:]]
        # A clipped polygon's y extrema occur on an edge: clip each edge only
        # against the slabs it intersects, rather than rescan the whole polygon.
        for a, b in zip(contour, (*contour[1:], contour[0])):
            lo, hi = sorted((a[0], b[0]))
            first = max(0, bisect_left(cuts, lo) - 1)
            last = min(len(bounds) - 1, bisect_right(cuts, hi) - 1)
            for i in range(first, last + 1):
                work[0] += 1
                _require(work[0] <= MAX_CLIP_WORK, 'CLIP_WORK_BOUND')
                left, right = max(lo, cuts[i]), min(hi, cuts[i + 1])
                if left > right:
                    continue
                ys = (a[1], b[1]) if a[0] == b[0] else tuple(
                    a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]) for x in (left, right))
                bounds[i][0] = min(bounds[i][0], *ys)
                bounds[i][1] = max(bounds[i][1], *ys)
        for left, right, (low, high) in zip(cuts, cuts[1:], bounds):
            _require(math.isfinite(low) and math.isfinite(high), 'FILLED_SLAB_WITHOUT_BOUNDARY')
            _append(result, (left - pad[0], low - pad[1], right + pad[0], high + pad[1]), FILL_METHOD)


def _stroke_pieces(component, strip, result, budget):
    matrix = Affine2D(*component['matrix'])
    radius = component['stroke_width'] / 2
    # A transformed radius-r disk has these exact axis extents. Square caps
    # need sqrt(2)*r; filling dash gaps also includes their possible cap sites.
    factor = math.sqrt(2) if component['stroke_linecap'] == 'square' else 1.
    rx, ry = radius * math.hypot(matrix.a, matrix.c), radius * math.hypot(matrix.b, matrix.d)
    px, py = rx * factor + FLATTEN_ERROR_PX, ry * factor + FLATTEN_ERROR_PX
    for path in _segments(component['geometry']):
        for segment in path:
            points = _flatten_segment(segment, matrix, budget)
            for a, b in zip(points, points[1:]):
                count = _count(abs(b[0] - a[0]), strip)
                for i in range(count):
                    ends = [tuple(x + (y - x) * n / count for x, y in zip(a, b)) for n in (i, i + 1)]
                    _append(result, (min(p[0] for p in ends) - px, min(p[1] for p in ends) - py,
                        max(p[0] for p in ends) + px, max(p[1] for p in ends) + py), STROKE_METHOD)
        if component['stroke_linejoin'] == 'miter':
            joins = [segment[-1] for segment in path[:-1]]
            if path[0][0] == path[-1][-1]:
                joins.append(path[0][0])
            mx = rx * component['stroke_miterlimit'] + FLATTEN_ERROR_PX
            my = ry * component['stroke_miterlimit'] + FLATTEN_ERROR_PX
            for point in joins:
                x, y = matrix.apply(*point)
                _append(result, (x - mx, y - my, x + mx, y + my), STROKE_METHOD)


def _preflight(component, budget):
    """Bound existing fill replay before its established flattening allocates."""
    matrix = Affine2D(*component['matrix'])
    _require(abs(matrix.a * matrix.d - matrix.b * matrix.c) >= 1e-15, 'SINGULAR_MATRIX')
    if component['kind'] == 'path':
        data = component['d']
        _require(type(data) is str and 0 < len(data) <= MAX_PATH_CHARS, 'PATH_BOUND')
        for path in _segments({'tag': 'path', 'd': data}):
            for segment in path:
                _flatten_segment(segment, matrix, budget)
    elif component['kind'] in {'polygon', 'stroke', 'rectangle'}:
        points = component['points']
        _require(len(points) <= MAX_POINTS and all(_number(v) for point in points for v in point), 'POINT_BOUND')
        budget[0] += len(points)
    elif component['kind'] == 'circle':
        budget[0] += component['approximation']['segments']
    _require(budget[0] <= MAX_POINTS, 'FLATTEN_POINT_BOUND')


def pieces_from_evidence(record, strip_width_px):
    """Return bounded ``bbox_xyxy/method/max_error_px`` rows in the final frame.

    ``max_error_px`` is the curve-flattening allowance, not a claim that these
    conservative boxes differ from ink by at most that amount. Inputs are not
    modified. An unsupported or empty required primitive fails closed.
    """
    _require(_number(strip_width_px) and strip_width_px > 0, 'STRIP_WIDTH')
    compatible = _compat(record)
    components = record.get('vector_components')
    _require(type(components) is list and 1 <= len(components) <= MAX_COMPONENTS
        and all(type(c) is dict and 'native_stylesheet' not in c for c in components), 'COMPONENT_BOUND')
    result, budget, work = [], [0], [0]
    if any(c.get('kind') == 'bounded_path_stroke' for c in components):
        _require(len(components) == 1, 'STROKE_COMPONENT_CARDINALITY')
        expected = bounded_stroke_component(record)
        _require(components[0] == expected, 'STROKE_LITERAL_BINDING')
        _stroke_pieces(expected, strip_width_px, result, budget)
        if _filled(expected['paint']):
            geometry = expected['geometry']
            if geometry['tag'] == 'path':
                data = geometry['d']
                fill = {'kind': 'path', 'd': data, 'matrix': expected['matrix'], 'paint': expected['paint'],
                    'definition_id': None, 'definition_chain': [],
                    'definition_path_sha256': sha256(data.encode('utf-8')).hexdigest()}
                _preflight(fill, budget)
                contours = contours_from_evidence({**compatible, 'vector_components': [fill]})
            elif geometry['tag'] == 'polyline' and len(geometry['points']) >= 3:
                matrix = Affine2D(*expected['matrix'])
                contours = [tuple(matrix.apply(*p) for p in geometry['points'])]
            else:
                contours = ()
            _fill_pieces(contours, strip_width_px, result, work)
    else:
        _require(record['element']['tag'].rsplit('}', 1)[-1] == 'use' or len(components) == 1,
            'COMPONENT_CARDINALITY')
        for component in components:
            _require(len(component.get('definition_chain', ())) <= MAX_CHAIN, 'DEFINITION_BOUND')
            _preflight(component, budget)
        # Existing replay owns literal paths, glyph references, matrix/paint
        # joins, circles and straight butt strokes. No replacement parser.
        for component in components:
            contours = contours_from_evidence({**compatible, 'vector_components': [component]})
            px = py = FLATTEN_ERROR_PX
            if component['kind'] in {'path', 'polygon'}:
                _, definition = _terminal(record, component)
                style, visible = _stroke_style([*record['ancestor_chain'], *definition], component['paint'])
                if visible:
                    matrix = Affine2D(*component['matrix'])
                    factor = max(math.sqrt(2) if style['stroke_linecap'] == 'square' else 1.,
                        style['stroke_miterlimit'] if style['stroke_linejoin'] == 'miter' else 1.)
                    radius = style['stroke_width'] / 2 * factor
                    px += radius * math.hypot(matrix.a, matrix.c)
                    py += radius * math.hypot(matrix.b, matrix.d)
            _fill_pieces(contours, strip_width_px, result, work, (px, py))
    _require(result, 'REQUIRED_GEOMETRY_MISSING')
    return result
