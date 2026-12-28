"""Actual source-owned primitives for the bounded two-staff spacing model.

This is an inventory, not a gap selector. Every visible, non-diagnostic shape
must have both literal vector evidence and an unambiguous source motion owner.
Glyphs keep their size; only the explicitly identified structural connectors
have a vertical affine motion. Mixed non-beam relations are outside this model.
"""
from __future__ import annotations

from copy import deepcopy
import math

from score_data_generator.contracts import canonical_sha256
from score_data_generator.geometry.frames import PageFrames
from score_data_generator.geometry.piano_vector import _local_segment, _tag
from score_data_generator.geometry.spacing_vector import CHAIN_ATTRIBUTES, bounded_stroke_component, pieces_from_evidence
from score_data_generator.notation.score_display import display_staves
from score_data_generator.notation.printed_owners import tables as printed_tables

from .geometry import _inherited
from .piano_clearance import (
    _actual, _classes, _components, _literal, _system, _tables, build_inventory,
)
from .semantic_join import nearest_source_id, source_id
from .tempo_curve import primitive_sha256

POLICY = 'adaptive-staff-gap-v1'
EPS = 1e-7
_OWNER_ATTRIBUTES = frozenset({'id', 'data-id', 'class', 'data-class', 'data-n',
    'data-staff', 'data-layer', 'data-related', 'data-startid', 'data-endid',
    'data-corresp', 'data-type', 'data-symbol', 'data-group-id', 'data-event-id',
    'data-display-staff-id', 'data-omr-piano-hand-group', 'data-omr-piano-hand-return'})


def _require(condition, code):
    if not condition:
        raise ValueError('STAFF_GAP_' + code)


def _ancestors(index, element):
    result = []
    while element is not None:
        result.append(element)
        element = index.parents.get(element)
    return list(reversed(result))


def _record(index, shape, owner, role):
    element = shape.element
    nodes = _ancestors(index, element)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[element]
    record = {'source_shape_number': shape.shape_number, 'source_node_number': shape.node_number,
        'source_svg_id': nearest_source_id(index, element), 'native_element_id': element.get('id'),
        'native_class': element.get('class', ''), 'primitive_sha256': primitive_sha256(element),
        'element': _literal(index, element),
        'ancestor_chain': [{'tag': node.tag, 'source_node_number': index.node_numbers[node],
            'attributes': {k: v for k, v in node.attrib.items() if k in CHAIN_ATTRIBUTES}} for node in nodes],
        'ownership_chain': [{'tag': node.tag, 'source_node_number': index.node_numbers[node],
            'attributes': {k: v for k, v in node.attrib.items() if k in _OWNER_ATTRIBUTES}} for node in nodes],
        'raster_matrix': list(matrix.as_tuple()), 'svg_viewbox': list(index.root_viewbox),
        'raster_size': list(index.raster_size), 'source_owner': deepcopy(owner), 'role': role}
    stroke = _inherited(index, element, 'stroke', 'none')
    width = float(_inherited(index, element, 'stroke-width', '1'))
    if _tag(element) in {'path', 'polyline', 'line'} and stroke not in {'none', 'transparent'} and width > 0:
        record['vector_components'] = [bounded_stroke_component(record)]
    else:
        record['vector_components'] = _components(index, shape)
    return record


