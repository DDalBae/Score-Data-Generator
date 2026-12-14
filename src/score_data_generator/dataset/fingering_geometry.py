"""Independent actual digit, chord-subset bracket and child geometry joins."""
from math import sqrt
import re

from .contract import require
from .fingering import controls, validate_source
from .grouped_graph import _index
from .piano_hand import _geometry_projection
from .piano_hand_geometry import _box, _close, _overlap, _primitive_boxes, _staff, _union
from .primitive_transport import PrimitiveTransport, clean_linear_geometry


def _marked(row):
    return (row.get('owner_kind') == 'fingering_subset' or 'fingering_group_id' in row
        or row.get('class_key') == 'fingering_subset_bracket')


def _groups(source, engraving):
    plan = validate_source(source)
    if plan is None:
        return {}, {}
    selected = controls(source, engraving.get('page_layout', {}).get('fingering'))
    from score_data_generator.notation.piano_display import display_owner
    return {g['group_id']: {**display_owner(source, g), 'printed': all(selected[c]['printed'] for c in g['control_ids'])}
        for g in plan['groups']}, selected


def validate_links(source, engraving, visual, alignment):
    objects = [r for r in visual.get('objects', []) if _marked(r)]
    links = [r for r in alignment.get('links', []) if _marked(r)]
    if 'fingering_plan' not in source:
        require('fingering_subsets' not in visual and 'fingering_subsets' not in alignment
            and not objects and not links, 'FINGERING_UNSELECTED_SUBSET_CARRIERS')
        return None
    require(type(engraving) is dict, 'FINGERING_ENGRAVING_REQUIRED')
    groups, _ = _groups(source, engraving)
    events = {e['event_id']: e for e in source['events']}
    layouts = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    measures = {n for layout in layouts for n in layout['measure_numbers']}
    expected = {key for key, g in groups.items() if events[g['event_id']]['measure_index'] in measures}
    rows = _index(visual.get('fingering_subsets'), 'group_id', 'FINGERING_SUBSET_IDS')
    aligned = _index(alignment.get('fingering_subsets'), 'group_id', 'FINGERING_SUBSET_ALIGNMENT_IDS')
    require(rows.keys() == aligned.keys() == expected, 'FINGERING_SUBSET_MEMBERSHIP')
    frame = visual.get('coordinate_space')
    require(frame in {'CLEAN_PX', 'DEGRADED_PX'}, 'FINGERING_SUBSET_FRAME')
    for key, row in rows.items():
        require(row == aligned[key] if frame == 'CLEAN_PX' else
            _geometry_projection(row, frame) == _geometry_projection(aligned[key], 'CLEAN_PX'),
            'FINGERING_SUBSET_ALIGNMENT_BINDING')
    carriers = {key + '_subset' for key in groups}
    objects = [r for r in visual.get('objects', []) if _marked(r) or r.get('source_svg_id') in carriers]
    links = [r for r in alignment.get('links', []) if _marked(r) or r.get('source_svg_id') in carriers]
    object_map = _index(objects, 'visual_id', 'FINGERING_SUBSET_OBJECT_IDS')
    link_map = _index(links, 'visual_id', 'FINGERING_SUBSET_LINK_IDS')
    require(object_map.keys() == link_map.keys(), 'FINGERING_SUBSET_OBJECT_LINK_MEMBERSHIP')
    shapes = {o.get('source_shape_number'): o for o in objects}
    require(len(shapes) == len(objects), 'FINGERING_SUBSET_SHAPE_IDS')
    used = set()
    for identity, row in rows.items():
        group = groups[identity]; event = events[group['event_id']]
        require(set(row) == set(group) | {'status', 'fragments'}
            and all(row[k] == v for k, v in group.items())
            and row['status'] == ('PRINTED' if group['printed'] else 'SOURCE_ONLY_NOT_PRINTED'),
            'FINGERING_SUBSET_SOURCE_BINDING')
        require(type(row['fragments']) is list and len(row['fragments']) == int(group['printed']),
            'FINGERING_SUBSET_FRAGMENT_MEMBERSHIP')
        if not group['printed']:
            continue
        fragment = row['fragments'][0]
        layout = next(s for s in layouts if event['measure_index'] in s['measure_numbers'])
        ordinal = layouts.index(layout) + 1; system = visual['page_id'] + f'.system_{ordinal:03d}'
        owner = {k: group[k] for k in ('group_id', 'event_id', 'note_ids', 'control_ids', 'hand',
            'part_id', 'voice_id', 'semantic_staff_id', 'display_staff_id', 'side')}
        owner.update(page_id=visual['page_id'], page_no=visual['page_no'], system_id=system,
            engraving_system_id=layout['system_id'], native_system_number=ordinal,
            measure_number=event['measure_index'], source_svg_id=identity + '_subset',
            fragment_id=system + '.' + identity + '.fingering_subset', provenance='SOURCE_BOUND_RENDERER_FINALIZER')
        require(all(fragment.get(k) == v for k, v in owner.items())
            and type(fragment.get('native_system_id')) is str and fragment['native_system_id'],
            'FINGERING_SUBSET_FRAGMENT_OWNER')
        primitives = fragment.get('primitives'); numbers = fragment.get('shape_numbers')
        require(type(primitives) is list and len(primitives) == 3
            and [p.get('role') for p in primitives] == ['vertical', 'top_hook', 'bottom_hook']
            and type(numbers) is list and len(numbers) == len(set(numbers)) == 3
            and not used.intersection(numbers) and [p.get('source_shape_number') for p in primitives] == numbers,
            'FINGERING_SUBSET_PRIMITIVE_MEMBERSHIP')
        used.update(numbers)
        physical = {k: group[k] for k in ('hand', 'part_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')}
        physical.update(owner_kind='fingering_subset', fingering_group_id=identity,
            source_svg_id=identity + '_subset', source_member_event_ids=[group['event_id']],
            source_member_note_ids=group['note_ids'], relation_ids=[identity], page_id=visual['page_id'], system_id=system)
        for primitive in primitives:
            obj = shapes.get(primitive['source_shape_number'])
            require(obj is not None, 'FINGERING_SUBSET_PRIMITIVE_OBJECT')
            link = link_map[obj['visual_id']]
            require(all(obj.get(k) == v and link.get(k) == v for k, v in physical.items())
                and obj['class_key'] == 'fingering_subset_bracket'
                and obj.get('semantic_event_ids') == obj.get('tone_ids') == []
                and link.get('event_ids') == link.get('note_ids') == []
                and primitive.get('geometry') == obj.get('geometry')
                and primitive.get('source_node_number') == obj.get('source_node_number')
                and type(primitive.get('primitive_sha256')) is str
                and re.fullmatch('[a-f0-9]{64}', primitive['primitive_sha256']), 'FINGERING_SUBSET_PRIMITIVE_OWNER')
    require(used == set(shapes), 'FINGERING_SUBSET_EXCLUSIVE_CARRIERS')
    return rows


