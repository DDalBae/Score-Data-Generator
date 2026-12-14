"""Normalize bounded native cue sizes and place source-owned donor labels."""
import json
import math
from hashlib import sha256
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.affine import Affine2D, parse_transform
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.mei.part_cue import overlay
from score_data_generator.visual.geometry import envelope_for_shapes, geometry_for_shape
from score_data_generator.visual.part_cue import _carrier, _overlap, staff_metrics, validate_carriers
from score_data_generator.visual.semantic_join import codepoint
from score_data_generator.visual.tempo_curve import primitive_sha256
from .page_centering import _index, _page

RECEIPT = 'data-omr-part-cue-layout'
SHIFTS = tuple(n / 2 for n in range(9))
SIZE_EPS = 1e-7


def _size_require(condition, code):
    if not condition:
        raise ValueError('CUE_NATIVE_SIZE_' + code)


def _uniform_scale(matrix):
    first, second = math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d)
    _size_require(first > 0 and abs(first - second) <= SIZE_EPS
        and abs(matrix.a * matrix.c + matrix.b * matrix.d) <= SIZE_EPS
        and matrix.a * matrix.d - matrix.b * matrix.c > 0, 'UNIFORM_MATRIX')
    return first


def _size_record(index, shape):
    from score_data_generator.geometry.spacing_vector import pieces_from_evidence
    from score_data_generator.visual.staff_gap_inventory import _record
    _size_require(shape.visible and shape.bbox is not None, 'VISIBLE_PRIMITIVE')
    record = _record(index, shape, {}, 'cue_size_normalization')
    _size_require(bool(pieces_from_evidence(record, strip_width_px=1.)), 'ACTUAL_LITERAL_INK')
    return record


def _size_change(index, shape, record, space, observed, requested, kind):
    box = geometry_for_shape(index, shape)['bbox_xyxy']
    return {'kind': kind, 'source_shape_number': shape.shape_number,
        'source_node_number': shape.node_number,
        'original_attributes': dict(shape.element.attrib),
        'original_primitive_sha256': primitive_sha256(shape.element),
        'original_matrix': record['raster_matrix'],
        'center_px': [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2],
        'staff_space_px': space, 'raw_observed_scale': observed, 'requested_scale': requested,
        'frame': 'CLEAN_PX', 'stage': 'BEFORE_DONOR_LABEL_AND_SYSTEM_PLACEMENT'}


def _normalize_glyph(index, shape, reference, space, requested):
    """Correct only a native integer-font-size deficit of at most one unit."""
    _size_require(shape.element.tag.rsplit('}', 1)[-1] == 'use'
        and reference.element.tag.rsplit('}', 1)[-1] == 'use'
        and codepoint(shape.element) and codepoint(reference.element), 'QUALIFIED_GLYPH')
    record, normal = _size_record(index, shape), _size_record(index, reference)
    actual, full = Affine2D(*record['raster_matrix']), Affine2D(*normal['raster_matrix'])
    actual_scale, full_scale = _uniform_scale(actual), _uniform_scale(full)
    _size_require(abs(full_scale * 250 / space - 1.) <= SIZE_EPS, 'NORMAL_REFERENCE_SCALE')
    local, reference_local = parse_transform(shape.element.get('transform')), parse_transform(reference.element.get('transform'))
    for matrix in (local, reference_local):
        _size_require(matrix.a > 0 and abs(matrix.a - matrix.d) <= SIZE_EPS
            and abs(matrix.b) <= SIZE_EPS and abs(matrix.c) <= SIZE_EPS, 'NATIVE_GLYPH_MATRIX')
    _size_require(abs(actual_scale / local.a - full_scale / reference_local.a) <= SIZE_EPS,
        'NORMAL_REFERENCE_FRAME')
    observed = actual_scale * 250 / space
    if abs(observed - requested) <= SIZE_EPS:
        return None
    desired = reference_local.a * requested
    _size_require(abs(local.a * 1000 - round(local.a * 1000)) <= SIZE_EPS
        and abs(reference_local.a * 1000 - round(reference_local.a * 1000)) <= SIZE_EPS
        and 0 < desired - local.a <= .001 + 1e-12, 'FONT_UNIT_QUANTIZATION_BOUND')
    change = _size_change(index, shape, record, space, observed, requested, 'NATIVE_GLYPH_FONT_UNIT')
    change.update(native_font_size_units=local.a * 1000,
        normal_font_size_units=reference_local.a * 1000,
        target_font_size_units=desired * 1000, maximum_deficit_font_units=1,
        reference_shape_number=reference.shape_number, reference_node_number=reference.node_number,
        reference_primitive_sha256=primitive_sha256(reference.element),
        reference_matrix=normal['raster_matrix'])
    href = shape.element.get('href') or shape.element.get('{http://www.w3.org/1999/xlink}href')
    change.update(definition_id=href[1:], definition_sha256=primitive_sha256(index.by_id[href[1:]]))
    # Scaling about the measured glyph center retains its reference/pitch
    # position. Only the use affine changes; the qualified outline is untouched.
    center = change['center_px']
    ratio = requested / observed
    delta = Affine2D(e=center[0], f=center[1]) @ Affine2D(a=ratio, d=ratio) @ Affine2D(e=-center[0], f=-center[1])
    parent = index.parents[shape.element]
    parent_matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[parent]
    corrected = parent_matrix.inverse() @ delta @ parent_matrix @ local
    shape.element.set('transform', 'matrix(' + ' '.join(format(v, '.17g') for v in corrected.as_tuple()) + ')')
    return change


