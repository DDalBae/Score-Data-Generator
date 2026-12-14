"""Portable final cue primitive, staff, label and capture joins."""
from dataclasses import replace
from math import hypot, isfinite

from .contract import canonical_digest, require
from .part_cue_overlay import POLICY, selected, _active
from .primitive_transport import PrimitiveTransport


def _marked(row):
    return row.get('owner_kind') == 'printed_reference' or any(k in row for k in ('cue_id', 'cue_event_id', 'cue_note_id'))


def _index(rows, key, code):
    require(type(rows) is list and all(type(r) is dict and type(r.get(key)) is str and r[key] for r in rows), code)
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), code)
    return result


def _box(geometry):
    value = geometry.get('bbox_xyxy')
    require(geometry.get('kind') != 'NOT_COMPUTED' and geometry.get('frame') == 'CLEAN_PX'
        and type(value) is list and len(value) == 4 and all(type(n) in (int, float) and isfinite(n) for n in value)
        and value[0] < value[2] and value[1] < value[3], 'CUE_ACTUAL_GEOMETRY')
    return value


def _close(a, b, tolerance=1e-7):
    return len(a) == len(b) and all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=True))


def _scale_receipt(actual, expected, computed, code):
    """Allow arithmetic roundoff only in independently recomputed measurements."""
    require(type(actual) is dict and set(actual) == set(expected)
        and all(type(actual[k]) in (int, float) and isfinite(actual[k])
            and isfinite(expected[k]) and abs(actual[k] - expected[k]) <= 1e-7 for k in computed)
        and all(type(actual[k]) is type(value) and actual[k] == value
            for k, value in expected.items() if k not in computed), code)


def _space(visual, surface, fragment):
    rows = [o for o in visual['objects'] if o['class_key'] == 'staff_line'
        and o.get('system_id') == fragment['system_id'] and o.get('display_staff_id') == surface.display_staff_id
        and o.get('measure_id') == fragment['measure_id']]
    require(len(rows) == 5, 'CUE_ACTUAL_STAFF_LINES')
    ys = []
    for row in rows:
        geometry = row['geometry']; points = geometry.get('points')
        require(geometry.get('kind') == 'polyline' and geometry.get('frame') == 'CLEAN_PX'
            and points and all(abs(p[1] - points[0][1]) <= 1e-7 for p in points), 'CUE_ACTUAL_STAFF_LINE_GEOMETRY')
        ys.append(points[0][1])
    ys.sort(); space = (ys[-1] - ys[0]) / 4
    require(space > 0 and all(abs(b - a - space) <= 1e-7 for a, b in zip(ys, ys[1:]))
        and all(abs(value - space) <= 1e-7 for _, value in surface.local_spacing_px)
        and all(abs(point[1] - ys[2]) <= 1e-7 for point in surface.centerline_px), 'CUE_ACTUAL_STAFF_SPACE')
    return space


def _carrier(evidence, kind):
    return next((r for r in reversed(evidence['ownership_chain'])
        if kind in r['attributes'].get('class', '').split()), None)


def _native_id(row):
    return None if row is None else row['attributes'].get('data-id', row['attributes'].get('id'))


