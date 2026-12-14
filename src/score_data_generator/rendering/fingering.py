"""Native digit clearance and source-owned vertical chord-subset brackets."""
import json
import math
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.notation.fingering_plan import control_selection, print_policy, printed_groups
from score_data_generator.visual.geometry import geometry_for_shape
from .page_centering import _index, _page
from .piano_hand import (_box, _visible, _note, _staff, _overlap, _line_box,
    _placement, _reserve_system_capacity)

SVG = '{http://www.w3.org/2000/svg}'
GROUP = 'omr-fingering-subset'
LINE = 'omr-fingering-subset-bracket'
RECEIPT = 'data-omr-fingering'
PROVENANCE = 'SOURCE_BOUND_RENDERER_FINALIZER'
OFFSETS = tuple(.75 + n / 2 for n in range(8))
ROLES = ('vertical', 'top_hook', 'bottom_hook')


def _native_digit(index, source, row, system):
    nodes = [n for n in index.source_instances(row['control_id'])
        if 'fing' in n.get('class', '').split() and _visible(index, n)]
    if len(nodes) != 1 or index.ancestor(nodes[0], 'system') is not system:
        raise ValueError('FINGERING_NATIVE_DIGIT_OWNER')
    node = nodes[0]
    staff = next(s for s in source['staves'] if s['staff_id'] == row['display_staff_id'])
    voice = next(v for v in source['voices'] if v['voice_id'] == row['voice_id'])
    if any(node.get(key) != value for key, value in {
            'data-startid': '#' + row['note_id'], 'data-staff': str(staff['number']),
            'data-layer': str(voice['number']), 'data-place': row['placement']}.items()):
        raise ValueError('FINGERING_NATIVE_DIGIT_ATTRIBUTES')
    if [n.get('data-text') for n in node.iter()
            if 'omr-text-outline' in n.get('class', '').split()] != [str(row['digit'])]:
        raise ValueError('FINGERING_NATIVE_DIGIT_TEXT')
    return node


def _staff_lines(index, staff):
    return [s for s in index.descendant_shapes(staff)
        if index.parents[s.element] is staff and s.visible]


def _subset_placement(index, source, row, event, system, margin):
    staff = _staff(index, source, system, event['measure_index'], row['display_staff_id'])
    boxes = {n['note_id']: _note(index, n['note_id'], system)[1] for n in event['notes']}
    centers = [(boxes[identity][1] + boxes[identity][3]) / 2 for identity in row['note_ids']]
    top, bottom = min(centers), max(centers)
    if top >= bottom:
        raise ValueError('FINGERING_SUBSET_DISTINCT_ENDPOINTS')
    direction = -1 if row['side'] == 'left' else 1
    edge = min(box[0] for box in boxes.values()) if direction < 0 else max(box[2] for box in boxes.values())
    spacing = staff[5]
    allowed = {s.shape_number for s in _staff_lines(index, staff[0])}
    if len(allowed) != 5:
        raise ValueError('FINGERING_SUBSET_FIVE_STAFF_LINES')
    obstacles = [geometry_for_shape(index, shape)['bbox_xyxy'] for shape in index.shapes
        if shape.visible and shape.bbox is not None and shape.shape_number not in allowed
        and index.ancestor(shape.element, 'system') is system]
    width, height = index.raster_size
    for offset in OFFSETS:
        x = edge + direction * offset * spacing
        hook = x - direction * .35 * spacing
        segments = [([x, top], [x, bottom]), ([x, top], [hook, top]), ([x, bottom], [hook, bottom])]
        envelopes = [_line_box(a, b, .12 * (1 + math.sqrt(2)) * spacing) for a, b in segments]
        if any(box[0] < max(margin, staff[1]) or box[2] > min(width - margin, staff[2])
                or box[1] < margin or box[3] > height - margin for box in envelopes):
            continue
        if any(_overlap(box, obstacle) for box in envelopes for obstacle in obstacles):
            continue
        return staff, {'offset_staff_spaces': offset, 'staff_space_px': spacing,
            'notehead_edge_px': edge, 'segments_px': segments,
            'staff_source_svg_id': staff[0].get('data-id'),
            'allowed_staff_line_shape_numbers': sorted(allowed)}
    raise ValueError('FINGERING_SUBSET_CLEARANCE_CAPACITY')


