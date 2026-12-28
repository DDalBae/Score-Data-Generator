"""Source-owned piano beam geometry from one actual final SVG.

The inventory contains filled outlines, never the boxes used by the ordinary
visual graph.  Literal vector evidence is separate so a portable reader can
reconstruct the contours without importing or instantiating ``SvgIndex``.
Selection of the new policy belongs to the caller; diagnostic extraction of a
saved, unmarked page uses this same function and does not qualify that product.
"""
from __future__ import annotations

from hashlib import sha256
import math

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.affine import Affine2D, parse_transform
from score_data_generator.geometry.curves import y_at_x
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.piano_vector import (
    _BLACK, _CHAIN_ATTRIBUTES, _circle_component, _rectangle_component, _local_segment, _require, _stroke_value, _tag,
    contours_from_evidence, evidence_matrix,
)
from score_data_generator.geometry.readability_paths import (
    _effective_paint, _paint, actual_contours, edges, inside, point_distance,
)
from score_data_generator.geometry.staff import extract_staff_surfaces
from score_data_generator.notation.score_display import display_staves, staff_aliases, staff_numbers, voice_bindings
from score_data_generator.notation.printed_owners import tables as printed_tables

from .geometry import _inherited
from .ontology import GLYPHS
from .semantic_join import codepoint, nearest_source_id, source_id
from .tempo_curve import primitive_sha256

POLICY = 'piano-beam-clearance-v1'
_DIAGNOSTIC = {'bounding-box', 'content-bounding-box'}


def _classes(node):
    return set(node.get('class', '').split()) | set(node.get('data-class', '').split())


def _actual(index, node):
    if index.hidden[node] or index.in_defs[node]:
        return False
    while node is not None:
        if _DIAGNOSTIC.intersection(_classes(node)):
            return False
        node = index.parents.get(node)
    return True


def _points(contours):
    return [list(point) for point in contours]


def _wire_contours(contours):
    return [_points(contour) for contour in contours]


def _literal(index, node, *, chain=False):
    return {'tag': node.tag, 'source_node_number': index.node_numbers[node],
        'attributes': {key: value for key, value in node.attrib.items()
            if not chain or key in _CHAIN_ATTRIBUTES},
        **({} if chain else {'text': node.text, 'tail': node.tail})}


def _chain(index, element):
    nodes = []
    while element is not None:
        nodes.append(_literal(index, element, chain=True))
        element = index.parents.get(element)
    return list(reversed(nodes))


def _supported_paint_context(index, element):
    for key in ('clip-path', 'mask', 'filter', 'vector-effect'):
        _require(_inherited(index, element, key, 'none') == 'none', 'UNSUPPORTED_' + key.upper())


def _stroke_component(index, element, matrix, native_stylesheet=None):
    paint = _effective_paint(index, element)
    stroke = (_stroke_value(_chain(index, element), native_stylesheet) if native_stylesheet is not None
        else _inherited(index, element, 'stroke', 'none'))
    opacity = float(_inherited(index, element, 'stroke-opacity', '1'))
    width = float(_inherited(index, element, 'stroke-width', '1'))
    _require(math.isfinite(width) and width > 0 and paint['opacity'] * opacity == 1,
        'REQUIRED_STROKE_PAINT')
    color = paint['color'] if stroke == 'currentColor' else stroke
    _require(color in _BLACK, 'REQUIRED_STROKE_COLOR')
    _require(_inherited(index, element, 'stroke-linecap', 'butt') == 'butt'
        and _inherited(index, element, 'stroke-dasharray', 'none') == 'none',
        'UNSUPPORTED_STROKE_CAP_OR_DASH')
    return {'kind': 'stroke', 'points': _points(_local_segment(element)),
        'matrix': list(matrix.as_tuple()), 'stroke_width': width, 'stroke_linecap': 'butt',
        'stroke': color, 'stroke_opacity': opacity, 'paint': paint,
        **({'native_stylesheet': native_stylesheet} if native_stylesheet is not None else {})}