def _primitive(primitive, obj, link, visual, fragment, space, scale):
    from score_data_generator.geometry.affine import Affine2D
    from score_data_generator.geometry.spacing_vector import pieces_from_evidence
    from .piano_clearance import _record_join, _inside_geometry
    evidence = primitive.get('evidence')
    require(type(evidence) is dict and primitive.get('source_shape_number') == obj.get('source_shape_number')
        and primitive.get('source_node_number') == obj.get('source_node_number')
        and primitive.get('primitive_sha256') == evidence.get('primitive_sha256')
        and primitive.get('geometry') == obj.get('geometry'), 'CUE_PRIMITIVE_OBJECT_JOIN')
    _record_join(obj['visual_id'], evidence, visual)
    require(obj['page_id'] == visual['page_id'] and evidence['source_shape_number'] == obj['source_shape_number']
        and evidence['source_node_number'] == obj['source_node_number'], 'CUE_PRIMITIVE_IDENTITY')
    pieces = pieces_from_evidence(evidence, strip_width_px=space / 4)
    matrix = Affine2D(*evidence['raster_matrix'])
    _inside_geometry([[(p['bbox_xyxy'][0], p['bbox_xyxy'][1]), (p['bbox_xyxy'][2], p['bbox_xyxy'][3])]
        for p in pieces], obj['geometry'])
    require(all(obj.get(k) == link.get(k) for k in ('source_svg_id', 'owner_kind', 'cue_id', 'cue_event_id', 'cue_note_id',
        'donor_part_id', 'donor_voice_id', 'donor_event_id', 'donor_note_id', 'target_part_id', 'display_staff_id',
        'page_id', 'system_id', 'measure_id', 'measure_number'))
        and obj['semantic_event_ids'] == link['event_ids'] == [] and obj['tone_ids'] == link['note_ids'] == []
        and obj['relation_ids'] == link['relation_ids'] and obj.get('visibility') == 'VISIBLE', 'CUE_PRINTED_REFERENCE_OWNER')
    require(all(evidence['source_owner'].get(k) == obj.get(k) for k in ('owner_kind', 'cue_id', 'cue_event_id',
        'cue_note_id', 'donor_part_id', 'donor_voice_id', 'donor_event_id', 'donor_note_id', 'target_part_id', 'display_staff_id')),
        'CUE_LITERAL_SOURCE_OWNER')
    measure = _carrier(evidence, 'measure'); staff = _carrier(evidence, 'staff')
    layer = _carrier(evidence, 'layer')
    require(_native_id(measure) == fragment['measure_id'] and measure['attributes'].get('data-n') == str(fragment['measure_number']),
        'CUE_LITERAL_MEASURE_STAFF')
    carrier = next((r for r in evidence['ownership_chain'] if _native_id(r) == obj['source_svg_id']), None)
    if staff is not None:
        require(staff['attributes'].get('data-n') == str(fragment['expected_staff_number']), 'CUE_LITERAL_MEASURE_STAFF')
    else:
        require(obj.get('cue_event_id') is None and carrier is not None
            and carrier['attributes'].get('data-staff') == str(fragment['expected_staff_number'])
            and carrier['attributes'].get('data-layer') == str(fragment['cue_layer_number']), 'CUE_LITERAL_RELATION_STAFF')
    if obj.get('cue_event_id') is not None:
        # Ledger containers may be direct staff children. Their explicit
        # data-related leaf reference carries the same non-performing owner.
        related = {token.removeprefix('#') for row in evidence['ownership_chain']
            for token in row['attributes'].get('data-related', '').split()}
        carrier = next((r for r in evidence['ownership_chain'] if _native_id(r) == obj['cue_event_id']), None)
        require((carrier is not None and carrier['attributes'].get('data-corresp') == '#' + obj['donor_event_id']
            and layer is not None and layer['attributes'].get('data-n') == str(fragment['cue_layer_number']))
            or obj['class_key'] == 'ledger_line' and related == {obj['cue_event_id']}, 'CUE_LITERAL_DONOR_CARRIER')
    else:
        require(carrier is not None and carrier['attributes'].get('data-corresp') == '#' + obj['donor_relation_id'],
            'CUE_LITERAL_DONOR_RELATION')
    if 'codepoint' in primitive:
        columns = hypot(matrix.a, matrix.b), hypot(matrix.c, matrix.d)
        observed = columns[0] * 250 / space
        require(abs(columns[0] - columns[1]) <= 1e-7 and abs(matrix.a * matrix.c + matrix.b * matrix.d) <= 1e-7
            and abs(observed - scale) <= 1e-7 and primitive.get('actual_matrix') == evidence['raster_matrix'], 'CUE_ACTUAL_GLYPH_SCALE')
        _scale_receipt(primitive.get('glyph_scale'), {'requested': scale, 'observed': observed, 'staff_space_px': space,
            'normal_units_per_staff_space': 250, 'basis': 'ACTUAL_NATIVE_GLYPH_MATRIX_AND_STAFF_LINES'},
            {'observed', 'staff_space_px'}, 'CUE_GLYPH_SCALE_RECEIPT')
        definition = primitive.get('definition_id')
        require(definition and all(c.get('definition_id') == definition for c in evidence['vector_components'])
            and primitive['codepoint'].upper() in definition.upper(), 'CUE_ACTUAL_GLYPH_DEFINITION')
    require((evidence['element']['tag'].rsplit('}', 1)[-1] == 'use') == ('codepoint' in primitive),
        'CUE_REQUIRED_GLYPH_SCALE')
    require(obj['class_key'] != 'augmentation_dot' or 'dot_scale' in primitive, 'CUE_REQUIRED_DOT_SCALE')
    if 'dot_scale' in primitive:
        attributes = evidence['element']['attributes']
        radius = float(attributes.get('r', attributes.get('rx', 'nan')))
        require(radius > 0 and float(attributes.get('ry', radius)) == radius, 'CUE_DOT_LITERAL_RADIUS')
        linear = hypot(matrix.a, matrix.b); observed = 2 * radius * linear / (.4 * space)
        tolerance = linear / (.4 * space)
        require(abs(observed - scale) <= tolerance + 1e-7, 'CUE_ACTUAL_DOT_SCALE')
        _scale_receipt(primitive['dot_scale'], {
            'requested': scale, 'observed': observed, 'tolerance': tolerance,
            'normal_diameter_staff_spaces': .4, 'basis': 'ACTUAL_CIRCLE_RADIUS_NATIVE_HALF_UNIT_ROUNDING'},
            {'observed', 'tolerance'}, 'CUE_ACTUAL_DOT_SCALE')