def _assert_clearance(index, source, printed, groups, margin):
    shapes = [s for s in index.shapes if s.visible and s.bbox is not None]
    boxes = {s.shape_number: geometry_for_shape(index, s)['bbox_xyxy'] for s in shapes}
    owned = []
    for row in printed:
        nodes = [n for n in index.source_instances(row['control_id'])
            if 'fing' in n.get('class', '').split() and _visible(index, n)]
        if len(nodes) != 1:
            raise ValueError('FINGERING_FINAL_DIGIT_CARDINALITY')
        owned.append(({s.shape_number for s in index.descendant_shapes(nodes[0])}, set()))
    events = {e['event_id']: e for e in source['events']}
    for row in groups:
        nodes = [n for n in index.source_instances(row['group_id'] + '_subset') if n.get('class') == GROUP]
        if len(nodes) != 1:
            raise ValueError('FINGERING_FINAL_SUBSET_CARDINALITY')
        node = nodes[0]
        staff = _staff(index, source, index.ancestor(node, 'system'),
            events[row['event_id']]['measure_index'], row['display_staff_id'])[0]
        owned.append(({s.shape_number for s in index.descendant_shapes(node)},
            {s.shape_number for s in _staff_lines(index, staff)}))
    width, height = index.raster_size
    for own, allowed in owned:
        for number in own:
            box = boxes[number]
            if box[0] < margin or box[1] < margin or box[2] > width - margin or box[3] > height - margin:
                raise ValueError('FINGERING_FINAL_PAGE_CLEARANCE')
            if any(_overlap(box, obstacle) for other, obstacle in boxes.items() if other not in own | allowed):
                raise ValueError('FINGERING_FINAL_INK_CLEARANCE')


