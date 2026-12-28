"""Independent source/vector/staff joins for the selected piano clearance gate."""
from copy import deepcopy
from math import ceil, dist, hypot, isfinite
import re
from statistics import median

from .contract import canonical_digest, require
from score_data_generator.notation.piano_engraving import selected, validate_binding
from score_data_generator.geometry.piano_clearance import validate_inventory


def geometry_rows(inventory):
    """Carry every inspected contour through the existing primitive transport."""
    rows = []
    for category in ('heads', 'beams', 'stems', 'obstacles'):
        for row in inventory[category]:
            if category == 'stems':
                contours, kind, stroke, error = [row['points']], 'polyline', row['stroke_width_px'], 0.
            else:
                contours = [row['polygon']] if category == 'beams' else row['contours']
                kind, stroke, error = 'polygon', 0., (0. if category == 'beams' else .002)
            for ordinal, points in enumerate(contours):
                margin = stroke / 2 + error
                box = [min(p[0] for p in points)-margin, min(p[1] for p in points)-margin,
                       max(p[0] for p in points)+margin, max(p[1] for p in points)+margin]
                rows.append({'primitive_id': row['id'], 'category': category, 'contour_index': ordinal,
                    'geometry': {'kind': kind, 'frame': 'CLEAN_PX', 'points': deepcopy(points),
                        'bbox_xyxy': box, 'stroke_width_px': stroke,
                        'approximation': {'method': 'final_vector_flattening', 'max_error_px': error}}})
    return rows


def _same_points(a, b):
    return (len(a) == len(b) and all(len(x) == len(y) == 2
        and all(type(v) in (int, float) and isfinite(v) for v in (*x, *y))
        and max(abs(x[0]-y[0]), abs(x[1]-y[1])) <= 1e-7 for x, y in zip(a, b)))


def _same_contours(a, b):
    return len(a) == len(b) and all(_same_points(x, y) for x, y in zip(a, b))


def _stroke(record):
    from score_data_generator.geometry.affine import Affine2D
    components = record['vector_components']
    require(len(components) == 1 and components[0]['kind'] == 'stroke', 'PIANO_CLEARANCE_STEM_VECTOR')
    c = components[0]
    a, b = c['points']
    matrix = Affine2D(*c['matrix'])
    points = [list(matrix.apply(*p)) for p in (a, b)]
    length = dist(a, b)
    require(length > 0, 'PIANO_CLEARANCE_STEM_VECTOR_LENGTH')
    nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
    normal = (matrix.a * nx + matrix.c * ny, matrix.b * nx + matrix.d * ny)
    direction = (points[1][0] - points[0][0], points[1][1] - points[0][1])
    require(abs(sum(x * y for x, y in zip(direction, normal))) <=
        1e-8 * hypot(*direction) * hypot(*normal), 'PIANO_CLEARANCE_UNSUPPORTED_SHEARED_STEM_STROKE')
    return points, c['stroke_width'] * hypot(*normal)


def _inside_geometry(contours, geometry):
    # An envelope is corroborating evidence only; it never replaces fill ink.
    box = geometry.get('bbox_xyxy', ())
    require(geometry.get('frame') == 'CLEAN_PX' and len(box) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in box)
        and box[0] <= box[2] and box[1] <= box[3], 'PIANO_CLEARANCE_ORDINARY_GEOMETRY')
    require(all(box[0] - .0020001 <= x <= box[2] + .0020001
        and box[1] - .0020001 <= y <= box[3] + .0020001
        for contour in contours for x, y in contour), 'PIANO_CLEARANCE_ACTUAL_ENVELOPE_JOIN')