def _beam(relation, by_event, objects):
    from score_data_generator.geometry.piano_clearance import _section, _merge, _meets
    polygons = [p['geometry']['points'] for f in relation['fragments'] for p in f['primitives']
        if p['geometry']['kind'] == 'polygon']
    require(polygons, 'CUE_BEAM_POLYGONS')
    positions = []
    for identity, level in zip(relation['event_ids'], relation['beam_levels'], strict=True):
        stems = [objects[f"{by_event[identity]['page_id']}.visual_{n:05d}"] for n in by_event[identity]['shape_numbers']
            if objects[f"{by_event[identity]['page_id']}.visual_{n:05d}"]['class_key'] == 'stem']
        require(len(stems) == 1, 'CUE_BEAM_MEMBER_STEM')
        points = stems[0]['geometry']['points']; first, last = points[0], points[-1]
        x = (first[0] + last[0]) / 2; positions.append(x)
        sections = _merge([span for polygon in polygons if (span := _section(polygon, (x, 0), (0, 1))) is not None])
        low, high = sorted((first[1], last[1]))
        require(len(sections) == level and all(a <= high + 1e-7 and b >= low - 1e-7 for a, b in sections)
            and any(_meets((first, last), (polygon,)) for polygon in polygons), 'CUE_BEAM_ACTUAL_LEVELS')
    for boundary in relation['breaks']:
        index = relation['event_ids'].index(boundary['after_event_id'])
        x = (positions[index] + positions[index + 1]) / 2
        sections = _merge([span for polygon in polygons if (span := _section(polygon, (x, 0), (0, 1))) is not None])
        require(len(sections) == boundary['remaining_levels'], 'CUE_BEAM_ACTUAL_BREAK')


