"""Bounded outward beam translation for the explicit piano clearance profile.

Only a complete, source-owned beam stack and its beam-side stem endpoints move.
The proposal uses filled contours; the applied SVG is independently extracted
again before common whole-system capacity and the unchanged final hard gates.
"""
from copy import deepcopy
import json
import math
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.piano_clearance import inspect_inventory, validate_inventory
from score_data_generator.notation.piano_engraving import selected, validate_binding

RECEIPT = 'data-omr-piano-beam-layout'
POLICY = 'source-owned-outward-beam-stack-v1'
STEM_OBSTACLE_POLICY = 'source-owned-outward-beam-stack-v2'
SHIFTS = tuple(n / 2 for n in range(1, 9))
EPS = 1e-7


def _keys(observation):
    return {(row['code'], tuple(row['owner_ids'])) for row in observation['violations']}


def _targets(inventory, observation, evidence=None):
    heads = {row['id']: row for row in inventory['heads']}
    beams = {row['id']: row for row in inventory['beams']}
    stems = {row['id']: row for row in inventory['stems']}
    groups = {row['id']: row for row in inventory['groups']}
    obstacles = {row['id']: row for row in inventory['obstacles']}
    targets = set()
    for failure in observation['violations']:
        if failure['code'] == 'PIANO_CLEARANCE_HEAD_BEAM_CONTACT':
            head, beam = (heads[failure['owner_ids'][0]], beams[failure['owner_ids'][1]])
            group = groups[beam['group_id']]
            if not head['is_grace'] and head['event_id'] in group['event_ids']:
                targets.add(group['id'])
        elif failure['code'] == 'PIANO_CLEARANCE_FREE_STEM_TOO_SHORT':
            targets.add(stems[failure['owner_ids'][0]]['group_id'])
        elif failure['code'] == 'PIANO_CLEARANCE_EXTERNAL_OBSTACLE_CONTACT':
            beam_id, obstacle_id = failure['owner_ids']
            # A grace/unbeamed stem is fixed ink. Move only the complete,
            # source-owned main stack; every original hard gate still applies.
            if beam_id not in beams:
                continue
            gid = beams[beam_id]['group_id']
            ink = obstacles[obstacle_id]['kind']
            owner = (evidence or {}).get(obstacle_id, {}).get('source_owner', {})
            if ink == 'unbeamed_stem' or (ink == 'accidental'
                    and owner.get('event_id') in groups[gid]['event_ids']
                    and owner.get('grace_group_id') is None):
                targets.add(gid)
    return targets


def _axis(inventory, group):
    stems = {row['id']: row for row in inventory['stems']}
    heads = {row['id']: row for row in inventory['heads']}
    directions, spaces = set(), []
    for identity in group['stem_ids']:
        stem = stems[identity]
        start, end = stem['points']
        if abs(start[0] - end[0]) > EPS or abs(start[1] - end[1]) <= EPS:
            raise ValueError('PIANO_BEAM_REPAIR_REQUIRES_VERTICAL_STEMS')
        directions.add(1 if end[1] > start[1] else -1)
        spaces.extend(heads[identity]['staff_space_px'] for identity in stem['head_ids'])
    if len(directions) != 1:
        raise ValueError('PIANO_BEAM_REPAIR_MIXED_STEM_DIRECTIONS')
    # The bound applies to every owned head even if local staff scales differ.
    return directions.pop(), min(spaces)


def _translated(inventory, group, dy):
    candidate = deepcopy(inventory)
    for row in candidate['beams']:
        if row['id'] in group['beam_ids']:
            row['polygon'] = [[x, y + dy] for x, y in row['polygon']]
    for row in candidate['stems']:
        if row['id'] in group['stem_ids']:
            row['points'][1][1] += dy
    return candidate