def _systems(bundle, native_systems, source):
    staves = sorted(display_staves(source), key=lambda row: row['number'])
    _require(len(staves) == 2, 'TWO_DISPLAY_STAVES_REQUIRED')
    result = []
    for node, planned in native_systems.items():
        system_id = planned['system_id']
        all_surfaces = [row for row in bundle['staff_evidence'].values() if row['system_id'] == system_id]
        surfaces = [row for row in all_surfaces if row['display_staff_id'] in {s['staff_id'] for s in staves}]
        _require(len(surfaces) == 2, 'STAFF_SURFACE_CARDINALITY')
        resolved = {}
        for surface in surfaces:
            lines = surface['ordered_line_curves_px']
            _require(len(lines) == 5 and all(len(line) >= 2 for line in lines), 'FIVE_STAFF_LINES_REQUIRED')
            ys = []
            for line in lines:
                _require(max(p[1] for p in line) - min(p[1] for p in line) <= EPS,
                    'HORIZONTAL_STAFF_MODEL_REQUIRED')
                ys.append(sum(p[1] for p in line) / len(line))
            ys.sort()
            spacing = (ys[-1] - ys[0]) / 4
            _require(spacing > 0 and all(abs(b - a - spacing) <= EPS for a, b in zip(ys, ys[1:])),
                'UNIFORM_STAFF_SPACE_REQUIRED')
            resolved[surface['display_staff_id']] = (ys[0], ys[-1], spacing)
        upper_id, lower_id = (row['staff_id'] for row in staves)
        _require(set(resolved) == {upper_id, lower_id}, 'SOURCE_DISPLAY_STAFF_BINDING')
        upper, lower = resolved[upper_id], resolved[lower_id]
        _require(abs(upper[2] - lower[2]) <= EPS and lower[0] > upper[1], 'PAIR_STAFF_SCALE_OR_ORDER')
        aux = {s: p for s, p in printed_tables(source)[3].items() if 'host_staff_id' in p}
        aux_rows = []
        for surface in all_surfaces:
            sid = surface['display_staff_id']
            if sid not in aux:
                continue
            lines = surface['ordered_line_curves_px']
            ys = [sum(p[1] for p in line) / len(line) for line in lines]
            _require(len(lines) == 5 and all(max(p[1] for p in line)-min(p[1] for p in line) <= EPS for line in lines)
                and all(abs(b-a-upper[2]*aux[sid]['scale']) <= EPS for a,b in zip(ys,ys[1:])), 'AUXILIARY_STAFF_SCALE')
            aux_rows.append({'staff_id': sid, 'host_staff_id': aux[sid]['host_staff_id'],
                'top': ys[0], 'bottom': ys[-1], 's': upper[2]*aux[sid]['scale']})
        result.append({'system_id': system_id, 'native_system_id': source_id(node),
            'upper_staff_id': upper_id, 'lower_staff_id': lower_id, 's': upper[2],
            'upper_top': upper[0], 'upper_bottom': upper[1],
            'lower_top': lower[0], 'lower_bottom': lower[1],
            'gap_spaces': (lower[0] - upper[1]) / upper[2],
            **({'auxiliary_staves': aux_rows} if aux_rows else {})})
    return result


def _weight(staff_id, system):
    staff_id = next((s['host_staff_id'] for s in system.get('auxiliary_staves', ()) if s['staff_id'] == staff_id), staff_id)
    _require(staff_id in {system['upper_staff_id'], system['lower_staff_id']}, 'PRIMITIVE_DISPLAY_STAFF')
    return int(staff_id == system['lower_staff_id'])


def _staff_motion(staff_id, system):
    return {'kind': 'translate', 'weight': _weight(staff_id, system)}


def _single_staff(event_ids, events, declared=None):
    _require(all(identity in events for identity in event_ids), 'SOURCE_EVENT_REFERENCE')
    owners = {events[identity]['display_staff_id'] for identity in event_ids}
    if not owners and declared is not None:
        owners.add(declared)
    _require(len(owners) == 1, 'MIXED_NONBEAM_RELATION_UNSUPPORTED')
    return next(iter(owners))


def _group(source, identity, system):
    groups = [row for row in source.get('staff_groups', ()) if row['group_id'] == identity]
    _require(len(groups) == 1 and set(groups[0]['staff_ids']) ==
        {system['upper_staff_id'], system['lower_staff_id']}, 'STAFF_GROUP_SOURCE_OWNER')
    return {'staff_group_id': identity, 'staff_ids': list(groups[0]['staff_ids'])}