def validate_clean(source, engraving, visual, alignment, staff):
    plan = selected(source)
    if plan is None:
        require('cues' not in visual and 'cues' not in alignment
            and 'cue_obstacles' not in visual and 'cue_obstacles' not in alignment
            and not any(_marked(r) for r in (*visual.get('objects', []), *alignment.get('links', []), *visual.get('text_regions', [])))
            and not staff.get('cue_notehead_staff_alignment') and not staff.get('cue_ledger_alignment'), 'CUE_UNREQUESTED_INK')
        return None
    require(engraving['semantic_sha256'] == canonical_digest(source) and visual['coordinate_space'] == 'CLEAN_PX'
        and staff['coordinate_space'] == 'RASTER_PIXEL' and visual['page_id'] == staff['page_id']
        and visual.get('view_id') == alignment.get('view_id') == plan['view_id']
        and visual.get('cues') == alignment.get('cues')
        and visual.get('cue_obstacles') == alignment.get('cue_obstacles'), 'CUE_CLEAN_SOURCE_FRAME')
    from score_data_generator.geometry.staff import StaffSurface, staff_coordinate
    from score_data_generator.geometry.curves import y_at_x
    surfaces = [StaffSurface(**s) for s in staff['surfaces']]
    staff_number = next(s['number'] for s in source['staves'] if s['staff_id'] == plan['target_staff_id'])
    objects = _index(visual['objects'], 'visual_id', 'CUE_OBJECT_IDS')
    links = _index(alignment['links'], 'visual_id', 'CUE_LINK_IDS')
    page_systems = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    measure_systems = {n: (i + 1, s) for i, s in enumerate(page_systems) for n in s['measure_numbers']}
    expected = [w for w in plan['windows'] if any(e['measure_index'] in measure_systems for e in w['events'])]
    rows = visual.get('cues')
    require(type(rows) is list and [r['cue_id'] for r in rows] == [w['cue_id'] for w in expected], 'CUE_WINDOW_MEMBERSHIP')
    claimed, heads, fragments = set(), {}, {}
    metadata = ('source_score_id', 'source_semantic_sha256', 'view_id', 'target_part_id', 'target_staff_id',
        'target_voice_id', 'cue_layer_number', 'cue_scale', 'role')
    for window, row in zip(expected, rows, strict=True):
        require(all(row.get(k) == v for k, v in window.items() if k not in {'events', 'relations'})
            and all(row.get(k) == plan[k] for k in metadata), 'CUE_WINDOW_SOURCE_BINDING')
        local = [e for e in window['events'] if e['measure_index'] in measure_systems]
        require(len(row['events']) == len(local), 'CUE_EVENT_MEMBERSHIP')
        for event, actual in zip(local, row['events'], strict=True):
            require(set(actual) == {*event, 'fragments'} and all(actual[k] == v for k, v in event.items())
                and len(actual['fragments']) == 1, 'CUE_EVENT_SOURCE_BINDING')
            fragment = actual['fragments'][0]; fragments[event['cue_event_id']] = fragment
            ordinal, system = measure_systems[event['measure_index']]
            require(fragment['source_svg_id'] == fragment['cue_event_id'] == event['cue_event_id']
                and fragment['donor_event_id'] == event['donor_event_id'] and fragment['cue_id'] == window['cue_id']
                and fragment['page_id'] == visual['page_id'] and fragment['page_no'] == visual['page_no']
                and fragment['measure_id'] == event['measure_id'] and fragment['measure_number'] == event['measure_index']
                and fragment['display_staff_id'] == plan['target_staff_id'] and fragment['target_part_id'] == plan['target_part_id']
                and fragment['system_id'] == f"{visual['page_id']}.system_{ordinal:03d}"
                and fragment['engraving_system_id'] == system['system_id'] and fragment['native_system_number'] == ordinal,
                'CUE_EVENT_PHYSICAL_OWNER')
            physical = [s for s in surfaces if s.system_id == fragment['system_id'] and s.display_staff_id == plan['target_staff_id']
                and event['measure_id'] in s.source_measure_ids]
            require(len(physical) == 1 and physical[0].line_count == 5, 'CUE_PHYSICAL_STAFF')
            space = _space(visual, physical[0], fragment)
            require(fragment['shape_numbers'] == [p['source_shape_number'] for p in fragment['primitives']]
                and fragment['shape_numbers'] and not claimed.intersection(fragment['shape_numbers']), 'CUE_EVENT_PRIMITIVE_MEMBERSHIP')
            claimed.update(fragment['shape_numbers']); event_objects = []
            for primitive in fragment['primitives']:
                identity = f"{visual['page_id']}.visual_{primitive['source_shape_number']:05d}"
                obj, link = objects.get(identity), links.get(identity)
                require(obj is not None and link is not None and obj.get('cue_event_id') == event['cue_event_id']
                    and obj.get('donor_event_id') == event['donor_event_id'], 'CUE_EVENT_OBJECT_OWNER')
                _primitive(primitive, obj, link, visual, {**fragment, 'cue_layer_number': plan['cue_layer_number'],
                    'expected_staff_number': staff_number}, space, plan['cue_scale'])
                event_objects.append(obj)
            _envelope(fragment)
            classes = [o['class_key'] for o in event_objects]
            require(sum(k.startswith('notehead_') for k in classes) == len(event['notes'])
                and sum(k == 'augmentation_dot' for k in classes) == (0 if event['kind'] == 'mrest' else event['notated_duration']['dots'])
                and sum(k.startswith('accidental_') for k in classes) == sum(n['visible_accidental'] is not None for n in event['notes'])
                and (event['kind'] == 'note' or sum(k.startswith('rest_') for k in classes) == 1), 'CUE_NOTE_REST_DOT_ACCIDENTAL_INVENTORY')
            require(len(fragment['notes']) == len(event['notes']), 'CUE_HEAD_MEMBERSHIP')
            for note, head in zip(event['notes'], fragment['notes'], strict=True):
                obj = objects.get(head['visual_id']); box = _box(obj['geometry'])
                center = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
                require(obj['class_key'].startswith('notehead_') and obj['cue_note_id'] == head['cue_note_id'] == note['cue_note_id']
                    and head['donor_note_id'] == note['donor_note_id'] and head['shape_number'] == obj['source_shape_number']
                    and _close(center, head['center_px']), 'CUE_ACTUAL_HEAD_JOIN')
                state = _active(source, plan['target_staff_id'], event); pitch = note['written_pitch']
                require(state['clef_shape'] in {'G', 'F', 'C'}, 'CUE_TARGET_CLEF')
                middle = {'G': 32, 'F': 24, 'C': 28}[state['clef_shape']] + 4 - 2 * (state['clef_line'] - 1)
                expected_step = pitch['octave'] * 7 + 'cdefgab'.index(pitch['step']) - middle
                radius = max(physical[0].valid_normal_distance_px, (abs(expected_step) / 2 + 1) * space)
                coordinate = staff_coordinate(replace(physical[0], valid_normal_distance_px=radius), center, stationary_endpoints_only=True)
                require(coordinate['status'] == 'VALID' and abs(coordinate['continuous_staff_step_above_center'] - expected_step) / 2 <= .15,
                    'CUE_ACTUAL_TARGET_PITCH')
                heads[note['cue_note_id']] = (head, expected_step, coordinate, radius, event, physical[0], space)
        observed_relations = _index(row['relations'], 'cue_relation_id', 'CUE_RELATION_IDS')
        expected_relations = [r for r in window['relations'] if any(i in fragments for i in r['event_ids'])]
        require(list(observed_relations) == [r['cue_relation_id'] for r in expected_relations], 'CUE_RELATION_MEMBERSHIP')
        for relation in expected_relations:
            actual = observed_relations[relation['cue_relation_id']]
            require(all(actual.get(k) == v for k, v in relation.items()) and actual['fragments'], 'CUE_RELATION_SOURCE_BINDING')
            for fragment in actual['fragments']:
                require(fragment['source_svg_id'] == relation['cue_relation_id']
                    and fragment['display_staff_id'] == plan['target_staff_id']
                    and fragment['shape_numbers'] == [p['source_shape_number'] for p in fragment['primitives']]
                    and fragment['shape_numbers'] and not claimed.intersection(fragment['shape_numbers']), 'CUE_RELATION_PRIMITIVES')
                claimed.update(fragment['shape_numbers'])
                first = fragments[relation['event_ids'][0]]
                physical = next(s for s in surfaces if s.system_id == first['system_id'] and s.display_staff_id == plan['target_staff_id'])
                space = _space(visual, physical, first)
                for primitive in fragment['primitives']:
                    identity = f"{visual['page_id']}.visual_{primitive['source_shape_number']:05d}"
                    obj, link = objects.get(identity), links.get(identity)
                    require(obj is not None and link is not None and obj['relation_ids'] == [relation['cue_relation_id']]
                        and obj.get('donor_relation_id') == relation['donor_relation_id'], 'CUE_RELATION_OBJECT_OWNER')
                    _primitive(primitive, obj, link, visual, {**fragment, 'cue_layer_number': plan['cue_layer_number'],
                        'expected_staff_number': staff_number}, space, plan['cue_scale'])
                _envelope(fragment)
            if relation['kind'] == 'beam':
                _beam(actual, fragments, objects)
        labels = [r for r in visual.get('text_regions', []) if r.get('cue_id') == window['cue_id']]
        require(row['labels'] == labels and len(labels) == int(window['start_measure'] in measure_systems), 'CUE_LABEL_MEMBERSHIP')
        for label in labels:
            require(label['source_svg_id'] == window['cue_id'] + '_label' and label['text'] == window['label']
                and label['owner_kind'] == 'printed_reference' and label['donor_part_id'] == window['donor_part_id']
                and label['target_part_id'] == plan['target_part_id'] and label['display_staff_id'] == plan['target_staff_id']
                and label.get('font_source') == 'verified_bundle_Liberation_css' and label['source_shape_numbers'], 'CUE_ACTUAL_DONOR_LABEL')
            _box(label['geometry'])
    require(claimed == {o['source_shape_number'] for o in objects.values() if _marked(o)}, 'CUE_COMPLETE_PRIMITIVE_NAMESPACE')
    aligned = _index(staff.get('cue_notehead_staff_alignment'), 'cue_note_id', 'CUE_STAFF_HEAD_IDS')
    require(aligned.keys() == heads.keys(), 'CUE_STAFF_HEAD_MEMBERSHIP')
    ledger_claim = staff.get('cue_ledger_alignment')
    require(type(ledger_claim) is dict and ledger_claim.get('status') == 'PASSED'
        and ledger_claim.get('basis') == 'actual_reference_ledgers_and_verified_target_written_pitch', 'CUE_LEDGER_RECEIPT')
    ledger_ink = _index(ledger_claim.get('unique_ink'), 'visual_id', 'CUE_LEDGER_INK_IDS')
    ledger_links = _index(ledger_claim.get('note_links'), 'cue_note_id', 'CUE_LEDGER_LINK_IDS')
    require(ledger_links.keys() == heads.keys(), 'CUE_LEDGER_LINK_MEMBERSHIP')
    used_ledgers = set()
    for identity, (head, step, coordinate, radius, event, surface, space) in heads.items():
        row = aligned[identity]; receipt = row['pitch_geometry']
        require(row['visual_id'] == head['visual_id'] and _close(row['center_px'], head['center_px'])
            and row['cue_event_id'] == event['cue_event_id'] and row['donor_note_id'] == head['donor_note_id']
            and canonical_digest(row['staff_coordinate']) == canonical_digest(coordinate)
            and abs(row['query_valid_normal_distance_px'] - radius) <= 1e-7
            and row['page_id'] == visual['page_id'] and row['system_id'] == surface.system_id
            and row['measure_id'] == event['measure_id'] and row['display_staff_id'] == plan['target_staff_id']
            and receipt['status'] == 'PASSED' and receipt['expected_staff_step'] == step and receipt['tolerance_staff_spaces'] == .15
            and abs(receipt['observed_staff_step'] - coordinate['continuous_staff_step_above_center']) <= 1e-7,
            'CUE_STAFF_PITCH_RECEIPT')
        ledgers = [o for o in objects.values() if o.get('cue_note_id') == identity and o['class_key'] == 'ledger_line']
        expected_steps = [(-1 if step < 0 else 1) * n for n in range(6, abs(step) + 1, 2)]
        actual_steps = []; by_step = {}
        for ledger in ledgers:
            box = _box(ledger['geometry']); x = head['center_px'][0]
            require(box[0] <= x <= box[2], 'CUE_LEDGER_HEAD_X')
            observed = 2 * (y_at_x(surface.centerline_px, x) - (box[1] + box[3]) / 2) / space
            level = round(observed)
            require(abs(observed - level) / 2 <= .15, 'CUE_LEDGER_LEVEL')
            actual_steps.append(level)
            claim = ledger_ink.get(ledger['visual_id'])
            require(claim is not None and claim['geometry'] == ledger['geometry'] and claim['cue_note_ids'] == [identity]
                and claim['source_shape_number'] == ledger['source_shape_number'] and claim['staff_step'] == level
                and claim['surface_id'] == surface.surface_id
                and all(claim[k] == ledger[k] for k in ('page_id', 'system_id', 'measure_id', 'display_staff_id')),
                'CUE_LEDGER_ACTUAL_JOIN')
            by_step[level] = ledger['visual_id']; used_ledgers.add(ledger['visual_id'])
        require(sorted(actual_steps) == sorted(expected_steps), 'CUE_LEDGER_MEMBERSHIP')
        require(ledger_links[identity] == {'cue_note_id': identity, 'cue_event_id': event['cue_event_id'],
            'expected_staff_steps': expected_steps, 'observed_ink_ids': [by_step[s] for s in expected_steps], 'status': 'PASSED'},
            'CUE_LEDGER_SOURCE_LINK')
    require(used_ledgers == ledger_ink.keys(), 'CUE_LEDGER_INK_MEMBERSHIP')
    _clearance(visual, engraving, surfaces)
    return {'policy_id': POLICY, 'cue_windows': len(rows), 'reference_noteheads': len(heads),
        'reference_primitives': len(claimed), 'cue_added_attacks': 0}