def validate_document(source, engraving, document, visual, alignment):
    if 'fingering_plan' not in source:
        require('fingering_subset_chains' not in document, 'FINGERING_UNSELECTED_DOCUMENT')
        return
    groups, _ = _groups(source, engraving)
    chains = _index(document.get('fingering_subset_chains'), 'group_id', 'FINGERING_DOCUMENT_GROUPS')
    require(chains.keys() == groups.keys(), 'FINGERING_DOCUMENT_GROUPS')
    events = {e['event_id']: e for e in source['events']}
    local = {g['group_id']: g for g in alignment['fingering_subsets']}
    for identity, group in groups.items():
        chain = chains[identity]
        require(set(chain) == set(group) | {'status', 'print_status', 'fragments'}
            and all(chain[k] == v for k, v in group.items()) and chain['status'] == 'PASSED'
            and chain['print_status'] == ('PRINTED' if group['printed'] else 'SOURCE_ONLY_NOT_PRINTED')
            and type(chain['fragments']) is list and len(chain['fragments']) == int(group['printed']),
            'FINGERING_DOCUMENT_SOURCE_BINDING')
        if group['printed']:
            fragment = chain['fragments'][0]; number = events[group['event_id']]['measure_index']
            layout = next(s for s in engraving['systems'] if number in s['measure_numbers'])
            page = source['score_id'] + f'_p{layout["page_number"]:03d}'
            systems = [s for s in engraving['systems'] if s['page_number'] == layout['page_number']]
            system = page + f'.system_{systems.index(layout) + 1:03d}'
            require(fragment.get('page_id') == page and fragment.get('system_id') == system
                and fragment.get('fragment_id') == system + '.' + identity + '.fingering_subset'
                and all(fragment.get(k) == group[k] for k in ('group_id', 'event_id', 'note_ids', 'control_ids')),
                'FINGERING_DOCUMENT_FRAGMENT_OWNER')
        expected = [f for f in chain['fragments'] if f['page_id'] == visual['page_id']]
        require(expected == local.get(identity, {'fragments': []})['fragments'], 'FINGERING_DOCUMENT_PAGE_BINDING')


