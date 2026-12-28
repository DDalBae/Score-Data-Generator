"""Independent source, literal-vector and clean/child staff-gap joins."""
from copy import deepcopy
from math import isfinite
import re
from xml.etree import ElementTree as ET

from .contract import canonical_digest, require
from . import piano_clearance
from score_data_generator.geometry.affine import Affine2D, numbers
from score_data_generator.geometry.adaptive_staff_gap import (
    MODEL, POLICY, inspect_candidate, move_inventory, select_gaps, unpack_bundle,
)
from score_data_generator.geometry.piano_vector import _local_segment
from score_data_generator.geometry.readability_paths import path_segments
from score_data_generator.geometry.spacing_vector import pieces_from_evidence
from score_data_generator.notation.adaptive_staff_gap import selected, selection, validate_binding
from score_data_generator.notation.printed_owners import tables as printed_tables

EPS = 1e-6
_OWNER_ATTRIBUTES = frozenset({'id', 'data-id', 'class', 'data-class', 'data-n',
    'data-staff', 'data-layer', 'data-related', 'data-startid', 'data-endid',
    'data-corresp', 'data-type', 'data-symbol', 'data-group-id', 'data-event-id',
    'data-display-staff-id', 'data-omr-piano-hand-group', 'data-omr-piano-hand-return'})


def _same(a, b):
    if type(a) in (int, float) and type(b) in (int, float):
        return isfinite(a) and isfinite(b) and abs(a - b) <= EPS
    if type(a) is dict and type(b) is dict:
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if type(a) in (list, tuple) and type(b) in (list, tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _index(rows, key, name):
    require(type(rows) is list and len(rows) <= 32768 and all(type(r) is dict and
        type(r.get(key)) is str and r[key] for r in rows), 'ADAPTIVE_GAP_' + name)
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), 'ADAPTIVE_GAP_' + name)
    return result


def _hash(value):
    return type(value) is str and re.fullmatch('[a-f0-9]{64}', value) is not None


def _identity(row):
    return row['attributes'].get('data-id', row['attributes'].get('id'))


def _classes(row):
    attrs = row['attributes']
    return set(attrs.get('class', '').split()) | set(attrs.get('data-class', '').split())


def _carrier(record, token):
    return next((row for row in reversed(record['ownership_chain']) if token in _classes(row)), None)


def _segment(record):
    element = record['element']
    local = _local_segment(ET.Element(element['tag'], element['attributes']))
    matrix = Affine2D(*record['raster_matrix'])
    return [list(matrix.apply(*p)) for p in local]


def _control_points(record):
    element = record['element']; tag = element['tag'].rsplit('}', 1)[-1]
    matrix = Affine2D(*record['raster_matrix'])
    if tag == 'path':
        paths = path_segments(element['attributes']['d'])
    elif tag in {'polyline', 'polygon'}:
        values = numbers(element['attributes']['points'])
        paths = ((tuple(zip(values[::2], values[1::2])),),)
    else:
        require(tag == 'line', 'ADAPTIVE_GAP_CONNECTOR_TAG')
        paths = ((_local_segment(ET.Element(element['tag'], element['attributes'])),),)
    return [[[list(matrix.apply(*p)) for p in segment] for segment in path] for path in paths]


def geometry_rows(bundle):
    """One transport envelope per primitive; never used for spacing decisions."""
    if 'encoding' in bundle or any('pieces' not in row for row in bundle['primitives']):
        bundle = unpack_bundle(bundle)
    result = []
    for row in bundle['primitives']:
        pieces = row['pieces']; boxes = [p['bbox_xyxy'] for p in pieces]
        require(boxes, 'ADAPTIVE_GAP_TRANSPORT_EMPTY_PRIMITIVE')
        a, b, c, d = (min(p[0] for p in boxes), min(p[1] for p in boxes),
            max(p[2] for p in boxes), max(p[3] for p in boxes))
        result.append({'primitive_id': row['id'], 'system_id': row['system_id'],
            'role': row['role'], 'source_piece_count': len(pieces),
            'source_pieces_sha256': canonical_digest(pieces),
            'method': 'CONSERVATIVE_PRIMITIVE_TRANSPORT_ENVELOPE_NOT_SOLVER_GEOMETRY',
            'vector_flatten_error_px': max(p['max_error_px'] for p in pieces),
            'geometry': {'kind': 'polygon', 'frame': 'CLEAN_PX',
                'points': [[a, b], [c, b], [c, d], [a, d]], 'bbox_xyxy': [a, b, c, d],
                'stroke_width_px': 0., 'approximation': {
                    'method': 'conservative_vector_envelope_rectangle', 'max_error_px': 0.}}})
    return result


def _chain_join(record):
    owned, paint = record['ownership_chain'], record['ancestor_chain']
    require(len(owned) == len(paint) and 0 < len(owned) <= 64, 'ADAPTIVE_GAP_OWNER_CHAIN')
    for a, b in zip(owned, paint):
        require(a['tag'] == b['tag'] and a['source_node_number'] == b['source_node_number']
            and all(a['attributes'][k] == b['attributes'][k] for k in a['attributes'].keys() & b['attributes'].keys()),
            'ADAPTIVE_GAP_OWNER_CHAIN_JOIN')
    require(owned[-1]['attributes'] == {k: v for k, v in record['element']['attributes'].items()
        if k in _OWNER_ATTRIBUTES}, 'ADAPTIVE_GAP_OWNER_TERMINAL')


class _MotionIndex:
    """Indexes local to the validation of a bundle during independent replay."""

    def __init__(self, source, piano):
        self.source = source
        self.printed = printed_tables(source)
        self.heads = {row['id']: row for row in piano['heads']}
        self.stems = {row['id']: row for row in piano['stems']}
        self.beams = {row['id']: row for row in piano['beams']}
        self.obstacles = {row['id']: row for row in piano['obstacles']}


