"""Independent final hand geometry and child transport over stored primitives."""
from math import isfinite, sqrt
from statistics import median

from .contract import require
from .piano_hand import _marked, validate_links
from .primitive_transport import clean_linear_geometry


def _box(value):
    require(type(value) in (list, tuple) and len(value) == 4
        and all(type(v) in (int, float) and isfinite(v) for v in value)
        and value[0] <= value[2] and value[1] <= value[3], 'PIANO_HAND_ACTUAL_BOX')
    return value


def _close(a, b):
    return len(a) == len(b) and all(abs(x - y) <= 1e-6 for x, y in zip(a, b))


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
        max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) - 1e-6 and max(a[1], b[1]) < min(a[3], b[3]) - 1e-6


def _staff(visual, staff, system_id, staff_id, measure):
    lines = [r for r in visual['objects'] if r.get('class_key') == 'staff_line'
        and r.get('system_id') == system_id and r.get('display_staff_id') == staff_id
        and r.get('measure_number') == measure]
    require(len(lines) == 5, 'PIANO_HAND_OWNED_FIVE_STAFF_LINES')
    points = [r['geometry'].get('points') for r in lines]
    require(all(type(p) is list and len(p) >= 2 and all(len(v) == 2 for v in p)
        and max(v[1] for v in p) - min(v[1] for v in p) <= 1e-6 for p in points),
        'PIANO_HAND_HORIZONTAL_STAFF')
    ys = sorted(p[0][1] for p in points)
    space = median(b - a for a, b in zip(ys, ys[1:]))
    left, right = [min(v[0] for v in p) for p in points], [max(v[0] for v in p) for p in points]
    ids = {r.get('source_svg_id') for r in lines}
    surfaces = [r for r in staff['surfaces'] if r['system_id'] == system_id
        and r['display_staff_id'] == staff_id]
    require(space > 0 and max(left) - min(left) <= 1e-6 and max(right) - min(right) <= 1e-6
        and len(ids) == 1 and None not in ids and len(surfaces) == 1
        and surfaces[0]['line_count'] == 5 and ids <= set(surfaces[0]['source_staff_group_ids'])
        and abs(median(v for _, v in surfaces[0]['local_spacing_px']) - space) <= 1e-6,
        'PIANO_HAND_STAFF_SURFACE_BINDING')
    return {'id': next(iter(ids)), 'left': left[0], 'right': right[0],
        'top': ys[0], 'bottom': ys[-1], 'space': space}


def _note_x(visual, source, note_id, system_id):
    event = next(e for e in source['events'] if any(n['note_id'] == note_id for n in e.get('notes', ())))
    heads = [r for r in visual['objects'] if r.get('class_key', '').startswith('notehead_')
        and r.get('tone_ids') == [note_id]]
    require(len(heads) == 1 and heads[0].get('system_id') == system_id
        and heads[0].get('semantic_event_ids') == [event['event_id']]
        and all(heads[0].get(k) == event[k] for k in ('voice_id', 'semantic_staff_id', 'display_staff_id')),
        'PIANO_HAND_ACTUAL_NOTEHEAD_OWNER')
    box = _box(heads[0]['geometry']['bbox_xyxy'])
    return (box[0] + box[2]) / 2


def _primitive_boxes(visual):
    """Actual primitive envelopes, including ordinary and dedicated graphs."""
    result = {}
    def visit(value):
        if type(value) is dict:
            number = value.get('source_shape_number')
            geometry = value.get('geometry', {})
            if type(number) is int and geometry.get('bbox_xyxy') is not None:
                box = _box(geometry['bbox_xyxy'])
                require(number not in result or _close(result[number], box), 'PIANO_HAND_ACTUAL_PRIMITIVE_ALIAS')
                result[number] = box
            for child in value.values():
                visit(child)
        elif type(value) is list:
            for child in value:
                visit(child)
    visit(visual)
    # Noncompact text has its actual union envelope but no per-glyph rows.
    for region in visual['text_regions']:
        if not set(region.get('source_shape_numbers', ())) <= result.keys():
            result[('text', region['region_id'])] = _box(region['geometry']['bbox_xyxy'])
    return result


def _clear(boxes, own_shapes, own_regions, obstacles, width, height, margin):
    for box in boxes:
        require(box[0] >= margin - 1e-6 and box[1] >= margin - 1e-6
            and box[2] <= width - margin + 1e-6 and box[3] <= height - margin + 1e-6,
            'PIANO_HAND_FINAL_PAGE_CLEARANCE')
        require(not any(_overlap(box, other) for number, other in obstacles.items()
            if number not in own_shapes and number not in {('text', n) for n in own_regions}),
            'PIANO_HAND_FINAL_OBSTACLE_CLEARANCE')


