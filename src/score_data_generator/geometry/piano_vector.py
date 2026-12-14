"""Portable replay of literal piano-clearance SVG vector evidence.

No rendering, visual, core, font or native provider imports belong here. The
reader joins evidence to the actual primitive inventory; this owner verifies
the literal geometry, paint and transform chain before reconstructing ink.
"""
from __future__ import annotations

from hashlib import sha256
import math
from xml.etree import ElementTree as ET

from .affine import Affine2D, nested_svg_matrix, numbers, parse_transform
from .frames import PageFrames
from .readability_paths import FLATTEN_ERROR_PX, _filled, _paint, path_segments, transformed_contours

_BLACK = {'black', '#000', '#000000', 'rgb(0,0,0)', 'rgb(0, 0, 0)'}
_CHAIN_ATTRIBUTES = frozenset({
    'id', 'data-id', 'class', 'data-class', 'transform', 'viewBox', 'x', 'y',
    'width', 'height', 'preserveAspectRatio', 'fill', 'fill-rule', 'fill-opacity',
    'opacity', 'color', 'style', 'stroke', 'stroke-width', 'stroke-opacity',
    'stroke-linecap', 'stroke-linejoin', 'stroke-dasharray', 'vector-effect',
    'clip-path', 'mask', 'filter', 'display', 'visibility',
})


def _require(condition, code):
    if not condition:
        raise ValueError('PIANO_CLEARANCE_' + code)


def _tag(node):
    return node.tag.rsplit('}', 1)[-1]


def _local_segment(element):
    if _tag(element) == 'line':
        points = ((float(element.get('x1', 0)), float(element.get('y1', 0))),
            (float(element.get('x2', 0)), float(element.get('y2', 0))))
    elif _tag(element) == 'polyline':
        values = numbers(element.get('points', ''))
        _require(len(values) == 4, 'STRAIGHT_SEGMENT_REQUIRED')
        points = tuple(zip(values[::2], values[1::2]))
    elif _tag(element) == 'path':
        contours = path_segments(element.get('d', ''))
        _require(len(contours) == 1 and len(contours[0]) == 1 and len(contours[0][0]) == 2,
            'STRAIGHT_SEGMENT_REQUIRED')
        points = contours[0][0]
    else:
        raise ValueError('PIANO_CLEARANCE_STRAIGHT_SEGMENT_REQUIRED')
    _require(all(math.isfinite(v) for point in points for v in point) and math.dist(*points) > 1e-9,
        'INVALID_STRAIGHT_SEGMENT')
    return points


def _inherited(chain, name, default):
    for row in reversed(chain):
        attributes = row['attributes']
        style = dict(item.split(':', 1) for item in attributes.get('style', '').split(';') if ':' in item)
        style = {key.strip(): value.strip() for key, value in style.items()}
        if name in style:
            return style[name]
        if name in attributes:
            return attributes[name]
    return default


def _stroke_value(chain, native_stylesheet=None):
    """Replay only the exact pinned native paint rule for raw diagnostics.

    The producer also verifies this sheet with the existing materializer. The
    portable replay does not trust that claim or interpret arbitrary CSS.
    """
    if native_stylesheet is None:
        return _inherited(chain, 'stroke', 'none')
    root_id = chain[0]['attributes'].get('id', '')
    rules = ((['g.ending', 'g.fing', 'g.reh', 'g.tempo'], 'font-weight', 'bold'),
        (['g.dir', 'g.dynam', 'g.mNum'], 'font-style', 'italic'),
        (['g.label'], 'font-weight', 'normal'),
        (['ellipse', 'path', 'polygon', 'polyline', 'rect'], 'stroke', 'currentColor'))
    expected = ''.join(', '.join(f'#{root_id} {selector}' for selector in selectors)
        + ' {' + key + ':' + value + ('}' if key == 'stroke' else ';}')
        for selectors, key, value in rules)
    _require(bool(root_id) and native_stylesheet.get('root_id') == root_id
        and type(native_stylesheet.get('source_style_node_number')) is int
        and native_stylesheet['source_style_node_number'] > 0
        and type(native_stylesheet.get('text')) is str
        and native_stylesheet['text'].strip() == expected
        and sha256(native_stylesheet['text'].encode('utf-8')).hexdigest() == native_stylesheet.get('sha256'),
        'EVIDENCE_NATIVE_STYLESHEET')
    terminal = chain[-1]
    inline = {entry.split(':', 1)[0].strip() for entry in terminal['attributes'].get('style', '').split(';') if ':' in entry}
    if terminal['tag'].rsplit('}', 1)[-1] in rules[-1][0] and 'stroke' not in inline:
        # The root-scoped CSS selector wins over a presentation attribute.
        return 'currentColor'
    return _inherited(chain, 'stroke', 'none')


