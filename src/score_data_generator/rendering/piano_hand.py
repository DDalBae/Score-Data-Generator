"""Bounded source-owned hand brackets over native note and staff geometry.

Runs before common layout receipts.  System-local coordinates follow every
subsequent system translation; full raw/final replay and final readers remain
the authorities for resulting geometry and clearance.
"""
import json
import math
from statistics import median
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.mei.piano_hand import printed_labels
from score_data_generator.notation.piano_hand_plan import selected, print_policy, fragment_specs
from score_data_generator.visual.geometry import envelope_for_shapes, geometry_for_shape
from score_data_generator.visual.ontology import GLYPHS
from score_data_generator.visual.semantic_join import codepoint
from .page_centering import _index, _page

SVG = '{http://www.w3.org/2000/svg}'
GROUP = 'omr-piano-hand-fragment'
LINE = 'omr-piano-hand-bracket'
RECEIPT = 'data-omr-piano-hands'
PROVENANCE = 'SOURCE_BOUND_RENDERER_FINALIZER'
SHIFTS = tuple(n / 2 for n in range(9))


def _box(index, node):
    return envelope_for_shapes(index, index.descendant_shapes(node))['bbox_xyxy']


def _visible(index, node):
    return not index.hidden[node] and not index.in_defs[node] and not {
        'bounding-box', 'content-bounding-box'}.intersection(node.get('class', '').split())


def _note(index, identity, system):
    nodes = [n for n in index.source_instances(identity) if n.get('class') == 'note' and _visible(index, n)]
    if len(nodes) != 1 or index.ancestor(nodes[0], 'system') is not system:
        raise ValueError('PIANO_HAND_ACTUAL_NOTE_OWNER')
    shapes = [s for s in index.descendant_shapes(nodes[0])
        if s.visible and GLYPHS.get(codepoint(s.element), '').startswith('notehead_')]
    if len(shapes) != 1:
        raise ValueError('PIANO_HAND_ACTUAL_NOTEHEAD')
    box = geometry_for_shape(index, shapes[0])['bbox_xyxy']
    return (box[0] + box[2]) / 2, box


def _staff(index, source, system, measure, staff_id):
    number = next(s['number'] for s in source['staves'] if s['staff_id'] == staff_id)
    measures = [n for n in system.iter() if n.get('class') == 'measure'
        and n.get('data-n') == str(measure) and _visible(index, n)]
    if len(measures) != 1:
        raise ValueError('PIANO_HAND_ACTUAL_STAFF_MEASURE')
    staves = [n for n in measures[0] if n.get('class') == 'staff' and n.get('data-n') == str(number)]
    if len(staves) != 1:
        raise ValueError('PIANO_HAND_ACTUAL_STAFF')
    node = staves[0]
    shapes = [s for s in index.descendant_shapes(node) if index.parents[s.element] is node and s.visible]
    if len(shapes) != 5:
        raise ValueError('PIANO_HAND_FIVE_STAFF_LINES')
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    points = [[frame.apply(*p) for p in shape.points] for shape in shapes]
    if any(len(row) < 2 or max(p[1] for p in row) - min(p[1] for p in row) > 1e-6 for row in points):
        raise ValueError('PIANO_HAND_HORIZONTAL_STAFF')
    ys = sorted(row[0][1] for row in points)
    spacing = median(b - a for a, b in zip(ys, ys[1:]))
    left = [min(p[0] for p in row) for row in points]
    right = [max(p[0] for p in row) for row in points]
    if spacing <= 0 or max(left) - min(left) > 1e-6 or max(right) - min(right) > 1e-6:
        raise ValueError('PIANO_HAND_STAFF_EDGE')
    return node, left[0], right[0], ys[0], ys[-1], spacing


