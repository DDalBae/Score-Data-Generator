"""Source-owned rest lanes beside actual piano stems and beams.

This selected stage moves existing rest carriers only. Unchanged independent
beam faults remain visible to the following beam repair and full final gate.
"""
from copy import deepcopy
import json
from xml.etree import ElementTree as ET

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.piano_clearance import _broad, _contact, _parse, inspect_inventory
from score_data_generator.notation.piano_engraving import selected, validate_binding

RECEIPT = 'data-omr-piano-rest-layout'
POLICY = 'source-owned-piano-rest-lane-v1'
SIMULTANEOUS_POLICY = 'source-owned-simultaneous-rest-lane-v2'
SHIFTS = tuple(n / 2 for n in range(1, 9))
SIDE_SHIFTS = (.25, .5, .75, 1.)


def _keys(observation):
    return {(row['code'], tuple(row['owner_ids'])) for row in observation['violations']}


def _targets(inventory, observation):
    rests = {row['id'] for row in inventory['obstacles'] if row['kind'] == 'rest'}
    return {identity for row in observation['violations']
        if row['code'] in {'PIANO_CLEARANCE_EXTERNAL_OBSTACLE_CONTACT',
                          'PIANO_CLEARANCE_REST_REQUIRED_CONTOUR_CONTACT'}
        for identity in row['owner_ids'] if identity in rests}


def _contacts(inventory, own):
    """Actual filled/stroked primitives and the common contact uncertainty."""
    tables = _parse(inventory)
    others = [row for kind in ('heads', 'beams', 'stems', 'obstacles')
        for row in tables[kind].values() if row['id'] not in own]
    failures = []
    for identity in sorted(own):
        rest = tables['obstacles'][identity]
        for other in others:
            if _broad(rest['box'], other['box']):
                witness = _contact(rest, other)
                if witness is not None:
                    failures.append({'rest_id': identity, 'other_id': other['id'], 'witness': witness})
    return failures


def _bounds(inventory, ids):
    points = [point for row in inventory['obstacles'] if row['id'] in ids
        for contour in row['contours'] for point in contour]
    return [min(p[0] for p in points), min(p[1] for p in points),
        max(p[0] for p in points), max(p[1] for p in points)]


def _proposal(inventory, specs):
    observation = inspect_inventory(inventory)
    targets = _targets(inventory, observation)
    if not targets:
        return inventory, [], observation
    if targets - {identity for row in specs for identity in row['primitive_ids']}:
        raise ValueError('PIANO_REST_LAYOUT_SOURCE_TARGET_MEMBERSHIP')
    current, changes = inventory, []
    for spec in specs:
        own = set(spec['primitive_ids'])
        if not own.intersection(targets):
            continue
        if spec['stem_direction'] not in {'up', 'down'}:
            raise ValueError('PIANO_REST_LAYOUT_SOURCE_VOICE_DIRECTION')
        preferred = -1 if spec['stem_direction'] == 'up' else 1
        before_keys = _keys(observation)
        original_contacts = _contacts(current, own)
        candidates = [(0., direction * amount) for direction in (preferred, -preferred) for amount in SHIFTS]
        lane = spec.get('simultaneous_lane')
        if lane is not None:
            # Preserve every old vertical winner. A narrow side displacement is
            # available only beside an actual same-onset foreign-voice stem.
            candidates += [(side * amount, dy) for amount in SIDE_SHIFTS for side in (-1, 1)
                for dy in (0., *(preferred * n for n in SHIFTS), *(-preferred * n for n in SHIFTS))]
        for dx_spaces, dy_spaces in candidates:
            dx, dy = dx_spaces * spec['staff_space_px'], dy_spaces * spec['staff_space_px']
            if dx and not lane['minimum_center_x'] < sum(_bounds(current, own)[0:3:2]) / 2 + dx < lane['maximum_center_x']:
                continue
            candidate = deepcopy(current)
            for row in candidate['obstacles']:
                if row['id'] in own:
                    row['contours'] = [[[x + dx, y + dy] for x, y in contour] for contour in row['contours']]
            # A failed local contact already rejects this candidate. Avoid
            # recomputing every unrelated beam connection for that failure.
            if _contacts(candidate, own):
                continue
            measured = inspect_inventory(candidate)
            if (_keys(measured) - before_keys
                    or any(own.intersection(row['owner_ids']) for row in measured['violations'])):
                continue
            change = {k: deepcopy(v) for k, v in spec.items() if k != 'simultaneous_lane'}
            if dx:
                change.update(dx_px=dx, horizontal_shift_staff_spaces=dx_spaces, simultaneous_lane=deepcopy(lane))
            changes.append({**change, 'shift_staff_spaces': dy_spaces, 'dy_px': dy,
                'original_bounds_px': _bounds(current, own), 'shifted_bounds_px': _bounds(candidate, own),
                'original_contacts': original_contacts})
            current, observation = candidate, measured
            break
        else:
            raise ValueError('PIANO_REST_LAYOUT_CLEARANCE_CAPACITY:' + spec['event_id'])
    return current, changes, observation