def _supported_context(chain):
    for row in chain:
        _require(_inherited([row], 'display', 'inline') in {'inline', 'block', 'inherit'}
            and _inherited([row], 'visibility', 'visible') in {'visible', 'inherit'},
            'EVIDENCE_HIDDEN_PRIMITIVE')
        for key in ('clip-path', 'mask', 'filter', 'vector-effect'):
            _require(_inherited([row], key, 'none') in {'none', 'inherit'},
                'EVIDENCE_UNSUPPORTED_' + key.upper())


def _node(row):
    return ET.Element(row['tag'], row['attributes'])


def evidence_matrix(record):
    """Recompose and verify every literal ancestor and nested SVG viewport."""
    chain, element = record['ancestor_chain'], record['element']
    _require(bool(chain), 'EVIDENCE_ANCESTOR_CHAIN')
    _require(chain[-1]['tag'] == element['tag']
        and chain[-1]['source_node_number'] == element['source_node_number'] == record['source_node_number']
        and chain[-1]['attributes'] == {key: value for key, value in element['attributes'].items()
            if key in _CHAIN_ATTRIBUTES}, 'EVIDENCE_TERMINAL_ELEMENT')
    _require(_tag(_node(chain[0])) == 'svg'
        and list(numbers(chain[0]['attributes'].get('viewBox', ''))) == record['svg_viewbox'],
        'EVIDENCE_ROOT_FRAME')
    _supported_context(chain)
    viewport = tuple(record['svg_viewbox'][2:])
    matrix = Affine2D()
    for ordinal, row in enumerate(chain):
        node = _node(row)
        local = parse_transform(node.get('transform'))
        if _tag(node) == 'svg' and ordinal:
            local = local @ nested_svg_matrix(node, viewport)
            if node.get('viewBox'):
                viewport = numbers(node.get('viewBox'))[2:]
        matrix = matrix @ local
    matrix = PageFrames(tuple(record['svg_viewbox']), tuple(record['raster_size'])).svg_to_raster @ matrix
    _require(list(matrix.as_tuple()) == record['raster_matrix'], 'EVIDENCE_ANCESTOR_MATRIX')
    return matrix


def _terminal(record, component):
    element = record['element']
    definition = component.get('definition_chain', [])
    if _tag(_node(element)) == 'use':
        attributes = element['attributes']
        href = attributes.get('href') or attributes.get('{http://www.w3.org/1999/xlink}href', '')
        _require(href.startswith('#') and len(href) > 1 and bool(definition)
            and component.get('definition_id') == href[1:]
            and definition[0]['attributes'].get('id', definition[0]['attributes'].get('data-id')) == href[1:],
            'EVIDENCE_GLYPH_REFERENCE')
        _require(all(_tag(_node(row)) in {'g', 'defs'} for row in definition[:-1])
            and _tag(_node(definition[-1])) == 'path', 'EVIDENCE_GLYPH_DEFINITION')
        _supported_context(definition)
        return definition[-1], definition
    _require(not definition and component.get('definition_id') is None, 'EVIDENCE_UNEXPECTED_DEFINITION')
    return element, []


def _literal_stroke(component, terminal, chain, paint):
    points = _local_segment(_node(terminal))
    width = float(_inherited(chain, 'stroke-width', '1'))
    opacity = float(_inherited(chain, 'stroke-opacity', '1'))
    stroke = _stroke_value(chain, component.get('native_stylesheet'))
    color = paint['color'] if stroke == 'currentColor' else stroke
    _require(component['points'] == [list(point) for point in points]
        and component['stroke_width'] == width and component['stroke_opacity'] == opacity
        and component['stroke'] == color, 'EVIDENCE_STROKE_LITERAL')
    _require(component['stroke_linecap'] == _inherited(chain, 'stroke-linecap', 'butt') == 'butt'
        and _inherited(chain, 'stroke-dasharray', 'none') == 'none'
        and color in _BLACK and opacity * paint['opacity'] == 1, 'EVIDENCE_STROKE_PAINT')
    _require(math.isfinite(width) and width > 0, 'EVIDENCE_STROKE_GEOMETRY')
    return points, width