def _components(index, shape, *, stroke=False, native_stylesheet=None):
    element = shape.element
    _supported_paint_context(index, element)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[element]
    if stroke:
        return [_stroke_component(index, element, matrix, native_stylesheet)]
    paint = _effective_paint(index, element)
    tag = _tag(element)
    if tag == 'path':
        data = element.get('d', '')
        return [{'kind': 'path', 'd': data, 'matrix': list(matrix.as_tuple()), 'paint': paint,
            'definition_id': None, 'definition_chain': [],
            'definition_path_sha256': sha256(data.encode('utf-8')).hexdigest()}]
    if tag == 'polygon':
        from score_data_generator.geometry.affine import numbers
        values = numbers(element.get('points', ''))
        _require(len(values) >= 6 and len(values) % 2 == 0, 'POLYGON_POINTS')
        return [{'kind': 'polygon', 'points': _points(tuple(zip(values[::2], values[1::2]))),
            'matrix': list(matrix.as_tuple()), 'paint': paint}]
    if tag in {'circle', 'ellipse'}:
        return [_circle_component(element, _chain(index, element), matrix, paint, native_stylesheet)]
    if tag == 'rect':
        return [_rectangle_component(element, _chain(index, element), matrix, paint, native_stylesheet)]
    _require(tag == 'use', 'UNSUPPORTED_REQUIRED_FILLED_PRIMITIVE')
    href = element.get('href') or element.get('{http://www.w3.org/1999/xlink}href', '')
    _require(href.startswith('#') and href[1:] in index.by_id, 'UNRESOLVED_GLYPH')
    matrix = matrix @ Affine2D(e=float(element.get('x', 0)), f=float(element.get('y', 0)))
    result = []

    def walk(node, parent, inherited, ancestors):
        _supported_paint_context(index, node)
        actual = parent @ parse_transform(node.get('transform'))
        node_paint = _paint(node, inherited)
        chain = ancestors + [_literal(index, node)]
        if _tag(node) == 'path':
            data = node.get('d', '')
            result.append({'kind': 'path', 'd': data, 'matrix': list(actual.as_tuple()),
                'paint': node_paint, 'definition_id': href[1:], 'definition_chain': chain,
                'definition_path_sha256': sha256(data.encode('utf-8')).hexdigest()})
        else:
            _require(_tag(node) in {'g', 'defs'}, 'UNSUPPORTED_REQUIRED_GLYPH_PRIMITIVE')
        for child in node:
            walk(child, actual, node_paint, chain)

    walk(index.by_id[href[1:]], matrix, paint, [])
    _require(result, 'GLYPH_WITHOUT_LITERAL_PATHS')
    return result


def _evidence(index, shape, owner, role, *, stroke=False, native_stylesheet=None):
    element = shape.element
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[element]
    return {'source_shape_number': shape.shape_number, 'source_node_number': shape.node_number,
        'source_svg_id': nearest_source_id(index, element), 'native_element_id': element.get('id'),
        'native_class': element.get('class', ''), 'primitive_sha256': primitive_sha256(element),
        'element': _literal(index, element), 'ancestor_chain': _chain(index, element),
        'raster_matrix': list(matrix.as_tuple()), 'svg_viewbox': list(index.root_viewbox),
        'raster_size': list(index.raster_size), 'vector_components': _components(index, shape, stroke=stroke,
            native_stylesheet=native_stylesheet),
        'source_owner': owner, 'role': role}


def _tables(index, source, engraving, page_no):
    page_id = f"{source['score_id']}_p{page_no:03d}"
    native = [node for node in index.elements if 'system' in _classes(node) and _actual(index, node)]
    planned = [row for row in engraving['systems'] if row['page_number'] == page_no]
    _require(len(native) == len(planned) and bool(planned), 'SYSTEM_CARDINALITY')
    systems = {node: {'system_id': f'{page_id}.system_{ordinal:03d}', 'layout': layout}
        for ordinal, (node, layout) in enumerate(zip(native, planned, strict=True), 1)}
    events = {row['event_id']: row for row in source['events']}
    _require(len(events) == len(source['events']), 'SOURCE_EVENT_ID')
    notes = {}
    for event in events.values():
        for note in event['notes']:
            _require(note['note_id'] not in notes, 'SOURCE_NOTE_ID')
            notes[note['note_id']] = (event, None)
    for group in source.get('grace_groups', ()):
        _require(group['anchor_event_id'] in events, 'SOURCE_GRACE_ANCHOR')
        for note in group['notes']:
            _require(note['note_id'] not in notes, 'SOURCE_GRACE_NOTE_ID')
            notes[note['note_id']] = (events[group['anchor_event_id']], group['group_id'])
    measures = {number for layout in planned for number in layout['measure_numbers']}
    events, notes, _, _, _ = printed_tables(source)
    return page_id, systems, events, notes, measures