def _label(index, row, source, system):
    nodes = [n for n in index.source_instances(row['carrier_id'])
        if 'dir' in n.get('class', '').split() and _visible(index, n)]
    if len(nodes) != 1 or index.ancestor(nodes[0], 'system') is not system:
        raise ValueError('PIANO_HAND_NATIVE_LABEL_OWNER')
    node = nodes[0]
    event = next(e for e in source['events'] if any(n['note_id'] == row['note_id'] for n in e.get('notes', ())))
    staff = next(s for s in source['staves'] if s['staff_id'] == event['display_staff_id'])
    voice = next(v for v in source['voices'] if v['voice_id'] == event['voice_id'])
    attrs = {'data-startid': '#' + row['note_id'], 'data-staff': str(staff['number']),
        'data-layer': str(voice['number']), 'data-place': row['placement'],
        'data-corresp': '#' + row['group_id'],
        'data-type': 'piano-hand-return' if row['is_return'] else 'piano-hand'}
    if any(node.get(k) != v for k, v in attrs.items()):
        raise ValueError('PIANO_HAND_NATIVE_LABEL_ATTRIBUTES')
    texts = [n.get('data-text') for n in node.iter() if 'omr-text-outline' in n.get('class', '').split()]
    if texts != [row['text']]:
        raise ValueError('PIANO_HAND_NATIVE_LABEL_TEXT')
    return node


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _line_box(a, b, width):
    return [min(a[0], b[0]) - width / 2, min(a[1], b[1]) - width / 2,
        max(a[0], b[0]) + width / 2, max(a[1], b[1]) + width / 2]


def _placement(index, system, label_node, *, start, end, top, bottom, spacing,
               placement, span, terminal, margin, reserve_systems=False,
               exterior_label=False):
    """First passing finite vertical candidate, against actual primitive envelopes."""
    direction = -1 if placement == 'above' else 1
    original = _box(index, label_node) if label_node is not None else None
    own = {s.shape_number for s in index.descendant_shapes(label_node)} if label_node is not None else set()
    obstacle_shapes = [s for s in index.shapes
        if s.visible and s.bbox is not None and s.shape_number not in own]
    continuation = reserve_systems and label_node is None and span
    if reserve_systems:
        # Other systems move as complete units in the shared capacity stage.
        # This stage reserves a lane against the actual ink of its own system.
        obstacle_shapes = [s for s in obstacle_shapes if index.ancestor(s.element, 'system') is system]
    obstacles = [geometry_for_shape(index, s)['bbox_xyxy'] for s in obstacle_shapes]
    width, height = index.raster_size
    edge = top if placement == 'above' else bottom
    base_y = edge + direction * .75 * spacing
    lane = {}
    if continuation:
        half_stroke = .12 * (1 + math.sqrt(2)) * spacing / 2
        overlapping = [(shape, box) for shape, box in zip(obstacle_shapes, obstacles, strict=True)
            if box[0] < end + half_stroke and box[2] > start - half_stroke]
        if not overlapping:
            raise ValueError('PIANO_HAND_CONTINUATION_ACTUAL_ENVELOPE')
        envelope_edge = (min(box[1] for _, box in overlapping) if direction < 0
            else max(box[3] for _, box in overlapping))
        clearance = (.35 + (.45 if terminal else 0)) * spacing + half_stroke
        exterior = envelope_edge + direction * clearance
        base_y = min(base_y, exterior) if direction < 0 else max(base_y, exterior)
        lane = {'placement_basis': 'ACTUAL_SYSTEM_ENVELOPE_CONTINUATION',
            'continuation_lane_base_px': base_y, 'continuation_envelope_edge_px': envelope_edge,
            'continuation_clearance_px': clearance,
            'continuation_obstacle_shape_numbers': [shape.shape_number for shape, _ in overlapping]}
    if exterior_label and (original is None or span or not reserve_systems):
        raise ValueError('PIANO_LABEL_EXTERIOR_SCOPE')

    def candidates():
        yield from ((spaces, direction * spaces * spacing, {}) for spaces in SHIFTS)
        if not exterior_label:
            return
        # A selected engraving may lengthen the owning stem beyond the legacy
        # digit lane. Retain those first candidates, then reserve a lane outside
        # actual horizontally overlapping system ink, never by a fixed pixel
        # offset or by relaxing the final collision/capacity checks.
        overlapping = [(shape, box) for shape, box in zip(obstacle_shapes, obstacles, strict=True)
            if box[0] < original[2] and box[2] > original[0]]
        if not overlapping:
            raise ValueError('PIANO_LABEL_EXTERIOR_ENVELOPE')
        clearance = .5 * spacing
        # Consider the nearest exterior of each real obstacle in order. Do not
        # jump across an opposite staff if an inter-staff lane is already clear.
        boundaries = sorted({edge, *(box[1] if direction < 0 else box[3]
            for _, box in overlapping)}, reverse=direction < 0)
        for boundary in boundaries:
            base = boundary + direction * clearance - (original[3] if direction < 0 else original[1])
            if direction * base <= SHIFTS[-1] * spacing:
                continue
            basis = {'placement_basis': 'ACTUAL_SYSTEM_OBSTACLE_LABEL',
                'label_envelope_edge_px': boundary, 'label_lane_base_dy_px': base,
                'label_clearance_px': clearance,
                'label_obstacle_shape_numbers': [shape.shape_number for shape, _ in overlapping]}
            yield 0., base, basis
    for spaces, dy, label_basis in candidates():
        box = [original[0], original[1] + dy, original[2], original[3] + dy] if original is not None else None
        y = (box[1] + box[3]) / 2 if box is not None else base_y + dy
        if box is not None and (box[3] > edge - .5 * spacing if direction < 0 else box[1] < edge + .5 * spacing):
            continue
        line_start = max(start, box[2] + .35 * spacing) if box is not None else start
        segments = []
        if span:
            if end <= line_start:
                continue
            segments.append(([line_start, y], [end, y]))
            if terminal:
                segments.append(([end, y], [end, y - direction * .45 * spacing]))
        # SvgIndex first bounds degenerate line extents by the actual stroke;
        # geometry_for_shape then adds its common Frobenius stroke bound.
        boxes = ([box] if box is not None else []) + [
            _line_box(a, b, .12 * (1 + math.sqrt(2)) * spacing) for a, b in segments]
        if any(b[0] < margin or b[2] > width - margin
                or not reserve_systems and (b[1] < margin or b[3] > height - margin) for b in boxes):
            continue
        if any(_overlap(a, b) for a in boxes for b in obstacles):
            continue
        return {'shift_staff_spaces': spaces, 'dy_px': dy, 'original_bbox_px': original,
            'label_bbox_px': box, 'segments_px': segments, 'staff_space_px': spacing, **lane, **label_basis}
    raise ValueError('PIANO_HAND_ANNOTATION_CLEARANCE_CAPACITY')