def _normalize_dot(index, shape, space, requested):
    """Normalize the observed unscaled circular cue dot, retaining its center."""
    element = shape.element
    tag = element.tag.rsplit('}', 1)[-1]
    _size_require(tag in {'ellipse', 'circle'}, 'CIRCULAR_DOT_LITERAL')
    record = _size_record(index, shape)
    matrix_scale = _uniform_scale(Affine2D(*record['raster_matrix']))
    rx, ry = (float(element.get(key, element.get('r', 'nan'))) for key in ('rx', 'ry'))
    _size_require(math.isfinite(rx) and rx > 0 and rx == ry, 'CIRCULAR_DOT_RADIUS')
    observed = 2 * rx * matrix_scale / (.4 * space)
    if abs(observed - requested) <= SIZE_EPS:
        return None
    _size_require(abs(observed - 1.) <= SIZE_EPS, 'UNSCALED_NATIVE_DOT_REQUIRED')
    change = _size_change(index, shape, record, space, observed, requested, 'NATIVE_UNSCALED_CIRCULAR_DOT')
    desired = .2 * space * requested / matrix_scale
    change.update(normal_diameter_staff_spaces=.4, original_radius=rx, normalized_radius=desired)
    for key in (('r',) if tag == 'circle' else ('rx', 'ry')):
        element.set(key, format(desired, '.17g'))
    return change


def _normalize_cue_sizes(index, joined, source):
    events = {event['event_id']: event for event in source['events']}
    shape_by_number = {shape.shape_number: shape for shape in index.shapes}
    changes = []
    for identity, node in joined['actual'].items():
        event, window = joined['events'][identity], joined['windows'][identity]
        staff, _, space, _ = staff_metrics(index, node)
        references = []
        for rest_id in window['target_rest_event_ids']:
            rest = events[rest_id]
            if rest['measure_index'] != event['measure_index']:
                continue
            _size_require(rest['kind'] in {'rest', 'mrest'}, 'ORIGINAL_REST_OWNER')
            original = _carrier(index, rest_id, 'mRest' if rest['kind'] == 'mrest' else 'rest')
            _size_require(index.ancestor(original, 'staff') is staff, 'ORIGINAL_REST_STAFF')
            references.extend(s for s in index.descendant_shapes(original) if codepoint(s.element))
        _size_require(bool(references), 'ORIGINAL_REST_GLYPH_REQUIRED')
        own = [shape_by_number[number] for number, owner in joined['shape_owners'].items()
            if owner == ('event', identity)]
        dots = [s for s in own if index.ancestor(s.element, 'dots') is not None]
        _size_require(len(dots) == event['notated_duration']['dots'], 'SOURCE_DOT_CARDINALITY')
        for shape in own:
            if codepoint(shape.element):
                change = _normalize_glyph(index, shape, references[0], space, joined['plan']['cue_scale'])
            elif shape in dots:
                change = _normalize_dot(index, shape, space, joined['plan']['cue_scale'])
            else:
                continue
            if change is not None:
                changes.append({**change, 'cue_id': window['cue_id'], 'cue_event_id': identity,
                    'donor_event_id': event['donor_event_id'], 'target_staff_id': joined['plan']['target_staff_id']})
    if not changes:
        return index, []
    index = _index(ET.tostring(index.root), index.raster_size)
    from score_data_generator.visual.part_cue import _primitive
    by_number = {shape.shape_number: shape for shape in index.shapes}
    for change in changes:
        shape = by_number[change['source_shape_number']]
        measured = _primitive(index, shape, change['staff_space_px'], change['requested_scale'], {}, 'cue_normalized_size')
        box = measured['geometry']['bbox_xyxy']
        center = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
        _size_require(all(abs(a - b) <= SIZE_EPS for a, b in zip(center, change['center_px'])), 'CENTER_PRESERVATION')
        change.update(normalized_attributes=dict(shape.element.attrib),
            normalized_primitive_sha256=primitive_sha256(shape.element),
            normalized_matrix=measured['evidence']['raster_matrix'], normalized_center_px=center,
            normalized_observed_scale=measured.get('glyph_scale', measured.get('dot_scale'))['observed'])
    return index, changes


