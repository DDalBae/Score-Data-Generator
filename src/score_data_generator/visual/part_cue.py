"""Actual native cue carriers with reference ownership and ordinary glyph truth."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import math
from xml.etree import ElementTree as ET

from score_data_generator.geometry.affine import Affine2D
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.mei.part_cue import overlay
from .geometry import envelope_for_shapes, geometry_for_shape
from .semantic_join import source_id, codepoint, nearest_source_id
from .tempo_curve import primitive_sha256


def _require(condition, code):
    if not condition:
        raise ValueError('CUE_' + code)


def _classes(node):
    return set(node.get('class', '').split())


def _actual(index, node):
    return (not {'bounding-box', 'content-bounding-box'}.intersection(_classes(node))
        and not index.in_defs[node])


def _carrier(index, identity, kind):
    nodes = [node for node in index.elements if source_id(node) == identity
        and kind in _classes(node) and _actual(index, node)]
    _require(len(nodes) == 1 and not index.hidden[nodes[0]], 'NATIVE_CARRIER:' + identity)
    return nodes[0]


def staff_metrics(index, node):
    staff = index.ancestor(node, 'staff')
    _require(staff is not None, 'ACTUAL_STAFF_REQUIRED')
    lines = [index.shape_by_element[child] for child in staff
        if child in index.shape_by_element and index.shape_by_element[child].visible]
    _require(len(lines) == 5, 'FIVE_ACTUAL_STAFF_LINES')
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    points = [[frame.apply(*point) for point in line.points] for line in lines]
    _require(all(row and max(p[1] for p in row) - min(p[1] for p in row) < 1e-7 for row in points),
        'HORIZONTAL_STAFF_LINES')
    ys = sorted(sum(p[1] for p in row) / len(row) for row in points)
    space = (ys[-1] - ys[0]) / 4
    _require(space > 0 and all(abs(b - a - space) < 1e-7 for a, b in zip(ys, ys[1:])),
        'UNIFORM_ACTUAL_STAFF_SPACE')
    return staff, lines, space, ys[2]


def validate_carriers(index, source, engraving, page_no):
    """Validate the complete reference namespace before ordinary event joins."""
    source = source.as_mapping() if hasattr(source, 'as_mapping') else source
    plan = overlay(source)
    marked = [node for node in index.elements if _actual(index, node)
        and (node.get('data-cue') == 'true' or node.get('data-type', '').startswith('part-cue'))]
    if plan is None:
        _require(not marked, 'UNREQUESTED_NATIVE_REFERENCE')
        return None
    from score_data_generator.notation.part_cue_overlay import validate_view
    from score_data_generator.notation.score_display import staff_numbers
    validate_view(source)
    page_measures = {n for system in engraving['systems'] if system['page_number'] == page_no
        for n in system['measure_numbers']}
    number = staff_numbers(source)[plan['target_staff_id']]
    actual, event_rows, relations, shapes, window_rows = {}, {}, {}, {}, {}

    def claim(shape, owner):
        _require(shape.visible and (shape.shape_number not in shapes or shapes[shape.shape_number] == owner),
            'PRIMITIVE_REFERENCE_OWNER')
        shapes[shape.shape_number] = owner

    for window in plan['windows']:
        for event in window['events']:
            if event['measure_index'] not in page_measures:
                continue
            identity = event['cue_event_id']
            node = _carrier(index, identity, 'mRest' if event['kind'] == 'mrest' else event['kind'])
            staff, _, _, _ = staff_metrics(index, node)
            layer, measure = index.ancestor(node, 'layer'), index.ancestor(node, 'measure')
            _require(layer is not None and layer.get('data-n') == str(plan['cue_layer_number'])
                and source_id(layer) == f"{window['cue_id']}_m{event['measure_index']:03d}_layer"
                and layer.get('data-type') == 'part-cue' and layer.get('data-corresp') == '#' + window['cue_id']
                and staff.get('data-n') == str(number) and source_id(measure) == event['measure_id']
                and node.get('data-cue') == 'true' and node.get('data-corresp') == '#' + event['donor_event_id'],
                'NATIVE_EVENT_BINDING:' + identity)
            notation = event['notated_duration']
            if event['kind'] != 'mrest':
                _require((int(node.get('data-dur', '0')), int(node.get('data-dots', '0')))
                    == (notation['base'], notation['dots']), 'NATIVE_DURATION')
                duration = Fraction(1, notation['base']) * sum((Fraction(1, 2 ** n)
                    for n in range(notation['dots'] + 1)), Fraction(0))
                _require(duration == Fraction(*event['duration']), 'EXACT_DURATION')
            _require(source_id(index.ancestor(node, 'beam')) == event['cue_beam_id'], 'NATIVE_BEAM_OWNER')
            if event['kind'] == 'note':
                from .semantic_join import _note
                _require(len(event['notes']) == 1 and event['notes'][0]['cue_note_id'] == identity,
                    'SINGLE_NATIVE_NOTE_ALIAS')
                note = event['notes'][0]
                _note(index, node, {**note, 'note_id': identity, 'ottava_octaves': 0})
            owned = index.descendant_shapes(node)
            _require(bool(owned), 'REFERENCE_WITHOUT_INK')
            for shape in owned:
                claim(shape, ('event', identity))
            actual[identity], event_rows[identity], window_rows[identity] = node, event, window
        for relation in window['relations']:
            if not any(identity in actual for identity in relation['event_ids']):
                continue
            identity = relation['cue_relation_id']
            nodes = [node for node in index.elements if source_id(node) == identity
                and relation['kind'] in _classes(node) and _actual(index, node)]
            _require(bool(nodes) and all(not index.hidden[node] for node in nodes), 'RELATION_CARRIER')
            for node in nodes:
                _require(node.get('data-corresp') == '#' + relation['donor_relation_id'], 'RELATION_DONOR')
                if relation['kind'] == 'beam':
                    from .beams import validate_beam_geometry
                    validate_beam_geometry(index, node, relation, {'actual': actual})
                else:
                    _require(node.get('data-startid') == '#' + relation['note_ids'][0]
                        and node.get('data-endid') == '#' + relation['note_ids'][-1]
                        and node.get('data-staff') == str(number)
                        and node.get('data-layer') == str(plan['cue_layer_number']), 'TIE_ENDPOINTS')
                for shape in index.descendant_shapes(node):
                    if shape.shape_number not in shapes:
                        claim(shape, ('relation', identity))
            relations[identity] = (relation, nodes, window)
        if window['start_measure'] in page_measures:
            label = _carrier(index, window['cue_id'] + '_label', 'dir')
            expected = {'data-startid': '#' + window['events'][0]['cue_event_id'],
                'data-staff': str(number), 'data-layer': str(plan['cue_layer_number']),
                'data-place': 'above', 'data-type': 'part-cue-label',
                'data-corresp': '#' + window['donor_part_id']}
            _require(all(label.get(k) == v for k, v in expected.items()), 'LABEL_NATIVE_ATTRIBUTES')
            _require(source_id(index.ancestor(label, 'measure')) == window['events'][0]['measure_id']
                and index.ancestor(label, 'system') is index.ancestor(actual[window['events'][0]['cue_event_id']], 'system'),
                'LABEL_SOURCE_SYSTEM')
            _require([n.get('data-text') for n in label.iter() if 'omr-text-outline' in _classes(n)]
                == [window['label']], 'LABEL_NATIVE_TEXT')
    # Native ledger containers can be siblings of the source note. Their exact
    # data-related identity, never proximity, supplies the reference owner.
    for node in index.elements:
        related = node.get('data-related', '').split()
        identities = [value.removeprefix('#') for value in related]
        owners = set(identities).intersection(actual)
        if not owners:
            continue
        _require(len(owners) == 1 and set(identities) == owners and not index.hidden[node], 'LEDGER_REFERENCE_OWNER')
        identity = next(iter(owners))
        for shape in index.descendant_shapes(node):
            claim(shape, ('event', identity))
    allowed = set(actual) | set(relations) | {window['cue_id'] + '_label' for window in plan['windows']
        if window['start_measure'] in page_measures}
    allowed.update(f"{window['cue_id']}_m{number:03d}_layer" for window in plan['windows']
        for number in range(window['start_measure'], window['end_measure'] + 1) if number in page_measures)
    _require(all(source_id(node) in allowed and not index.hidden[node] for node in marked), 'EXTRA_OR_HIDDEN_CARRIER')
    return {'plan': plan, 'actual': actual, 'events': event_rows, 'relations': relations,
        'shape_owners': shapes, 'windows': window_rows, 'page_measures': page_measures}


def _primitive(index, shape, space, requested, owner, role):
    from .staff_gap_inventory import _record
    record = _record(index, shape, owner, role)
    result = {'source_shape_number': shape.shape_number, 'source_node_number': shape.node_number,
        'primitive_sha256': primitive_sha256(shape.element), 'geometry': geometry_for_shape(index, shape),
        'evidence': record, 'role': role}
    cp = codepoint(shape.element)
    if cp:
        matrix = Affine2D(*record['raster_matrix'])
        columns = math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d)
        observed = columns[0] * 250 / space
        _require(abs(columns[0] - columns[1]) <= 1e-7 and abs(matrix.a * matrix.c + matrix.b * matrix.d) <= 1e-7
            and abs(observed - requested) <= 1e-7, 'ACTUAL_GLYPH_SCALE')
        result.update(codepoint=cp, definition_id=record['vector_components'][0].get('definition_id'),
            actual_matrix=record['raster_matrix'], glyph_scale={'requested': requested, 'observed': observed,
                'staff_space_px': space, 'normal_units_per_staff_space': 250,
                'basis': 'ACTUAL_NATIVE_GLYPH_MATRIX_AND_STAFF_LINES'})
    elif index.ancestor(shape.element, 'dots') is not None:
        element = shape.element
        _require(element.tag.rsplit('}', 1)[-1] in {'ellipse', 'circle'}, 'DOT_LITERAL_KIND')
        matrix = Affine2D(*record['raster_matrix'])
        rx, ry = (float(element.get(key, element.get('r', 'nan'))) for key in ('rx', 'ry'))
        scale = math.hypot(matrix.a, matrix.b)
        observed = 2 * rx * scale / (.4 * space)
        tolerance = scale / (.4 * space)
        _require(rx > 0 and rx == ry and abs(observed - requested) <= tolerance + 1e-7, 'ACTUAL_DOT_SCALE')
        result['dot_scale'] = {'requested': requested, 'observed': observed, 'tolerance': tolerance,
            'normal_diameter_staff_spaces': .4, 'basis': 'ACTUAL_CIRCLE_RADIUS_NATIVE_HALF_UNIT_ROUNDING'}
    return result


def bind_cues(index, source, engraving, page_no, owner, visual, alignment, joined, *, compact=False):
    if joined is None:
        return
    from .extraction import _classify
    from .ontology import ontology_id
    from .ownership import projected_staff_fields
    plan = joined['plan']
    shape_by_number = {shape.shape_number: shape for shape in index.shapes}
    primitives, rows = {}, []
    event_fields = {}
    for identity, event in joined['events'].items():
        window = joined['windows'][identity]
        event_fields[identity] = {'cue_id': window['cue_id'], 'cue_event_id': identity,
            'cue_note_id': event['notes'][0]['cue_note_id'] if event['notes'] else None,
            'donor_part_id': window['donor_part_id'], 'donor_voice_id': window['donor_voice_id'],
            'donor_event_id': event['donor_event_id'],
            'donor_note_id': event['notes'][0]['donor_note_id'] if event['notes'] else None}
    for number, (kind, identity) in joined['shape_owners'].items():
        shape = shape_by_number[number]
        relation_id = None
        if kind == 'event':
            node = joined['actual'][identity]
            fields = event_fields[identity]
        else:
            relation, nodes, window = joined['relations'][identity]
            node = next(node for node in nodes if shape in index.descendant_shapes(node))
            fields = {'cue_id': window['cue_id'], 'cue_event_id': None, 'cue_note_id': None,
                'donor_part_id': window['donor_part_id'], 'donor_voice_id': window['donor_voice_id'],
                'donor_event_id': None, 'donor_note_id': None, 'donor_relation_id': relation['donor_relation_id']}
            relation_id = identity
        staff_node = node if kind == 'event' else joined['actual'][relation['event_ids'][0]]
        _, _, space, _ = staff_metrics(index, staff_node)
        name = _classify(index, shape)
        physical = {**owner(node), **projected_staff_fields(source, plan['target_staff_id']),
            'display_staff_id': plan['target_staff_id'],
            'target_part_id': plan['target_part_id'], 'owner_kind': 'printed_reference', **fields}
        primitive = _primitive(index, shape, space, plan['cue_scale'], physical, name)
        primitives[number] = primitive
        visual_id = f"{physical['page_id']}.visual_{number:05d}"
        relation_ids = [relation_id] if relation_id else ([joined['events'][identity]['cue_beam_id']]
            if joined['events'][identity]['cue_beam_id'] else [])
        object_row = {'visual_id': visual_id, 'ontology_id': ontology_id(name), 'class_key': name,
            'source_svg_id': identity, 'source_shape_number': number, 'source_node_number': shape.node_number,
            'geometry': primitive['geometry'], 'visibility': 'VISIBLE', 'semantic_event_ids': [], 'tone_ids': [],
            'relation_ids': relation_ids, 'state_id': None, **physical}
        if compact:
            parent = index.parents.get(shape.element)
            object_row.update(source_parent_class=parent.get('class', '') if parent is not None else '',
                native_obstacle_owner_id=nearest_source_id(index, shape.element),
                primitive_sha256=sha256(ET.tostring(shape.element, encoding='utf-8')).hexdigest())
        if 'notation_controls' in source:
            object_row.update(notation_role=('local_accidental' if index.ancestor(shape.element, 'accid') is not None
                else 'augmentation_dot' if name == 'augmentation_dot' else 'unspecified'), notation_feature_keys=[])
        visual['objects'].append(object_row)
        alignment['links'].append({'visual_id': visual_id, 'source_svg_id': identity,
            'event_ids': [], 'note_ids': [], 'relation_ids': relation_ids, 'state_id': None,
            'ownership_validation': 'PASSED', **physical})
    for window in plan['windows']:
        local = [event for event in window['events'] if event['cue_event_id'] in joined['actual']]
        if not local:
            continue
        row = {**deepcopy(window), **{key: plan[key] for key in ('source_score_id', 'source_semantic_sha256',
            'view_id', 'target_part_id', 'target_staff_id', 'target_voice_id', 'cue_layer_number', 'cue_scale', 'role')},
            'events': [], 'relations': [], 'labels': []}
        for event in local:
            identity = event['cue_event_id']
            node = joined['actual'][identity]
            numbers = [n for n, value in joined['shape_owners'].items() if value == ('event', identity)]
            shapes = [shape_by_number[n] for n in numbers]
            fragment = {'fragment_id': f"{owner(node)['system_id']}.{identity}.cue", 'source_svg_id': identity,
                **owner(node), 'display_staff_id': plan['target_staff_id'], 'target_part_id': plan['target_part_id'],
                **event_fields[identity], 'shape_numbers': numbers, 'primitives': [primitives[n] for n in numbers],
                'geometry': envelope_for_shapes(index, shapes), 'notes': [],
                'native_attributes': dict(node.attrib), 'native_layer_number': plan['cue_layer_number'],
                'native_staff_number': int(index.ancestor(node, 'staff').get('data-n'))}
            if event['notes']:
                heads = [shape for shape in shapes if _classify(index, shape).startswith('notehead_')]
                _require(len(heads) == 1, 'ONE_ACTUAL_HEAD_PER_REFERENCE')
                shape = heads[0]
                box = primitives[shape.shape_number]['geometry']['bbox_xyxy']
                fragment['notes'].append({'cue_note_id': identity, 'donor_note_id': event['notes'][0]['donor_note_id'],
                    'visual_id': f"{owner(node)['page_id']}.visual_{shape.shape_number:05d}",
                    'shape_number': shape.shape_number, 'center_px': [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2],
                    'glyph_scale': primitives[shape.shape_number]['glyph_scale']})
            row['events'].append({**deepcopy(event), 'fragments': [fragment]})
        for relation in window['relations']:
            matched = joined['relations'].get(relation['cue_relation_id'])
            if matched is None:
                continue
            fragments = []
            for ordinal, node in enumerate(matched[1]):
                numbers = [shape.shape_number for shape in index.descendant_shapes(node)
                    if joined['shape_owners'].get(shape.shape_number) == ('relation', relation['cue_relation_id'])]
                fragments.append({'fragment_id': f"{owner(node)['system_id']}.{relation['cue_relation_id']}.{ordinal}",
                    'source_svg_id': relation['cue_relation_id'], **owner(node),
                    **projected_staff_fields(source, plan['target_staff_id']),
                    'display_staff_id': plan['target_staff_id'], 'shape_numbers': numbers,
                    'primitives': [primitives[n] for n in numbers],
                    'geometry': envelope_for_shapes(index, [shape_by_number[n] for n in numbers])})
            row['relations'].append({**deepcopy(relation), 'fragments': fragments})
        if window['start_measure'] in joined['page_measures']:
            labels = [region for region in visual['text_regions'] if region.get('source_svg_id') == window['cue_id'] + '_label']
            _require(len(labels) == 1 and labels[0]['text'] == window['label']
                and labels[0]['font_source'] == 'verified_bundle_Liberation_css', 'DONOR_LABEL')
            labels[0].update(owner_kind='printed_reference', cue_id=window['cue_id'],
                donor_part_id=window['donor_part_id'], target_part_id=plan['target_part_id'],
                display_staff_id=plan['target_staff_id'])
            node = _carrier(index, window['cue_id'] + '_label', 'dir')
            _, _, space, _ = staff_metrics(index, joined['actual'][window['events'][0]['cue_event_id']])
            # Donor text uses the normal qualified text face. Its literal path
            # evidence proves visibility and geometry, not musical glyph scale.
            labels[0]['primitives'] = [_primitive(index, s, space, plan['cue_scale'],
                {'cue_id': window['cue_id'], 'donor_part_id': window['donor_part_id']}, 'donor_label')
                for s in index.descendant_shapes(node)]
            row['labels'] = [deepcopy(labels[0])]
        rows.append(row)
    visual['cues'] = alignment['cues'] = rows
    visual['cue_obstacles'] = alignment['cue_obstacles'] = validate_clearance(index, source, engraving, joined, visual)


def validate_clearance(index, source, engraving, joined, visual):
    """Actual cue ink must clear original music; source staff/ledger contacts remain explicit."""
    from score_data_generator.geometry.spacing_vector import pieces_from_evidence
    from .staff_gap_inventory import _record
    plan = joined['plan']
    cue_numbers = set(joined['shape_owners'])
    label_owners = {s.shape_number: w['cue_id'] for w in plan['windows'] if w['start_measure'] in joined['page_measures']
        for s in index.descendant_shapes(_carrier(index, w['cue_id'] + '_label', 'dir'))}
    label_numbers = set(label_owners)
    if not cue_numbers:
        return []
    first = next(iter(joined['actual'].values()))
    _, _, space, _ = staff_metrics(index, first)
    shapes = {s.shape_number: s for s in index.shapes if s.visible and s.bbox is not None}
    targets = cue_numbers | label_numbers
    target_boxes = [geometry_for_shape(index, shapes[n])['bbox_xyxy'] for n in sorted(targets)]
    # The four-thousandth-pixel band covers two independent 0.002 px
    # conservative contour approximations. Membership can be reconstructed
    # from ordinary object/region envelopes before replaying literal vectors.
    def candidate(box):
        return any(max(box[0], b[0]) < min(box[2], b[2]) + .004
            and max(box[1], b[1]) < min(box[3], b[3]) + .004 for b in target_boxes)
    owners, full_size_rests = {}, set()
    rest_ids = {identity for window in plan['windows'] for identity in window['target_rest_event_ids']}
    for obj in visual['objects']:
        original_rest = bool(rest_ids.intersection(obj.get('semantic_event_ids', ())))
        if obj.get('owner_kind') != 'printed_reference' and (original_rest or candidate(obj['geometry']['bbox_xyxy'])):
            owners[obj['source_shape_number']] = {'visual_id': obj['visual_id'], 'source_svg_id': obj.get('source_svg_id')}
            if original_rest:
                full_size_rests.add(obj['source_shape_number'])
    for region in visual['text_regions']:
        if region.get('owner_kind') != 'printed_reference' and candidate(region['geometry']['bbox_xyxy']):
            for number in region['source_shape_numbers']:
                owners[number] = {'region_id': region['region_id'], 'source_svg_id': region.get('source_svg_id')}
    ordinary = set(owners)
    pieces, obstacles = {}, []
    for number in sorted(targets | ordinary):
        shape = shapes[number]
        record = _record(index, shape, owners.get(number, {}), 'cue_clearance')
        geometry = geometry_for_shape(index, shape)
        pieces[number] = [row['bbox_xyxy'] for row in pieces_from_evidence(record, strip_width_px=space / 4)]
        if number in ordinary:
            obstacles.append({'source_shape_number': number, 'source_node_number': shape.node_number,
                'primitive_sha256': primitive_sha256(shape.element), 'geometry': geometry, 'evidence': record})
            if number in full_size_rests and codepoint(shape.element):
                measured = _primitive(index, shape, space, 1., owners[number], 'original_rest')
                obstacles[-1]['full_size_rest_scale'] = measured['glyph_scale']
    staff_lines = {n for n in ordinary if index.parents.get(shapes[n].element) is not None
        and 'staff' in _classes(index.parents[shapes[n].element])}
    # The projected view is one target staff. Only its own actual five-line
    # primitives are intentional reference contacts; no other symbols are exempt.
    target_staff_number = str(next(s['number'] for s in source['staves'] if s['staff_id'] == plan['target_staff_id']))
    allowed_lines = {n for n in staff_lines if index.parents[shapes[n].element].get('data-n') == target_staff_number}
    for number in cue_numbers:
        own_system = index.ancestor(shapes[number].element, 'system')
        own_lines = {n for n in allowed_lines if index.ancestor(shapes[n].element, 'system') is own_system}
        for other in ordinary - own_lines:
            _require(not any(_overlap(a, b) for a in pieces[number] for b in pieces[other]),
                f'ORIGINAL_MUSIC_CLEARANCE:{number}:{other}')
    for number in label_numbers:
        same_label = {n for n, identity in label_owners.items() if identity == label_owners[number]}
        for other in (targets | ordinary) - same_label:
            _require(not any(_overlap(a, b) for a in pieces[number] for b in pieces[other]),
                f'DONOR_LABEL_CLEARANCE:{number}:{other}')
    page = engraving['page_layout']
    page_height_mm = 297 if page['page_format'] == 'A4_portrait' else 420
    margin = page['margin_mm'] * index.raster_size[1] / page_height_mm
    for number in cue_numbers | label_numbers:
        _require(all(b[0] >= margin - .002 and b[1] >= margin - .002
            and b[2] <= index.raster_size[0] - margin + .002
            and b[3] <= index.raster_size[1] - margin + .002 for b in pieces[number]), 'PRINTABLE_PAGE_CLEARANCE')
    return obstacles


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) - 1e-7 and max(a[1], b[1]) < min(a[3], b[3]) - 1e-7