def _proposal(inventory, evidence=None):
    """First passing finite candidate per source group; never mutate input."""
    observation = inspect_inventory(inventory)
    original_observation = observation
    targets = _targets(inventory, observation, evidence)
    if not targets:
        return inventory, [], original_observation, observation
    current, changes = inventory, []
    for group in inventory['groups']:
        if group['id'] not in targets:
            continue
        direction, space = _axis(current, group)
        owned = {group['id'], *group['beam_ids'], *group['stem_ids']}
        before_keys = _keys(observation)
        for amount in SHIFTS:
            dy = direction * amount * space
            candidate = _translated(current, group, dy)
            measured = inspect_inventory(candidate)
            if (_keys(measured) - before_keys or any(owned.intersection(row['owner_ids'])
                    for row in measured['violations'])):
                continue
            changes.append({'group_id': group['id'], 'system_id': group['system_id'],
                'event_ids': list(group['event_ids']), 'beam_levels': list(group['beam_levels']),
                'breaks': deepcopy(group['breaks']), 'beam_ids': list(group['beam_ids']),
                'stem_ids': list(group['stem_ids']), 'direction': 'down' if direction > 0 else 'up',
                'staff_space_px': space, 'shift_staff_spaces': amount, 'dy_px': dy,
                'original_violations': [deepcopy(row) for row in observation['violations']
                    if owned.intersection(row['owner_ids'])]})
            current, observation = candidate, measured
            break
        else:
            raise ValueError('PIANO_BEAM_REPAIR_CLEARANCE_CAPACITY:' + group['id'])
    # Another source group or external contact cannot be silently grandfathered.
    validate_inventory(current)
    return current, changes, original_observation, observation


def _stem_path(element, matrix, original, dy):
    """Extend only the literal endpoint that the actual head does not own."""
    from score_data_generator.geometry.piano_vector import _local_segment

    points = [list(point) for point in _local_segment(element)]
    actual = [matrix.apply(*point) for point in points]
    owned = [n for n, point in enumerate(actual) if math.dist(point, original['points'][0]) <= EPS]
    if len(owned) != 1 or math.dist(actual[1 - owned[0]], original['points'][1]) > EPS:
        raise ValueError('PIANO_BEAM_REPAIR_LITERAL_STEM_ENDPOINT')
    inverse = matrix.inverse()
    zero, delta = inverse.apply(0., 0.), inverse.apply(0., dy)
    moving = 1 - owned[0]
    points[moving] = [points[moving][n] + delta[n] - zero[n] for n in range(2)]
    tag = element.tag.rsplit('}', 1)[-1]
    if tag == 'path':
        element.set('d', 'M ' + ' '.join(format(v, '.17g') for v in points[0])
            + ' L ' + ' '.join(format(v, '.17g') for v in points[1]))
    elif tag == 'polyline':
        element.set('points', ' '.join(','.join(format(v, '.17g') for v in point) for point in points))
    elif tag == 'line':
        for coordinate, value in zip(('x', 'y'), points[moving], strict=True):
            element.set(coordinate + str(moving + 1), format(value, '.17g'))
    else:
        raise ValueError('PIANO_BEAM_REPAIR_LITERAL_STEM_TAG')


def _apply(index, evidence, inventory, changes):
    from score_data_generator.geometry.piano_vector import evidence_matrix
    from score_data_generator.visual.tempo_curve import primitive_sha256

    original = {row['id']: row for kind in ('beams', 'stems') for row in inventory[kind]}
    elements = {index.node_numbers[node]: node for node in index.elements}
    shapes = {shape.shape_number: shape for shape in index.shapes}
    for change in changes:
        change['primitives'] = []
        for identity in (*change['beam_ids'], *change['stem_ids']):
            record = evidence[identity]
            element = elements[record['source_node_number']]
            shape = shapes[record['source_shape_number']]
            role = 'beam' if identity in change['beam_ids'] else 'stem'
            if (shape.element is not element or record['role'] != role
                    or record['source_owner']['group_id'] != change['group_id']
                    or primitive_sha256(element) != record['primitive_sha256']):
                raise ValueError('PIANO_BEAM_REPAIR_LITERAL_OWNER')
            matrix = evidence_matrix(record)
            before = dict(element.attrib)
            if role == 'beam':
                if element.tag.rsplit('}', 1)[-1] != 'polygon':
                    raise ValueError('PIANO_BEAM_REPAIR_LITERAL_BEAM_TAG')
                inverse = matrix.inverse()
                zero, delta = inverse.apply(0., 0.), inverse.apply(0., change['dy_px'])
                translation = f'translate({delta[0] - zero[0]:.17g},{delta[1] - zero[1]:.17g})'
                element.set('transform', ((element.get('transform') + ' ') if element.get('transform') else '')
                    + translation)
            else:
                _stem_path(element, matrix, original[identity], change['dy_px'])
            change['primitives'].append({'primitive_id': identity, 'role': role,
                'original_vector_evidence': deepcopy(record), 'original_geometry': deepcopy(original[identity]),
                'original_attributes': before, 'final_attributes': dict(element.attrib)})