def _motion(row, system, index):
    """Derive staff motion from musical owners, never a semantic-staff guess."""
    owner, record, role = row['source_owner'], row['evidence'], row['role']
    source = index.source
    events, notes, relations, printed_staves, auxiliary = index.printed
    refs = {_identity(r) for r in record['ownership_chain']}
    require(owner.get('system_id') == row['system_id'] and record['source_owner'] == owner,
        'ADAPTIVE_GAP_SOURCE_SYSTEM')
    def weight(staff):
        host = printed_staves.get(staff, {}).get('host_staff_id', staff)
        require(host in {system['upper_staff_id'], system['lower_staff_id']}, 'ADAPTIVE_GAP_DISPLAY_STAFF')
        require(owner.get('display_staff_id') == staff, 'ADAPTIVE_GAP_SOURCE_DISPLAY_STAFF')
        return int(host == system['lower_staff_id'])
    def ordinary(staff):
        return {'kind': 'translate', 'weight': weight(staff)}
    beams, stems, heads = index.beams, index.stems, index.heads
    if row['id'] in beams:
        group = beams[row['id']]['group_id']
        require(role == 'beam' and owner == {'group_id': group, 'system_id': row['system_id']}
            and group in refs, 'ADAPTIVE_GAP_BEAM_OWNER')
        return {'kind': 'beam', 'group_id': group}
    if row['id'] in stems:
        stem = stems[row['id']]; event = events[stem['event_id']]
        require(role == 'stem' and owner.get('group_id') == stem['group_id']
            and owner.get('event_id') == event['event_id']
            and owner.get('note_ids') == [n['note_id'] for n in event['notes']]
            and stem['group_id'] in refs, 'ADAPTIVE_GAP_STEM_OWNER')
        return {'kind': 'stem', 'event_id': event['event_id'], 'group_id': stem['group_id'],
            'head_weight': weight(event['display_staff_id'])}
    if row['id'] in heads:
        head = heads[row['id']]; event, grace = notes[head['note_id']]
        require(role == 'notehead' and owner.get('note_id') == head['note_id']
            and owner.get('event_id') == event['event_id'] and owner.get('grace_group_id') == grace
            and owner.get('semantic_staff_id') == event['semantic_staff_id']
            and owner.get('voice_id') == event['voice_id'] and head['note_id'] in refs,
            'ADAPTIVE_GAP_HEAD_OWNER')
        return ordinary(event['display_staff_id'])
    require(role not in {'beam', 'notehead'}, 'ADAPTIVE_GAP_ROLE_MEMBERSHIP')
    if role == 'barline' and 'native_barline_id' in owner:
        carrier, measure = _carrier(record, 'barLine'), _carrier(record, 'measure')
        number = next((m['number'] for m in source['measures'] if m['measure_id'] == owner.get('measure_id')), None)
        staff = owner.get('display_staff_id')
        auxiliary = [s for s in system.get('auxiliary_staves', ()) if s['staff_id'] == staff]
        require(carrier is not None and _identity(carrier) == owner['native_barline_id']
            and measure is not None and _identity(measure) == owner.get('measure_id')
            and len(auxiliary) == 1 and any(e['measure_index'] == number and e['display_staff_id'] == staff
                for e in events.values()), 'ADAPTIVE_GAP_AUXILIARY_BARLINE_SOURCE_MEASURE')
        a, b = _segment(record)
        require(abs(a[0]-b[0]) <= EPS and _same(sorted((a[1],b[1])),
            [auxiliary[0]['top'], auxiliary[0]['bottom']]), 'ADAPTIVE_GAP_AUXILIARY_BARLINE_ENDPOINTS')
        return ordinary(staff)
    if 'staff_group_id' in owner:
        group = next((g for g in source['staff_groups'] if g['group_id'] == owner['staff_group_id']), None)
        require(group is not None and owner['staff_ids'] == group['staff_ids']
            and set(group['staff_ids']) == {system['upper_staff_id'], system['lower_staff_id']},
            'ADAPTIVE_GAP_STAFF_GROUP_OWNER')
        if role == 'group_label':
            carrier = _carrier(record, 'label') or _carrier(record, 'labelAbbr')
            require(carrier is not None and carrier['attributes'].get('data-corresp') == '#' + group['group_id'],
                'ADAPTIVE_GAP_GROUP_LABEL_OWNER')
            return {'kind': 'group_center'}
        require(role in {'brace', 'barline'}, 'ADAPTIVE_GAP_STRUCTURAL_ROLE')
        if role == 'brace':
            carrier = _carrier(record, 'grpSym')
            require(carrier is not None and carrier['attributes'].get('data-type') == group['group_id']
                and carrier['attributes'].get('data-symbol') == group['symbol'] == 'brace',
                'ADAPTIVE_GAP_BRACE_OWNER')
            top, bottom = system['upper_top'], system['lower_bottom']
        else:
            require(group['bar_thru'] is True, 'ADAPTIVE_GAP_BARLINE_GROUP')
            a, b = _segment(record); top, bottom = sorted((a[1], b[1]))
            require(abs(a[0] - b[0]) <= EPS, 'ADAPTIVE_GAP_VERTICAL_BARLINE')
            for name in ('upper', 'lower'):
                if _same([top, bottom], [system[name + '_top'], system[name + '_bottom']]):
                    return ordinary(system[name + '_staff_id'])
            require(any(_same([top, bottom], pair) for pair in (
                [system['upper_bottom'], system['lower_top']], [system['upper_top'], system['lower_bottom']])),
                'ADAPTIVE_GAP_CONNECTOR_ANCHORS')
        return {'kind': 'connector', 'anchor_top_px': top, 'anchor_bottom_px': bottom}
    if role == 'hand':
        group = next((g for g in source.get('piano_hand_plan', {}).get('groups', ())
            if g['group_id'] == owner.get('group_id')), None)
        require(group is not None and owner.get('note_id') in notes, 'ADAPTIVE_GAP_HAND_OWNER')
        carriers = [r for r in record['ownership_chain'] if r['attributes'].get('data-group-id') == group['group_id']
            or r['attributes'].get('data-omr-piano-hand-group') == group['group_id']
            or _identity(r) in {group['group_id'], group['group_id'] + '_return'}]
        require(carriers, 'ADAPTIVE_GAP_HAND_CARRIER')
        carrier = carriers[-1]['attributes']; declared = carrier.get('data-display-staff-id')
        returning = _identity(carriers[-1]) == group['group_id'] + '_return'
        note = carrier.get('data-startid', '').removeprefix('#') or (
            group.get('return_note_id') if returning else group['start_note_id'])
        require(owner['note_id'] == note, 'ADAPTIVE_GAP_HAND_NOTE')
        staff = declared or notes[owner['note_id']][0]['display_staff_id']
        require(staff in {events[e]['display_staff_id'] for e in group['event_ids']}
            or owner['note_id'] == group.get('return_note_id'), 'ADAPTIVE_GAP_HAND_FRAGMENT_STAFF')
        return ordinary(staff)
    if role == 'fingering_subset':
        group = next((g for g in source.get('fingering_plan', {}).get('groups', ())
            if g['group_id'] == owner.get('group_id')), None)
        require(group is not None and owner.get('event_id') == group['event_id'], 'ADAPTIVE_GAP_FINGER_OWNER')
        require(any(r['attributes'].get('data-group-id') == group['group_id'] or
            _identity(r) == group['group_id'] for r in record['ownership_chain']), 'ADAPTIVE_GAP_FINGER_CARRIER')
        return ordinary(events[group['event_id']]['display_staff_id'])
    if 'event_id' in owner:
        event = events.get(owner['event_id'])
        if _carrier(record, 'ledgerLines') is not None:
            chain = record['ownership_chain']
            # A line for a displaced rest has a rest ancestor instead of
            # note references. Replay both the literal nesting and glyph join.
            obstacle = index.obstacles.get(row['id'])
            glyph = index.obstacles.get(obstacle.get('rest_glyph_id')) if obstacle else None
            require(role == 'rest' and event is not None and event['kind'] in {'rest', 'mrest'}
                and not event['notes'] and 'note_id' not in owner and len(chain) >= 3
                and 'ledgerLines' in _classes(chain[-2]) and _carrier(record, 'lineDash') is None
                and _classes(chain[-3]) & {'rest', 'mRest'} and _identity(chain[-3]) == event['event_id']
                and obstacle and glyph and obstacle['id'] != glyph['id']
                and glyph['kind'] == obstacle['kind'] == 'rest'
                and glyph['system_id'] == obstacle['system_id'] == row['system_id']
                and len(record['vector_components']) == 1
                and record['vector_components'][0]['kind'] == 'bounded_path_stroke',
                'ADAPTIVE_GAP_REST_LEDGER')

        require(event is not None and role in {'note', 'chord', 'rest', 'mRest', 'accid', 'dots', 'flag', 'stem', 'artic'}
            and owner.get('voice_id') == event['voice_id'], 'ADAPTIVE_GAP_EVENT_OWNER')
        identity = owner.get('note_id', event['event_id'])
        require(identity in refs and (identity == event['event_id'] or
            identity in notes and notes[identity][0]['event_id'] == event['event_id']
            and owner.get('grace_group_id') == notes[identity][1]), 'ADAPTIVE_GAP_EVENT_CARRIER')
        return ordinary(event['display_staff_id'])
    if 'relation_id' in owner or 'event_ids' in owner:
        ids = owner['event_ids']
        fallback = None
        if 'relation_id' in owner:
            relation = relations.get(owner['relation_id'])
            require(relation is not None and role == relation['kind'] and ids == relation['event_ids']
                and owner.get('note_ids') == relation['note_ids'] and relation['relation_id'] in refs,
                'ADAPTIVE_GAP_RELATION_OWNER')
            fallback = relation.get('staff_id')
        elif 'control_id' in owner:
            control = next((c for c in source.get('notation_controls', ()) if c['control_id'] == owner['control_id']), None)
            require(control is not None and role == control['kind'] and ids == control['event_ids']
                and control['control_id'] in refs, 'ADAPTIVE_GAP_CONTROL_OWNER')
            fallback = control.get('staff_id')
        else:
            carrier = _carrier(record, 'lineDash'); note_ids = owner.get('note_ids', [])
            require(role == 'ledger' and carrier is not None and note_ids
                and carrier['attributes'].get('data-related', '').split() == ['#' + n for n in note_ids]
                and all(n in notes for n in note_ids)
                and ids == list(dict.fromkeys(notes[n][0]['event_id'] for n in note_ids)), 'ADAPTIVE_GAP_LEDGER_OWNER')
        require(all(e in events for e in ids), 'ADAPTIVE_GAP_EVENT_REFERENCES')
        staves = {events[e]['display_staff_id'] for e in ids} or {fallback}
        require(len(staves) == 1, 'ADAPTIVE_GAP_MIXED_NONBEAM_OWNER')
        return ordinary(next(iter(staves)))
    if 'control_id' in owner:
        control = next((c for c in source.get('time_controls', ()) if c['control_id'] == owner['control_id']), None)
        if role == 'pedal':
            control = next((c for c in (source.get('pedal_timeline') or {}).get('actions', ())
                if c['control_id'] == owner['control_id']), None)
            require(control is not None and control['control_id'] in refs, 'ADAPTIVE_GAP_PEDAL_OWNER')
            return ordinary(control['anchor']['staff_id'])
        require(control is not None and role == 'tempo' and control['control_id'] in refs, 'ADAPTIVE_GAP_TIME_OWNER')
        return ordinary(control['anchor']['staff_id'])
    if role == 'ossia_label':
        from score_data_generator.notation.ossia import printed_windows
        from fractions import Fraction
        for r in printed_windows(source):
            label = f"ossia_{r['window']['window_id']}_{r['alternative']['alternative_id']}_label"
            if owner.get('label_id') != label:
                continue
            first = min(r['alternative']['events'], key=lambda e:(e['measure_index'], Fraction(**e['onset']), e['event_id']))
            carrier = next((c for c in record['ownership_chain'] if _identity(c) == label), None)
            require(carrier is not None and carrier['attributes'].get('data-startid') == '#'+first['event_id'], 'ADAPTIVE_GAP_OSSIA_LABEL_ANCHOR')
            return ordinary(events[first['event_id']]['display_staff_id'])
        require(False, 'ADAPTIVE_GAP_OSSIA_LABEL_OWNER')
    if role == 'measure_number':
        require(owner.get('measure_id') in {m['measure_id'] for m in source['measures']}
            and owner['measure_id'] in refs and _carrier(record, 'mNum') is not None, 'ADAPTIVE_GAP_MEASURE_OWNER')
        return ordinary(system['upper_staff_id'])
    require(role in {'staff_line', 'clef', 'keySig', 'meterSig'} or role == 'barline'
        and owner.get('display_staff_id') in printed_staves and 'host_staff_id' in printed_staves[owner['display_staff_id']], 'ADAPTIVE_GAP_UNOWNED_PRIMITIVE')
    carrier = _carrier(record, 'staff')
    staves = {str(s['number']): s['staff_id'] for s in printed_staves.values()}
    require(carrier is not None and carrier['attributes'].get('data-n') in staves
        and owner.get('staff_source_svg_id') == _identity(carrier), 'ADAPTIVE_GAP_STAFF_CARRIER')
    return ordinary(staves[carrier['attributes']['data-n']])