def _move_label(index, node, row, placement):
    if node is None:
        return
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[node]
    if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.d <= 0:
        raise ValueError('PIANO_HAND_LABEL_AXIS')
    original = node.get('transform')
    node.set('transform', (original + ' ' if original else '') + f"translate(0,{placement['dy_px'] / matrix.d:.17g})")
    node.set('data-omr-piano-hand-group', row['group_id'])
    node.set('data-omr-piano-hand-return', str(row['is_return']).lower())


def _reserve_system_capacity(index, source, engraving, original_bounds):
    """Reserve actual added ink through the established whole-system packer."""
    from .compact_text_lanes import _capacity, _systems, _layouts, _staff_metrics, _transform
    systems = _systems(index, engraving, source=source)
    rows = [{'harmonies': [], 'dy_px': 0.,
        'staff_space_px': _staff_metrics(index, node, layout['measure_numbers'][0])[2]}
        for node, layout in zip(systems, _layouts(index, engraving, source=source), strict=True)]
    try:
        shifts = _capacity(index, systems, rows, [], engraving, preserve_actual_input=True,
            original_system_bounds=original_bounds)
    except ValueError as exc:
        if str(exc) == 'COMPACT_TEXT_PAGE_CAPACITY' and any(
                key in engraving['page_layout'] for key in ('document_context', 'fit_policy')):
            from .layout_capacity import PageCapacityRejected
            raise PageCapacityRejected() from exc
        raise
    for node, row in zip(systems, shifts, strict=True):
        if row['dy_px']:
            node.set('transform', _transform(row))
        row['final_transform'] = node.get('transform')
    final = _index(ET.tostring(index.root), index.raster_size)
    final_systems = _systems(final, engraving, source=source)
    return final, {'policy_id': 'shared-system-page-capacity-v1',
        'original_system_bounds_px': original_bounds, 'systems': shifts,
        'final_system_bounds_px': {n.get('data-id'): _box(final, n) for n in final_systems}}