def _simultaneous_lane(index, source, bundle, event, own):
    """Bind the offset to source time and the neighboring printed attack columns."""
    from fractions import Fraction
    from .piano_hand import _box, _visible

    def time(row):return Fraction(row['onset']['numerator'], row['onset']['denominator'])
    events = {r['event_id']: r for r in source['events']}
    instant = time(event)
    contacts = _contacts(bundle['inventory'], own)
    stems = {r['id']: r for r in bundle['inventory']['stems']}
    peers = []
    for contact in contacts:
        stem = stems.get(contact['other_id'])
        other = events.get(stem['event_id']) if stem else None
        if (other and other['voice_id'] != event['voice_id'] and other['display_staff_id'] == event['display_staff_id']
                and other['measure_index'] == event['measure_index'] and time(other) == instant):
            peers.append(other['event_id'])
    if not peers:
        return None
    left, _, right, _ = _bounds(bundle['inventory'], own)
    center = (left + right) / 2
    earlier, later = [], []
    for other in source['events']:
        if other['measure_index'] != event['measure_index'] or other['display_staff_id'] != event['display_staff_id']:
            continue
        when = time(other)
        if when == instant:
            continue
        nodes = [n for n in index.source_instances(other['event_id'])
            if set(n.get('class', '').split()).intersection({'note', 'chord', 'rest'}) and _visible(index, n)]
        if len(nodes) != 1:
            continue
        box = _box(index, nodes[0])
        (earlier if when < instant else later).append((box[0] + box[2]) / 2)
    # No extrapolation at an unobserved neighbor: this bounded fallback requires
    # a genuine temporal column on both sides, in the same measure and staff.
    if not earlier or not later or max(earlier) >= center or min(later) <= center:
        return None
    return {'same_onset_foreign_event_ids': sorted(set(peers)),
        'minimum_center_x': (max(earlier) + center) / 2,
        'maximum_center_x': (min(later) + center) / 2}