def _system(index, node, systems, *, event=None):
    native = index.ancestor(node, 'system')
    _require(native in systems, 'PRIMITIVE_SYSTEM_OWNER')
    row = systems[native]
    if event is not None:
        measure = index.ancestor(node, 'measure')
        _require(event['measure_index'] in row['layout']['measure_numbers'] and measure is not None
            and int(measure.get('data-n', '0')) == event['measure_index'], 'EVENT_SYSTEM_MEASURE_OWNER')
    return row['system_id']


def _note_owner(index, leaf, event, grace_id, source):
    numbers = staff_numbers(source)
    bindings = voice_bindings(source)
    _, _, _, printed, auxiliary = printed_tables(source)
    alternative = event['event_id'] in auxiliary
    if alternative:
        numbers = {**numbers, **{k: v['number'] for k, v in printed.items()}}
    staff, layer = index.ancestor(leaf, 'staff'), index.ancestor(leaf, 'layer')
    _require(staff is not None and layer is not None
        and staff.get('data-n') == str(numbers[event['display_staff_id'] if alternative else event['semantic_staff_id']])
        and layer.get('data-n') == str(bindings[event['voice_id']]['layer_number']), 'NOTE_SEMANTIC_OWNER')
    _require(('ossia' in _classes(staff)) == alternative, 'NOTE_ALTERNATIVE_OWNER')
    chord = index.ancestor(leaf, 'chord')
    declared = leaf.get('data-staff') or (chord.get('data-staff') if chord is not None else None)
    _require((declared or staff.get('data-n')) == str(numbers[event['display_staff_id']]), 'NOTE_DISPLAY_OWNER')
    if grace_id is not None:
        _require(source_id(index.ancestor(leaf, 'graceGrp')) == grace_id, 'GRACE_GROUP_OWNER')
    else:
        _require(source_id(chord) == (event['event_id'] if event['kind'] == 'chord' else None), 'NOTE_CHORD_OWNER')
        _require(source_id(index.ancestor(leaf, 'beam')) == event.get('beam_group_id'), 'NOTE_BEAM_OWNER')


def _staff_evidence(index, source, page_id, systems, evidence, native_stylesheet=None):
    printed = printed_tables(source)[3]
    surfaces = extract_staff_surfaces(index, page_id, sample_step_staff_spaces=8,
        auxiliary_staff_numbers=frozenset(r['number'] for r in printed.values() if 'host_staff_id' in r))
    display = {str(row['number']): row['staff_id'] for row in printed.values()}
    result, lookup = {}, {}
    for surface in surfaces:
        number = surface.display_staff_id.removeprefix('staff_')
        _require(number in display and surface.line_count == 5 and surface.spacing_status == 'MEASURED',
            'MEASURED_FIVE_LINE_STAFF_REQUIRED')
        staff_id = display[number]
        members = set(surface.source_staff_group_ids)
        primitive_ids = []
        for shape in index.shapes:
            staff = index.parents.get(shape.element)
            if (not shape.visible or not _actual(index, shape.element) or staff is None
                    or 'staff' not in _classes(staff) or source_id(staff) not in members):
                continue
            _require(_system(index, staff, systems) == surface.system_id, 'STAFF_SYSTEM_BINDING')
            identity = f'{page_id}.visual_{shape.shape_number:05d}'
            evidence[identity] = _evidence(index, shape, {'system_id': surface.system_id,
                'display_staff_id': staff_id, 'staff_source_svg_id': source_id(staff)}, 'staff_line', stroke=True,
                native_stylesheet=native_stylesheet)
            primitive_ids.append(identity)
        _require(len(primitive_ids) == 5 * len(members), 'STAFF_LINE_PRIMITIVE_CARDINALITY')
        result[surface.surface_id] = {'system_id': surface.system_id, 'display_staff_id': staff_id,
            'line_count': surface.line_count, 'ordered_line_curves_px': _wire_contours(surface.ordered_line_curves_px),
            'local_spacing_px': _points(surface.local_spacing_px), 'source_staff_group_ids': list(surface.source_staff_group_ids),
            'line_primitive_ids': primitive_ids}
        key = (surface.system_id, staff_id)
        _require(key not in lookup, 'DUPLICATE_STAFF_SURFACE')
        lookup[key] = surface
    return result, lookup