def _head(visual, source, note_id, system):
    event = next(e for e in source['events'] if any(n['note_id'] == note_id for n in e['notes']))
    found = [o for o in visual['objects'] if o['class_key'].startswith('notehead_') and o.get('tone_ids') == [note_id]]
    require(len(found) == 1 and found[0]['system_id'] == system
        and found[0]['semantic_event_ids'] == [event['event_id']]
        and all(found[0].get(k) == event[k] for k in ('voice_id', 'semantic_staff_id', 'display_staff_id')),
        'FINGERING_ACTUAL_NOTEHEAD_OWNER')
    return _box(found[0]['geometry']['bbox_xyxy'])


def _clear(boxes, ignored, obstacles, size, margin):
    for box in boxes:
        require(box[0] >= margin - 1e-6 and box[1] >= margin - 1e-6
            and box[2] <= size[0] - margin + 1e-6 and box[3] <= size[1] - margin + 1e-6,
            'FINGERING_FINAL_PAGE_CLEARANCE')
        require(not any(_overlap(box, other) for key, other in obstacles.items() if key not in ignored),
            'FINGERING_FINAL_OBSTACLE_CLEARANCE')


def validate_clean(source, engraving, visual, alignment, staff):
    rows = validate_links(source, engraving, visual, alignment)
    if rows is None:
        return []
    from .notation_graph import validate_notation_links
    from .page_policy import page_size_mm
    validate_notation_links(source, visual, alignment, engraving=engraving)
    require(visual['coordinate_space'] == 'CLEAN_PX' and staff['coordinate_space'] == 'RASTER_PIXEL',
        'FINGERING_CLEAN_FRAME')
    size = visual['raster_size']; margin = engraving['page_layout']['margin_mm'] * size[0] / page_size_mm(engraving['page_layout'])[0]
    obstacles = _primitive_boxes(visual); observations = []
    selected = controls(source, engraving.get('page_layout', {}).get('fingering'))
    for region in visual['text_regions']:
        control = selected.get(region.get('notation_control_id'))
        if control is None:
            continue
        require(control['printed'], 'FINGERING_HIDDEN_DIGIT_INK')
        _head(visual, source, control['note_id'], region['system_id'])
        ignored = set(region['source_shape_numbers']) | {('text', region['region_id'])}
        _clear([_box(region['geometry']['bbox_xyxy'])], ignored, obstacles, size, margin)
        observations.append({'control_id': control['control_id'], 'status': 'PRINTED', 'digit': control['digit']})
    events = {e['event_id']: e for e in source['events']}
    for row in rows.values():
        if not row['printed']:
            observations.append({'group_id': row['group_id'], 'status': 'SOURCE_ONLY_NOT_PRINTED', 'carrier_count': 0})
            continue
        fragment = row['fragments'][0]; event = events[row['event_id']]; system = fragment['system_id']
        metrics = _staff(visual, staff, system, row['display_staff_id'], event['measure_index'])
        space = metrics['space']
        staff_shapes = sorted(o['source_shape_number'] for o in visual['objects'] if o['class_key'] == 'staff_line'
            and o.get('source_svg_id') == metrics['id'] and o['system_id'] == system
            and o.get('measure_number') == event['measure_index'] and o.get('display_staff_id') == row['display_staff_id'])
        require(fragment.get('staff_source_svg_id') == metrics['id']
            and fragment.get('allowed_staff_line_shape_numbers') == staff_shapes and len(staff_shapes) == 5
            and abs(fragment['staff_space_px'] - space) <= 1e-6, 'FINGERING_ACTUAL_STAFF_BINDING')
        offset = fragment.get('offset_staff_spaces')
        require(type(offset) in (int, float) and offset in [0.75 + i * 0.5 for i in range(8)],
            'FINGERING_BRACKET_OFFSET_DOMAIN')
        selected_heads = [_head(visual, source, n, system) for n in row['note_ids']]
        all_heads = [_head(visual, source, n['note_id'], system) for n in event['notes']]
        centers = [(b[1] + b[3]) / 2 for b in selected_heads]; y0, y1 = min(centers), max(centers)
        sign = -1 if row['side'] == 'left' else 1
        edge = min(b[0] for b in all_heads) if sign < 0 else max(b[2] for b in all_heads)
        x = edge + sign * offset * space
        expected = [[[x, y0], [x, y1]], [[x, y0], [x - sign * .35 * space, y0]],
            [[x, y1], [x - sign * .35 * space, y1]]]
        boxes = []
        for primitive, points in zip(fragment['primitives'], expected, strict=True):
            geometry = primitive['geometry']
            clean_linear_geometry(geometry, prefix='FINGERING_BRACKET', conservative_bbox=True)
            require(geometry['kind'] == 'polyline' and len(geometry['points']) == 2 and y0 < y1
                and all(_close(a, b) for a, b in zip(geometry['points'], points, strict=True))
                and abs(geometry.get('stroke_width_upper_bound_px', -1) - .12 * sqrt(2) * space) <= 1e-6
                and geometry.get('stroke_join_cap_extent_factor') == 1, 'FINGERING_BRACKET_ACTUAL_ENDPOINTS')
            boxes.append(_box(geometry['bbox_xyxy']))
        require(fragment['geometry'].get('kind') == 'conservative_envelope'
            and fragment['geometry'].get('frame') == 'CLEAN_PX'
            and _close(fragment['geometry']['bbox_xyxy'], _union(boxes))
            and all(b[0] >= metrics['left'] - 1e-6 and b[2] <= metrics['right'] + 1e-6 for b in boxes),
            'FINGERING_BRACKET_FINAL_ENVELOPE')
        _clear(boxes, set(fragment['shape_numbers']) | set(staff_shapes), obstacles, size, margin)
        observations.append({'group_id': row['group_id'], 'status': 'PRINTED', 'primitive_count': 3,
            'scope': 'ACTUAL_PRIMITIVE_ENVELOPES_NOT_SILHOUETTES'})
    return observations