def finalize_fingering(payload, score, engraving, raster_size=None):
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    if source.get('fingering_plan') is None:
        return payload
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    from score_data_generator.notation.piano_engraving import selected as clearance_selected
    exterior_label = clearance_selected(mapping)
    policy = print_policy(source, mapping.get('page_layout', {}).get('fingering'))
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError('FINGERING_FINALIZER_REQUIRES_ORIGINAL_STAGE')
    page = _page(index, mapping, source=source)
    layouts = [s for s in mapping['systems'] if s['page_number'] == page]
    systems = [n for n in index.elements if n.get('class') == 'system' and _visible(index, n)]
    if len(systems) != len(layouts):
        raise ValueError('FINGERING_ACTUAL_SYSTEM_CARDINALITY')
    native_ids = {layout['system_id']: node.get('data-id') for layout, node in zip(layouts, systems, strict=True)}
    original_bounds = {n.get('data-id'): _box(index, n) for n in systems}
    measures = {number for layout in layouts for number in layout['measure_numbers']}
    events = {e['event_id']: e for e in source['events']}
    selected = [control_selection(source, row['control_id'], policy) for row in source['fingering_plan']['controls']]
    printed = [row for row in selected if row['printed'] and events[row['event_id']]['measure_index'] in measures]
    owned_ids = {row['control_id'] for row in selected}
    carriers = [n for n in index.elements if 'fing' in n.get('class', '').split()
        and not {'bounding-box', 'content-bounding-box'}.intersection(n.get('class', '').split())
        and n.get('data-id') in owned_ids]
    if ({n.get('data-id') for n in carriers} != {row['control_id'] for row in printed}
            or len(carriers) != len(printed) or any(not _visible(index, n) for n in carriers)):
        raise ValueError('FINGERING_NATIVE_PRINT_MEMBERSHIP')
    groups = [row for row in printed_groups(source, policy)
        if row['printed'] and events[row['event_id']]['measure_index'] in measures]
    receipt = {'policy': policy, 'source_sha256': canonical_sha256(source),
        'engraving_sha256': canonical_sha256(mapping), 'page_no': page,
        'digits': [], 'subsets': [], 'scope': 'ACTUAL_NATIVE_NOTE_AND_STAFF_ANCHORS_CONSERVATIVE_ENVELOPES'}
    margin = mapping['page_layout']['margin_mm'] * index.raster_size[0] / 210

    def current(event):
        layout = next(s for s in layouts if event['measure_index'] in s['measure_numbers'])
        system = next(n for n in index.elements if n.get('class') == 'system'
            and n.get('data-id') == native_ids[layout['system_id']] and _visible(index, n))
        return layout, system

    for row in printed:
        index = _index(ET.tostring(index.root), index.raster_size)
        event = events[row['event_id']]
        layout, system = current(event)
        staff = _staff(index, source, system, event['measure_index'], row['display_staff_id'])
        node = _native_digit(index, source, row, system)
        x, _ = _note(index, row['note_id'], system)
        try:
            chosen = _placement(index, system, node, start=x, end=x, top=staff[3], bottom=staff[4],
                spacing=staff[5], placement=row['placement'], span=False, terminal=False,
                margin=margin, reserve_systems=True, exterior_label=exterior_label)
        except ValueError as exc:
            if str(exc) == 'PIANO_HAND_ANNOTATION_CLEARANCE_CAPACITY':
                raise ValueError('FINGERING_DIGIT_CLEARANCE_CAPACITY') from exc
            raise
        matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
        if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
            raise ValueError('FINGERING_NATIVE_DIGIT_AXIS')
        original = node.get('transform')
        node.set('transform', (original + ' ' if original else '') + f"translate(0,{chosen['dy_px'] / matrix.d:.17g})")
        node.set('data-omr-fingering-control', row['control_id'])
        receipt['digits'].append({'control_id': row['control_id'], 'engraving_system_id': layout['system_id'],
            'original_transform': original, 'final_transform': node.get('transform'), **chosen})
    for row in groups:
        index = _index(ET.tostring(index.root), index.raster_size)
        event = events[row['event_id']]
        layout, system = current(event)
        staff, chosen = _subset_placement(index, source, row, event, system, margin)
        carrier = ET.SubElement(system, SVG + 'g', {'class': GROUP, 'data-id': row['group_id'] + '_subset',
            'data-group-id': row['group_id'], 'data-event-id': row['event_id'],
            'data-note-ids': ' '.join(row['note_ids']), 'data-control-ids': ' '.join(row['control_ids']),
            'data-hand': row['hand'], 'data-side': row['side'], 'data-display-staff-id': row['display_staff_id'],
            'data-staff-source-id': staff[0].get('data-id'), 'data-system-id': system.get('data-id'),
            'data-page-number': str(page), 'data-offset-staff-spaces': str(chosen['offset_staff_spaces']),
            'data-provenance': PROVENANCE})
        matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[system]
        if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0 or abs(matrix.a - matrix.d) > 1e-9:
            raise ValueError('FINGERING_SUBSET_SYSTEM_AXIS')
        inverse = matrix.inverse()
        for role, (a, b) in zip(ROLES, chosen['segments_px'], strict=True):
            a, b = inverse.apply(*a), inverse.apply(*b)
            ET.SubElement(carrier, SVG + 'line', {'class': LINE, 'data-role': role,
                'x1': format(a[0], '.17g'), 'y1': format(a[1], '.17g'),
                'x2': format(b[0], '.17g'), 'y2': format(b[1], '.17g'),
                'stroke': '#000000', 'stroke-width': format(.12 * staff[5] / matrix.a, '.17g'),
                'fill': 'none', 'stroke-linecap': 'butt', 'stroke-linejoin': 'bevel'})
        receipt['subsets'].append({'group_id': row['group_id'], 'engraving_system_id': layout['system_id'], **chosen})
    if printed:
        index = _index(ET.tostring(index.root), index.raster_size)
        index, receipt['system_capacity'] = _reserve_system_capacity(index, source, mapping, original_bounds)
        _assert_clearance(index, source, printed, groups, margin)
    index.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