def _connector(index, shape, system, source, *, brace=False):
    if brace:
        carrier = index.ancestor(shape.element, 'grpSym')
        identity = carrier.get('data-type')
        owner = _group(source, identity, system)
        _require(carrier.get('data-symbol') == 'brace' and _tag(shape.element) == 'path', 'BRACE_LITERAL_SCOPE')
        return 'brace', owner, {'kind': 'connector', 'anchor_top_px': system['upper_top'],
            'anchor_bottom_px': system['lower_bottom']}
    points = _local_segment(shape.element)
    matrix = PageFrames(index.root_viewbox, index.raster_size).svg_to_raster @ index.matrices[shape.element]
    actual = [matrix.apply(*point) for point in points]
    _require(abs(actual[0][0] - actual[1][0]) <= EPS, 'VERTICAL_BARLINE_REQUIRED')
    lo, hi = sorted(point[1] for point in actual)
    auxiliary = [s for s in system.get('auxiliary_staves', ())
        if abs(lo-s['top']) <= EPS and abs(hi-s['bottom']) <= EPS]
    if auxiliary:
        carrier, measure = index.ancestor(shape.element, 'barLine'), index.ancestor(shape.element, 'measure')
        measure_id = source_id(measure)
        number = next((m['number'] for m in source['measures'] if m['measure_id'] == measure_id), None)
        _require(len(auxiliary) == 1 and carrier is not None and source_id(carrier)
            and any(e['measure_index'] == number and e['display_staff_id'] == auxiliary[0]['staff_id']
                for e in printed_tables(source)[0].values()), 'AUXILIARY_BARLINE_SOURCE_MEASURE')
        staff = auxiliary[0]['staff_id']
        return 'barline', {'display_staff_id':staff, 'measure_id':measure_id,
            'native_barline_id':source_id(carrier)}, _staff_motion(staff, system)
    groups = [row for row in source.get('staff_groups', ()) if set(row['staff_ids']) ==
        {system['upper_staff_id'], system['lower_staff_id']} and row.get('bar_thru') is True]
    _require(len(groups) == 1, 'BARLINE_SOURCE_GROUP')
    owner = _group(source, groups[0]['group_id'], system)
    for a, b, weight in ((system['upper_top'], system['upper_bottom'], 0),
            (system['lower_top'], system['lower_bottom'], 1)):
        if abs(lo - a) <= EPS and abs(hi - b) <= EPS:
            owner['display_staff_id'] = system['lower_staff_id'] if weight else system['upper_staff_id']
            return 'barline', owner, {'kind': 'translate', 'weight': weight}
    for a, b in ((system['upper_bottom'], system['lower_top']),
            (system['upper_top'], system['lower_bottom'])):
        if abs(lo - a) <= EPS and abs(hi - b) <= EPS:
            return 'barline', owner, {'kind': 'connector', 'anchor_top_px': a, 'anchor_bottom_px': b}
    raise ValueError('STAFF_GAP_BARLINE_ENDPOINT_OWNER')


