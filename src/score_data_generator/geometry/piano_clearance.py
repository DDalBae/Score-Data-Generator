"""Portable, bounded piano beam clearance in the final clean pixel frame.

The caller owns SVG extraction and source joins. Contours use nonzero winding
and are flattened *after* every ancestor transform, with error at most
``readability_paths.FLATTEN_ERROR_PX``. Boxes only eliminate candidate pairs.
The 1.0 staff-space floor is this selected product policy, not an engraving law.
Unresolved contact within twice the curve error fails closed; that band never
relaxes the free-stem floor. This does not certify every glyph's visible ink.

Stem points run from the head side to the beam side. Their stroke is a straight
butt-capped segment. Staff and owned ledger support contacts are outside the
obstacle inventory; no notehead/beam pair receives an ownership exemption.
"""
from __future__ import annotations

from math import hypot, isfinite
import re

from .readability_paths import FLATTEN_ERROR_PX, cross, edges, inside, penetration_witness, point_distance

POLICY = 'piano-beam-clearance-v1'
MIN_FREE_STAFF_SPACES = 1.0
CONTACT_ERROR_PX = 2 * FLATTEN_ERROR_PX
ARITHMETIC_EPS_PX = 1e-7
MAX_ROWS = 8192
MAX_CONTOURS = 64
MAX_POINTS_PER_CONTOUR = 8192
MAX_TOTAL_POINTS = 262144


def _require(value, code):
    if not value:
        raise ValueError('PIANO_CLEARANCE_' + code)


def _number(value):
    return type(value) in (int, float) and isfinite(value) and abs(value) <= 1e7


def _fields(row, expected, code):
    _require(type(row) is dict and set(row) == set(expected.split()), code + '_FIELDS')


def _identity(value):
    return type(value) is str and 0 < len(value) <= 512


def _ids(rows, code):
    _require(type(rows) is list and len(rows) <= MAX_ROWS and all(_identity(v) for v in rows)
        and len(rows) == len(set(rows)), code)


def _point(value):
    _require(type(value) in (list, tuple) and len(value) == 2 and all(_number(v) for v in value), 'POINT')
    return tuple(value)


def _contours(value, budget):
    _require(type(value) is list and 1 <= len(value) <= MAX_CONTOURS, 'CONTOURS_REQUIRED')
    result = []
    for contour in value:
        _require(type(contour) in (list, tuple) and 3 <= len(contour) <= MAX_POINTS_PER_CONTOUR, 'CONTOUR_POINTS')
        points = tuple(_point(p) for p in contour)
        if points[0] == points[-1]:
            points = points[:-1]
        _require(len(set(points)) >= 3, 'CONTOUR_DEGENERATE')
        area = sum(cross(a, b) for a, b in zip(points, points[1:] + points[:1])) / 2
        _require(abs(area) > ARITHMETIC_EPS_PX ** 2, 'CONTOUR_ZERO_AREA')
        budget[0] += len(points)
        _require(budget[0] <= MAX_TOTAL_POINTS, 'TOTAL_POINT_BOUND')
        result.append(points)
    return tuple(result)


def _box(contours):
    points = [p for contour in contours for p in contour]
    return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)


def _broad(a, b, error=CONTACT_ERROR_PX):
    return all(max(a[i], b[i]) <= min(a[i + 2], b[i + 2]) + error for i in (0, 1))


def _segment_distance(a, b, c, d):
    ab = (b[0] - a[0], b[1] - a[1]); cd = (d[0] - c[0], d[1] - c[1])
    denominator = cross(ab, cd)
    if abs(denominator) > 1e-15:
        delta = (c[0] - a[0], c[1] - a[1])
        t, u = cross(delta, cd) / denominator, cross(delta, ab) / denominator
        if 0 <= t <= 1 and 0 <= u <= 1:
            return 0.0
    return min(point_distance(a, c, d), point_distance(b, c, d), point_distance(c, a, b), point_distance(d, a, b))


def _contact(a, b):
    """Return actual fill penetration or unresolved boundary contact, never a box."""
    if not _broad(a['box'], b['box']):
        return None
    left, right = a['contours'], b['contours']
    witness = penetration_witness(left, right, 0) or penetration_witness(right, left, 0)
    if witness is not None:
        return {'kind': 'FILLED_INTERIOR', **witness}
    for first, second in edges(left):
        line_box = (min(first[0], second[0]), min(first[1], second[1]), max(first[0], second[0]), max(first[1], second[1]))
        for third, fourth in edges(right):
            other_box = (min(third[0], fourth[0]), min(third[1], fourth[1]), max(third[0], fourth[0]), max(third[1], fourth[1]))
            if _broad(line_box, other_box):
                distance = _segment_distance(first, second, third, fourth)
                if distance <= CONTACT_ERROR_PX:
                    return {'kind': 'BOUNDARY_CONTACT_OR_CURVE_ERROR_BAND', 'distance_px': distance}
    return None