def _systems(bundle, source, engraving, visual):
    systems = _index(bundle['systems'], 'system_id', 'SYSTEMS')
    planned = [s for s in engraving['systems'] if s['page_number'] == visual['page_no']]
    expected = [f"{visual['page_id']}.system_{ordinal:03d}" for ordinal in range(1, len(planned) + 1)]
    require(list(systems) == expected and len(systems) <= 128, 'ADAPTIVE_GAP_SYSTEM_ORDER')
    measures = {m['number']: m['measure_id'] for m in source['measures']}
    events, _, _, printed_staves, _ = printed_tables(source)
    staff_ids = [s['staff_id'] for s in sorted(source['staves'], key=lambda s: s['number'])]
    for (identity, system), layout in zip(systems.items(), planned, strict=True):
        require(layout['measure_numbers'] and all(n in measures for n in layout['measure_numbers']),
            'ADAPTIVE_GAP_LAYOUT_MEASURES')
        required_measures = {measures[n]: n for n in layout['measure_numbers']}
        observed_measures = set()
        require([system['upper_staff_id'], system['lower_staff_id']] == staff_ids, 'ADAPTIVE_GAP_STAFF_PAIR')
        auxiliary = {sid: s for sid, s in printed_staves.items() if 'host_staff_id' in s
            and any(e['display_staff_id'] == sid and e['measure_index'] in layout['measure_numbers'] for e in events.values())}
        levels = {staff: [] for staff in [*staff_ids, *auxiliary]}
        for row in bundle['primitives']:
            if row['system_id'] != identity:
                continue
            measure = _carrier(row['evidence'], 'measure')
            if measure is not None:
                measure_id = _identity(measure)
                require(measure_id in required_measures
                    and measure['attributes'].get('data-n') == str(required_measures[measure_id]),
                    'ADAPTIVE_GAP_ACTUAL_MEASURE_OWNER')
                observed_measures.add(measure_id)
                owner = row['source_owner']
                require('measure_id' not in owner or owner['measure_id'] == measure_id,
                    'ADAPTIVE_GAP_PRIMITIVE_MEASURE_OWNER')
                if 'event_id' in owner:
                    require(owner['event_id'] in events and events[owner['event_id']]['measure_index'] ==
                        required_measures[measure_id], 'ADAPTIVE_GAP_EVENT_MEASURE_OWNER')
            if row['role'] != 'staff_line':
                continue
            require(measure is not None, 'ADAPTIVE_GAP_STAFF_MEASURE_OWNER')
            a, b = _segment(row['evidence'])
            require(abs(a[1] - b[1]) <= EPS and abs(a[0] - b[0]) > EPS, 'ADAPTIVE_GAP_STRAIGHT_STAFF')
            require(row['source_owner']['display_staff_id'] in levels, 'ADAPTIVE_GAP_AUXILIARY_STAFF_OWNER')
            levels[row['source_owner']['display_staff_id']].append((a[1] + b[1]) / 2)
        require(observed_measures == required_measures.keys(), 'ADAPTIVE_GAP_SYSTEM_MEASURE_MEMBERSHIP')
        measured = []
        for staff in staff_ids:
            unique = []
            for value in sorted(levels[staff]):
                if not unique or abs(value - unique[-1]) > EPS:
                    unique.append(value)
            require(len(unique) == 5 and all(abs(unique[i] - unique[0] - i * system['s']) <= EPS
                for i in range(5)), 'ADAPTIVE_GAP_ACTUAL_FIVE_LINE_SCALE')
            measured.extend([unique[0], unique[-1]])
        require(_same(measured, [system[k] for k in ('upper_top', 'upper_bottom', 'lower_top', 'lower_bottom')])
            and system['s'] > 0 and _same(system['gap_spaces'], (measured[2] - measured[1]) / system['s']),
            'ADAPTIVE_GAP_ACTUAL_PAIR_GAP')
        claimed = _index(system.get('auxiliary_staves', []), 'staff_id', 'AUXILIARY_STAVES')
        require(claimed.keys() == auxiliary.keys(), 'ADAPTIVE_GAP_AUXILIARY_MEMBERSHIP')
        for sid, original in auxiliary.items():
            unique = []
            for value in sorted(levels[sid]):
                if not unique or abs(value-unique[-1]) > EPS:
                    unique.append(value)
            scale = system['s'] * original['scale']
            require(len(unique) == 5 and all(abs(y-unique[0]-i*scale) <= EPS for i,y in enumerate(unique)),
                'ADAPTIVE_GAP_AUXILIARY_ACTUAL_SCALE')
            require(_same(claimed[sid], {'staff_id':sid, 'host_staff_id':original['host_staff_id'],
                'top':unique[0], 'bottom':unique[-1], 's':scale}), 'ADAPTIVE_GAP_AUXILIARY_METRICS')
    return systems