def _linear_join(record, actual, geometry):
    _inside_geometry(actual, geometry)
    if record['vector_components'][0]['kind'] == 'stroke':
        points, width = _stroke(record)
        ordinary = []
        for point in geometry.get('points', ()):
            if not ordinary or point != ordinary[-1]:
                ordinary.append(point)
        require(geometry.get('kind') == 'polyline' and
            (_same_points(points, ordinary) or _same_points(points[::-1], ordinary)),
            'PIANO_CLEARANCE_ACTUAL_CENTERLINE_JOIN')
        require(geometry.get('stroke_width_upper_bound_px', -1) + 1e-7 >= width,
            'PIANO_CLEARANCE_ACTUAL_STROKE_BOUND')
    elif record['element']['tag'].rsplit('}', 1)[-1] == 'polygon':
        require(geometry.get('kind') == 'polygon' and len(actual) == 1
            and _same_points(actual[0], geometry.get('points', ())), 'PIANO_CLEARANCE_ACTUAL_POLYGON_JOIN')


def _source_ids(record):
    return [r['attributes'].get('data-id', r['attributes'].get('id')) for r in record['ancestor_chain']]


def _record_join(identity, record, visual, obj=None, region=None):
    require(type(record) is dict and all('native_stylesheet' not in component
        for component in record.get('vector_components', ())), 'PIANO_CLEARANCE_RAW_DIAGNOSTIC_NOT_PRODUCT')
    require(type(record) is dict and identity ==
        f"{visual['page_id']}.visual_{record['source_shape_number']:05d}"
        and record['svg_viewbox'] == visual['svg_viewbox']
        and record['raster_size'] == visual['raster_size'], 'PIANO_CLEARANCE_PRIMITIVE_FRAME_JOIN')
    literal = record['element']
    primitive = {'tag': literal['tag'], 'attributes': literal['attributes'],
        'text': literal['text'], 'tail': literal['tail'], 'children': []}
    require(record['primitive_sha256'] == canonical_digest({
        'policy_id': 'expanded-name-svg-primitive-v1', 'primitive': primitive}),
        'PIANO_CLEARANCE_PRIMITIVE_LITERAL_DIGEST')
    ids = _source_ids(record)
    nearest = next((v for v in reversed(ids) if v), None)
    require(record['source_svg_id'] == nearest
        and record['native_element_id'] == literal['attributes'].get('id')
        and record['native_class'] == literal['attributes'].get('class', ''),
        'PIANO_CLEARANCE_NATIVE_PRIMITIVE_IDENTITY')
    if obj is not None:
        require(record['source_shape_number'] == obj['source_shape_number']
            and obj['page_id'] == visual['page_id'] and obj.get('source_svg_id') in ids
            and (obj.get('source_node_number') is None or
                 obj['source_node_number'] == record['source_node_number']), 'PIANO_CLEARANCE_PRIMITIVE_JOIN')
    if region is not None:
        require(record['source_shape_number'] in region['source_shape_numbers']
            and (region.get('source_svg_id') is None or region['source_svg_id'] in ids),
            'PIANO_CLEARANCE_TEXT_PRIMITIVE_JOIN')


def _obstacle_owner(record, source, notes, events, ordinary):
    # Hand/finger group attributes are not in the filtered ancestor transform
    # chain. Their existing source-owned ordinary rows retain the exact join.
    group = ordinary.get('piano_hand_group_id') or ordinary.get('fingering_group_id')
    if group is not None:
        groups = {r['group_id'] for key in ('piano_hand_plan', 'fingering_plan')
            for r in (source.get(key) or {}).get('groups', ())}
        require(group in groups, 'PIANO_CLEARANCE_OBSTACLE_GROUP_OWNER')
        return {'group_id': group}
    ids = _source_ids(record)
    for identity in reversed(ids):
        if identity in notes:
            event, grace = notes[identity]
            return {'note_id': identity, 'event_id': event['event_id'], 'grace_group_id': grace,
                'display_staff_id': event['display_staff_id'], 'voice_id': event['voice_id']}
    for identity in reversed(ids):
        if identity in events:
            event = events[identity]
            return {'event_id': identity, 'display_staff_id': event['display_staff_id'], 'voice_id': event['voice_id']}
    controls = {r['control_id'] for r in source.get('notation_controls', ())}
    hand = {r['group_id'] for r in (source.get('piano_hand_plan') or {}).get('groups', ())}
    fingers = {r['group_id'] for r in (source.get('fingering_plan') or {}).get('groups', ())}
    for literal, identity in reversed(list(zip(record['ancestor_chain'], ids))):
        if identity in controls:
            return {'control_id': identity}
        attributes = literal['attributes']
        group = attributes.get('data-group-id') or attributes.get('data-omr-piano-hand-group')
        if group in hand | fingers:
            return {'group_id': group}
        if identity in hand:
            return {'group_id': identity}
        if identity and identity.endswith('_return') and identity[:-7] in hand:
            return {'group_id': identity[:-7], 'return_label': True}
    return {'native_owner_id': record['source_svg_id']}