def _label_geometry(item, placement, metrics):
    box = _box(item['geometry'].get('bbox_xyxy'))
    require(item['geometry'].get('frame') == 'CLEAN_PX'
        and item['geometry'].get('kind') == 'conservative_envelope', 'PIANO_HAND_LABEL_GEOMETRY')
    clean_linear_geometry(item['baseline'], prefix='PIANO_HAND_BASELINE')
    require(item['baseline']['kind'] == 'polyline' and len(item['baseline']['points']) == 2
        and item['baseline']['points'][0] != item['baseline']['points'][1], 'PIANO_HAND_LABEL_BASELINE')
    require(box[3] <= metrics['top'] - .5 * metrics['space'] + 1e-6 if placement == 'above'
        else box[1] >= metrics['bottom'] + .5 * metrics['space'] - 1e-6,
        'PIANO_HAND_FINAL_OWN_STAFF_CLEARANCE')
    return box


def validate_clean(source, engraving, visual, alignment, staff):
    """Recheck final geometry after all layout stages, without renderer imports."""
    rows = validate_links(source, visual, alignment, engraving=engraving)
    if rows is None:
        return []
    require(visual.get('coordinate_space') == 'CLEAN_PX'
        and staff.get('coordinate_space') == 'RASTER_PIXEL', 'PIANO_HAND_CLEAN_FRAME')
    width, height = visual['raster_size']
    from .page_policy import page_size_mm
    policy = engraving['page_layout']
    margin = policy['margin_mm'] * width / page_size_mm(policy)[0]
    obstacles = _primitive_boxes(visual)
    events = {n['note_id']: e for e in source['events'] for n in e.get('notes', ())}
    observations = []
    for row in rows.values():
        for fragment in row['fragments']:
            system, display = fragment['system_id'], fragment['display_staff_id']
            first = _staff(visual, staff, system, display, min(fragment['measure_numbers']))
            last = _staff(visual, staff, system, display, max(fragment['measure_numbers']))
            space = first['space']
            require(abs(fragment['staff_space_px'] - space) <= 1e-6 and abs(last['space'] - space) <= 1e-6,
                'PIANO_HAND_ACTUAL_STAFF_SPACE')
            native = [s for s in visual.get('compact_text_lane_systems', []) if s['system_id'] == system]
            if native:
                require(len(native) == 1 and native[0]['native_system_id'] == fragment['native_system_id'],
                    'PIANO_HAND_ACTUAL_NATIVE_SYSTEM')
            if fragment['semantic_start_present']:
                x0 = _note_x(visual, source, fragment['start_anchor_id'], system)
            else:
                require(fragment['start_anchor_id'] == first['id'], 'PIANO_HAND_ACTUAL_STAFF_START')
                x0 = first['left'] + .25 * space
            if fragment['semantic_end_present']:
                x1 = _note_x(visual, source, fragment['end_anchor_id'], system)
            else:
                require(fragment['end_anchor_id'] == last['id'], 'PIANO_HAND_ACTUAL_STAFF_END')
                x1 = last['right'] - .25 * space
            label_boxes = [_label_geometry(item, row['placement'], first) for item in fragment['labels']]
            own_shapes = set(fragment['shape_numbers']) | {n for item in fragment['labels'] for n in item['shape_numbers']}
            own_regions = {item['region_id'] for item in fragment['labels']}
            boxes = []
            if row['kind'] == 'point':
                require(fragment['geometry'] == {'kind': 'NOT_COMPUTED', 'frame': 'CLEAN_PX',
                    'reason': 'explicit_point_label'}, 'PIANO_HAND_POINT_HAS_BRACKET')
            else:
                geometries = [p['geometry'] for p in fragment['primitives']]
                for geometry in geometries:
                    clean_linear_geometry(geometry, prefix='PIANO_HAND_BRACKET', conservative_bbox=True)
                    require(geometry['kind'] == 'polyline' and len(geometry['points']) == 2
                        and abs(geometry.get('stroke_width_upper_bound_px', -1) - .12 * sqrt(2) * space) <= 1e-6
                        and geometry.get('stroke_join_cap_extent_factor') == 1,
                        'PIANO_HAND_BRACKET_LINEAR_STROKE')
                    boxes.append(_box(geometry['bbox_xyxy']))
                a, b = geometries[0]['points']
                if label_boxes:
                    x0 = max(x0, label_boxes[0][2] + .35 * space)
                    require(abs(a[1] - (label_boxes[0][1] + label_boxes[0][3]) / 2) <= 1e-6,
                        'PIANO_HAND_BRACKET_LABEL_LANE')
                else:
                    edge = first['top'] if row['placement'] == 'above' else first['bottom']
                    distance = (edge - a[1] if row['placement'] == 'above' else a[1] - edge) / space
                    require(distance >= .75 - 1e-6, 'PIANO_HAND_CONTINUATION_STAFF_LANE')
                require(x1 > x0 and _close(a, [x0, b[1]]) and _close(b, [x1, a[1]]),
                    'PIANO_HAND_BRACKET_ACTUAL_ANCHORS')
                if fragment['semantic_end_present']:
                    c, d = geometries[1]['points']
                    sign = 1 if row['placement'] == 'above' else -1
                    require(_close(c, b) and _close(d, [x1, b[1] + sign * .45 * space]),
                        'PIANO_HAND_BRACKET_TERMINAL_HOOK')
                require(fragment['geometry'].get('kind') == 'conservative_envelope'
                    and fragment['geometry'].get('frame') == 'CLEAN_PX'
                    and _close(_box(fragment['geometry'].get('bbox_xyxy')), _union(boxes)),
                    'PIANO_HAND_BRACKET_FRAGMENT_ENVELOPE')
            _clear(boxes + label_boxes, own_shapes, own_regions, obstacles, width, height, margin)
            observations.append({'group_id': row['group_id'], 'fragment_id': fragment['fragment_id'],
                'status': 'PASSED', 'scope': 'ACTUAL_PRIMITIVE_ENVELOPES_NOT_SILHOUETTES',
                'primitive_count': len(fragment['primitives']), 'label_count': len(fragment['labels'])})
        for item in row['return_labels']:
            event = events[item['note_id']]
            metrics = _staff(visual, staff, item['system_id'], event['display_staff_id'], event['measure_index'])
            _note_x(visual, source, item['note_id'], item['system_id'])
            box = _label_geometry(item, row['placement'], metrics)
            _clear([box], set(item['shape_numbers']), {item['region_id']}, obstacles, width, height, margin)
        if row['status'] == 'SOURCE_ONLY_NOT_PRINTED':
            observations.append({'group_id': row['group_id'], 'status': row['status'], 'carrier_count': 0})
    return observations