def _ordinary(visual):
    objects = _index(visual['objects'], 'visual_id', 'ORDINARY_IDS')
    text = {}
    for region in visual.get('text_regions', ()):
        for number in region['source_shape_numbers']:
            identity = f"{visual['page_id']}.visual_{number:05d}"
            require(identity not in objects and identity not in text, 'ADAPTIVE_GAP_TEXT_MEMBERSHIP')
            text[identity] = region
    def fragments(value):
        if isinstance(value, dict):
            for key in ('shape_numbers', 'source_shape_numbers'):
                for number in value.get(key, ()):
                    require(f"{visual['page_id']}.visual_{number:05d}" in objects.keys() | text.keys(),
                        'ADAPTIVE_GAP_REQUIRED_FRAGMENT_PRIMITIVE')
            for item in value.values():
                fragments(item)
        elif isinstance(value, list):
            for item in value:
                fragments(item)
    for key in ('relations', 'staff_groups', 'time_controls', 'piano_hands', 'fingering_subsets'):
        fragments(visual.get(key, []))
    return objects, text


def _bundle(bundle, source, engraving, visual, objects, text, *, final):
    require(bundle['bindings'].get('beam_staff_policy') == (selection(engraving) or {}).get('beam_staff_policy'),
        'BEAM_STAFF_SELECTED_AUTHORITY')
    require(bundle['policy_id'] == POLICY and bundle['frame'] == visual['coordinate_space'] == 'CLEAN_PX'
        and bundle['page_id'] == visual['page_id'] and bundle['bindings']['source_sha256'] == canonical_digest(source)
        and bundle['bindings']['engraving_sha256'] == canonical_digest(engraving)
        and _hash(bundle['bindings']['svg_sha256']), 'ADAPTIVE_GAP_BUNDLE_BINDING')
    hard = bundle['piano_inventory']
    require(hard['page_id'] == bundle['page_id'] and hard['frame'] == bundle['frame']
        and hard['bindings'] == {'source_sha256': bundle['bindings']['source_sha256'],
            'engraving_sha256': bundle['bindings']['engraving_sha256'],
            'final_svg_sha256': bundle['bindings']['svg_sha256']}, 'ADAPTIVE_GAP_HARD_BINDING')
    rows = _index(bundle['primitives'], 'id', 'PRIMITIVES')
    require(rows.keys() == objects.keys() | text.keys(), 'ADAPTIVE_GAP_COMPLETE_PRIMITIVES')
    systems = _index(bundle['systems'], 'system_id', 'SYSTEMS')
    motion_index = _MotionIndex(source, hard)
    for identity, row in rows.items():
        require(row['system_id'] in systems, 'ADAPTIVE_GAP_PRIMITIVE_SYSTEM')
        record = row['evidence']; system = systems[row['system_id']]
        _chain_join(record)
        native = _carrier(record, 'system')
        require(native is not None and _identity(native) == system['native_system_id'], 'ADAPTIVE_GAP_NATIVE_SYSTEM')
        piano_clearance._record_join(identity, record, visual,
            obj=objects.get(identity) if final else None, region=text.get(identity) if final else None)
        require(record['role'] == row['role'] and _same(row['motion'], _motion(row, system, motion_index)),
            'ADAPTIVE_GAP_SOURCE_MOTION')
        pieces = pieces_from_evidence(record, strip_width_px=system['s'] / 4)
        require(_same(pieces, row['pieces']), 'ADAPTIVE_GAP_LITERAL_PIECES')
        if final:
            witness = visual['piano_clearance']['evidence'].get(identity)
            if witness is not None:
                require(record['element'] == witness['element']
                    and _same(record['raster_matrix'], witness['raster_matrix'])
                    and all(record[k] == witness[k] for k in ('source_node_number', 'source_shape_number')),
                    'ADAPTIVE_GAP_ACTUAL_HARD_LITERAL')
                if witness['role'] in {'notehead', 'beam', 'stem', 'staff_line'}:
                    require(row['role'] == witness['role'], 'ADAPTIVE_GAP_ACTUAL_HARD_ROLE')
            owner = objects.get(identity, text.get(identity))
            require(owner['system_id'] == row['system_id'], 'ADAPTIVE_GAP_ACTUAL_SYSTEM_JOIN')
            piano_clearance._inside_geometry([[(p['bbox_xyxy'][0], p['bbox_xyxy'][1]),
                (p['bbox_xyxy'][2], p['bbox_xyxy'][3])] for p in pieces], owner['geometry'])
    _systems(bundle, source, engraving, visual)
    return systems, rows