def _envelope(fragment):
    boxes = [_box(p['geometry']) for p in fragment['primitives']]
    expected = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
    require(_close(_box(fragment['geometry']), expected), 'CUE_FRAGMENT_ENVELOPE')


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) - 1e-7 and max(a[1], b[1]) < min(a[3], b[3]) - 1e-7


def _clearance(visual, engraving, surfaces):
    """Replay only bbox-selected ordinary obstacles, with literal fill/stroke pieces."""
    from score_data_generator.geometry.spacing_vector import pieces_from_evidence
    from .piano_clearance import _record_join, _inside_geometry
    targets = {}
    labels = {r['region_id']: r for r in visual['text_regions'] if _marked(r)}
    for window in visual['cues']:
        for event in (*window['events'], *window['relations']):
            for fragment in event['fragments']:
                for primitive in fragment['primitives']:
                    targets[primitive['source_shape_number']] = (primitive, fragment, None)
        for label in window['labels']:
            require(label['source_shape_numbers'] == [p['source_shape_number'] for p in label['primitives']],
                'CUE_LABEL_PRIMITIVE_MEMBERSHIP')
            for primitive in label['primitives']:
                targets[primitive['source_shape_number']] = (primitive, label, label['region_id'])
    if not targets:
        require(visual.get('cue_obstacles') == [], 'CUE_EMPTY_OBSTACLES')
        return
    boxes = [_box(p['geometry']) for p, _, _ in targets.values()]
    def near(box):
        return any(max(box[0], b[0]) < min(box[2], b[2]) + .004
            and max(box[1], b[1]) < min(box[3], b[3]) + .004 for b in boxes)
    rest_ids = {identity for w in visual['cues'] for identity in w['target_rest_event_ids']}
    objects = {o['source_shape_number']: o for o in visual['objects'] if not _marked(o)
        and (rest_ids.intersection(o.get('semantic_event_ids', [])) or near(o['geometry']['bbox_xyxy']))}
    regions = {n: r for r in visual['text_regions'] if not _marked(r)
        and near(r['geometry']['bbox_xyxy']) for n in r['source_shape_numbers']}
    obstacles = visual.get('cue_obstacles')
    require(type(obstacles) is list and len(obstacles) == len({p['source_shape_number'] for p in obstacles})
        and {p['source_shape_number'] for p in obstacles} == objects.keys() | regions.keys(), 'CUE_OBSTACLE_COMPLETENESS')
    pieces, owners = {}, {}
    # The current complete-bar part view has one five-line staff and a uniform
    # physical scale. Every primitive still joins its own final system owner.
    spaces = [value for surface in surfaces for _, value in surface.local_spacing_px]
    require(spaces and max(spaces) - min(spaces) <= 1e-7, 'CUE_CLEARANCE_STAFF_SPACE')
    space = spaces[0]
    for primitive in [p for p, _, _ in targets.values()] + obstacles:
        number = primitive['source_shape_number']; evidence = primitive['evidence']
        obj, region = objects.get(number), regions.get(number)
        if number in targets:
            _, owner, region_id = targets[number]
            region = labels.get(region_id)
            owners[number] = owner, region_id
        else:
            owners[number] = obj if obj is not None else region, None
        identity = f"{visual['page_id']}.visual_{number:05d}"
        _record_join(identity, evidence, visual, obj=obj, region=region)
        require(primitive['primitive_sha256'] == evidence['primitive_sha256']
            and primitive['source_node_number'] == evidence['source_node_number'], 'CUE_CLEARANCE_LITERAL_JOIN')
        if obj is not None:
            require(primitive['geometry'] == obj['geometry'], 'CUE_OBSTACLE_OBJECT_GEOMETRY')
        value = pieces_from_evidence(evidence, strip_width_px=space / 4)
        if (obj is not None and rest_ids.intersection(obj.get('semantic_event_ids', []))
                and evidence['element']['tag'].rsplit('}', 1)[-1] == 'use'):
            from score_data_generator.geometry.affine import Affine2D
            matrix = Affine2D(*evidence['raster_matrix']); observed = hypot(matrix.a, matrix.b) * 250 / space
            require(abs(observed - 1.) <= 1e-7 and abs(hypot(matrix.c, matrix.d) * 250 / space - 1.) <= 1e-7
                and abs(matrix.a * matrix.c + matrix.b * matrix.d) <= 1e-7, 'CUE_ORIGINAL_REST_FULL_SIZE')
            _scale_receipt(primitive.get('full_size_rest_scale'), {'requested': 1., 'observed': observed,
                'staff_space_px': space, 'normal_units_per_staff_space': 250,
                'basis': 'ACTUAL_NATIVE_GLYPH_MATRIX_AND_STAFF_LINES'},
                {'observed', 'staff_space_px'}, 'CUE_ORIGINAL_REST_FULL_SIZE')
        _inside_geometry([[(p['bbox_xyxy'][0], p['bbox_xyxy'][1]), (p['bbox_xyxy'][2], p['bbox_xyxy'][3])]
            for p in value], primitive['geometry'])
        if region is not None:
            _inside_geometry([[(p['bbox_xyxy'][0], p['bbox_xyxy'][1]), (p['bbox_xyxy'][2], p['bbox_xyxy'][3])]
                for p in value], region['geometry'])
        pieces[number] = [p['bbox_xyxy'] for p in value]
    for number, (_, owner, label_id) in targets.items():
        candidates = pieces.keys() if label_id is not None else objects.keys() | regions.keys()
        for other in candidates:
            other_owner, other_label = owners[other]
            if label_id is not None and label_id == other_label:
                continue
            if (label_id is None and other in objects and objects[other]['class_key'] == 'staff_line'
                    and other_owner['system_id'] == owner['system_id'] and other_owner['display_staff_id'] == owner['display_staff_id']):
                continue
            require(not any(_overlap(a, b) for a in pieces[number] for b in pieces[other]), 'CUE_ORIGINAL_MUSIC_CLEARANCE')
    page = engraving['page_layout']; height_mm = 297 if page['page_format'] == 'A4_portrait' else 420
    margin = page['margin_mm'] * visual['raster_size'][1] / height_mm
    require(all(b[0] >= margin - .002 and b[1] >= margin - .002
        and b[2] <= visual['raster_size'][0] - margin + .002 and b[3] <= visual['raster_size'][1] - margin + .002
        for number in targets for b in pieces[number]), 'CUE_PRINTABLE_PAGE_CLEARANCE')