def _circle_component(element, chain, matrix, paint, native_stylesheet=None):
    """Bind an opaque circular dot and its solid stroke to literal SVG data.

    A local circle, including an ellipse with equal radii, stays supported
    through a full affine transform. Unequal local ellipse radii are rejected:
    their stroked outline is not an ellipse with both radii simply enlarged.
    """
    _require(_tag(element) in {'circle', 'ellipse'}, 'EVIDENCE_CIRCLE_LITERAL')
    _supported_context(chain)
    for row in chain:
        style_keys = {entry.split(':', 1)[0].strip()
            for entry in row['attributes'].get('style', '').split(';') if ':' in entry}
        _require(not style_keys.intersection({'cx', 'cy', 'r', 'rx', 'ry',
            'transform', 'transform-origin', 'transform-box'}), 'UNSUPPORTED_CIRCLE_CSS_GEOMETRY')

    def scalar(value):
        parsed = numbers(value)
        _require(len(parsed) == 1, 'EVIDENCE_CIRCLE_SCALAR')
        return parsed[0]

    center = [scalar(element.get('cx', '0')), scalar(element.get('cy', '0'))]
    if _tag(element) == 'circle':
        radius = scalar(element.get('r', ''))
    else:
        radius = scalar(element.get('rx', ''))
        _require(radius == scalar(element.get('ry', '')), 'CIRCULAR_ELLIPSE_REQUIRED')
    _require(radius > 0 and abs(matrix.a * matrix.d - matrix.b * matrix.c) >= 1e-15,
        'EVIDENCE_CIRCLE_GEOMETRY')
    _require(_filled(paint), 'REQUIRED_CIRCLE_FILL')
    stroke = _stroke_value(chain, native_stylesheet)
    color = paint['color'] if stroke == 'currentColor' else stroke
    width = scalar(_inherited(chain, 'stroke-width', '1'))
    opacity = scalar(_inherited(chain, 'stroke-opacity', '1'))
    _require(width >= 0 and 0 <= opacity <= 1, 'EVIDENCE_CIRCLE_STROKE_GEOMETRY')
    _require(_inherited(chain, 'stroke-dasharray', 'none') == 'none'
        and (color == 'none' or (color in _BLACK and opacity * paint['opacity'] == 1)),
        'EVIDENCE_CIRCLE_STROKE_PAINT')
    outer_radius = radius + (width / 2 if color != 'none' else 0)
    # A circumscribed regular polygon encloses the filled disk plus its whole
    # stroke. The affine Frobenius norm bounds its final-frame outward error.
    scale_bound = math.hypot(matrix.a, matrix.b, matrix.c, matrix.d)
    _require(math.isfinite(outer_radius * scale_bound), 'EVIDENCE_CIRCLE_GEOMETRY')
    segments = 16
    while True:
        error = outer_radius * scale_bound * (1 / math.cos(math.pi / segments) - 1)
        if error <= FLATTEN_ERROR_PX:
            break
        _require(segments < 8192, 'CIRCLE_CONTOUR_POINT_BOUND')
        segments *= 2
    return {'kind': 'circle', 'center': center, 'radius': radius,
        'stroke': color, 'stroke_width': width, 'stroke_opacity': opacity,
        'outer_radius': outer_radius, 'matrix': list(matrix.as_tuple()), 'paint': paint,
        'approximation': {'method': 'circumscribed_circle', 'segments': segments,
            'max_error_px': error},
        **({'native_stylesheet': native_stylesheet} if native_stylesheet is not None else {})}


def _rectangle_component(element, chain, matrix, paint, native_stylesheet=None):
    """Literal filled rectangle with a conservative solid outline envelope.

    Native pedal feet are rectangles. Rounded/CSS geometry and transparent
    paint remain unsupported; this does not turn an envelope into exact ink.
    """
    _require(_tag(element) == 'rect', 'EVIDENCE_RECTANGLE_LITERAL')
    _supported_context(chain)
    for row in chain:
        keys = {item.split(':', 1)[0].strip()
            for item in row['attributes'].get('style', '').split(';') if ':' in item}
        _require(not keys.intersection({'x', 'y', 'width', 'height', 'rx', 'ry',
            'transform', 'transform-origin', 'transform-box'}), 'UNSUPPORTED_RECTANGLE_CSS_GEOMETRY')
    def scalar(name, default='0'):
        values = numbers(element.get(name, default))
        _require(len(values) == 1 and math.isfinite(values[0]) and abs(values[0]) <= 1e7,
            'EVIDENCE_RECTANGLE_SCALAR')
        return values[0]
    x, y, width, height = (scalar(key) for key in ('x', 'y', 'width', 'height'))
    _require(width > 0 and height > 0 and scalar('rx') == scalar('ry') == 0
        and abs(matrix.a * matrix.d - matrix.b * matrix.c) >= 1e-15,
        'EVIDENCE_RECTANGLE_GEOMETRY')
    _require(_filled(paint), 'REQUIRED_RECTANGLE_FILL')
    stroke = _stroke_value(chain, native_stylesheet)
    color = paint['color'] if stroke == 'currentColor' else stroke
    sw = float(_inherited(chain, 'stroke-width', '1'))
    opacity = float(_inherited(chain, 'stroke-opacity', '1'))
    _require(math.isfinite(sw) and 0 <= sw <= 1e7 and 0 <= opacity <= 1,
        'EVIDENCE_RECTANGLE_STROKE_GEOMETRY')
    _require(_inherited(chain, 'stroke-dasharray', 'none') == 'none'
        and _inherited(chain, 'stroke-linejoin', 'miter') in {'miter', 'round', 'bevel'}
        and (color == 'none' or color in _BLACK and opacity * paint['opacity'] == 1),
        'EVIDENCE_RECTANGLE_STROKE_PAINT')
    half = sw / 2 if color != 'none' else 0
    points = [[x-half, y-half], [x+width+half, y-half],
        [x+width+half, y+height+half], [x-half, y+height+half]]
    return {'kind': 'rectangle', 'points': points, 'matrix': list(matrix.as_tuple()),
        'paint': paint, 'stroke': color, 'stroke_width': sw, 'stroke_opacity': opacity,
        'envelope_policy': 'CONSERVATIVE_FILLED_RECTANGLE_AND_OUTLINE',
        **({'native_stylesheet': native_stylesheet} if native_stylesheet is not None else {})}