def _staff_rows(payload, visual, staff, objects, replay):
    from score_data_generator.geometry.curves import sample_polyline, tangent_at_x, y_at_x
    from score_data_generator.geometry.staff import _merge_line_segments
    references = payload['staff_evidence']
    surfaces = {r['surface_id']: r for r in staff['surfaces']}
    require(type(references) is dict and set(references) == set(surfaces), 'PIANO_CLEARANCE_STAFF_MEMBERSHIP')
    line_ids = set()
    for identity, ref in references.items():
        surface = surfaces[identity]
        fields = ('system_id', 'display_staff_id', 'line_count', 'ordered_line_curves_px',
            'local_spacing_px', 'source_staff_group_ids')
        require(set(ref) == {*fields, 'line_primitive_ids'} and all(ref[k] == surface[k] for k in fields)
            and surface['line_count'] == 5 and surface['spacing_status'] == 'MEASURED',
            'PIANO_CLEARANCE_STAFF_REFERENCE')
        actual = [r for r in objects.values() if r['class_key'] == 'staff_line'
            and r['system_id'] == surface['system_id'] and r['display_staff_id'] == surface['display_staff_id']]
        require(len(ref['line_primitive_ids']) == len(set(ref['line_primitive_ids'])) == len(actual)
            and set(ref['line_primitive_ids']) == {r['visual_id'] for r in actual}
            and not line_ids.intersection(ref['line_primitive_ids']), 'PIANO_CLEARANCE_STAFF_LINE_MEMBERSHIP')
        line_ids.update(ref['line_primitive_ids'])
        groups = {}
        for obj in actual:
            record = payload['evidence'].get(obj['visual_id'])
            _record_join(obj['visual_id'], record, visual, obj=obj)
            ink = replay(record)
            _linear_join(record, ink, obj['geometry'])
            require(record['role'] == 'staff_line' and record['source_owner'] == {
                'system_id': surface['system_id'], 'display_staff_id': surface['display_staff_id'],
                'staff_source_svg_id': obj['source_svg_id']}, 'PIANO_CLEARANCE_STAFF_LINE_OWNER')
            points, _ = _stroke(record)
            if points[-1][0] < points[0][0]:
                points.reverse()
            groups.setdefault(obj['source_svg_id'], []).append(points)
        require(set(groups) == set(surface['source_staff_group_ids']) and
            all(len(lines) == 5 for lines in groups.values()), 'PIANO_CLEARANCE_FIVE_STAFF_LINES')
        members = [sorted(lines, key=lambda p: sum(v[1] for v in p) / len(p)) for lines in groups.values()]
        curves = [_merge_line_segments([lines[rank] for lines in members]) for rank in range(5)]
        left, right = max(p[0][0] for p in curves), min(p[-1][0] for p in curves)
        spacing = median(y_at_x(curves[n + 1], left) - y_at_x(curves[n], left) for n in range(4))
        require(right > left and spacing > 0, 'PIANO_CLEARANCE_STAFF_DOMAIN')
        step = max(.5, spacing * 8)
        count = max(1, ceil((right - left) / step))
        xs = sorted({left + (right - left) * n / count for n in range(count + 1)} |
            {x for curve in curves for x, _ in curve if left <= x <= right})
        center = [(x, (y_at_x(curves[0], x) + y_at_x(curves[-1], x)) / 2) for x in xs]
        spaces = [(x, median(y_at_x(curves[n + 1], x) - y_at_x(curves[n], x)
            for n in range(4)) * tangent_at_x(center, x)[0]) for x in xs]
        require(_same_contours([sample_polyline(p, step) for p in curves], ref['ordered_line_curves_px'])
            and _same_points(spaces, ref['local_spacing_px'])
            and _same_points(center, surface['centerline_px'])
            and all(abs(a - b) <= 1e-7 for a, b in zip((left, right), surface['valid_x'])),
            'PIANO_CLEARANCE_ACTUAL_STAFF_REPLAY')
    return references, line_ids