def _shape(contours):
    return {'contours': contours, 'box': _box(contours)}


def _stroke(points, width):
    a, b = points; length = hypot(b[0] - a[0], b[1] - a[1])
    _require(length > ARITHMETIC_EPS_PX, 'STEM_ZERO_LENGTH')
    unit = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    normal = (-unit[1] * width / 2, unit[0] * width / 2)
    polygon = ((a[0] + normal[0], a[1] + normal[1]), (b[0] + normal[0], b[1] + normal[1]),
        (b[0] - normal[0], b[1] - normal[1]), (a[0] - normal[0], a[1] - normal[1]))
    return unit, length, _shape((polygon,))


def _projection(point, origin, unit):
    return (point[0] - origin[0]) * unit[0] + (point[1] - origin[1]) * unit[1]


def _section(polygon, origin, unit):
    """Closed convex fill interval on an infinite, directed stem centerline."""
    values = []
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        da = cross(unit, (a[0] - origin[0], a[1] - origin[1]))
        db = cross(unit, (b[0] - origin[0], b[1] - origin[1]))
        if abs(da) <= ARITHMETIC_EPS_PX:
            values.append(_projection(a, origin, unit))
        if (da < 0 < db) or (db < 0 < da):
            t = da / (da - db)
            point = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            values.append(_projection(point, origin, unit))
    return (min(values), max(values)) if values else None


def _merge(intervals):
    result = []
    for low, high in sorted(intervals):
        if result and low <= result[-1][1] + ARITHMETIC_EPS_PX:
            result[-1] = (result[-1][0], max(result[-1][1], high))
        else:
            result.append((low, high))
    return result


def _meets(points, contours):
    a, b = points
    return (inside(a, contours) or inside(b, contours)
        or any(_segment_distance(a, b, c, d) <= ARITHMETIC_EPS_PX for c, d in edges(contours)))


def _linear_touch(left, right):
    """Connectivity is positive evidence; a curve uncertainty band cannot join ink."""
    a, b = left['contours'], right['contours']
    return (any(inside(point, b) for contour in a for point in contour)
        or any(inside(point, a) for contour in b for point in contour)
        or any(_segment_distance(p, q, r, s) <= ARITHMETIC_EPS_PX
            for p, q in edges(a) for r, s in edges(b)))