def _assert_reserved_clearance(index, margin):
    """Added ink must fit after reservation; final readers check again later."""
    shapes = [s for s in index.shapes if s.visible and s.bbox is not None]
    obstacles = {s.shape_number: geometry_for_shape(index, s)['bbox_xyxy'] for s in shapes}
    labels = {n.get('data-id'): n for n in index.elements if 'dir' in n.get('class', '').split()
        and _visible(index, n) and n.get('data-omr-piano-hand-group') is not None}
    owned = []
    for node in index.elements:
        if node.get('class') != GROUP:
            continue
        nodes = [node]
        if node.get('data-begins') == 'true':
            label = labels.get(node.get('data-group-id'))
            if label is None:
                raise ValueError('PIANO_HAND_RESERVED_START_LABEL')
            nodes.append(label)
        owned.append(nodes)
    owned.extend([node] for node in labels.values() if node.get('data-omr-piano-hand-return') == 'true')
    width, height = index.raster_size
    for nodes in owned:
        own = {s.shape_number for n in nodes for s in index.descendant_shapes(n)}
        boxes = [geometry_for_shape(index, s)['bbox_xyxy'] for s in index.descendant_shapes(nodes[0])]
        if 'dir' in nodes[0].get('class', '').split():
            boxes = [_box(index, nodes[0])]
        boxes.extend(_box(index, n) for n in nodes[1:])
        if any(b[0] < margin - 1e-6 or b[1] < margin - 1e-6
                or b[2] > width - margin + 1e-6 or b[3] > height - margin + 1e-6 for b in boxes):
            raise ValueError('PIANO_HAND_RESERVED_PAGE_CLEARANCE')
        if any(_overlap(box, other) for box in boxes for number, other in obstacles.items() if number not in own):
            raise ValueError('PIANO_HAND_RESERVED_OBSTACLE_CLEARANCE')