def _label_shift(box, obstacles, space):
    """First finite native or actual-envelope exterior candidate with half-space clearance."""
    overlapping = [b for b in obstacles if max(box[0], b[0]) < min(box[2], b[2])]
    bases = [0.]
    if overlapping:
        bases.append(min(0., min(b[1] for b in overlapping) - .5 * space - box[3]))
    for base in bases:
        for shift in SHIFTS:
            dy = base - shift * space
            moved = [box[0], box[1] + dy, box[2], box[3] + dy]
            if not any(_overlap(moved, b) for b in obstacles):
                return {'dy_px': dy, 'base_dy_px': base, 'residual_staff_spaces': shift,
                    'original_bbox_px': box, 'selected_bbox_px': moved,
                    'basis': 'NATIVE_POSITION' if base == 0 else 'ACTUAL_SYSTEM_ENVELOPE'}
    raise ValueError('CUE_DONOR_LABEL_CLEARANCE_CAPACITY')


def finalize_part_cues(payload, score, engraving, raster_size=None):
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    if overlay(source) is None:
        return payload
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError('CUE_FINALIZER_REQUIRES_ORIGINAL_STAGE')
    page = _page(index, mapping, source=source)
    joined = validate_carriers(index, source, mapping, page)
    from .compact_text_lanes import _systems, _box, _translate, _transform
    systems = _systems(index, mapping, source=source)
    original_bounds = {node.get('data-id'): _box(index, node) for node in systems}
    index, normalizations = _normalize_cue_sizes(index, joined, source)
    joined = validate_carriers(index, source, mapping, page)
    placements = []
    for window in joined['plan']['windows']:
        if window['start_measure'] not in joined['page_measures']:
            continue
        node = _carrier(index, window['cue_id'] + '_label', 'dir')
        system = index.ancestor(node, 'system')
        event = joined['actual'][window['events'][0]['cue_event_id']]
        _, _, space, _ = staff_metrics(index, event)
        own = {s.shape_number for s in index.descendant_shapes(node)}
        box = envelope_for_shapes(index, index.descendant_shapes(node))['bbox_xyxy']
        obstacles = [geometry_for_shape(index, s)['bbox_xyxy'] for s in index.descendant_shapes(system)
            if s.shape_number not in own and s.visible and s.bbox is not None]
        selected = _label_shift(box, obstacles, space)
        placement = {**selected, **_translate(index, node, 0., selected['dy_px']),
            'source_svg_id': window['cue_id'] + '_label', 'native_system_id': system.get('data-id')}
        if selected['dy_px']:
            node.set('transform', _transform(placement))
        placement['final_transform'] = node.get('transform')
        placements.append(placement)
        index = _index(ET.tostring(index.root), index.raster_size)
        joined = validate_carriers(index, source, mapping, page)
    # The common packer moves complete systems, retaining each cue's real
    # glyph size, pitch, source ownership and internal geometry.
    from .piano_hand import _reserve_system_capacity
    index, capacity = _reserve_system_capacity(index, source, mapping, original_bounds)
    index.root.set(RECEIPT, json.dumps({'policy_id': 'part-cue-overlay-v1',
        'source_sha256': canonical_sha256(source), 'engraving_sha256': canonical_sha256(mapping),
        'input_svg_sha256': sha256(payload).hexdigest(), 'page_no': page,
        'size_normalizations': normalizations, 'placements': placements, 'capacity': capacity,
        'scope': 'ACTUAL_NATIVE_REFERENCE_WITH_BOUNDED_SIZE_NORMALIZATION_AND_DONOR_LABEL_PLACEMENT'},
        sort_keys=True, separators=(',', ':')))
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