def _required_obstacle(obj):
    key = obj['class_key']
    return key in {'stem', 'piano_hand_bracket', 'fingering_subset_bracket'} or key.startswith((
        'accidental_', 'rest_', 'tuplet_digit_', 'tuplet_colon', 'clef_', 'meter_', 'dynamic_',
        'articulation_', 'fermata_', 'ornament_', 'flag_', 'metronome_'))


def validate_clean(source, engraving, visual, alignment, staff, *, final_svg_sha256=None):
    validate_binding(source, engraving)
    present = 'piano_clearance' in visual or 'piano_clearance' in alignment or 'piano_clearance_shapes' in visual
    if not selected(engraving):
        require(not present, 'PIANO_CLEARANCE_UNSELECTED_EVIDENCE')
        return None
    payload = visual.get('piano_clearance')
    require(type(payload) is dict and set(payload) == {'inventory', 'evidence', 'staff_evidence'}
        and payload == alignment.get('piano_clearance'), 'PIANO_CLEARANCE_EVIDENCE_ALIGNMENT')
    inv, evidence = payload['inventory'], payload['evidence']
    require(type(final_svg_sha256) is str and re.fullmatch('[a-f0-9]{64}', final_svg_sha256)
        and inv.get('bindings', {}).get('final_svg_sha256') == final_svg_sha256,
        'PIANO_CLEARANCE_FINAL_SVG_BINDING')
    require(inv.get('page_id') == visual['page_id'] == alignment['page_id'] == staff['page_id']
        and inv.get('frame') == visual['coordinate_space'] == 'CLEAN_PX'
        and inv['bindings']['source_sha256'] == canonical_digest(source)
        and inv['bindings']['engraving_sha256'] == canonical_digest(engraving),
        'PIANO_CLEARANCE_SOURCE_FRAME_BINDING')
    objects = {r['visual_id']: r for r in visual['objects']}
    require(len(objects) == len(visual['objects']), 'PIANO_CLEARANCE_DUPLICATE_ORDINARY_PRIMITIVE')
    text = {}
    for region in visual.get('text_regions', ()):
        for number in region['source_shape_numbers']:
            identity = f"{visual['page_id']}.visual_{number:05d}"
            require(identity not in text and identity not in objects, 'PIANO_CLEARANCE_TEXT_SHAPE_MEMBERSHIP')
            text[identity] = region
    outlines = {r['source_shape_number']: r for r in visual.get('compact_text_lane_shapes', ())}
    from score_data_generator.notation.printed_owners import tables
    events, notes, printed_relations, printed_staves, auxiliary = tables(source)
    from score_data_generator.geometry.piano_vector import contours_from_evidence
    from score_data_generator.geometry.curves import y_at_x
    from score_data_generator.notation.score_display import staff_aliases
    aliases = {**staff_aliases(source), **{k: k for k in printed_staves if 'host_staff_id' in printed_staves[k]}}
    surfaces, staff_ids = _staff_rows(payload, visual, staff, objects, contours_from_evidence)
    from .sustain_carriers import validate_links
    from score_data_generator.notation.sustain_carriers import carrier_maps
    holds = validate_links(source, engraving, visual, alignment)
    event_map, tone_map = carrier_maps(holds) if holds else ({}, {})
    for head in inv['heads']:
        obj = objects.get(head['id'])
        event, grace = notes[head['note_id']]
        nid, eid = head['note_id'], event['event_id']
        tone_ids = tone_map[nid]['note_ids'] if nid in tone_map else [nid]
        event_ids = event_map[eid]['event_ids'] if eid in event_map else [eid]
        alternate = auxiliary.get(event['event_id'])
        if alternate:
            require(obj is not None and obj.get('owner_kind') == 'ossia_alternative'
                and obj.get('ossia_window_id') == alternate['window_id']
                and obj.get('ossia_alternative_id') == alternate['alternative_id']
                and obj.get('alternative_event_id') == event['event_id']
                and obj.get('alternative_note_id') == head['note_id']
                and obj.get('host_staff_id') == alternate['host_staff_id']
                and obj['tone_ids'] == obj['semantic_event_ids'] == [], 'PIANO_CLEARANCE_ALTERNATIVE_HEAD_OWNER')
        require(obj is not None and obj['class_key'].startswith('notehead_')
            and nid == tone_ids[0] and eid == event_ids[0]
            and (alternate or obj['tone_ids'] == tone_ids and obj['semantic_event_ids'] == event_ids)
            and head['event_id'] == event['event_id']
            and head['is_grace'] is (grace is not None) and head['display_staff_id'] == aliases[event['display_staff_id']]
            and obj['system_id'] == head['system_id'] and obj['display_staff_id'] == head['display_staff_id']
            and (alternate or obj['voice_id'] == event['voice_id'] and obj['semantic_staff_id'] == event['semantic_staff_id'])
            and obj['measure_number'] == event['measure_index'],
            'PIANO_CLEARANCE_HEAD_SOURCE_OWNER')
        record = evidence[head['id']]
        require(record['role'] == 'notehead' and record['source_owner'] == {
            'note_id': head['note_id'], 'event_id': event['event_id'], 'semantic_staff_id': event['semantic_staff_id'],
            'display_staff_id': head['display_staff_id'], 'voice_id': event['voice_id'], 'grace_group_id': grace},
            'PIANO_CLEARANCE_HEAD_EVIDENCE_OWNER')
        surface = surfaces.get(record.get('staff_surface_id'))
        require(surface is not None and surface['system_id'] == head['system_id']
            and surface['display_staff_id'] == head['display_staff_id'], 'PIANO_CLEARANCE_HEAD_STAFF_REFERENCE')
        xs = [x for contour in head['contours'] for x, _ in contour]
        space = y_at_x(surface['local_spacing_px'], (min(xs) + max(xs)) / 2)
        require(abs(space - head['staff_space_px']) <= 1e-7, 'PIANO_CLEARANCE_ACTUAL_STAFF_SPACE')
    expected_heads = {r['visual_id'] for r in visual['objects'] if r['class_key'].startswith('notehead_')}
    require({r['id'] for r in inv['heads']} == expected_heads, 'PIANO_CLEARANCE_ALL_ACTUAL_HEADS')
    relations = {k: r for k, r in printed_relations.items() if r['kind'] == 'beam'}
    expected_groups = {r['relation_id'] for r in visual['relations'] if r['kind'] == 'beam'}
    expected_groups.update(r['alternative_relation_id'] for r in visual['objects']
        if r['class_key'] == 'beam' and r.get('owner_kind') == 'ossia_alternative')
    require({g['id'] for g in inv['groups']} == expected_groups, 'PIANO_CLEARANCE_ALL_SOURCE_BEAMS')
    for group in inv['groups']:
        r = relations[group['id']]
        require(group['event_ids'] == r['event_ids'] and group['beam_levels'] == r['beam_levels']
            and group['breaks'] == r['breaks'], 'PIANO_CLEARANCE_BEAM_SOURCE_MEMBERSHIP')
    beam_ids = {r['id'] for r in inv['beams']}
    stem_ids = {r['id'] for r in inv['stems']}
    obstacle_ids = {r['id'] for r in inv['obstacles']}
    require(beam_ids == {r['visual_id'] for r in objects.values() if r['class_key'] == 'beam'},
        'PIANO_CLEARANCE_ALL_ACTUAL_BEAM_POLYGONS')
    required_obstacles = {r['visual_id'] for r in objects.values() if _required_obstacle(r)} - stem_ids
    require(required_obstacles | set(text) <= obstacle_ids, 'PIANO_CLEARANCE_REQUIRED_OBSTACLE_MEMBERSHIP')
    expected_evidence = {r['id'] for category in ('heads', 'beams', 'stems', 'obstacles') for r in inv[category]} | staff_ids
    require(set(evidence) == expected_evidence, 'PIANO_CLEARANCE_EVIDENCE_MEMBERSHIP')
    for category in ('heads', 'beams', 'stems', 'obstacles'):
        for row in inv[category]:
            record = evidence.get(row['id']); obj = objects.get(row['id']); region = text.get(row['id'])
            require(obj is not None or region is not None, 'PIANO_CLEARANCE_PRIMITIVE_JOIN')
            owner = obj if obj is not None else region
            require(owner['system_id'] == row['system_id'], 'PIANO_CLEARANCE_PRIMITIVE_SYSTEM')
            _record_join(row['id'], record, visual, obj=obj, region=region)
            actual = contours_from_evidence(record)
            if obj is not None:
                _linear_join(record, actual, obj['geometry'])
            else:
                _inside_geometry(actual, region['geometry'])
                outline = outlines.get(record['source_shape_number'])
                if outline is not None:
                    require(outline['region_id'] == region['region_id']
                        and outline['source_node_number'] == record['source_node_number']
                        and outline['system_id'] == row['system_id'], 'PIANO_CLEARANCE_TEXT_OUTLINE_JOIN')
                    _inside_geometry(actual, outline['geometry'])
            if category == 'stems':
                points, width = _stroke(record)
                require(_same_points(points, row['points']) or _same_points(points[::-1], row['points']),
                    'PIANO_CLEARANCE_STEM_ACTUAL_CENTERLINE')
                require(abs(width - row['stroke_width_px']) <= 1e-7, 'PIANO_CLEARANCE_STEM_ACTUAL_WIDTH')
                alternate = auxiliary.get(row['event_id'])
                require(obj['class_key'] == 'stem' and (obj.get('owner_kind') == 'ossia_alternative'
                    and obj.get('alternative_event_id') == row['event_id'] and obj['semantic_event_ids'] == []
                    if alternate else obj['semantic_event_ids'] == [row['event_id']] and row['group_id'] in obj['relation_ids'])
                    and record['role'] == 'stem'
                    and record['source_owner'] == {'group_id': row['group_id'], 'event_id': row['event_id'],
                        'system_id': row['system_id'], 'note_ids': [n['note_id'] for n in events[row['event_id']]['notes']]},
                    'PIANO_CLEARANCE_STEM_EVENT')
            else:
                expected = [row['polygon']] if category == 'beams' else row['contours']
                require(_same_contours(actual, expected), 'PIANO_CLEARANCE_LITERAL_VECTOR_REPLAY')
            if category == 'beams':
                require((obj.get('owner_kind') == 'ossia_alternative' and obj.get('alternative_relation_id') == row['group_id']
                    and obj['relation_ids'] == [] if row['group_id'] in auxiliary else row['group_id'] in obj['relation_ids']) and obj['class_key'] == 'beam'
                    and record['role'] == 'beam' and record['source_owner'] == {
                        'group_id': row['group_id'], 'system_id': row['system_id']},
                    'PIANO_CLEARANCE_BEAM_PRIMITIVE_OWNER')
            if category == 'obstacles':
                require(record['role'] == row['kind'] and record['source_owner'] ==
                    _obstacle_owner(record, source, notes, events, owner), 'PIANO_CLEARANCE_OBSTACLE_SOURCE_OWNER')
                if 'rest_glyph_id' in row or (obj and obj['class_key'] == 'ledger_line' and row['kind'] == 'rest'):
                    glyph = objects.get(row.get('rest_glyph_id'))
                    event_id = record['source_owner'].get('event_id')
                    require(obj and obj['class_key'] == 'ledger_line' and glyph
                        and glyph['class_key'].startswith('rest_')
                        and event_id in events and events[event_id]['kind'] in {'rest', 'mrest'}
                        and glyph['source_svg_id'] == obj['source_svg_id'] == event_id
                        and glyph['system_id'] == obj['system_id']
                        and record['vector_components'][0]['kind'] == 'stroke'
                        and any('ledgerLines' in t['attributes'].get('class','').split()
                                for t in record['ancestor_chain']),
                        'PIANO_CLEARANCE_REST_LEDGER_GLYPH')
                if region is not None:
                    expected_kind = 'fingering' if region['role'] == 'fingering' else (
                        'hand_label' if region.get('owner_kind') == 'piano_hand' else 'text')
                    require(row['kind'] == expected_kind, 'PIANO_CLEARANCE_TEXT_OBSTACLE_ROLE')
                elif obj['class_key'] in {'piano_hand_bracket', 'fingering_subset_bracket', 'stem'}:
                    require(row['kind'] == {'piano_hand_bracket': 'hand_bracket',
                        'fingering_subset_bracket': 'fingering_bracket', 'stem': 'unbeamed_stem'}[obj['class_key']],
                        'PIANO_CLEARANCE_OBSTACLE_ROLE')
    shapes = geometry_rows(inv)
    require(visual.get('piano_clearance_shapes') == shapes, 'PIANO_CLEARANCE_TRANSPORT_SOURCE')
    return validate_inventory(inv)


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    page = selected_page_policy(dataset.parents[row['parent_id']], row.get('view_id')) or {}
    if 'piano_engraving' not in page:
        require('piano_clearance' not in visual and 'piano_clearance' not in alignment
            and 'piano_clearance_shapes' not in visual,
            'PIANO_CLEARANCE_UNSELECTED_EVIDENCE')
        return None
    engraving = read_json(render['engraving'])
    require(engraving['page_layout'] == page, 'PIANO_CLEARANCE_PAGE_POLICY')
    clean = dataset.by_id[row['clean_parent_id']]
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    ca = read_json(clean['roles']['alignment'])
    metadata = read_json(clean['roles']['staff_metadata'])
    require(metadata.get('page_id') == cv['page_id'] and metadata.get('raster_size') == cv['raster_size']
        and metadata.get('coordinate_space') == cv['coordinate_space'] == 'CLEAN_PX',
        'PIANO_CLEARANCE_CLEAN_METADATA_FRAME')
    compute = lambda: validate_clean(source, engraving, cv, ca, cs,
        final_svg_sha256=metadata.get('final_svg_sha256'))
    session = getattr(dataset, 'session', None)
    key = canonical_digest({'validator': 'piano-clearance-reader-v1', 'source': source,
        'engraving': engraving, 'visual': cv, 'alignment': ca, 'staff': cs,
        'clean_target_metadata': metadata, 'font_id': row['font_id']})
    result = session.validated_json(key, compute) if session is not None else compute()
    require(visual.get('piano_clearance') == cv['piano_clearance']
        and alignment.get('piano_clearance') == ca['piano_clearance'], 'PIANO_CLEARANCE_CLEAN_VECTOR_REFERENCE')
    if transform is not None:
        from .primitive_transport import PrimitiveTransport
        transport = PrimitiveTransport(transform['transform'], page_map=capture_map, legacy_paper=True)
        actual = visual.get('piano_clearance_shapes')
        expected = cv['piano_clearance_shapes']
        require(type(actual) is list and len(actual) == len(expected), 'PIANO_CLEARANCE_CHILD_SHAPE_COUNT')
        for a, b in zip(expected, actual):
            require({k: v for k, v in a.items() if k != 'geometry'} ==
                {k: v for k, v in b.items() if k != 'geometry'}, 'PIANO_CLEARANCE_CHILD_OWNER')
            transport.validate(a['geometry'], b['geometry'], prefix='PIANO_CLEARANCE_CHILD')
    return {'policy_id': 'piano-beam-clearance-v1', 'scope': 'GEOMETRIC_CLEARANCE_VERIFIED_SCOPED',
        'observation': result, 'child_geometry_replayed': transform is not None,
        'global_exact_visible_ink': 'NOT_COMPUTED', 'formal_legibility': 'NOT_COMPUTED'}