def _shift_pieces(pieces, amount):
    return [{**p, 'bbox_xyxy': [p['bbox_xyxy'][0], p['bbox_xyxy'][1] + amount,
        p['bbox_xyxy'][2], p['bbox_xyxy'][3] + amount]} for p in pieces]


def _literal_motion(before, after, system, decision, shift):
    left, right = before['evidence'], after['evidence']; motion = before['motion']
    delta = (decision['gaps'][before['system_id']] - system['gap_spaces']) * system['s']
    dy = shift['dy_px']; kind = motion['kind']
    require(before['source_owner'] == after['source_owner'] and before['role'] == after['role']
        and left['ownership_chain'] == right['ownership_chain']
        and all(left[k] == right[k] for k in ('source_node_number', 'source_shape_number', 'source_svg_id',
            'native_element_id', 'native_class', 'svg_viewbox', 'raster_size')),
        'ADAPTIVE_GAP_REMAP_IDENTITIES')
    require(all(left['element'][k] == right['element'][k] for k in ('tag', 'source_node_number', 'text', 'tail'))
        and len(left['ancestor_chain']) == len(right['ancestor_chain']), 'ADAPTIVE_GAP_REMAP_LITERAL_MEMBERSHIP')
    require([c.get('definition_chain', []) for c in left['vector_components']] ==
        [c.get('definition_chain', []) for c in right['vector_components']], 'ADAPTIVE_GAP_GLYPH_DEFINITION')
    for a, b in zip(left['ancestor_chain'][:-1], right['ancestor_chain'][:-1]):
        require(a['tag'] == b['tag'] and a['source_node_number'] == b['source_node_number'], 'ADAPTIVE_GAP_REMAP_ANCESTOR')
        if 'system' in _classes(a):
            require(_identity(a) == shift['native_system_id']
                and a['attributes'].get('transform') == shift['original_transform']
                and b['attributes'].get('transform') == shift['final_transform']
                and {k: v for k, v in a['attributes'].items() if k != 'transform'} ==
                    {k: v for k, v in b['attributes'].items() if k != 'transform'}, 'ADAPTIVE_GAP_SYSTEM_TRANSFORM')
        else:
            require(a == b, 'ADAPTIVE_GAP_UNDECLARED_ANCESTOR_CHANGE')
    la, ra = left['element']['attributes'], right['element']['attributes']
    if kind in {'translate', 'beam', 'group_center'}:
        amount = (delta * motion['weight'] if kind == 'translate' else delta / 2 if kind == 'group_center'
            else decision['beam_shifts_px'][motion['group_id']])
        require({k: v for k, v in la.items() if k != 'transform'} == {k: v for k, v in ra.items() if k != 'transform'},
            'ADAPTIVE_GAP_RIGID_LITERAL')
        expected = list(left['raster_matrix']); expected[5] += amount + dy
        require(_same(expected, right['raster_matrix']), 'ADAPTIVE_GAP_RIGID_VECTOR_REPLAY')
        # Each frame's pieces are already replayed from its literal evidence in
        # _bundle. Tiny measured-spacing differences can change ceil-based slab
        # counts, so bind the actual vectors rather than their subdivisions.
        require(len(left['vector_components']) == len(right['vector_components']),
            'ADAPTIVE_GAP_RIGID_COMPONENT_LITERAL')
        for a, b in zip(left['vector_components'], right['vector_components']):
            require({k: v for k, v in a.items() if k != 'matrix'} ==
                {k: v for k, v in b.items() if k != 'matrix'}, 'ADAPTIVE_GAP_RIGID_COMPONENT_LITERAL')
            expected_component = list(a['matrix']); expected_component[5] += amount + dy
            require(_same(expected_component, b['matrix']), 'ADAPTIVE_GAP_RIGID_COMPONENT_MATRIX')
    else:
        geometry_keys = {'d', 'points', 'x1', 'y1', 'x2', 'y2'}
        require({k: v for k, v in la.items() if k not in geometry_keys} ==
            {k: v for k, v in ra.items() if k not in geometry_keys}, 'ADAPTIVE_GAP_DEFORMED_LITERAL')
        expected = list(left['raster_matrix']); expected[5] += dy
        require(_same(expected, right['raster_matrix']), 'ADAPTIVE_GAP_DEFORMED_MATRIX')
        if kind == 'stem':
            return  # Both physical endpoints are independently joined through the hard inventory below.
        require(kind == 'connector', 'ADAPTIVE_GAP_MOTION_KIND')
        top, bottom = motion['anchor_top_px'], motion['anchor_bottom_px']
        require(bottom > top and bottom + delta > top, 'ADAPTIVE_GAP_CONNECTOR_ORDER')
        points = _control_points(left)
        expected = [[[[x, top + (y - top) * (bottom + delta - top) / (bottom - top) + dy]
            for x, y in segment] for segment in path] for path in points]
        require(_same(expected, _control_points(right)), 'ADAPTIVE_GAP_CONNECTOR_VECTOR_REPLAY')