def _classify(index, shape, system, source, tables, known):
    events, notes, relations, controls, times = tables
    element = shape.element
    if known is not None and known['role'] in {'notehead', 'beam', 'stem', 'staff_line'}:
        role, owner = known['role'], deepcopy(known['source_owner'])
        if role == 'beam':
            return role, owner, {'kind': 'beam', 'group_id': owner['group_id']}
        if role == 'stem':
            event = events[owner['event_id']]
            owner['display_staff_id'] = event['display_staff_id']
            return role, owner, {'kind': 'stem', 'event_id': owner['event_id'],
                'group_id': owner['group_id'], 'head_weight': _weight(event['display_staff_id'], system)}
        return role, owner, _staff_motion(owner['display_staff_id'], system)
    ledger = index.ancestor(element, 'ledgerLines')
    if ledger is not None:
        carrier = index.ancestor(element, 'lineDash')
        # A displaced rest owns its stroke directly. build_inventory already
        # joined this precise shape to one rest glyph and its source event.
        if carrier is None and known is not None and known['role'] == 'rest':
            rest = index.parents.get(ledger)
            event = events.get(source_id(rest))
            _require(index.parents.get(element) is ledger and event is not None
                and event['kind'] in {'rest', 'mrest'} and not event['notes']
                and any(index.ancestor(element, token) is rest for token in ('rest', 'mRest')),
                'REST_LEDGER_SOURCE_CARRIER')
            owner = {'event_id': event['event_id'], 'voice_id': event['voice_id'],
                'display_staff_id': event['display_staff_id']}
            _require(known['source_owner'] == owner, 'REST_LEDGER_SOURCE_EVENT')
            return 'rest', owner, _staff_motion(owner['display_staff_id'], system)
        _require(carrier is not None, 'LEDGER_SOURCE_CARRIER')
        ids = carrier.get('data-related', '').split()
        _require(bool(ids) and all(identity.startswith('#') and identity[1:] in notes for identity in ids),
            'LEDGER_SOURCE_NOTE_REFERENCES')
        note_ids = [identity[1:] for identity in ids]
        event_ids = list(dict.fromkeys(notes[identity][0]['event_id'] for identity in note_ids))
        staff = _single_staff(event_ids, events)
        return 'ledger', {'note_ids': note_ids, 'event_ids': event_ids, 'display_staff_id': staff}, _staff_motion(staff, system)
    # Musical children remain in their semantic SVG staff even when routed.
    for token in ('note', 'chord', 'rest', 'mRest'):
        carrier = index.ancestor(element, token)
        identity = source_id(carrier)
        event = notes[identity][0] if identity in notes else events.get(identity)
        if event is not None:
            role = next((name for name in ('accid', 'dots', 'flag', 'stem', 'artic', 'rest', 'mRest')
                if index.ancestor(element, name) is not None), token)
            owner = {'event_id': event['event_id'], 'display_staff_id': event['display_staff_id'],
                'voice_id': event['voice_id']}
            if identity in notes:
                owner['note_id'] = identity
                owner['grace_group_id'] = notes[identity][1]
            return role, owner, _staff_motion(event['display_staff_id'], system)
    hand_groups = {row['group_id']: row for row in (source.get('piano_hand_plan') or {}).get('groups', ())}
    finger_groups = {row['group_id']: row for row in (source.get('fingering_plan') or {}).get('groups', ())}
    for carrier in reversed(_ancestors(index, element)):
        identity = source_id(carrier)
        group_id = carrier.get('data-group-id') or carrier.get('data-omr-piano-hand-group') or identity
        is_return = bool(group_id and group_id.endswith('_return') and group_id[:-7] in hand_groups)
        if is_return:
            group_id = group_id[:-7]
        if group_id in hand_groups:
            group = hand_groups[group_id]
            declared_note = carrier.get('data-startid', '').removeprefix('#')
            note_id = declared_note or (group.get('return_note_id') if is_return else group['start_note_id'])
            if carrier.get('data-display-staff-id'):
                staff = carrier.get('data-display-staff-id')
                _require(staff in {events[e]['display_staff_id'] for e in group['event_ids']}, 'HAND_FRAGMENT_STAFF')
            else:
                _require(note_id in notes, 'HAND_LABEL_NOTE')
                staff = notes[note_id][0]['display_staff_id']
            return 'hand', {'group_id': group_id, 'note_id': note_id, 'display_staff_id': staff}, _staff_motion(staff, system)
        if group_id in finger_groups:
            group = finger_groups[group_id]
            event = events[group['event_id']]
            staff = event['display_staff_id']
            return 'fingering_subset', {'group_id': group_id, 'event_id': event['event_id'],
                'display_staff_id': staff}, _staff_motion(staff, system)
        if identity in controls:
            control = controls[identity]
            staff = _single_staff(control.get('event_ids', ()), events, control.get('staff_id'))
            return control['kind'], {'control_id': identity, 'event_ids': list(control.get('event_ids', ())),
                'display_staff_id': staff}, _staff_motion(staff, system)
        if identity in relations:
            relation = relations[identity]
            _require(relation['kind'] != 'beam', 'UNCLASSIFIED_BEAM_CHILD')
            staff = _single_staff(relation['event_ids'], events, relation.get('staff_id'))
            return relation['kind'], {'relation_id': identity, 'event_ids': list(relation['event_ids']),
                'note_ids': list(relation.get('note_ids', ())), 'display_staff_id': staff}, _staff_motion(staff, system)
        if identity in times:
            control = times[identity]
            staff = control.get('anchor', {}).get('staff_id')
            _require(staff is not None, 'TIME_CONTROL_STAFF_ANCHOR')
            return 'tempo', {'control_id': identity, 'display_staff_id': staff}, _staff_motion(staff, system)
        action = next((a for a in (source.get('pedal_timeline') or {}).get('actions', ())
            if a['control_id'] == identity), None)
        if action is not None:
            staff = action['anchor']['staff_id']
            return 'pedal', {'control_id': identity, 'display_staff_id': staff}, _staff_motion(staff, system)
        from score_data_generator.notation.ossia import printed_windows
        for row in printed_windows(source):
            label = f"ossia_{row['window']['window_id']}_{row['alternative']['alternative_id']}_label"
            if identity == label:
                from fractions import Fraction
                first = min(row['alternative']['events'], key=lambda e: (e['measure_index'],
                    Fraction(e['onset']['numerator'], e['onset']['denominator']), e['event_id']))
                staff = next(s['display_staff_id'] for s in row['staves'] if s['host_staff_id'] == first['semantic_staff_id'])
                _require(carrier.get('data-startid') == '#' + first['event_id'], 'AUXILIARY_LABEL_ANCHOR')
                return 'ossia_label', {'label_id': label, 'display_staff_id': staff}, _staff_motion(staff, system)
    auxiliary_staff = index.ancestor(element, 'staff')
    if (auxiliary_staff is not None and 'ossia' in _classes(auxiliary_staff)
            and index.ancestor(element, 'barLine') is not None):
        numbers = {str(s['number']): s['staff_id'] for s in printed_tables(source)[3].values()}
        staff = numbers[auxiliary_staff.get('data-n')]
        return 'barline', {'display_staff_id': staff, 'staff_source_svg_id': source_id(auxiliary_staff)}, _staff_motion(staff, system)
    if index.ancestor(element, 'grpSym') is not None:
        return _connector(index, shape, system, source, brace=True)
    if index.ancestor(element, 'barLine') is not None or 'system' in _classes(index.parents.get(element)):
        return _connector(index, shape, system, source)
    for token in ('label', 'labelAbbr'):
        carrier = index.ancestor(element, token)
        if carrier is not None:
            owner = _group(source, carrier.get('data-corresp', '').removeprefix('#'), system)
            return 'group_label', owner, {'kind': 'group_center'}
    if index.ancestor(element, 'mNum') is not None:
        measure = index.ancestor(element, 'measure')
        identity = source_id(measure)
        _require(identity in {row['measure_id'] for row in source['measures']}, 'MEASURE_LABEL_SOURCE')
        return 'measure_number', {'measure_id': identity, 'display_staff_id': system['upper_staff_id']}, {'kind': 'translate', 'weight': 0}
    staff = index.ancestor(element, 'staff')
    if staff is not None:
        numbers = {str(row['number']): row['staff_id'] for row in printed_tables(source)[3].values()}
        _require(staff.get('data-n') in numbers, 'STAFF_STATE_NUMBER')
        staff_id = numbers[staff.get('data-n')]
        role = next((token for token in ('clef', 'keySig', 'meterSig') if index.ancestor(element, token) is not None), None)
        _require(role is not None, 'UNOWNED_STAFF_PRIMITIVE')
        measure = index.ancestor(element, 'measure')
        return role, {'display_staff_id': staff_id, 'staff_source_svg_id': source_id(staff),
            'measure_id': source_id(measure)}, _staff_motion(staff_id, system)
    raise ValueError('STAFF_GAP_UNOWNED_VISIBLE_PRIMITIVE:' + str(shape.shape_number))