def validate_capture(clean, child, transform, *, capture_map=None):
    replay = PrimitiveTransport(transform['transform'], page_map=capture_map, legacy_paper=True, conservative_clean_bbox=True)
    def forward(point):
        if replay.page_map is not None:
            return replay.page_map.forward(*point)
        from .paper_capture import paper_forward
        return paper_forward(replay.mapping, *point)
    def compare(before, after):
        if type(before) is dict:
            require(type(after) is dict, 'CUE_CHILD_STRUCTURE')
            if 'kind' in before and before.get('frame') in {'CLEAN_PX', 'DEGRADED_PX'}:
                if before['kind'] == 'NOT_COMPUTED':
                    require(after == {**before, 'frame': 'DEGRADED_PX'}, 'CUE_CHILD_ABSENT_GEOMETRY')
                    return
                replay.validate(before, after, prefix='CUE_CHILD_GEOMETRY')
                return
            require(set(after) == set(before) | ({'clean_visibility'} if 'visibility' in before else set()), 'CUE_CHILD_FIELDS')
            for key, value in before.items():
                if key == 'center_px':
                    require(_close(forward(value), after[key], 1e-6), 'CUE_CHILD_CENTER')
                elif key == 'visibility':
                    expected = {'OUTSIDE_PAGE': 'OUTSIDE_PAGE', 'CLIPPED': 'PARTIALLY_CLIPPED'}.get(after['geometry']['clipping'], value)
                    require(after[key] == expected and after.get('clean_visibility') == value, 'CUE_CHILD_VISIBILITY')
                else:
                    compare(value, after[key])
        elif type(before) is list:
            require(type(after) is list and len(after) == len(before), 'CUE_CHILD_MEMBERSHIP')
            for a, b in zip(before, after, strict=True): compare(a, b)
        else:
            require(before == after, 'CUE_CHILD_OWNER')
    compare(clean.get('cues', []), child.get('cues', []))
    compare(clean.get('cue_obstacles', []), child.get('cue_obstacles', []))
    for key in ('cue_notehead_staff_alignment', 'cue_ledger_alignment'):
        if key in clean or key in child:
            compare(clean.get(key), child.get(key))
    for key, identity in (('objects', 'visual_id'), ('text_regions', 'region_id')):
        before = _index([r for r in clean.get(key, []) if _marked(r)], identity, 'CUE_CHILD_CARRIER_IDS')
        after = _index([r for r in child.get(key, []) if _marked(r)], identity, 'CUE_CHILD_CARRIER_IDS')
        require(before.keys() == after.keys(), 'CUE_CHILD_CARRIER_MEMBERSHIP')
        for key, row in before.items(): compare(row, after[key])