def _replay(baseline, final, receipt, source, engraving, visual, objects, text):
    decision = select_gaps(baseline)
    require(_same(receipt['decision'], decision), 'ADAPTIVE_GAP_GRID_MINIMALITY')
    old = _index(baseline['primitives'], 'id', 'BASELINE_PRIMITIVES')
    new = _index(final['primitives'], 'id', 'FINAL_PRIMITIVES')
    systems = _index(baseline['systems'], 'system_id', 'BASELINE_SYSTEMS')
    shifts = _index(receipt['system_shifts'], 'system_id', 'SYSTEM_SHIFTS')
    require(old.keys() == new.keys() and list(shifts) == list(systems), 'ADAPTIVE_GAP_REPLAY_MEMBERSHIP')
    remap = receipt['primitive_remap']; changes = _index(remap['changes'], 'id', 'CHANGED_PRIMITIVES')
    require(remap['policy_id'] == POLICY and remap['frame'] == 'CLEAN_PX' and remap['page_no'] == visual['page_no']
        and remap['source_sha256'] == canonical_digest(source) and remap['engraving_sha256'] == canonical_digest(engraving)
        and remap['input_svg_sha256'] == baseline['bindings']['svg_sha256']
        and remap['input_inventory_sha256'] == canonical_digest(baseline)
        and _hash(remap['output_svg_sha256']) and _hash(remap['output_inventory_sha256'])
        and remap['systems_before'] == baseline['systems']
        and _same(remap['gaps_by_system'], decision['gaps'])
        and _same(remap['beam_shifts_by_group'], decision['beam_shifts_px']), 'ADAPTIVE_GAP_REMAP_BINDING')
    expected_changed = {k for k in old if old[k]['evidence']['element']['attributes'] != new[k]['evidence']['element']['attributes']}
    require(changes.keys() == expected_changed and remap['status'] == ('APPLIED' if changes else 'UNCHANGED'),
        'ADAPTIVE_GAP_CHANGED_MEMBERSHIP')
    for identity, before in old.items():
        after = new[identity]; shift = shifts[before['system_id']]
        require(type(shift['dy_px']) in (int, float) and isfinite(shift['dy_px']), 'ADAPTIVE_GAP_SYSTEM_DY')
        _literal_motion(before, after, systems[before['system_id']], decision, shift)
        if identity in changes:
            change = changes[identity]
            require(set(change) == {'id', 'original_primitive_sha256', 'final_attributes', 'final_primitive_sha256'}
                and change['original_primitive_sha256'] == before['evidence']['primitive_sha256']
                and change['final_attributes'] == after['evidence']['element']['attributes']
                and change['final_primitive_sha256'] == after['evidence']['primitive_sha256'],
                'ADAPTIVE_GAP_CHANGED_LITERAL_BINDING')
    intermediate = _index(remap['systems_after'], 'system_id', 'INTERMEDIATE_SYSTEMS')
    require(list(intermediate) == list(systems), 'ADAPTIVE_GAP_INTERMEDIATE_SYSTEM_MEMBERSHIP')
    for actual in final['systems']:
        identity = actual['system_id']; before = systems[identity]; shifted = deepcopy(intermediate[identity])
        for field in ('upper_top', 'upper_bottom', 'lower_top', 'lower_bottom'):
            shifted[field] += shifts[identity]['dy_px']
        for auxiliary in shifted.get('auxiliary_staves', ()):
            auxiliary['top'] += shifts[identity]['dy_px']
            auxiliary['bottom'] += shifts[identity]['dy_px']
        require(_same(shifted, actual) and _same(actual['s'], before['s'])
            and _same(actual['gap_spaces'], decision['gaps'][identity]), 'ADAPTIVE_GAP_FINAL_STAFF_METRICS')
    predicted = move_inventory(baseline, decision['gaps'], decision['beam_shifts_px'])
    for kind in ('heads', 'beams', 'stems', 'obstacles'):
        for row in predicted[kind]:
            dy = shifts[row['system_id']]['dy_px']
            if kind == 'stems':
                for p in row['points']:
                    p[1] += dy
            else:
                contours = [row['polygon']] if kind == 'beams' else row['contours']
                for contour in contours:
                    for p in contour:
                        p[1] += dy
    predicted['bindings'] = deepcopy(final['piano_inventory']['bindings'])
    require(_same(predicted, final['piano_inventory']), 'ADAPTIVE_GAP_HARD_INVENTORY_REPLAY')
    _page_bounds(final, shifts, engraving, visual, objects, text)
    return decision