def extract(index, source_mapping, engraving_mapping, page_no):
    """Return complete literal ink and the existing hard piano inventory.

    ``gap_spaces`` is lower top minus upper bottom divided by actual ``s``.
    Motion translations and beam shifts are expressed in final CLEAN_PX.
    ``pieces`` conservatively represent ink; structural roles are explicitly
    identified so the solver can treat their intended staff connections.
    """
    source, engraving = source_mapping, engraving_mapping
    piano = build_inventory(index, source, engraving, page_no)
    page_id, native_systems, events, notes, _ = _tables(index, source, engraving, page_no)
    systems = _systems(piano, native_systems, source)
    system_table = {row['system_id']: row for row in systems}
    tables = (events, notes, printed_tables(source)[2],
        {row['control_id']: row for row in source.get('notation_controls', ())},
        {row['control_id']: row for row in source.get('time_controls', ())})
    for element in index.elements:
        if _actual(index, element) and _tag(element) in {'text', 'tspan', 'image', 'foreignObject'}:
            _require(not ''.join(element.itertext()).strip() and _tag(element) in {'text', 'tspan'},
                'UNOUTLINED_OR_NONVECTOR_REQUIRED_INK')
    primitives = []
    for shape in index.shapes:
        if not shape.visible or not _actual(index, shape.element):
            continue
        system_id = _system(index, shape.element, native_systems)
        system = system_table[system_id]
        identity = f'{page_id}.visual_{shape.shape_number:05d}'
        role, owner, motion = _classify(index, shape, system, source, tables, piano['evidence'].get(identity))
        owner['system_id'] = system_id
        record = _record(index, shape, owner, role)
        pieces = pieces_from_evidence(record, strip_width_px=system['s'] / 4)
        _require(bool(pieces), 'VISIBLE_PRIMITIVE_WITHOUT_MEASURED_INK:' + identity)
        primitives.append({'id': identity, 'system_id': system_id, 'role': role,
            'source_owner': owner, 'motion': motion, 'pieces': pieces, 'evidence': record})
    _require(len({row['id'] for row in primitives}) == len(primitives), 'DUPLICATE_PRIMITIVE')
    from score_data_generator.notation.adaptive_staff_gap import selection
    joint = (selection(engraving) or {}).get('beam_staff_policy')
    return {'policy_id': POLICY, 'frame': 'CLEAN_PX', 'page_id': page_id,
        'bindings': {'source_sha256': canonical_sha256(source), 'engraving_sha256': canonical_sha256(engraving),
            'svg_sha256': index.payload_sha256, **({'beam_staff_policy': joint} if joint else {})},
        'systems': systems, 'primitives': primitives,
        'piano_inventory': piano['inventory']}