def _head_distance(point, contours):
    return 0. if inside(point, contours) else min(point_distance(point, a, b) for a, b in edges(contours))


def _stem(index, shape, heads, native_stylesheet=None):
    local = _local_segment(shape.element)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[shape.element]
    points = tuple(matrix.apply(*point) for point in local)
    length = math.dist(*local)
    tangent = ((local[1][0] - local[0][0]) / length, (local[1][1] - local[0][1]) / length)
    normal = (-tangent[1], tangent[0])
    direction = (points[1][0] - points[0][0], points[1][1] - points[0][1])
    transformed_normal = (matrix.a * normal[0] + matrix.c * normal[1], matrix.b * normal[0] + matrix.d * normal[1])
    _require(abs(sum(a * b for a, b in zip(direction, transformed_normal))) <=
        1e-8 * math.hypot(*direction) * math.hypot(*transformed_normal), 'UNSUPPORTED_SHEARED_STEM_STROKE')
    distances = [min(_head_distance(point, row['contours']) for row in heads) for point in points]
    _require(abs(distances[0] - distances[1]) > 1e-9, 'AMBIGUOUS_STEM_HEAD_ENDPOINT')
    if distances[1] < distances[0]:
        points = tuple(reversed(points))
    component = _stroke_component(index, shape.element, matrix, native_stylesheet)
    return _points(points), component['stroke_width'] * math.hypot(*transformed_normal)


def _obstacle_kind(index, element):
    for token, kind in (('omr-piano-hand-bracket', 'hand_bracket'),
            ('omr-fingering-subset-bracket', 'fingering_bracket'), ('fing', 'fingering'),
            ('piano-hand', 'hand_label'), ('piano-hand-return', 'hand_label'),
            ('accid', 'accidental'), ('rest', 'rest'), ('mRest', 'rest'),
            ('tupletNum', 'tuplet_digit'), ('omr-text-outline', 'text')):
        if index.ancestor(element, token) is not None:
            return kind
    cp = codepoint(element)
    if cp is not None:
        _require(cp in GLYPHS, 'UNSUPPORTED_REQUIRED_GLYPH')
        return GLYPHS[cp]
    if index.ancestor(element, 'stem') is not None:
        return 'unbeamed_stem'
    return None


def _obstacle_owner(index, element, source, notes, events):
    leaf = index.ancestor(element, 'note')
    identity = source_id(leaf)
    if identity in notes:
        event, grace = notes[identity]
        return {'note_id': identity, 'event_id': event['event_id'], 'grace_group_id': grace,
            'display_staff_id': event['display_staff_id'], 'voice_id': event['voice_id']}
    for token in ('rest', 'mRest', 'chord'):
        identity = source_id(index.ancestor(element, token))
        if identity in events:
            return {'event_id': identity, 'display_staff_id': events[identity]['display_staff_id'],
                'voice_id': events[identity]['voice_id']}
    controls = {row['control_id'] for row in source.get('notation_controls', ())}
    hand_groups = {row['group_id'] for row in (source.get('piano_hand_plan') or {}).get('groups', ())}
    finger_groups = {row['group_id'] for row in (source.get('fingering_plan') or {}).get('groups', ())}
    current = element
    while current is not None:
        identity = source_id(current)
        if identity in controls:
            return {'control_id': identity}
        group = current.get('data-group-id') or current.get('data-omr-piano-hand-group')
        if group in hand_groups | finger_groups:
            return {'group_id': group}
        if identity in hand_groups:
            return {'group_id': identity}
        if identity and identity.endswith('_return') and identity[:-7] in hand_groups:
            return {'group_id': identity[:-7], 'return_label': True}
        current = index.parents.get(current)
    return {'native_owner_id': nearest_source_id(index, element)}