def _page_bounds(bundle, shifts, engraving, visual, objects, text):
    width, height = visual['raster_size']; page = engraving['page_layout']
    margin = page['margin_mm'] * width / 210
    heights = [r['after_bounds_px'][3] - r['after_bounds_px'][1] for r in shifts.values()]
    total = sum(heights) + sum(page['system_gap_spaces'][0] * s['s'] for s in bundle['systems'][1:])
    leading = (height - total) / 2
    require(leading >= margin - EPS, 'ADAPTIVE_GAP_CONTENT_CAPACITY')
    previous = None
    for system in bundle['systems']:
        identity = system['system_id']; shift = shifts[identity]
        boxes = [row['geometry']['bbox_xyxy'] for row in (*objects.values(), *text.values()) if row['system_id'] == identity]
        require(boxes, 'ADAPTIVE_GAP_SYSTEM_CONTENT_MISSING')
        actual = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
        expected = list(shift['before_bounds_px']); expected[1] += shift['dy_px']; expected[3] += shift['dy_px']
        minimum = page['system_gap_spaces'][0] * system['s']
        require(shift['native_system_id'] == system['native_system_id'] and _same(actual, shift['after_bounds_px'])
            and _same(actual, expected) and _same(shift['minimum_content_gap_px'], minimum)
            and actual[0] >= -EPS and actual[2] <= width + EPS and actual[3] <= height - margin + EPS,
            'ADAPTIVE_GAP_CONTENT_BOUNDS')
        require(_same(actual[1], leading if previous is None else previous + minimum)
            and _same(shift['content_gap_px'], None if previous is None else actual[1] - previous),
            'ADAPTIVE_GAP_CONTENT_ORDER')
        previous = actual[3]


def validate_clean(source, engraving, visual, alignment, staff, *, final_svg_sha256=None):
    validate_binding(source, engraving)
    present = any(k in visual or k in alignment for k in ('adaptive_staff_gap', 'adaptive_staff_gap_shapes'))
    if not selected(engraving):
        require(not present, 'ADAPTIVE_GAP_UNSELECTED_EVIDENCE')
        return None
    payload = visual.get('adaptive_staff_gap')
    require(type(payload) is dict and set(payload) == {'inventory', 'receipt'}
        and payload == alignment.get('adaptive_staff_gap'), 'ADAPTIVE_GAP_EVIDENCE_ALIGNMENT')
    receipt = payload['receipt']
    require(_hash(final_svg_sha256) and payload['inventory']['bindings']['svg_sha256'] == final_svg_sha256,
        'ADAPTIVE_GAP_FINAL_SVG_BINDING')
    final = unpack_bundle(payload['inventory'])
    require(receipt['policy_id'] == POLICY and receipt['model'] == MODEL and receipt['page_id'] == visual['page_id']
        and receipt['source_sha256'] == canonical_digest(source) and receipt['engraving_sha256'] == canonical_digest(engraving)
        and _hash(receipt['pristine_input_sha256']), 'ADAPTIVE_GAP_RECEIPT_BINDING')
    hard = piano_clearance.validate_clean(source, engraving, visual, alignment, staff, final_svg_sha256=final_svg_sha256)
    require(final['piano_inventory'] == visual['piano_clearance']['inventory'], 'ADAPTIVE_GAP_ACTUAL_HARD_INVENTORY')
    objects, text = _ordinary(visual)
    _bundle(final, source, engraving, visual, objects, text, final=True)
    baseline = unpack_bundle(receipt['baseline'])
    _bundle(baseline, source, engraving, visual, objects, text, final=False)
    decision = _replay(baseline, final, receipt, source, engraving, visual, objects, text)
    observed = inspect_candidate(final, {s['system_id']: s['gap_spaces'] for s in final['systems']})
    require(observed['status'] == 'PASSED', 'ADAPTIVE_GAP_FINAL_CONSTRAINTS')
    require(visual.get('adaptive_staff_gap_shapes') == geometry_rows(final), 'ADAPTIVE_GAP_TRANSPORT_SOURCE')
    return {'policy_id': POLICY, 'model': MODEL, 'status': 'PASSED', 'gaps': decision['gaps'],
        'systems': decision['systems'], 'piano_clearance': hard,
        **({'beam_staff': observed['beam_staff_observation']} if 'beam_staff_observation' in observed else {}),
        'scope': 'COMPLETE_BOUND_SOURCE_OWNED_AFFINE_MODEL',
        'global_exact_visible_ink': 'NOT_COMPUTED', 'continuous_global_optimum': 'NOT_COMPUTED'}


