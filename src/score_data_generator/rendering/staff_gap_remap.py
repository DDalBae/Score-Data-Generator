"""Apply one supplied source-owned staff-gap plan to literal SVG primitives.

The caller selects gaps and beam positions. This module never runs a native
renderer, moves a whole semantic staff group, or changes musical source data.
Only structural braces/barlines may change shape; glyph scales stay fixed.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.affine import Affine2D, numbers
from score_data_generator.geometry.piano_vector import _local_segment
from score_data_generator.geometry.readability_paths import path_segments

POLICY = 'adaptive-staff-gap-v1'
EPS = 1e-7


def _require(condition, code):
    if not condition:
        raise ValueError('STAFF_GAP_REMAP_' + code)


def _number(value):
    _require(type(value) in (int, float) and math.isfinite(value), 'FINITE_PLAN_VALUE')
    return float(value)


def _format(point):
    return ' '.join(format(value, '.17g') for value in point)


def _translate(element, matrix, dy):
    if dy == 0:
        return
    inverse = matrix.inverse()
    zero, delta = inverse.apply(0., 0.), inverse.apply(0., dy)
    transform = 'translate(' + _format((delta[0] - zero[0], delta[1] - zero[1])) + ')'
    element.set('transform', (element.get('transform', '') + ' ' + transform).strip())


def _set_segment(element, points):
    tag = element.tag.rsplit('}', 1)[-1]
    if tag == 'path':
        element.set('d', 'M ' + _format(points[0]) + ' L ' + _format(points[1]))
    elif tag == 'polyline':
        element.set('points', ' '.join(','.join(format(value, '.17g') for value in point) for point in points))
    elif tag == 'line':
        for ordinal, point in enumerate(points, 1):
            for axis, value in zip(('x', 'y'), point, strict=True):
                element.set(axis + str(ordinal), format(value, '.17g'))
    else:
        raise ValueError('STAFF_GAP_REMAP_LITERAL_SEGMENT_TAG')


def _move_stem(element, matrix, original, head_dy, beam_dy):
    """Bind both actual endpoints; native stem.dir is not physical authority."""
    local = _local_segment(element)
    actual = [matrix.apply(*point) for point in local]
    head = [n for n, point in enumerate(actual) if math.dist(point, original['points'][0]) <= EPS]
    _require(len(head) == 1 and math.dist(actual[1 - head[0]], original['points'][1]) <= EPS,
        'STEM_LITERAL_ENDPOINT_OWNER')
    _require(abs(actual[0][0] - actual[1][0]) <= EPS, 'VERTICAL_STEM_REQUIRED')
    original_direction = original['points'][1][1] - original['points'][0][1]
    resulting_direction = original_direction + beam_dy - head_dy
    _require(original_direction * resulting_direction > 0, 'STEM_DIRECTION_REVERSAL')
    if head_dy == 0 and beam_dy == 0:
        return
    inverse = matrix.inverse()
    result = []
    for n, point in enumerate(actual):
        dy = head_dy if n == head[0] else beam_dy
        result.append(inverse.apply(point[0], point[1] + dy))
    _set_segment(element, result)


def _move_connector(element, matrix, top, bottom, delta):
    """Remap literal control points in final y, preserving x and stroke attrs."""
    _require(bottom > top and bottom + delta > top, 'CONNECTOR_ANCHOR_ORDER')
    if delta == 0:
        return
    inverse = matrix.inverse()

    def point(local):
        x, y = matrix.apply(*local)
        return inverse.apply(x, top + (y - top) * (bottom + delta - top) / (bottom - top))

    tag = element.tag.rsplit('}', 1)[-1]
    if tag == 'line':
        _set_segment(element, [point(local) for local in _local_segment(element)])
    elif tag in {'polyline', 'polygon'}:
        values = numbers(element.get('points', ''))
        _require(len(values) >= 4 and len(values) % 2 == 0, 'CONNECTOR_POINT_LIST')
        element.set('points', ' '.join(','.join(format(value, '.17g') for value in point(local))
            for local in zip(values[::2], values[1::2])))
    elif tag == 'path':
        data = element.get('d', '')
        contours = path_segments(data)
        sections = re.findall(r'[Mm][^Mm]*', data)
        _require(len(contours) == len(sections) and bool(contours), 'CONNECTOR_PATH_CONTOURS')
        output = []
        for segments, section in zip(contours, sections, strict=True):
            output.append('M ' + _format(point(segments[0][0])))
            closed = bool(re.search(r'[Zz]\s*$', section))
            for n, segment in enumerate(segments):
                # The parser represents Z by its closing segment. Preserve the
                # literal close so its stroke join is not replaced by two caps.
                if closed and n == len(segments) - 1 and len(segment) == 2 and segment[-1] == segments[0][0]:
                    output.append('Z')
                else:
                    command = {2: 'L', 3: 'Q', 4: 'C'}[len(segment)]
                    output.append(command + ' ' + ' '.join(_format(point(p)) for p in segment[1:]))
            if closed and output[-1] != 'Z':
                output.append('Z')
        element.set('d', ' '.join(output))
    else:
        raise ValueError('STAFF_GAP_REMAP_UNSUPPORTED_CONNECTOR_LITERAL')


def _apply(index, bundle, gaps_by_system, beam_shifts_by_group):
    """Apply one motion per indexed leaf, retaining exact source/evidence joins."""
    from score_data_generator.visual.tempo_curve import primitive_sha256

    systems = {row['system_id']: row for row in bundle['systems']}
    _require(type(gaps_by_system) is dict and set(gaps_by_system) == set(systems), 'SYSTEM_PLAN_MEMBERSHIP')
    deltas = {}
    for identity, row in systems.items():
        gap = _number(gaps_by_system[identity])
        _require(gap > 0, 'POSITIVE_GAP_REQUIRED')
        deltas[identity] = (gap - row['gap_spaces']) * row['s']
    groups = {row['id'] for row in bundle['piano_inventory']['groups']}
    _require(type(beam_shifts_by_group) is dict and set(beam_shifts_by_group) == groups, 'BEAM_PLAN_MEMBERSHIP')
    beam_shifts = {identity: _number(value) for identity, value in beam_shifts_by_group.items()}
    stems = {row['id']: row for row in bundle['piano_inventory']['stems']}
    shapes = {shape.shape_number: shape for shape in index.shapes}
    seen, changes = set(), []
    for row in bundle['primitives']:
        record = row['evidence']
        number = record['source_shape_number']
        _require(number not in seen and number in shapes, 'PRIMITIVE_SINGLE_APPLICATION')
        seen.add(number)
        shape = shapes[number]
        element = shape.element
        _require(shape.node_number == record['source_node_number'] and dict(element.attrib) == record['element']['attributes']
            and element.tag == record['element']['tag'] and primitive_sha256(element) == record['primitive_sha256'],
            'LITERAL_PRIMITIVE_BINDING')
        matrix = Affine2D(*record['raster_matrix'])
        motion, delta = row['motion'], deltas[row['system_id']]
        before = dict(element.attrib)
        kind = motion['kind']
        if kind == 'translate':
            _require(motion['weight'] in (0, 1) and type(motion['weight']) is int, 'TRANSLATE_WEIGHT')
            _translate(element, matrix, motion['weight'] * delta)
        elif kind == 'group_center':
            _translate(element, matrix, delta / 2)
        elif kind == 'beam':
            _translate(element, matrix, beam_shifts[motion['group_id']])
        elif kind == 'stem':
            _require(row['id'] in stems and motion['head_weight'] in (0, 1), 'STEM_PLAN_OWNER')
            stem = stems[row['id']]
            _require(stem['event_id'] == motion['event_id'] and stem['group_id'] == motion['group_id'], 'STEM_SOURCE_OWNER')
            _move_stem(element, matrix, stem, motion['head_weight'] * delta, beam_shifts[motion['group_id']])
        elif kind == 'connector':
            _require(row['role'] in {'barline', 'brace'}, 'CONNECTOR_ROLE')
            _move_connector(element, matrix, motion['anchor_top_px'], motion['anchor_bottom_px'], delta)
        else:
            raise ValueError('STAFF_GAP_REMAP_UNKNOWN_MOTION')
        if before != dict(element.attrib):
            changes.append({'id': row['id'], 'system_id': row['system_id'], 'role': row['role'],
                'source_owner': deepcopy(row['source_owner']), 'motion': deepcopy(motion),
                'original_vector_evidence': deepcopy(record), 'original_pieces': deepcopy(row['pieces']),
                'original_attributes': before, 'final_attributes': dict(element.attrib),
                'final_primitive_sha256': primitive_sha256(element)})
    return changes


def remap(payload, source, engraving, page_no, gaps_by_system, beam_shifts_by_group, raster_size=None):
    """Return ``(bytes, receipt)`` for supplied gaps (spaces) and beam dy (px).

    All page systems and all source beam groups require explicit plan entries.
    No acceptance claim is made here: the caller independently checks the
    resulting hard geometry, complete spacing model and page/system capacity.
    The returned receipt is separate; the caller owns its production wrapper.
    """
    from score_data_generator.visual.staff_gap_inventory import extract
    from .page_centering import _index

    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    engraving = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    payload = payload.encode('utf-8') if isinstance(payload, str) else payload
    index = _index(payload, raster_size)
    before = extract(index, source, engraving, page_no)
    changes = _apply(index, before, gaps_by_system, beam_shifts_by_group)
    result = ET.tostring(index.root, encoding='utf-8', xml_declaration=True) if changes else payload
    after = extract(_index(result, index.raster_size), source, engraving, page_no) if changes else before
    old_rows = {row['id']: row for row in before['primitives']}
    new_rows = {row['id']: row for row in after['primitives']}
    _require(set(old_rows) == set(new_rows), 'OUTPUT_PRIMITIVE_MEMBERSHIP')
    for identity, row in old_rows.items():
        new = new_rows[identity]
        _require(row['role'] == new['role'] and row['source_owner'] == new['source_owner']
            and row['evidence']['source_node_number'] == new['evidence']['source_node_number'], 'OUTPUT_SOURCE_OWNER')
    for row in after['systems']:
        _require(abs(row['gap_spaces'] - gaps_by_system[row['system_id']]) * row['s'] <= EPS,
            'OUTPUT_ACTUAL_STAFF_GAP')
    for change in changes:
        change['final_pieces'] = deepcopy(new_rows[change['id']]['pieces'])
    receipt = {'policy_id': POLICY, 'frame': 'CLEAN_PX', 'page_no': page_no,
        'source_sha256': canonical_sha256(source), 'engraving_sha256': canonical_sha256(engraving),
        'input_svg_sha256': index.payload_sha256, 'output_svg_sha256': after['bindings']['svg_sha256'],
        'input_inventory_sha256': canonical_sha256(before), 'output_inventory_sha256': canonical_sha256(after),
        'gaps_by_system': dict(gaps_by_system), 'beam_shifts_by_group': dict(beam_shifts_by_group),
        'systems_before': deepcopy(before['systems']), 'systems_after': deepcopy(after['systems']),
        'changes': changes, 'status': 'APPLIED' if changes else 'UNCHANGED',
        'scope': 'SOURCE_OWNED_RIGID_GLYPHS_COMMON_BEAM_TRANSLATION_OWNED_STEM_ENDPOINTS_AND_STRUCTURAL_CONNECTORS',
        'clearance_acceptance': 'CALLER_REQUIRED'}
    return result, receipt