def contours_from_evidence(record):
    """Replay literal paths, circular dots or straight butt strokes."""
    base = evidence_matrix(record)
    paint = {'fill': 'black', 'fill-rule': 'nonzero', 'fill-opacity': '1', 'opacity': 1., 'color': 'black'}
    for row in record['ancestor_chain']:
        paint = _paint(_node(row), paint)
    element = record['element']
    is_use = _tag(_node(element)) == 'use'
    components = record['vector_components']
    _require(bool(components) and (is_use or len(components) == 1), 'EVIDENCE_COMPONENT_CARDINALITY')
    if is_use:
        base = base @ Affine2D(e=float(element['attributes'].get('x', 0)),
            f=float(element['attributes'].get('y', 0)))
    result = []
    for component in components:
        terminal, definition = _terminal(record, component)
        matrix, component_paint = base, paint
        for row in definition:
            node = _node(row)
            matrix = matrix @ parse_transform(node.get('transform'))
            component_paint = _paint(node, component_paint)
        _require(list(matrix.as_tuple()) == component['matrix'] and component_paint == component['paint'],
            'EVIDENCE_COMPONENT_MATRIX_OR_PAINT')
        kind, tag = component['kind'], _tag(_node(terminal))
        if kind == 'stroke':
            _require(not is_use, 'EVIDENCE_GLYPH_STROKE_UNSUPPORTED')
            (a, b), width = _literal_stroke(component, terminal, record['ancestor_chain'], component_paint)
            length, half = math.dist(a, b), width / 2
            nx, ny = -(b[1] - a[1]) / length * half, (b[0] - a[0]) / length * half
            result.append(tuple(matrix.apply(x, y) for x, y in ((a[0] + nx, a[1] + ny),
                (a[0] - nx, a[1] - ny), (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny))))
        elif kind == 'path':
            _require(tag == 'path' and component['d'] == terminal['attributes'].get('d', ''),
                'EVIDENCE_PATH_LITERAL')
            _require(sha256(component['d'].encode('utf-8')).hexdigest() == component['definition_path_sha256'],
                'EVIDENCE_PATH_DIGEST')
            if _filled(component_paint):
                result.extend(transformed_contours(component['d'], matrix))
        elif kind == 'polygon':
            values = numbers(terminal['attributes'].get('points', ''))
            _require(not is_use and tag == 'polygon' and len(values) >= 6 and len(values) % 2 == 0
                and component['points'] == [list(point) for point in zip(values[::2], values[1::2])],
                'EVIDENCE_POLYGON_LITERAL')
            if _filled(component_paint):
                result.append(tuple(matrix.apply(*point) for point in component['points']))
        elif kind == 'rectangle':
            _require(not is_use, 'EVIDENCE_GLYPH_RECTANGLE_UNSUPPORTED')
            expected = _rectangle_component(_node(terminal), record['ancestor_chain'],
                matrix, component_paint, component.get('native_stylesheet'))
            _require(component == expected, 'EVIDENCE_RECTANGLE_LITERAL')
            result.append(tuple(matrix.apply(*point) for point in expected['points']))
        elif kind == 'circle':
            _require(not is_use, 'EVIDENCE_GLYPH_CIRCLE_UNSUPPORTED')
            expected = _circle_component(_node(terminal), record['ancestor_chain'],
                matrix, component_paint, component.get('native_stylesheet'))
            _require(component == expected, 'EVIDENCE_CIRCLE_LITERAL')
            segments = expected['approximation']['segments']
            radius = expected['outer_radius'] / math.cos(math.pi / segments)
            cx, cy = expected['center']
            result.append(tuple(matrix.apply(cx + radius * math.cos((2 * k + 1) * math.pi / segments),
                cy + radius * math.sin((2 * k + 1) * math.pi / segments)) for k in range(segments)))
        else:
            raise ValueError('PIANO_CLEARANCE_EVIDENCE_PRIMITIVE_KIND')
    return tuple(result)