def _parse(value):
    _require(type(value) is dict, 'INVENTORY')
    _fields(value, 'policy_id frame page_id bindings heads groups beams stems' + (' obstacles' if 'obstacles' in value else ''), 'INVENTORY')
    _require(value['policy_id'] == POLICY and value['frame'] == 'CLEAN_PX' and _identity(value['page_id']), 'POLICY_FRAME')
    _fields(value['bindings'], 'source_sha256 engraving_sha256 final_svg_sha256', 'BINDINGS')
    _require(all(type(v) is str and re.fullmatch('[a-f0-9]{64}', v) for v in value['bindings'].values()), 'BINDINGS')
    tables, budget, all_ids = {}, [0], set()
    specs = {'heads': 'id note_id event_id system_id display_staff_id staff_space_px is_grace contours',
        'groups': 'id system_id event_ids beam_levels breaks beam_ids stem_ids',
        'beams': 'id group_id system_id polygon',
        'stems': 'id group_id event_id system_id head_ids points stroke_width_px',
        'obstacles': 'id kind system_id contours'}
    for kind, fields in specs.items():
        rows = value.get(kind, [])
        _require(type(rows) is list and len(rows) <= MAX_ROWS, kind.upper() + '_BOUND')
        table = {}
        for row in rows:
            ledger = kind == 'obstacles' and isinstance(row, dict) and 'rest_glyph_id' in row
            _fields(row, fields + ' rest_glyph_id' if ledger else fields, kind.upper())
            if ledger:
                _require(row['kind'] == 'rest' and _identity(row['rest_glyph_id']), 'REST_LEDGER_OWNER')
            identity = row['id']
            _require(_identity(identity) and identity not in all_ids and _identity(row['system_id']), 'DUPLICATE_OR_INVALID_ID')
            all_ids.add(identity); local = dict(row)
            if kind in {'heads', 'obstacles'}:
                local.update(_shape(_contours(row['contours'], budget)))
            if kind == 'heads':
                _require(all(_identity(row[k]) for k in ('note_id', 'event_id', 'display_staff_id'))
                    and type(row['is_grace']) is bool
                    and _number(row['staff_space_px']) and row['staff_space_px'] > CONTACT_ERROR_PX, 'HEAD_OWNER_OR_SCALE')
            elif kind == 'obstacles':
                _require(_identity(row['kind']), 'OBSTACLE_KIND')
            elif kind == 'beams':
                contours = _contours([row['polygon']], budget); polygon = contours[0]
                _require(len(polygon) <= 64, 'BEAM_VERTEX_BOUND')
                area = sum(cross(a, b) for a, b in zip(polygon, polygon[1:] + polygon[:1]))
                orientation = 1 if area > 0 else -1
                _require(_identity(row['group_id']) and all(orientation * cross(
                    (b[0] - a[0], b[1] - a[1]), (p[0] - a[0], p[1] - a[1])) >= -ARITHMETIC_EPS_PX ** 2
                    for a, b in zip(polygon, polygon[1:] + polygon[:1]) for p in polygon), 'NONCONVEX_BEAM')
                local.update(_shape(contours)); local['polygon'] = polygon
            elif kind == 'stems':
                _require(_identity(row['group_id']) and _identity(row['event_id']), 'STEM_OWNER')
                _ids(row['head_ids'], 'STEM_HEAD_IDS'); _require(row['head_ids'], 'STEM_HEADS_REQUIRED')
                _require(type(row['points']) is list and len(row['points']) == 2
                    and _number(row['stroke_width_px']) and row['stroke_width_px'] > 0, 'STEM_GEOMETRY')
                local['points'] = tuple(_point(p) for p in row['points'])
                local['unit'], local['length'], shape = _stroke(local['points'], row['stroke_width_px'])
                local.update(shape)
            else:
                for key in ('event_ids', 'beam_ids', 'stem_ids'):
                    _ids(row[key], 'GROUP_' + key.upper())
                    _require(row[key], 'GROUP_MEMBERS_REQUIRED')
                _require(type(row['beam_levels']) is list and len(row['beam_levels']) == len(row['event_ids'])
                    and all(type(n) is int and 1 <= n <= 8 for n in row['beam_levels'])
                    and len(row['stem_ids']) == len(row['event_ids']), 'GROUP_LEVELS_OR_STEMS')
                _require(type(row['breaks']) is list and len(row['breaks']) < len(row['event_ids']), 'GROUP_BREAKS')
                after = set()
                for split in row['breaks']:
                    _fields(split, 'after_event_id remaining_levels', 'BREAK')
                    _require(split['after_event_id'] in row['event_ids'][:-1] and split['after_event_id'] not in after
                        and type(split['remaining_levels']) is int and 1 <= split['remaining_levels'] <= 8, 'BREAK_OWNER_OR_LEVEL')
                    after.add(split['after_event_id'])
            table[identity] = local
        tables[kind] = table
    for row in tables['obstacles'].values():
        if 'rest_glyph_id' in row:
            glyph = tables['obstacles'].get(row['rest_glyph_id'])
            _require(glyph and glyph['kind'] == 'rest' and glyph['system_id'] == row['system_id']
                     and 'rest_glyph_id' not in glyph, 'REST_LEDGER_MEMBERSHIP')
    heads, groups, beams, stems = (tables[k] for k in ('heads', 'groups', 'beams', 'stems'))
    _require(len({r['note_id'] for r in heads.values()}) == len(heads), 'HEAD_NOTE_MEMBERSHIP')
    used_beams, used_stems, used_events = set(), set(), set()
    for group in groups.values():
        _require(not used_beams.intersection(group['beam_ids']) and not used_stems.intersection(group['stem_ids'])
            and not used_events.intersection(group['event_ids']), 'GROUP_EXCLUSIVE_MEMBERSHIP')
        used_beams.update(group['beam_ids']); used_stems.update(group['stem_ids']); used_events.update(group['event_ids'])
        for identity in group['beam_ids']:
            _require(identity in beams and beams[identity]['group_id'] == group['id']
                and beams[identity]['system_id'] == group['system_id'], 'BEAM_GROUP_JOIN')
        for event_id, identity in zip(group['event_ids'], group['stem_ids'], strict=True):
            _require(identity in stems, 'STEM_REQUIRED')
            stem = stems[identity]
            _require(stem['group_id'] == group['id'] and stem['event_id'] == event_id
                and stem['system_id'] == group['system_id'] and set(stem['head_ids']) == {
                    h['id'] for h in heads.values() if h['event_id'] == event_id and not h['is_grace']}
                and all(h in heads and heads[h]['system_id'] == group['system_id'] for h in stem['head_ids']), 'STEM_HEAD_SOURCE_JOIN')
    _require(used_beams == set(beams) and used_stems == set(stems), 'EXCLUSIVE_GROUP_GEOMETRY')
    return tables