def _same_geometry(expected, actual):
    """Prove the literal edit applied only the proposed endpoint translation."""
    if type(expected) in (int, float) and type(actual) in (int, float):
        return abs(expected - actual) <= EPS
    if type(expected) is list and type(actual) is list:
        return len(expected) == len(actual) and all(_same_geometry(a, b) for a, b in zip(expected, actual))
    if type(expected) is dict and type(actual) is dict:
        return expected.keys() == actual.keys() and all(_same_geometry(v, actual[k]) for k, v in expected.items())
    return expected == actual


def finalize_piano_beams(payload, score, engraving, raster_size=None):
    """Selected-only, byte-preserving no-op when no eligible fault is present."""
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    if not selected(mapping):
        return payload
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    validate_binding(source, mapping)
    from score_data_generator.visual.geometry import geometry_for_shape
    from score_data_generator.visual.piano_clearance import build_inventory
    from .page_centering import _index, _page
    from .piano_hand import _box, _reserve_system_capacity, _visible

    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError('PIANO_BEAM_REPAIR_REQUIRES_ORIGINAL_STAGE')
    page = _page(index, mapping, source=source)
    before = build_inventory(index, source, mapping, page)
    proposed, changes, original_observation, _ = _proposal(before['inventory'], before['evidence'])
    if not changes:
        return payload
    original_bounds = {node.get('data-id'): _box(index, node) for node in index.elements
        if node.get('class') == 'system' and _visible(index, node)}
    _apply(index, before['evidence'], before['inventory'], changes)
    actual = _index(ET.tostring(index.root, encoding='utf-8', xml_declaration=True), index.raster_size)
    applied = build_inventory(actual, source, mapping, page)['inventory']
    if any(not _same_geometry(proposed[key], applied[key])
            for key in ('heads', 'groups', 'beams', 'stems', 'obstacles')):
        raise ValueError('PIANO_BEAM_REPAIR_APPLIED_GEOMETRY_MISMATCH')
    validate_inventory(applied)
    actual, capacity = _reserve_system_capacity(actual, source, mapping, original_bounds)
    final_bundle = build_inventory(actual, source, mapping, page)
    final_observation = validate_inventory(final_bundle['inventory'])
    margin = mapping['page_layout']['margin_mm'] * actual.raster_size[0] / 210
    changed = {primitive['original_vector_evidence']['source_shape_number']
        for change in changes for primitive in change['primitives']}
    for shape in actual.shapes:
        if shape.shape_number in changed:
            box = geometry_for_shape(actual, shape)['bbox_xyxy']
            if (box[0] < margin - EPS or box[1] < margin - EPS
                    or box[2] > actual.raster_size[0] - margin + EPS
                    or box[3] > actual.raster_size[1] - margin + EPS):
                raise ValueError('PIANO_BEAM_REPAIR_PAGE_CLEARANCE')
    expanded = any(row['code'] == 'PIANO_CLEARANCE_EXTERNAL_OBSTACLE_CONTACT'
        for change in changes for row in change['original_violations'])
    receipt = {'policy_id': STEM_OBSTACLE_POLICY if expanded else POLICY, 'source_sha256': canonical_sha256(source),
        'engraving_sha256': canonical_sha256(mapping), 'page_no': page,
        'input_svg_sha256': index.payload_sha256, 'input_inventory_sha256': canonical_sha256(before['inventory']),
        'final_stage_inventory_sha256': canonical_sha256(final_bundle['inventory']),
        'candidate_shift_staff_spaces': list(SHIFTS), 'changes': changes, 'capacity': capacity,
        'original_violations': original_observation['violations'], 'final_observation': final_observation,
        'scope': 'OUTLINED_NATIVE_INPUT_SAME_DIRECTION_BEAM_STACK_AND_OWNED_STEM_ENDS'}
    actual.root.set(RECEIPT, json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    return ET.tostring(actual.root, encoding='utf-8', xml_declaration=True)