def _diagnostic_stylesheet(index):
    """Validate a copy through the existing native normalizer; preserve raw bytes."""
    from copy import deepcopy
    from score_data_generator.rendering.general_finalize import _materialize_native_style

    _require(index.root.get('data-omr-finalizer') is None, 'RAW_DIAGNOSTIC_REQUIRES_RAW_SVG')
    sheets = [node for node in index.elements if _tag(node) == 'style' and '@font-face' not in (node.text or '')]
    _require(len(sheets) <= 1, 'RAW_DIAGNOSTIC_STYLESHEET_CARDINALITY')
    _materialize_native_style(deepcopy(index.root))
    if not sheets:
        return None
    text = sheets[0].text or ''
    return {'root_id': index.root.get('id', ''), 'source_style_node_number': index.node_numbers[sheets[0]],
        'text': text, 'sha256': sha256(text.encode('utf-8')).hexdigest()}


def build_inventory(index, source_mapping, engraving_mapping, page_no, *, diagnostic_raw=False):
    """Extract one page; callers retain source/engraving validation authority.

    ``inventory`` obeys the pure geometry owner's closed schema. ``evidence``
    also contains the staff-line primitives and literal provider paths used to
    reproduce it. Every primitive ID matches the ordinary visual shape ID.

    Explicit raw diagnostics may omit unoutlined text and are always marked
    PARTIAL_RAW_VECTOR_ONLY. They must never enter full product acceptance.
    """
    source, engraving = source_mapping, engraving_mapping
    _require(type(page_no) is int and page_no >= 1, 'PAGE_NUMBER')
    _require(type(diagnostic_raw) is bool, 'RAW_DIAGNOSTIC_FLAG')
    native_stylesheet = _diagnostic_stylesheet(index) if diagnostic_raw else None
    source_hash = canonical_sha256(source)
    _require(engraving['score_id'] == source['score_id'] and engraving['semantic_sha256'] == source_hash,
        'SOURCE_ENGRAVING_BINDING')
    page_id, systems, events, notes, page_measures = _tables(index, source, engraving, page_no)
    result = {'policy_id': POLICY, 'frame': 'CLEAN_PX', 'page_id': page_id,
        'bindings': {'source_sha256': source_hash, 'engraving_sha256': canonical_sha256(engraving),
            'final_svg_sha256': index.payload_sha256}, 'heads': [], 'groups': [], 'beams': [], 'stems': [], 'obstacles': []}
    evidence = {}
    staff_evidence, staff_lookup = _staff_evidence(index, source, page_id, systems, evidence, native_stylesheet)
    printed = printed_tables(source)
    aliases = {**staff_aliases(source), **{k: k for k in printed[3] if 'host_staff_id' in printed[3][k]}}
    unobserved = []
    for element in index.elements:
        if (_tag(element) in {'text', 'tspan'} and _actual(index, element)
                and ''.join(element.itertext()).strip()):
            if diagnostic_raw:
                unobserved.append({'source_node_number': index.node_numbers[element],
                    'source_svg_id': nearest_source_id(index, element), 'kind': 'native_text',
                    'status': 'UNOBSERVED', 'reason': 'NATIVE_TEXT_NOT_OUTLINED'})
            elif _obstacle_kind(index, element) is not None:
                raise ValueError('PIANO_CLEARANCE_REQUIRED_TEXT_NOT_OUTLINED')
    actual_shapes = [shape for shape in index.shapes if shape.visible and _actual(index, shape.element)]
    owned_shapes, leaf_nodes, heads_by_note = set(), {}, {}
    for shape in actual_shapes:
        element = shape.element
        glyph = GLYPHS.get(codepoint(element), '')
        head_carrier = index.ancestor(element, 'notehead')
        if not glyph.startswith('notehead_') and head_carrier is None:
            continue
        _require(glyph.startswith('notehead_'), 'UNSUPPORTED_REQUIRED_NOTEHEAD')
        leaf = index.ancestor(element, 'note')
        note_id = source_id(leaf)
        _require(note_id in notes and note_id not in heads_by_note, 'NOTEHEAD_SOURCE_CARDINALITY')
        event, grace = notes[note_id]
        _note_owner(index, leaf, event, grace, source)
        system_id = _system(index, element, systems, event=event)
        display_staff = aliases[event['display_staff_id']]
        surface = staff_lookup.get((system_id, display_staff))
        _require(surface is not None, 'HEAD_DISPLAY_STAFF_SURFACE')
        contours = actual_contours(index, shape)
        _require(bool(contours), 'NOTEHEAD_WITHOUT_FILLED_CONTOURS')
        xs = [point[0] for contour in contours for point in contour]
        center_x = (min(xs) + max(xs)) / 2
        _require(surface.valid_x[0] <= center_x <= surface.valid_x[1], 'HEAD_OUTSIDE_STAFF_X')
        spacing = y_at_x(surface.local_spacing_px, center_x)
        identity = f'{page_id}.visual_{shape.shape_number:05d}'
        row = {'id': identity, 'note_id': note_id, 'event_id': event['event_id'], 'system_id': system_id,
            'display_staff_id': display_staff, 'staff_space_px': spacing, 'is_grace': grace is not None,
            'contours': _wire_contours(contours)}
        result['heads'].append(row)
        heads_by_note[note_id], leaf_nodes[note_id] = row, leaf
        owned_shapes.add(shape.shape_number)
        evidence[identity] = _evidence(index, shape, {'note_id': note_id, 'event_id': event['event_id'],
            'semantic_staff_id': event['semantic_staff_id'], 'display_staff_id': display_staff,
            'voice_id': event['voice_id'], 'grace_group_id': grace}, 'notehead')
        evidence[identity]['staff_surface_id'] = surface.surface_id
        _require(contours_from_evidence(evidence[identity]) == contours, 'HEAD_LITERAL_REPLAY')
    # One printed head can represent a whole sequence of tied leaves.
    # Rebuild the exact cover before asking for heads and beams. No missing
    # attack, grace or partially covered beam can be waived by the SVG.
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps
    held = allocate(source, engraving)
    _, by_tone = carrier_maps(held)
    represented = set(held['represented_relation_ids'])
    expected = {by_tone[key]['carrier_id'] if key in by_tone else key
        for key, (event, _) in notes.items() if event['measure_index'] in page_measures}
    _require(set(heads_by_note) == expected, 'ALL_PAGE_NOTEHEAD_MEMBERSHIP')

    native_groups = [node for node in index.elements if 'beam' in _classes(node) and _actual(index, node)]
    relations = [row for row in printed[2].values() if row['kind'] == 'beam'
        and row['relation_id'] not in represented
        and any(events[identity]['measure_index'] in page_measures for identity in row['event_ids'])]
    _require(len({source_id(node) for node in native_groups}) == len(native_groups)
        and {source_id(node) for node in native_groups} == {row['relation_id'] for row in relations}, 'NATIVE_BEAM_SOURCE_MEMBERSHIP')
    for relation in relations:
        group_id = relation['relation_id']
        node = next(node for node in native_groups if source_id(node) == group_id)
        system_id = _system(index, node, systems)
        group = {'id': group_id, 'system_id': system_id, 'event_ids': list(relation['event_ids']),
            'beam_levels': list(relation['beam_levels']), 'breaks': [dict(row) for row in relation['breaks']],
            'beam_ids': [], 'stem_ids': []}
        shapes = [shape for shape in index.descendant_shapes(node) if _actual(index, shape.element)
            and index.ancestor(shape.element, 'beam') is node and index.ancestor(shape.element, 'note') is None
            and index.ancestor(shape.element, 'chord') is None and index.ancestor(shape.element, 'rest') is None]
        _require(bool(shapes), 'BEAM_POLYGONS_REQUIRED')
        for shape in shapes:
            _require(_tag(shape.element) == 'polygon', 'UNSUPPORTED_BEAM_PRIMITIVE')
            identity = f'{page_id}.visual_{shape.shape_number:05d}'
            record = _evidence(index, shape, {'group_id': group_id, 'system_id': system_id}, 'beam')
            contours = contours_from_evidence(record)
            _require(len(contours) == 1, 'BEAM_FILLED_POLYGON_REQUIRED')
            result['beams'].append({'id': identity, 'group_id': group_id, 'system_id': system_id,
                'polygon': _points(contours[0])})
            evidence[identity] = record
            group['beam_ids'].append(identity)
            owned_shapes.add(shape.shape_number)
        for event_id in relation['event_ids']:
            event = events[event_id]
            event_heads = [heads_by_note[note['note_id']] for note in event['notes'] if note['note_id'] in heads_by_note]
            _require(bool(event_heads) and len(event_heads) == len(event['notes'])
                and all(row['system_id'] == system_id for row in event_heads), 'BEAM_EVENT_HEAD_MEMBERSHIP')
            if event['kind'] == 'chord':
                carriers = [n for n in index.source_instances(event_id) if 'chord' in _classes(n) and _actual(index, n)]
            else:
                carriers = [leaf_nodes[event['notes'][0]['note_id']]]
            _require(len(carriers) == 1 and index.ancestor(carriers[0], 'beam') is node, 'BEAM_EVENT_CARRIER')
            stems = [shape for shape in index.descendant_shapes(carriers[0]) if _actual(index, shape.element)
                and index.ancestor(shape.element, 'stem') is not None and index.ancestor(shape.element, 'graceGrp') is None]
            _require(len(stems) == 1, 'BEAM_EVENT_STEM_CARDINALITY')
            shape = stems[0]
            identity = f'{page_id}.visual_{shape.shape_number:05d}'
            points, width = _stem(index, shape, event_heads, native_stylesheet)
            result['stems'].append({'id': identity, 'group_id': group_id, 'event_id': event_id,
                'system_id': system_id, 'head_ids': [row['id'] for row in event_heads],
                'points': points, 'stroke_width_px': width})
            evidence[identity] = _evidence(index, shape, {'group_id': group_id, 'event_id': event_id,
                'system_id': system_id, 'note_ids': [note['note_id'] for note in event['notes']]}, 'stem', stroke=True,
                native_stylesheet=native_stylesheet)
            group['stem_ids'].append(identity)
            owned_shapes.add(shape.shape_number)
        result['groups'].append(group)

    for shape in actual_shapes:
        if shape.shape_number in owned_shapes:
            continue
        kind = _obstacle_kind(index, shape.element)
        if kind is None:
            continue
        system_id = _system(index, shape.element, systems)
        ledger = kind == 'rest' and index.ancestor(shape.element, 'ledgerLines') is not None
        stroke = ledger or kind in {'hand_bracket', 'fingering_bracket', 'unbeamed_stem'}
        identity = f'{page_id}.visual_{shape.shape_number:05d}'
        record = _evidence(index, shape, _obstacle_owner(index, shape.element, source, notes, events), kind, stroke=stroke,
            native_stylesheet=native_stylesheet)
        contours = contours_from_evidence(record)
        _require(bool(contours), 'REQUIRED_OBSTACLE_WITHOUT_INK')
        obstacle = {'id': identity, 'kind': kind, 'system_id': system_id,
            'contours': _wire_contours(contours)}
        if ledger:
            # A displaced half/whole rest has its own small horizontal line.
            # Keep the stroke in the obstacle set, bound only to its own glyph.
            carrier = index.ancestor(shape.element, 'rest')
            if carrier is None:
                carrier = index.ancestor(shape.element, 'mRest')
            glyphs = [item for item in index.descendant_shapes(carrier) if item.visible
                      and _actual(index, item.element)
                      and GLYPHS.get(codepoint(item.element), '').startswith('rest_')]
            _require(len(glyphs) == 1 and source_id(carrier) == record['source_owner'].get('event_id'),
                     'REST_LEDGER_SOURCE')
            obstacle['rest_glyph_id'] = f'{page_id}.visual_{glyphs[0].shape_number:05d}'
        result['obstacles'].append(obstacle)
        evidence[identity] = record
    return {'inventory': result, 'evidence': evidence, 'staff_evidence': staff_evidence,
        **({'diagnostic': {'status': 'PARTIAL_RAW_VECTOR_ONLY', 'full_inventory_status': 'UNOBSERVED',
            'product_acceptance': 'NOT_EVALUATED', 'unobserved_obstacles': unobserved}}
            if diagnostic_raw else {})}


def inventory(index, source_mapping, engraving_mapping, page_no, *, diagnostic_raw=False):
    """Public spelling shared with diagnostic callers; includes replay evidence."""
    return build_inventory(index, source_mapping, engraving_mapping, page_no, diagnostic_raw=diagnostic_raw)