def _bindings(index, source, bundle, targets):
    from score_data_generator.notation.score_display import staff_numbers, voice_bindings
    from score_data_generator.visual.semantic_join import source_id
    from .piano_hand import _staff, _visible

    events = {row['event_id']: row for row in source['events']}
    voices = {row['voice_id']: row for row in source['voices']}
    numbers, bindings = staff_numbers(source), voice_bindings(source)
    evidence = bundle['evidence']
    target_events = {evidence[identity]['source_owner'].get('event_id') for identity in targets}
    if None in target_events or target_events - events.keys():
        raise ValueError('PIANO_REST_LAYOUT_SOURCE_EVENT')
    page_id = bundle['inventory']['page_id']
    obstacle_rows = {row['id']: row for row in bundle['inventory']['obstacles']}
    result = []
    for event in source['events']:
        if event['event_id'] not in target_events:
            continue
        nodes = [node for node in index.source_instances(event['event_id'])
            if 'rest' in node.get('class', '').split() and _visible(index, node)]
        if event['kind'] != 'rest' or event['notes'] or len(nodes) != 1:
            raise ValueError('PIANO_REST_LAYOUT_ACTUAL_EVENT')
        node = nodes[0]
        staff, layer = index.ancestor(node, 'staff'), index.ancestor(node, 'layer')
        measure, system = index.ancestor(node, 'measure'), index.ancestor(node, 'system')
        if (staff is None or layer is None or measure is None or system is None
                or staff.get('data-n') != str(numbers[event['semantic_staff_id']])
                or (node.get('data-staff') or staff.get('data-n')) != str(numbers[event['display_staff_id']])
                or layer.get('data-n') != str(bindings[event['voice_id']]['layer_number'])
                or measure.get('data-n') != str(event['measure_index'])
                or int(node.get('data-dur', '0')) != event['notated_duration']['base']
                or int(node.get('data-dots', '0')) != event['notated_duration']['dots']):
            raise ValueError('PIANO_REST_LAYOUT_NATIVE_SOURCE_OWNER')
        shapes = [shape for shape in index.descendant_shapes(node) if shape.visible]
        ids = [f'{page_id}.visual_{shape.shape_number:05d}' for shape in shapes]
        if not ids or any(identity not in obstacle_rows or obstacle_rows[identity]['kind'] != 'rest'
                or evidence[identity]['source_owner'].get('event_id') != event['event_id'] for identity in ids):
            raise ValueError('PIANO_REST_LAYOUT_COMPLETE_REQUIRED_PRIMITIVES')
        metrics = _staff(index, source, system, event['measure_index'], event['display_staff_id'])
        result.append({'event_id': event['event_id'], 'voice_id': event['voice_id'],
            'semantic_staff_id': event['semantic_staff_id'], 'display_staff_id': event['display_staff_id'],
            'measure_number': event['measure_index'], 'onset': deepcopy(event['onset']),
            'duration': deepcopy(event['duration']), 'notated_duration': deepcopy(event['notated_duration']),
            'stem_direction': voices[event['voice_id']]['stem_direction'], 'staff_space_px': metrics[5],
            'system_id': obstacle_rows[ids[0]]['system_id'], 'native_system_id': source_id(system),
            'source_node_number': index.node_numbers[node], 'source_svg_id': source_id(node),
            'primitive_ids': ids})
        lane = _simultaneous_lane(index, source, bundle, event, set(ids))
        if lane is not None:
            result[-1]['simultaneous_lane'] = lane
    return result


def _apply(index, evidence, changes):
    from score_data_generator.geometry.frames import PageFrames

    nodes = {index.node_numbers[node]: node for node in index.elements}
    frame = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster
    for change in changes:
        node = nodes[change['source_node_number']]
        matrix = frame @ index.matrices[node]
        inverse = matrix.inverse()
        zero, delta = inverse.apply(0., 0.), inverse.apply(change.get('dx_px', 0.), change['dy_px'])
        original = node.get('transform')
        node.set('transform', ((original + ' ') if original else '')
            + f'translate({delta[0] - zero[0]:.17g},{delta[1] - zero[1]:.17g})')
        change.update(original_transform=original, final_transform=node.get('transform'),
            original_vector_evidence={identity: deepcopy(evidence[identity]) for identity in change['primitive_ids']})