def validate_staff_capture(clean, child, transform, *, capture_map=None):
    from copy import deepcopy
    before = _index(clean.get('cue_notehead_staff_alignment'), 'cue_note_id', 'CUE_CHILD_STAFF_IDS')
    after = _index(child.get('cue_notehead_staff_alignment'), 'cue_note_id', 'CUE_CHILD_STAFF_IDS')
    require(before.keys() == after.keys(), 'CUE_CHILD_STAFF_MEMBERSHIP')
    normalized = []
    extra = {'clean_center_px', 'clean_staff_coordinate', 'pitch_geometry_frame', 'page_clipping'}
    for identity, row in before.items():
        actual = after[identity]
        require(set(actual) == set(row) | extra and actual['clean_center_px'] == row['center_px']
            and actual['clean_staff_coordinate'] == row['staff_coordinate']
            and actual['pitch_geometry_frame'] == 'inverse_pullback_to_verified_clean_notehead', 'CUE_CHILD_STAFF_SOURCE')
        coordinate = actual['staff_coordinate']
        require(set(coordinate) == {'status', 'clean_point_px', 'coordinate', 'not_nearest_warped_curve_coordinate',
            'source_finite_domain_preserved'} and coordinate['status'] == 'INVERSE_PULLBACK_TO_CLEAN_STAFF_FRAME'
            and _close(coordinate['clean_point_px'], row['center_px'], 1e-6)
            and coordinate['coordinate'] == row['staff_coordinate'] and coordinate['not_nearest_warped_curve_coordinate'] is True
            and coordinate['source_finite_domain_preserved'] is True, 'CUE_CHILD_STAFF_PULLBACK')
        require(actual['page_clipping'] == ('NONE' if capture_map is None or capture_map.source_valid(*actual['center_px'])
            else 'OUTSIDE_SAMPLING_DOMAIN'), 'CUE_CHILD_STAFF_DOMAIN')
        normalized.append({**{k: v for k, v in actual.items() if k not in extra}, 'staff_coordinate': row['staff_coordinate']})
    ledger = deepcopy(child.get('cue_ledger_alignment'))
    require(type(ledger) is dict and ledger.pop('coordinate_space', None) == 'DEGRADED_PX'
        and ledger.pop('staff_step_frame', None) == 'inverse_pullback_to_verified_clean_staff', 'CUE_CHILD_LEDGER_FRAME')
    for row in (*ledger['unique_ink'], *ledger['note_links']):
        require(row.pop('staff_step_frame', None) == 'inverse_pullback_to_verified_clean_staff', 'CUE_CHILD_LEDGER_FRAME')
    validate_capture({'cue_notehead_staff_alignment': list(before.values()), 'cue_ledger_alignment': clean['cue_ledger_alignment']},
        {'cue_notehead_staff_alignment': normalized, 'cue_ledger_alignment': ledger}, transform, capture_map=capture_map)


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None, staff=None):
    from .part_cue_overlay import validate_mei
    plan = selected(source)
    if plan is None:
        require('cues' not in visual and 'cues' not in alignment
            and 'cue_obstacles' not in visual and 'cue_obstacles' not in alignment
            and not any(_marked(r) for r in (*visual.get('objects', []), *alignment.get('links', []), *visual.get('text_regions', []))),
            'CUE_UNREQUESTED_INK')
        return None
    require('engraving' in render, 'CUE_ENGRAVING_REQUIRED')
    mei = validate_mei(source, dataset.payload(render['mei']))
    clean = dataset.by_id[row['clean_parent_id']]
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    ca = read_json(clean['roles']['alignment']); engraving = read_json(render['engraving'])
    key = ('part_cue', canonical_digest(source), canonical_digest(engraving), canonical_digest(cv),
        canonical_digest(ca), canonical_digest(cs), row['clean_parent_id'], row.get('view_id'), render['font_id'])
    check = lambda: validate_clean(source, engraving, cv, ca, cs)
    session = getattr(dataset, 'session', None)
    observed = check() if session is None else session.validated_json(key, check)
    if transform is not None:
        validate_capture(cv, visual, transform, capture_map=capture_map)
        require(type(staff) is dict, 'CUE_CHILD_STAFF_REQUIRED')
        validate_staff_capture(cs, staff, transform, capture_map=capture_map)
    return {**observed, 'mei': mei, 'status': 'PRINTED_REFERENCE_SOURCE_AND_GEOMETRY_VERIFIED',
        'child_geometry_replayed': transform is not None}