def finalize_piano_hands(payload, score, engraving, raster_size=None):
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    if not selected(source):
        return payload
    policy = print_policy(source, mapping.get('page_layout', {}).get('piano_hands'))
    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError('PIANO_HAND_FINALIZER_REQUIRES_ORIGINAL_STAGE')
    page = _page(index, mapping, source=source)
    layouts = [s for s in mapping['systems'] if s['page_number'] == page]
    systems = [n for n in index.elements if n.get('class') == 'system' and _visible(index, n)]
    if len(layouts) != len(systems):
        raise ValueError('PIANO_HAND_SYSTEM_COUNT')
    native_ids = {layout['system_id']: node.get('data-id') for layout, node in zip(layouts, systems, strict=True)}
    original_bounds = {node.get('data-id'): _box(index, node) for node in systems}
    groups = {g['group_id']: g for g in source['piano_hand_plan']['groups']}
    events = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    labels = printed_labels(source, mapping.get('page_layout', {}).get('piano_hands'))
    specs = [s for s in fragment_specs(source, mapping) if s['layout']['page_number'] == page]
    wanted = {r['carrier_id'] for r in labels if events[r['note_id']]['measure_index'] in {
        n for layout in layouts for n in layout['measure_numbers']}}
    carrier_ids = {g['group_id'] + suffix for g in groups.values() for suffix in ('', '_return')}
    actual = {n.get('data-id') for n in index.elements if 'dir' in n.get('class', '').split()
        and not {'bounding-box', 'content-bounding-box'}.intersection(n.get('class', '').split())
        and n.get('data-id') in carrier_ids}
    if actual != wanted:
        raise ValueError('PIANO_HAND_NATIVE_LABEL_MEMBERSHIP')
    receipt = {'policy': policy, 'source_sha256': canonical_sha256(source),
        'engraving_sha256': canonical_sha256(mapping), 'page_no': page, 'fragments': [], 'returns': [],
        'scope': 'ACTUAL_NATIVE_NOTE_AND_STAFF_ANCHORS_CONSERVATIVE_ENVELOPES'}
    if policy['show']:
        margin = mapping['page_layout']['margin_mm'] * index.raster_size[0] / 210
        reserve_systems = any(not spec['begins'] and groups[spec['group_id']]['kind'] == 'span' for spec in specs)
        for spec in specs:
            index = _index(ET.tostring(index.root), index.raster_size)
            layout = spec['layout']
            system = next(n for n in index.elements if n.get('class') == 'system'
                and n.get('data-id') == native_ids[layout['system_id']] and _visible(index, n))
            group = groups[spec['group_id']]
            first_note = spec['note_ids'][0] if spec['note_ids'] else group['start_note_id']
            staff_id = events[first_note]['display_staff_id']
            first = _staff(index, source, system, min(layout['measure_numbers']), staff_id)
            last = _staff(index, source, system, max(layout['measure_numbers']), staff_id)
            point = group['kind'] == 'point'
            # Continuation ink ends inside the measured staff boundary so its
            # full stroke envelope stays printable. Source interval is exact.
            x0 = _note(index, group['start_note_id'], system)[0] if spec['begins'] else first[1] + .25 * first[5]
            endpoint = group['start_note_id'] if point else group['end_note_id']
            x1 = _note(index, endpoint, system)[0] if spec['ends'] else last[2] - .25 * last[5]
            label_row = next((r for r in labels if r['carrier_id'] == group['group_id']), None) if spec['begins'] else None
            label_node = _label(index, label_row, source, system) if label_row is not None else None
            chosen = _placement(index, system, label_node, start=x0, end=x1,
                top=first[3], bottom=first[4], spacing=first[5], placement=group['placement'],
                span=not point, terminal=spec['ends'], margin=margin,
                reserve_systems=reserve_systems)
            _move_label(index, label_node, label_row, chosen)
            attrs = {'class': GROUP, 'data-id': f"{group['group_id']}_p{page:03d}_f{spec['fragment_index']:03d}",
                'data-group-id': group['group_id'], 'data-page-number': str(page),
                'data-system-id': native_ids[layout['system_id']], 'data-fragment-index': str(spec['fragment_index']),
                'data-begins': str(spec['begins']).lower(), 'data-ends': str(spec['ends']).lower(),
                'data-display-staff-id': staff_id, 'data-start': json.dumps(spec['start'], separators=(',', ':')),
                'data-end': json.dumps(spec['end'], separators=(',', ':')),
                'data-start-anchor-kind': 'note' if spec['begins'] else 'staff_start',
                'data-end-anchor-kind': 'note' if spec['ends'] else 'staff_end',
                'data-start-anchor-id': group['start_note_id'] if spec['begins'] else first[0].get('data-id'),
                'data-end-anchor-id': endpoint if spec['ends'] else last[0].get('data-id'),
                'data-provenance': PROVENANCE}
            carrier = ET.SubElement(system, SVG + 'g', attrs)
            matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[system]
            if abs(matrix.b) > 1e-9 or abs(matrix.c) > 1e-9 or matrix.a <= 0:
                raise ValueError('PIANO_HAND_SYSTEM_AXIS')
            inverse = matrix.inverse()
            for ordinal, (a, b) in enumerate(chosen['segments_px']):
                a, b = inverse.apply(*a), inverse.apply(*b)
                ET.SubElement(carrier, SVG + 'line', {'class': LINE,
                    'data-role': 'horizontal' if ordinal == 0 else 'terminal_hook',
                    'x1': format(a[0], '.17g'), 'y1': format(a[1], '.17g'),
                    'x2': format(b[0], '.17g'), 'y2': format(b[1], '.17g'),
                    'stroke': '#000000', 'stroke-width': format(.12 * first[5] / matrix.a, '.17g'),
                    'fill': 'none', 'stroke-linecap': 'butt', 'stroke-linejoin': 'bevel'})
            receipt['fragments'].append({'group_id': group['group_id'], 'fragment_index': spec['fragment_index'],
                'engraving_system_id': layout['system_id'], **chosen})
        for row in labels:
            if not row['is_return'] or row['carrier_id'] not in wanted:
                continue
            index = _index(ET.tostring(index.root), index.raster_size)
            event = events[row['note_id']]
            layout = next(s for s in layouts if event['measure_index'] in s['measure_numbers'])
            system = next(n for n in index.elements if n.get('class') == 'system'
                and n.get('data-id') == native_ids[layout['system_id']] and _visible(index, n))
            staff = _staff(index, source, system, event['measure_index'], event['display_staff_id'])
            label_node = _label(index, row, source, system)
            x, _ = _note(index, row['note_id'], system)
            chosen = _placement(index, system, label_node, start=x, end=x, top=staff[3], bottom=staff[4],
                spacing=staff[5], placement=row['placement'], span=False, terminal=False, margin=margin,
                reserve_systems=reserve_systems)
            _move_label(index, label_node, row, chosen)
            receipt['returns'].append({'carrier_id': row['carrier_id'], **chosen})
        if reserve_systems:
            index = _index(ET.tostring(index.root), index.raster_size)
            index, receipt['system_capacity'] = _reserve_system_capacity(index, source, mapping, original_bounds)
            _assert_reserved_clearance(index, margin)
    index.root.set(RECEIPT, json.dumps(receipt, sort_keys=True, separators=(',', ':')))
    return ET.tostring(index.root, encoding='utf-8', xml_declaration=True)