def finalize_piano_rests(payload, score, engraving, raster_size=None):
    mapping = engraving.as_mapping() if hasattr(engraving, 'as_mapping') else engraving
    if not selected(mapping):
        return payload
    source = score.as_mapping() if hasattr(score, 'as_mapping') else score
    validate_binding(source, mapping)
    from score_data_generator.visual.geometry import geometry_for_shape
    from score_data_generator.visual.piano_clearance import build_inventory
    from .page_centering import _index, _page
    from .piano_beam_layout import _same_geometry
    from .piano_hand import _box, _reserve_system_capacity, _visible

    index = _index(payload, raster_size)
    if index.root.get(RECEIPT) is not None:
        raise ValueError('PIANO_REST_LAYOUT_REQUIRES_ORIGINAL_STAGE')
    page = _page(index, mapping, source=source)
    before = build_inventory(index, source, mapping, page)
    original_observation = inspect_inventory(before['inventory'])
    targets = _targets(before['inventory'], original_observation)
    if not targets:
        return payload
    specs = _bindings(index, source, before, targets)
    proposed, changes, _ = _proposal(before['inventory'], specs)
    original_bounds = {node.get('data-id'): _box(index, node) for node in index.elements
        if node.get('class') == 'system' and _visible(index, node)}
    _apply(index, before['evidence'], changes)
    actual = _index(ET.tostring(index.root, encoding='utf-8', xml_declaration=True), index.raster_size)
    applied = build_inventory(actual, source, mapping, page)['inventory']
    if any(not _same_geometry(proposed[key], applied[key])
            for key in ('heads', 'groups', 'beams', 'stems', 'obstacles')):
        raise ValueError('PIANO_REST_LAYOUT_APPLIED_GEOMETRY_MISMATCH')
    actual, capacity = _reserve_system_capacity(actual, source, mapping, original_bounds)
    final_bundle = build_inventory(actual, source, mapping, page)
    final_inventory = final_bundle['inventory']
    final_observation = inspect_inventory(final_inventory)
    if _keys(final_observation) - _keys(original_observation):
        raise ValueError('PIANO_REST_LAYOUT_INTRODUCED_CLEARANCE_FAULT')
    margin = mapping['page_layout']['margin_mm'] * actual.raster_size[0] / 210
    changed_numbers = set()
    for change in changes:
        own = set(change['primitive_ids'])
        if _contacts(final_inventory, own):
            raise ValueError('PIANO_REST_LAYOUT_FINAL_REQUIRED_CONTOUR_CONTACT')
        change['final_bounds_px'] = _bounds(final_inventory, own)
        changed_numbers.update(final_bundle['evidence'][identity]['source_shape_number'] for identity in own)
    for shape in actual.shapes:
        if shape.shape_number in changed_numbers:
            box = geometry_for_shape(actual, shape)['bbox_xyxy']
            if (box[0] < margin - 1e-7 or box[1] < margin - 1e-7
                    or box[2] > actual.raster_size[0] - margin + 1e-7
                    or box[3] > actual.raster_size[1] - margin + 1e-7):
                raise ValueError('PIANO_REST_LAYOUT_PAGE_CLEARANCE')
    sideways = any('dx_px' in row for row in changes)
    receipt = {'policy_id': SIMULTANEOUS_POLICY if sideways else POLICY, 'source_sha256': canonical_sha256(source),
        'engraving_sha256': canonical_sha256(mapping), 'page_no': page,
        'input_svg_sha256': index.payload_sha256, 'input_inventory_sha256': canonical_sha256(before['inventory']),
        'final_stage_inventory_sha256': canonical_sha256(final_inventory), 'changes': changes, 'capacity': capacity,
        'candidate_shift_magnitudes_staff_spaces': list(SHIFTS),
        'candidate_order': 'SOURCE_VOICE_DIRECTION_THEN_OPPOSITE_EACH_INCREASING_MAGNITUDE',
        'remaining_independent_violations': final_observation['violations'],
        'scope': 'MOVED_RESTS_AGAINST_ALL_REQUIRED_FILLED_CONTOURS_PENDING_FULL_FINAL_GATE'}
    if sideways:
        receipt['candidate_horizontal_magnitudes_staff_spaces'] = list(SIDE_SHIFTS)
        receipt['candidate_order'] += '_THEN_BOUNDED_SIMULTANEOUS_VOICE_SIDE_LANES'
    actual.root.set(RECEIPT, json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    return ET.tostring(actual.root, encoding='utf-8', xml_declaration=True)