def validate_capture(clean, child, transform, *, capture_map=None):
    """Every nested carrier keeps its owner and follows the checked child map."""
    from .primitive_transport import PrimitiveTransport
    replay = PrimitiveTransport(transform['transform'], page_map=capture_map, conservative_clean_bbox=True)
    def compare(before, after):
        if type(before) is dict:
            require(type(after) is dict, 'PIANO_HAND_CAPTURE_STRUCTURE')
            if before.get('kind') == 'NOT_COMPUTED':
                require(after == {**before, 'frame': 'DEGRADED_PX'}, 'PIANO_HAND_CAPTURE_ABSENT_GEOMETRY')
            elif 'kind' in before and 'frame' in before:
                replay.validate(before, after, prefix='PIANO_HAND_CAPTURE')
            else:
                extra = {'clean_visibility'} if 'visibility' in before else set()
                require(set(after) == set(before) | extra, 'PIANO_HAND_CAPTURE_OWNER_FIELDS')
                for key, value in before.items():
                    if key == 'visibility':
                        clipping = after['geometry']['clipping']
                        expected = {'OUTSIDE_PAGE': 'OUTSIDE_PAGE', 'CLIPPED': 'PARTIALLY_CLIPPED'}.get(clipping, value)
                        require(after[key] == expected and after.get('clean_visibility') == value,
                            'PIANO_HAND_CAPTURE_VISIBILITY')
                    else:
                        compare(value, after[key])
        elif type(before) is list:
            require(type(after) is list and len(before) == len(after), 'PIANO_HAND_CAPTURE_MEMBERSHIP')
            for a, b in zip(before, after, strict=True):
                compare(a, b)
        else:
            require(before == after, 'PIANO_HAND_CAPTURE_OWNER')
    compare(clean.get('piano_hands'), child.get('piano_hands'))
    for key, identity in (('objects', 'visual_id'), ('text_regions', 'region_id')):
        before = {r[identity]: r for r in clean[key] if _marked(r)}
        after = {r[identity]: r for r in child[key] if _marked(r)}
        require(before.keys() == after.keys(), 'PIANO_HAND_CAPTURE_CARRIER_MEMBERSHIP')
        for name, original in before.items():
            compare(original, after[name])