def validate_capture(source, clean, child, transform, *, capture_map=None):
    replay = PrimitiveTransport(transform['transform'], page_map=capture_map, conservative_clean_bbox=True)
    def compare(before, after):
        if type(before) is dict:
            require(type(after) is dict, 'FINGERING_CAPTURE_STRUCTURE')
            if 'kind' in before and 'frame' in before:
                replay.validate(before, after, prefix='FINGERING_CAPTURE')
            else:
                require(set(after) == set(before) | ({'clean_visibility'} if 'visibility' in before else set()),
                    'FINGERING_CAPTURE_OWNER_FIELDS')
                for key, value in before.items():
                    if key == 'visibility':
                        expected = {'OUTSIDE_PAGE': 'OUTSIDE_PAGE', 'CLIPPED': 'PARTIALLY_CLIPPED'}.get(after['geometry']['clipping'], value)
                        require(after[key] == expected and after.get('clean_visibility') == value, 'FINGERING_CAPTURE_VISIBILITY')
                    else:
                        compare(value, after[key])
        elif type(before) is list:
            require(type(after) is list and len(before) == len(after), 'FINGERING_CAPTURE_MEMBERSHIP')
            for a, b in zip(before, after, strict=True):
                compare(a, b)
        else:
            require(before == after, 'FINGERING_CAPTURE_OWNER')
    compare(clean['fingering_subsets'], child['fingering_subsets'])
    ids = {r['control_id'] for r in source['fingering_plan']['controls']}
    for key, identity, selected in (('objects', 'visual_id', _marked),
            ('relations', 'relation_id', lambda r: r['relation_id'] in ids),
            ('text_regions', 'region_id', lambda r: r.get('notation_control_id') in ids)):
        a = {r[identity]: r for r in clean[key] if selected(r)}
        b = {r[identity]: r for r in child[key] if selected(r)}
        require(a.keys() == b.keys(), 'FINGERING_CAPTURE_CARRIER_MEMBERSHIP')
        for name, before in a.items():
            compare(before, b[name])