def inspect_inventory(value):
    """Measure valid input and retain every observed violation without passing it.

    Malformed, missing or unbounded geometry raises; it is never a zero-collision
    observation. ``validate_inventory`` additionally rejects observed violations.
    """
    tables = _parse(value)
    heads, groups, beams, stems, obstacles = (tables[k] for k in ('heads', 'groups', 'beams', 'stems', 'obstacles'))
    violations, measured, breaks = [], [], []
    pairs = {'head_beam': 0, 'stem_foreign_head': 0, 'foreign_beam': 0, 'external_obstacle': 0,
             'rest_required_contour': 0}
    def reject(code, owners, **fields):
        violations.append({'code': 'PIANO_CLEARANCE_' + code, 'owner_ids': owners, **fields})
    def contacts(left, right, counter, code):
        if not _broad(left['box'], right['box']):
            return
        pairs[counter] += 1
        witness = _contact(left, right)
        if witness is not None:
            reject(code, [left['id'], right['id']], witness=witness)
    for head in heads.values():
        for beam in beams.values():
            contacts(head, beam, 'head_beam', 'HEAD_BEAM_CONTACT')
    beam_rows = list(beams.values())
    for ordinal, beam in enumerate(beam_rows):
        for other in beam_rows[ordinal + 1:]:
            if beam['group_id'] != other['group_id']:
                contacts(beam, other, 'foreign_beam', 'FOREIGN_BEAM_CONTACT')
    for stem in stems.values():
        for head in heads.values():
            if head['id'] not in stem['head_ids']:
                contacts(stem, head, 'stem_foreign_head', 'STEM_FOREIGN_HEAD_CONTACT')
        for beam in beams.values():
            if stem['group_id'] != beam['group_id']:
                contacts(stem, beam, 'foreign_beam', 'STEM_FOREIGN_BEAM_CONTACT')
    for obstacle in obstacles.values():
        for shape in (*beams.values(), *stems.values()):
            contacts(shape, obstacle, 'external_obstacle', 'EXTERNAL_OBSTACLE_CONTACT')
        if obstacle['kind'] == 'rest':
            # A moved rest must remain clear after every subsequent layout stage.
            # Inspect all actual rest carriers so deleting a move receipt cannot
            # exempt a forged overlap in an independently resealed package.
            for other in (*heads.values(), *obstacles.values()):
                if other['id'] == obstacle['id']:
                    continue
                if other.get('kind') == 'rest' and other['id'] < obstacle['id']:
                    continue
                if (obstacle.get('rest_glyph_id') == other['id']
                        or other.get('rest_glyph_id') == obstacle['id']):
                    continue
                contacts(obstacle, other, 'rest_required_contour', 'REST_REQUIRED_CONTOUR_CONTACT')
    for group in groups.values():
        local_beams = [beams[i] for i in group['beam_ids']]
        local_stems = [stems[i] for i in group['stem_ids']]
        contacts_by_stem = {}
        for stem, required in zip(local_stems, group['beam_levels'], strict=True):
            origin, end = stem['points']; unit, length = stem['unit'], stem['length']
            sections = {b['id']: _section(b['polygon'], origin, unit) for b in local_beams}
            finite = {key: interval for key, interval in sections.items() if interval is not None
                and interval[1] >= -ARITHMETIC_EPS_PX and interval[0] <= length + ARITHMETIC_EPS_PX}
            contacts_by_stem[stem['id']] = set(finite)
            observed = len(_merge(list(finite.values())))
            if observed != required:
                reject('BEAM_LEVEL_CONNECTION', [stem['id'], group['id']], required_levels=required, observed_levels=observed)
            # The finite stem must meet every required level, but its tip may
            # protrude beyond the far beam face. Requiring the endpoint itself
            # inside fill rejects actual sloped native beams despite full joins.
            for identity in stem['head_ids']:
                if not _meets(stem['points'], heads[identity]['contours']):
                    reject('STEM_HEAD_CONNECTION', [stem['id'], identity])
            if not any(inside(origin, heads[i]['contours']) or min(point_distance(origin, a, b)
                    for a, b in edges(heads[i]['contours'])) <= ARITHMETIC_EPS_PX for i in stem['head_ids']):
                reject('STEM_HEAD_ENDPOINT', [stem['id'], *stem['head_ids']])
            forward = [interval[0] for interval in sections.values() if interval is not None and interval[1] >= 0]
            local = []
            for identity in stem['head_ids']:
                head = heads[identity]
                front = max(_projection(p, origin, unit) for contour in head['contours'] for p in contour)
                free = min(forward) - front if forward else None
                spaces = free / head['staff_space_px'] if free is not None else None
                local.append({'head_id': identity, 'free_stem_px': free, 'staff_space_px': head['staff_space_px'],
                    'free_stem_staff_spaces': spaces})
                if required > 1 and (free is None or free + ARITHMETIC_EPS_PX < MIN_FREE_STAFF_SPACES * head['staff_space_px']):
                    reject('FREE_STEM_TOO_SHORT', [stem['id'], identity], free_stem_staff_spaces=spaces,
                        minimum_staff_spaces=MIN_FREE_STAFF_SPACES)
            measured.append({'stem_id': stem['id'], 'group_id': group['id'], 'event_id': stem['event_id'],
                'head_ids': list(stem['head_ids']), 'required_levels': required, 'observed_levels': observed, 'heads': local})
        # A count at each stem must not disguise a disconnected primary bridge.
        unseen, components = set(group['beam_ids']), []
        while unseen:
            component = {min(unseen)}; unseen -= component; frontier = list(component)
            while frontier:
                identity = frontier.pop()
                joined = {other for other in unseen if _broad(beams[identity]['box'], beams[other]['box'], ARITHMETIC_EPS_PX)
                    and _linear_touch(beams[identity], beams[other])}
                component.update(joined); unseen -= joined; frontier.extend(sorted(joined))
            components.append(component)
        if not any(all(component.intersection(contacts_by_stem[s['id']]) for s in local_stems) for component in components):
            reject('PRIMARY_BEAM_DISCONNECTED', [group['id']])
        for split in group['breaks']:
            ordinal = group['event_ids'].index(split['after_event_id'])
            left, right = local_stems[ordinal:ordinal + 2]
            origin = tuple((a + b) / 2 for a, b in zip(left['points'][0], right['points'][0]))
            intervals = [_section(b['polygon'], origin, left['unit']) for b in local_beams]
            count = len(_merge([v for v in intervals if v is not None]))
            breaks.append({'group_id': group['id'], **split, 'observed_remaining_levels': count})
            if count != split['remaining_levels']:
                reject('SECONDARY_BREAK_LEVELS', [group['id'], split['after_event_id']],
                    required_levels=split['remaining_levels'], observed_levels=count)
    multilevel = [r for r in measured if r['required_levels'] > 1]
    minima = [h['free_stem_staff_spaces'] for r in multilevel for h in r['heads'] if h['free_stem_staff_spaces'] is not None]
    return {'policy_id': POLICY, 'status': 'REJECTED' if violations else 'PASSED', 'frame': 'CLEAN_PX',
        'page_id': value['page_id'], 'bindings': dict(value['bindings']),
        'thresholds': {'minimum_multi_beam_free_stem_staff_spaces': MIN_FREE_STAFF_SPACES,
            'curve_flatten_error_px': FLATTEN_ERROR_PX, 'contact_uncertainty_px': CONTACT_ERROR_PX,
            'arithmetic_epsilon_px': ARITHMETIC_EPS_PX},
        'denominators': {'noteheads': len(heads), 'beam_groups': len(groups), 'beam_polygons': len(beams),
            'stems': len(stems), 'multi_beam_stems': len(multilevel), 'external_obstacles': len(obstacles)},
        'candidate_pairs': pairs, 'missing_geometry_count': 0,
        'minimum_free_stem_staff_spaces': min(minima) if minima else None,
        'free_stem_status': 'OBSERVED' if multilevel else 'NOT_APPLICABLE_NO_MULTI_BEAM_STEMS',
        'stem_measurements': measured, 'break_measurements': breaks, 'violations': violations,
        'scope': 'FINAL_FILLED_CONTOURS_AND_SOURCE_OWNED_STRAIGHT_STEMS',
        'global_exact_visible_ink': 'NOT_COMPUTED', 'formal_legibility': 'NOT_COMPUTED'}


def validate_inventory(value):
    """Return the independently measured receipt only when every required check passes."""
    receipt = inspect_inventory(value)
    if receipt['violations']:
        raise ValueError(receipt['violations'][0]['code'] + ':' + ','.join(receipt['violations'][0]['owner_ids']))
    return receipt