def _capture_actual(clean, child, transport):
    """Join transported proof envelopes to every covered actual carrier."""
    for key, identity in (('objects', 'visual_id'), ('text_regions', 'region_id')):
        before = _index(clean.get(key, []), identity, 'CHILD_ACTUAL_IDS')
        after = _index(child.get(key, []), identity, 'CHILD_ACTUAL_IDS')
        require(before.keys() == after.keys(), 'ADAPTIVE_GAP_CHILD_ACTUAL_MEMBERSHIP')
        for name, original in before.items():
            actual = after[name]
            require(set(actual) == set(original) | ({'clean_visibility'} if 'visibility' in original else set()),
                'ADAPTIVE_GAP_CHILD_ACTUAL_FIELDS')
            require(all(actual.get(k) == v for k, v in original.items()
                if k not in {'geometry', 'baseline', 'visibility'}), 'ADAPTIVE_GAP_CHILD_ACTUAL_OWNER')
            transport.validate(original['geometry'], actual['geometry'], prefix='ADAPTIVE_GAP_CHILD_ACTUAL')
            if 'visibility' in original:
                clipped = actual['geometry'].get('clipping')
                expected = ('OUTSIDE_PAGE' if clipped == 'OUTSIDE_PAGE' else
                    'PARTIALLY_CLIPPED' if clipped == 'CLIPPED' else original['visibility'])
                require(actual['clean_visibility'] == original['visibility'] and actual['visibility'] == expected,
                    'ADAPTIVE_GAP_CHILD_ACTUAL_VISIBILITY')
            if 'baseline' in original:
                baseline = original['baseline']
                if baseline.get('kind') == 'NOT_COMPUTED':
                    require(baseline.get('frame') == 'CLEAN_PX' and
                        actual['baseline'] == {**baseline, 'frame': 'DEGRADED_PX'},
                        'ADAPTIVE_GAP_CHILD_BASELINE_ABSENT')
                else:
                    transport.validate(baseline, actual['baseline'], prefix='ADAPTIVE_GAP_CHILD_BASELINE')


def _capture_proof(clean, child, transport):
    """Replay diagnostic centers, retaining the literal clean solver proof.

    Visual truth transports ``center_px`` even inside rejected-candidate
    diagnostics. The immutable alignment receipt and every other proof field
    stay in the clean frame. These centers are diagnostic points, not child
    geometry envelopes or a new gap decision.
    """
    expected = deepcopy(clean)
    for i, system in enumerate(clean['receipt']['decision']['systems']):
        for j, candidate in enumerate(system['candidates']):
            failure = candidate.get('first_violation')
            if not failure or failure.get('code') != 'JOINT_NOTE_HEAD_FOREIGN_STAFF_CORE':
                continue
            point = failure['center_px']
            if transport.page_map is not None:
                forwarded = transport.page_map.forward(*point)
            else:
                from .paper_capture import paper_forward
                forwarded = paper_forward(transport.mapping, *point)
            try:
                actual = child['receipt']['decision']['systems'][i]['candidates'][j]['first_violation']['center_px']
            except (KeyError, IndexError, TypeError):
                require(False, 'ADAPTIVE_GAP_CHILD_DIAGNOSTIC_STRUCTURE')
            require(_same(forwarded, actual), 'ADAPTIVE_GAP_CHILD_DIAGNOSTIC_CENTER')
            expected['receipt']['decision']['systems'][i]['candidates'][j]['first_violation']['center_px'] = actual
    require(child == expected, 'ADAPTIVE_GAP_CLEAN_REFERENCE')


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    page = selected_page_policy(dataset.parents[row['parent_id']], row.get('view_id')) or {}
    if 'adaptive_staff_gap' not in page:
        require(not any(k in visual or k in alignment for k in ('adaptive_staff_gap', 'adaptive_staff_gap_shapes')),
            'ADAPTIVE_GAP_UNSELECTED_EVIDENCE')
        return None
    engraving = read_json(render['engraving'])
    require(engraving['page_layout'] == page, 'ADAPTIVE_GAP_PAGE_POLICY')
    clean = dataset.by_id[row['clean_parent_id']]
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    ca = read_json(clean['roles']['alignment']); metadata = read_json(clean['roles']['staff_metadata'])
    require(metadata.get('page_id') == cv['page_id'] and metadata.get('raster_size') == cv['raster_size']
        and metadata.get('coordinate_space') == cv['coordinate_space'] == 'CLEAN_PX', 'ADAPTIVE_GAP_CLEAN_METADATA')
    compute = lambda: validate_clean(source, engraving, cv, ca, cs, final_svg_sha256=metadata.get('final_svg_sha256'))
    session = getattr(dataset, 'session', None)
    key = canonical_digest({'validator': 'adaptive-staff-gap-reader-v1', 'source': source,
        'engraving': engraving, 'visual': cv, 'alignment': ca, 'staff': cs,
        'clean_target_metadata': metadata, 'font_id': row['font_id']})
    result = session.validated_json(key, compute) if session is not None else compute()
    require(alignment.get('adaptive_staff_gap') == ca['adaptive_staff_gap'], 'ADAPTIVE_GAP_CLEAN_REFERENCE')
    if transform is not None:
        from .primitive_transport import PrimitiveTransport
        transport = PrimitiveTransport(transform['transform'], page_map=capture_map, legacy_paper=True,
            conservative_clean_bbox=True)
        _capture_proof(cv['adaptive_staff_gap'], visual.get('adaptive_staff_gap'), transport)
        expected, actual = cv['adaptive_staff_gap_shapes'], visual.get('adaptive_staff_gap_shapes')
        require(type(actual) is list and len(actual) == len(expected), 'ADAPTIVE_GAP_CHILD_PIECES')
        for before, after in zip(expected, actual):
            require({k: v for k, v in before.items() if k != 'geometry'} ==
                {k: v for k, v in after.items() if k != 'geometry'}, 'ADAPTIVE_GAP_CHILD_OWNER')
            transport.validate(before['geometry'], after['geometry'], prefix='ADAPTIVE_GAP_CHILD')
        _capture_actual(cv, visual, transport)
    else:
        require(visual.get('adaptive_staff_gap') == cv['adaptive_staff_gap'], 'ADAPTIVE_GAP_CLEAN_REFERENCE')
    return {'policy_id': POLICY, 'status': 'ADAPTIVE_STAFF_GAP_SOURCE_VECTOR_AND_GRID_VERIFIED',
        'observation': result, 'child_geometry_replayed': transform is not None}
