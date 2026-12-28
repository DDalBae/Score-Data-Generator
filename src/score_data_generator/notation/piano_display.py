"""Reversible piano register notation over an immutable musical source.

Search is a bounded beam of four legal programs, not a global optimum. Each
attempt consumes one of 4096 expansions. The fixed lexicographic cost is ledger
maximum, excess above three, four-plus leaves, longest four-plus run, octave
spans, routes, then clef instructions. Only equal-cost choices use display_seed.
No composer, native library, dataset reader, or external state is used here.
"""
from copy import deepcopy
from fractions import Fraction
from itertools import product
import re

from score_data_generator.contracts import canonical_sha256
from .piano_engraving import PIANO_LAYOUT_FAMILIES, keyboard_pair

POLICY = 'piano-register-notation-v1'
MAX_EXPANSIONS = 4096
MAX_CANDIDATES = 4
_FIELDS = {'policy_id', 'mode', 'display_seed', 'clefs', 'routes', 'ottavas', 'windows'}
_PLAN_FIELDS = {'policy_id', 'selection', 'origin_score_id', 'origin_document_id',
    'origin_semantic_sha256', 'origin_music_content_key', 'origin_state_timeline',
    'program', 'event_routes', 'control_owners', 'relation_owners', 'ottava_spans',
    'search', 'ledger'}


def _fail(reason):
    raise ValueError('PIANO_DISPLAY_' + reason)


def _mapping(value):
    return value.as_mapping() if hasattr(value, 'as_mapping') else value


def selected(source):
    return _mapping(source).get('piano_display_plan') is not None


def _id(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_\-]{0,95}', value) is not None


def _q(value):
    if type(value) is dict:
        return Fraction(value['numerator'], value['denominator'])
    return Fraction(*value)


def _pair(value):
    return [value.numerator, value.denominator]


def _wire(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def _anchor(value):
    if (type(value) is not dict or set(value) != {'measure_index', 'onset'}
            or type(value['measure_index']) is not int or not 1 <= value['measure_index'] <= 129
            or type(value['onset']) is not list or len(value['onset']) != 2
            or any(type(x) is not int for x in value['onset'])
            or value['onset'][0] < 0 or value['onset'][1] < 1):
        _fail('ANCHOR')
    if _pair(_q(value['onset'])) != value['onset']:
        _fail('NONCANONICAL_ANCHOR')
    return deepcopy(value)


def _anchor_key(value):
    return value['measure_index'], _q(value['onset'])


def normalize(value):
    if (type(value) is not dict or set(value) != _FIELDS or value['policy_id'] != POLICY
            or type(value['mode']) is not str or value['mode'] not in {'declared', 'bounded_auto'}
            or type(value['display_seed']) is not int or not 0 <= value['display_seed'] < 2**63):
        _fail('SELECTION')
    result = deepcopy(value)
    for name, cap in (('clefs', 64), ('routes', 32), ('ottavas', 16), ('windows', 4)):
        rows = value[name]
        if type(rows) is not list or len(rows) > cap:
            _fail('SELECTION_BOUND')
        seen = set()
        for row in rows:
            keys = {'id', 'staff_number', 'at', 'clef'} if name == 'clefs' else (
                {'id', 'voice_id', 'start', 'end', 'staff_number'} if name == 'routes' else
                {'id', 'staff_number', 'start', 'end', 'octaves'} if name == 'ottavas' else
                {'id', 'start', 'end', 'staff_numbers', 'allow_routing', 'allow_ottava'})
            if type(row) is not dict or set(row) != keys or not _id(row['id']) or row['id'] in seen:
                _fail('SELECTION_ROW')
            seen.add(row['id'])
            if name != 'windows' and (type(row['staff_number']) is not int or row['staff_number'] not in (1, 2)):
                _fail('STAFF_NUMBER')
            if name == 'clefs':
                _anchor(row['at'])
                if type(row['clef']) is not str or row['clef'] not in {'G2', 'F4'}:
                    _fail('CLEF')
            else:
                _anchor(row['start']); _anchor(row['end'])
                if _anchor_key(row['start']) >= _anchor_key(row['end']):
                    _fail('INTERVAL')
            if name == 'routes' and not _id(row['voice_id']):
                _fail('VOICE')
            if name == 'ottavas' and (type(row['octaves']) is not int or row['octaves'] not in (-1, 1)):
                _fail('OCTAVES')
            if name == 'windows' and (type(row['staff_numbers']) is not list
                    or row['staff_numbers'] not in ([1], [2], [1, 2])
                    or any(type(x) is not int for x in row['staff_numbers'])
                    or type(row['allow_routing']) is not bool or type(row['allow_ottava']) is not bool):
                _fail('WINDOW')
        result[name] = sorted(deepcopy(rows), key=lambda r: (
            _anchor_key(r['at'] if name == 'clefs' else r['start']), r.get('staff_number', 0), r['id']))
    if ((value['mode'] == 'declared' and value['windows'])
            or value['mode'] == 'bounded_auto' and not value['windows']):
        _fail('WINDOW_MODE')
    return result


def check_context(family, intent):
    page = intent.get('page_layout', {})
    if 'piano_display' not in page:
        return
    normalize(page['piano_display'])
    if (family not in PIANO_LAYOUT_FAMILIES or intent.get('composition', {}).get('policy_id') != 'composable-music-v1'
            or page.get('piano_engraving') != {'policy_id': 'piano-beam-clearance-v1'}):
        _fail('COMPOSITION_OR_CLEARANCE_SCOPE')


def display_source_identity(origin_score_id, selection):
    if type(origin_score_id) is not str or re.fullmatch(r'composition-[0-9a-f]{24}', origin_score_id) is None:
        _fail('ORIGIN_ID')
    return 'composition-' + canonical_sha256({'policy_id': 'piano-display-source-v1',
        'origin_score_id': origin_score_id, 'selection': normalize(selection)})[:24]


def _inventory(source):
    if (type(source) is not dict or selected(source) or source.get('family') not in PIANO_LAYOUT_FAMILIES
            or source.get('temporal_domain') is not None or source.get('view_projection') is not None
            or not 1 <= len(source.get('measures', [])) <= 128
            or source.get('composition', {}).get('resolved_presentation', {}).get('piano_engraving')
                != {'policy_id': 'piano-beam-clearance-v1'}
            or 'piano_display' in source['composition']['resolved_presentation']):
        _fail('SOURCE_SCOPE')
    staves = keyboard_pair(source)
    if not staves:
        _fail('SOURCE_STAVES')
    prefix, durations, total = {}, {}, Fraction(0)
    for measure in source['measures']:
        prefix[measure['number']] = total
        durations[measure['number']] = _q(measure['duration'])
        total += durations[measure['number']]
    if list(prefix) != list(range(1, len(prefix) + 1)):
        _fail('MEASURE_ORDER')
    prefix[len(prefix) + 1] = total
    events = {e['event_id']: e for e in source['events']}
    times = {key: prefix[e['measure_index']] + _q(e['onset']) for key, e in events.items()}
    return staves, prefix, durations, total, events, times


def _time(anchor, inventory, *, end=False):
    _, prefix, durations, total, _, _ = inventory
    measure, onset = anchor['measure_index'], _q(anchor['onset'])
    if measure not in prefix or (measure not in durations and (not end or onset)):
        _fail('ANCHOR_MEASURE')
    if measure in durations and not 0 <= onset < durations[measure]:
        _fail('ANCHOR_ONSET')
    return prefix[measure] + onset


def _state(source, staff, measure, onset):
    states = [s for s in source['state_timeline'] if s['staff_id'] == staff
        and (s['measure_index'], _q(s['onset'])) <= (measure, onset)]
    if not states:
        _fail('MISSING_ACTIVE_STATE')
    return max(states, key=lambda s: (s['measure_index'], _q(s['onset'])))


def clef_carrier(source_or_score, state_or_mapping):
    source = _mapping(source_or_score)
    state = state_or_mapping
    if not isinstance(state, dict):
        state = {'staff_id': state.staff_id, 'measure_index': state.measure_index, 'onset': _wire(state.onset)}
    voices = {v['voice_id']: v for v in source['voices']}
    members = [e for e in source['events'] if e['semantic_staff_id'] == state['staff_id']
        and e['measure_index'] == state['measure_index'] and _q(e['onset']) == _q(state['onset'])]
    if not members:
        _fail('CLEF_CARRIER_BOUNDARY')
    return min(members, key=lambda e: (voices[e['voice_id']]['number'], e['voice_id'], e['event_id']))['event_id']


def clef_layer_carriers(source_or_score, state_or_mapping):
    """One printed staff clef plus unprinted per-layer state carriers.

    A native layer does not inherit another layer's midbar clef. Each other
    layer receives the state before its first subsequent event, without
    splitting a held event or creating a rest. A superseding clef ends the
    interval. These carriers contain no performed music and no extra glyph.
    """
    source = _mapping(source_or_score)
    state = state_or_mapping
    if not isinstance(state, dict):
        state = {'state_id': state.state_id, 'staff_id': state.staff_id,
            'measure_index': state.measure_index, 'onset': _wire(state.onset),
            'clef_shape': state.clef_shape, 'clef_line': state.clef_line}
    primary = clef_carrier(source, state)
    events = {e['event_id']: e for e in source['events']}
    position = lambda e: (e['measure_index'], _q(e['onset']))
    start = position(state)
    later = [position(s) for s in source['state_timeline'] if s['staff_id'] == state['staff_id']
        and position(s) > start and (s['clef_shape'], s['clef_line']) != (state['clef_shape'], state['clef_line'])]
    end = min(later) if later else (max(e['measure_index'] for e in events.values()) + 1, Fraction(0))
    rows = [{'event_id': primary, 'voice_id': events[primary]['voice_id'],
        'mei_id': state['state_id'] + '_staff_clef', 'visible': True}]
    for voice in source['voices']:
        if voice['voice_id'] == events[primary]['voice_id']:
            continue
        members = [e for e in events.values() if e['voice_id'] == voice['voice_id']
            and e['semantic_staff_id'] == state['staff_id'] and start <= position(e) < end]
        if members:
            event = min(members, key=lambda e: (*position(e), e['event_id']))
            rows.append({'event_id': event['event_id'], 'voice_id': voice['voice_id'],
                'mei_id': state['state_id'] + '_layer_' + voice['voice_id'], 'visible': False})
    return rows


def _relation_interval(relation, times, events):
    members = [events[k] for k in relation['event_ids']]
    return times[members[0]['event_id']], max(times[e['event_id']] + _q(e['duration']) for e in members)


def _original_offset(source, event, times, events):
    at = times[event['event_id']]
    return sum(int(r['value']) for r in source['relations'] if r['kind'] == 'ottava'
        and r['staff_id'] == event['display_staff_id']
        and times[r['event_ids'][0]] <= at <= times[r['event_ids'][-1]])


def _octave_members(source, events, times, staff, start, end, spans):
    """Check the full interval before displacing any of its written notes."""
    original = events
    if any(s['staff_id'] == staff and max(start, _q(s['start'])) < min(end, _q(s['end'])) for s in spans):
        _fail('OTTAVA_OVERLAP')
    for relation in source['relations']:
        if relation['kind'] == 'ottava' and relation['staff_id'] == staff:
            a, b = _relation_interval(relation, times, original)
            if max(start, a) < min(end, b):
                _fail('EXISTING_OTTAVA_LOCK')
    members = sorted((e for e in events.values() if e['display_staff_id'] == staff
        and e.get('notes') and start <= times[e['event_id']] < end), key=lambda e: (times[e['event_id']], e['voice_id'], e['event_id']))
    if len(members) < 2 or times[members[0]['event_id']] != start or times[members[0]['event_id']] == times[members[-1]['event_id']]:
        _fail('OTTAVA_ATTACK_ENDPOINTS')
    member_ids = {e['event_id'] for e in members}
    for event in events.values():
        if event['display_staff_id'] != staff or not event.get('notes'):
            continue
        at, release = times[event['event_id']], times[event['event_id']] + _q(event['duration'])
        if at < start < release or at < end < release:
            _fail('OTTAVA_HELD_BOUNDARY')
    for relation in source['relations']:
        ids = set(relation['event_ids'])
        if relation['kind'] in {'tie', 'beam', 'tuplet'} and ids & member_ids and not ids <= member_ids:
            _fail('OTTAVA_SPLIT_GROUP')
    if any(g.get('anchor_event_id') in member_ids for g in source.get('grace_groups', [])):
        _fail('OTTAVA_GRACE_SCOPE')
    unsupported = False
    for control in source.get('notation_controls', []):
        if control['kind'] not in {'pedal', 'glissando', 'tremolo_single', 'tremolo_pair'}:
            continue
        affected = [events[k] for k in control.get('event_ids', [])]
        if affected and any(e['display_staff_id'] == staff for e in affected):
            a = min(times[e['event_id']] for e in affected)
            b = max(times[e['event_id']] + _q(e['duration']) for e in affected)
            unsupported |= max(start, a) < min(end, b)
    pedal = source.get('pedal_timeline')
    if pedal is not None and pedal.get('policy_id') != 'piano-independent-pedals-v2' or unsupported:
        _fail('OTTAVA_UNSUPPORTED_SPAN')
    return members


def _program(source, program):
    """Apply only declared display operations and return exact inverse rows."""
    inv = _inventory(source)
    staves, prefix, durations, total, original, times = inv
    result = deepcopy(source)
    events = {e['event_id']: e for e in result['events']}
    route_rows, control_rows, relation_rows, spans = [], [], [], []
    intervals = []
    for row in program['routes']:
        start, end = _time(row['start'], inv), _time(row['end'], inv, end=True)
        if row['voice_id'] not in {v['voice_id'] for v in source['voices']
                if v['semantic_staff_id'] in staves.values()}:
            _fail('ROUTE_VOICE')
        if any(voice == row['voice_id'] and max(start, a) < min(end, b) for voice, a, b in intervals):
            _fail('ROUTE_OVERLAP')
        intervals.append((row['voice_id'], start, end))
        members = [e for e in events.values() if e['voice_id'] == row['voice_id'] and start <= times[e['event_id']] < end]
        if not members:
            _fail('EMPTY_ROUTE')
        for event in events.values():
            if event['voice_id'] != row['voice_id']:
                continue
            at, release = times[event['event_id']], times[event['event_id']] + _q(event['duration'])
            if at < start < release or at < end < release:
                _fail('ROUTE_HELD_BOUNDARY')
        member_ids = {e['event_id'] for e in members}
        for relation in source['relations']:
            ids = set(relation['event_ids'])
            if relation['kind'] in {'beam', 'tuplet', 'tie'} and ids & member_ids:
                if not ids <= member_ids:
                    _fail('ROUTE_SPLIT_GROUP')
                if relation['kind'] == 'beam' and relation.get('value') == 'mixed':
                    if any(original[k]['display_staff_id'] != staves[row['staff_number']] for k in ids):
                        _fail('ROUTE_CROSS_STAFF_LOCK')
        for event in members:
            destination = staves[row['staff_number']]
            if event['semantic_staff_id'] not in staves.values() or event['display_staff_id'] not in staves.values():
                _fail('ROUTE_PART')
            if event['display_staff_id'] != destination:
                route_rows.append({'event_id': event['event_id'], 'origin_display_staff_id': event['display_staff_id'],
                    'display_staff_id': destination})
                event['display_staff_id'] = destination
    for event in events.values():
        if _original_offset(source, original[event['event_id']], times, original) != _original_offset(source, event, times, original):
            _fail('ROUTE_EXISTING_OTTAVA_LOCK')
    # Clef is a staff-wide chronological axis. New states inherit every other
    # active axis; existing key/meter states keep their IDs and all other values.
    clefs = {}
    for row in program['clefs']:
        _time(row['at'], inv)
        key = staves[row['staff_number']], *_anchor_key(row['at'])
        if key in clefs:
            _fail('DUPLICATE_CLEF_ANCHOR')
        clefs[key] = row
    state_keys = {(s['staff_id'], s['measure_index'], _q(s['onset'])) for s in result['state_timeline']}
    for (staff, measure, onset), row in clefs.items():
        if (staff, measure, onset) not in state_keys:
            state = deepcopy(_state(source, staff, measure, onset))
            state.update(state_id='display_clef_' + source['score_id'] + '_' + row['id'],
                measure_index=measure, onset=_wire(onset))
            result['state_timeline'].append(state)
    for state in result['state_timeline']:
        prior = [(key, row) for key, row in clefs.items() if key[0] == state['staff_id']
            and key[1:] <= (state['measure_index'], _q(state['onset']))]
        if prior:
            row = max(prior, key=lambda pair: pair[0][1:])[1]
            state['clef_shape'], state['clef_line'] = row['clef'][0], int(row['clef'][1])
        if _q(state['onset']):
            clef_carrier(result, state)
    result['state_timeline'].sort(key=lambda s: (s['measure_index'], _q(s['onset']), s['staff_id']))
    for row in program['ottavas']:
        staff = staves[row['staff_number']]
        start, end = _time(row['start'], inv), _time(row['end'], inv, end=True)
        members = _octave_members(source, events, times, staff, start, end, spans)
        relation_id = 'display_ottava_' + source['score_id'] + '_' + row['id']
        ids = [e['event_id'] for e in members]
        spans.append({'relation_id': relation_id, 'staff_id': staff, 'start': _pair(start), 'end': _pair(end),
            'octaves': row['octaves'], 'event_ids': ids})
        result['relations'].append({'relation_id': relation_id, 'kind': 'ottava', 'event_ids': ids,
            'note_ids': [], 'staff_id': staff, 'voice_id': None, 'value': str(row['octaves']),
            'ratio': None, 'beam_levels': [], 'breaks': []})
        for event in members:
            for note in event['notes']:
                note['written_pitch']['octave'] -= row['octaves']
                if not 0 <= note['written_pitch']['octave'] <= 9:
                    _fail('DISPLAY_PITCH_RANGE')
    # Staff-owned symbols follow their first actual event. Logical voice, hand,
    # note-leaf ownership, IDs, value, and performance policy are unchanged.
    for control in result.get('notation_controls', []):
        if control.get('event_ids'):
            staff = events[control['event_ids'][0]]['display_staff_id']
            if staff != control['staff_id']:
                control_rows.append({'control_id': control['control_id'], 'origin_staff_id': control['staff_id'], 'staff_id': staff})
                control['staff_id'] = staff
    for relation in result['relations']:
        if relation['kind'] in {'slur', 'hairpin', 'dynamic'}:
            staff = events[relation['event_ids'][0]]['display_staff_id']
            if staff != relation['staff_id']:
                relation_rows.append({'relation_id': relation['relation_id'], 'origin_staff_id': relation['staff_id'], 'staff_id': staff})
                relation['staff_id'] = staff
    return result, route_rows, control_rows, relation_rows, spans


def ledger_count(pitch, clef, octaves=0):
    """Conventional ledger lines at written diatonic height, after a display shift."""
    # Diatonic position of the bottom line. C4 is the tenor clef.
    bottom = {'G2': 30, 'F4': 18, 'C4': 22}[clef]
    pos = (pitch['octave'] - octaves) * 7 + 'cdefgab'.index(pitch['step']) - bottom
    return max(0, (-pos) // 2, (pos - 8) // 2)


def ledger_metrics(source):
    """Count each printed pitched leaf; longest run is within one source voice."""
    counts, longest = [], 0
    graces = {g['anchor_event_id']: g['notes'] for g in source.get('grace_groups', [])}
    for voice in source['voices']:
        run = 0
        for event in sorted((e for e in source['events'] if e['voice_id'] == voice['voice_id']),
                key=lambda e: (e['measure_index'], _q(e['onset']), e['event_id'])):
            if not event.get('notes'):
                run = 0
            state = _state(source, event['display_staff_id'], event['measure_index'], _q(event['onset']))
            clef = state['clef_shape'] + str(state['clef_line'])
            if clef not in {'G2', 'F4'}:
                _fail('SOURCE_CLEF_SCOPE')
            for note in graces.get(event['event_id'], []) + event.get('notes', []):
                count = ledger_count(note['written_pitch'], clef)
                counts.append(count)
                run = run + 1 if count >= 4 else 0
                longest = max(longest, run)
    return {'maximum': max(counts, default=0), 'excess_sum': sum(max(n - 3, 0) for n in counts),
        'note_leaves': len(counts), 'four_plus_leaves': sum(n >= 4 for n in counts), 'longest_four_plus_run': longest}


def _cost(source, program, *, ledger=None):
    if ledger is None:
        ledger = ledger_metrics(source)
    return [ledger[k] for k in ('maximum', 'excess_sum', 'four_plus_leaves', 'longest_four_plus_run')] + [
        len(program['ottavas']), len(program['routes']), len(program['clefs'])]


def _merge_program(base, added):
    result = deepcopy(base)
    keys = {(r['staff_number'], *_anchor_key(r['at'])) for r in added['clefs']}
    result['clefs'] = [r for r in result['clefs'] if (r['staff_number'], *_anchor_key(r['at'])) not in keys] + added['clefs']
    for name in ('routes', 'ottavas'):
        result[name].extend(added[name])
    for name in result:
        result[name].sort(key=lambda r: (_anchor_key(r['at'] if name == 'clefs' else r['start']), r.get('staff_number', 0), r['id']))
    return result


def _search(source, selection):
    base = {name: deepcopy(selection[name]) for name in ('clefs', 'routes', 'ottavas')}
    if selection['mode'] == 'declared':
        projected = _program(source, base)
        after = ledger_metrics(projected[0])
        return base, {'status': 'DECLARED', 'expanded_states': 0, 'candidate_count': 1,
            'selected_index': 0, 'cost': _cost(projected[0], base, ledger=after),
            'candidate_program_sha256': [canonical_sha256(base)]}, projected, after
    _program(source, base)  # Validate fixed constraints before expanding any windows.
    inv = _inventory(source)
    staves, _, durations, _, _, times = inv
    previous_end = Fraction(-1)
    candidates, expanded = [base], 0
    for window in selection['windows']:
        start, end = _time(window['start'], inv), _time(window['end'], inv, end=True)
        if start < previous_end:
            _fail('WINDOW_OVERLAP')
        previous_end = end
        for row in selection['clefs']:
            if row['staff_number'] in window['staff_numbers'] and start <= _time(row['at'], inv) < end:
                _fail('AUTO_DECLARED_CLEF_LOCK')
        voices = sorted({e['voice_id'] for e in source['events'] if start <= times[e['event_id']] < end
            and e['display_staff_id'] in {staves[n] for n in window['staff_numbers']}}) if window['allow_routing'] else []
        legal = {}
        for base_candidate in candidates:
            for clefs, routes, octaves in product(product(('G2', 'F4'), repeat=len(window['staff_numbers'])),
                    product((0, 1, 2), repeat=len(voices)),
                    product((0, 1, -1), repeat=len(window['staff_numbers'])) if window['allow_ottava'] else [(0,) * len(window['staff_numbers'])]):
                expanded += 1
                if expanded > MAX_EXPANSIONS:
                    _fail('SEARCH_EXHAUSTED')
                added = {'clefs': [], 'routes': [], 'ottavas': []}
                for number, clef, octave in zip(window['staff_numbers'], clefs, octaves):
                    ident = 'auto_' + window['id'] + '_s' + str(number)
                    added['clefs'].append({'id': ident, 'staff_number': number, 'at': deepcopy(window['start']), 'clef': clef})
                    if window['end']['measure_index'] in durations:
                        state = _state(source, staves[number], window['end']['measure_index'], _q(window['end']['onset']))
                        added['clefs'].append({'id': ident + '_return', 'staff_number': number, 'at': deepcopy(window['end']),
                            'clef': state['clef_shape'] + str(state['clef_line'])})
                    if octave:
                        added['ottavas'].append({'id': ident + '_octave', 'staff_number': number,
                            'start': deepcopy(window['start']), 'end': deepcopy(window['end']), 'octaves': octave})
                for voice, number in zip(voices, routes):
                    if number:
                        added['routes'].append({'id': 'auto_' + window['id'] + '_' + voice, 'voice_id': voice,
                            'start': deepcopy(window['start']), 'end': deepcopy(window['end']), 'staff_number': number})
                program = _merge_program(base_candidate, added)
                try:
                    derived = _program(source, program)[0]
                except ValueError as exc:
                    if not str(exc).startswith('PIANO_DISPLAY_'):
                        raise
                    continue
                key = canonical_sha256(program)
                legal[key] = (_cost(derived, program), program)
        if not legal:
            _fail('NO_FEASIBLE_PLAN')
        # The beam width and tie order are fixed before any execution.
        candidates = [p for _, p in sorted(legal.values(), key=lambda row: (row[0], canonical_sha256(row[1])))[:MAX_CANDIDATES]]
    costs = [_cost(_program(source, p)[0], p) for p in candidates]
    best = min(costs)
    equal = [i for i, cost in enumerate(costs) if cost == best]
    music_key = source.get('piano_hand_plan', {}).get('origin_music_content_key', source['composition']['music_content_key'])
    seed = canonical_sha256({'policy_id': POLICY, 'music_content_key': music_key, 'display_seed': selection['display_seed'],
        'candidate_program_sha256': [canonical_sha256(p) for p in candidates]})
    index = equal[int(seed[:16], 16) % len(equal)]
    projected = _program(source, candidates[index])
    return candidates[index], {'status': 'BOUNDED_CHOICE', 'expanded_states': expanded, 'candidate_count': len(candidates),
        'selected_index': index, 'cost': costs[index], 'candidate_program_sha256': [canonical_sha256(p) for p in candidates]
    }, projected, ledger_metrics(projected[0])


def _solve_display(origin, selection):
    selection = normalize(selection)
    _inventory(origin)
    program, search, projected, after = _search(origin, selection)
    derived, routes, controls, relations, spans = projected
    plan = {'policy_id': POLICY, 'selection': selection, 'origin_score_id': origin['score_id'],
        'origin_document_id': origin['document_id'], 'origin_semantic_sha256': canonical_sha256(origin),
        'origin_music_content_key': origin['composition']['music_content_key'],
        'origin_state_timeline': deepcopy(origin['state_timeline']), 'program': program,
        'event_routes': routes, 'control_owners': controls, 'relation_owners': relations,
        'ottava_spans': spans, 'search': search,
        'ledger': {'before': ledger_metrics(origin), 'after': after}}
    return plan, derived


def bind(origin, selection):
    plan, _ = _solve_display(_mapping(origin), selection)
    return plan


def apply(origin, plan):
    origin, plan = _mapping(origin), _mapping(plan)
    if type(plan) is not dict or set(plan) != _PLAN_FIELDS or plan['policy_id'] != POLICY:
        _fail('PLAN_FIELDS')
    return _stamp_projection(_program(origin, plan['program'])[0], origin['score_id'], plan)


def _stamp_projection(result, origin_id, plan):
    result['score_id'] = result['document_id'] = display_source_identity(origin_id, plan['selection'])
    result['composition']['resolved_presentation']['piano_display'] = deepcopy(plan['selection'])
    result['piano_display_plan'] = deepcopy(plan)
    _rebind_ossia(result)
    return result


def _rebind_ossia(source):
    """Rebind the unchanged alternative declaration to the actual display body."""
    if 'ossia_plan' in source:
        from .ossia import bind
        old = source.pop('ossia_plan')
        new = bind(source, old['selection'], old['display'])
        for before, after in zip(old['windows'], new['windows'], strict=True):
            after['performance_choice'] = before['performance_choice']
        source['ossia_plan'] = new


def _inverse(source):
    plan = source['piano_display_plan']
    if type(plan) is not dict or set(plan) != _PLAN_FIELDS or plan['policy_id'] != POLICY:
        _fail('PLAN_FIELDS')
    result = deepcopy(source)
    result.pop('piano_display_plan')
    result['score_id'], result['document_id'] = plan['origin_score_id'], plan['origin_document_id']
    result['composition']['resolved_presentation'].pop('piano_display', None)
    result['state_timeline'] = deepcopy(plan['origin_state_timeline'])
    events = {e['event_id']: e for e in result['events']}
    for row in plan['event_routes']:
        events[row['event_id']]['display_staff_id'] = row['origin_display_staff_id']
    for span in plan['ottava_spans']:
        for identity in span['event_ids']:
            for note in events[identity]['notes']:
                note['written_pitch']['octave'] += span['octaves']
    added = {row['relation_id'] for row in plan['ottava_spans']}
    result['relations'] = [r for r in result['relations'] if r['relation_id'] not in added]
    for key, rows, identity in (('notation_controls', plan['control_owners'], 'control_id'),
            ('relations', plan['relation_owners'], 'relation_id')):
        objects = {r[identity]: r for r in result.get(key, [])}
        for row in rows:
            objects[row[identity]]['staff_id'] = row['origin_staff_id']
    _rebind_ossia(result)
    if (canonical_sha256(result) != plan['origin_semantic_sha256']
            or result['composition']['music_content_key'] != plan['origin_music_content_key']):
        _fail('ORIGIN_DIGEST')
    return result


def origin_source(source):
    source = _mapping(source)
    if not selected(source):
        return deepcopy(source)
    try:
        origin = _inverse(source)
        expected, projected = _solve_display(origin, source['piano_display_plan']['selection'])
        if (expected != source['piano_display_plan']
                or _stamp_projection(projected, origin['score_id'], expected) != source):
            _fail('SOURCE_BINDING')
        return origin
    except (KeyError, TypeError, IndexError, ZeroDivisionError) as exc:
        raise ValueError('PIANO_DISPLAY_SOURCE_SHAPE') from exc


def validate_source(source):
    source = _mapping(source)
    if selected(source):
        origin_source(source)
    elif 'piano_display' in source.get('composition', {}).get('resolved_presentation', {}):
        _fail('MISSING_PLAN')


def display_owner(source, row):
    source = _mapping(source)
    result = deepcopy(row)
    if selected(source):
        identity = row.get('event_id') or (row.get('event_ids') or [None])[0]
        event = next((e for e in source['events'] if e['event_id'] == identity), None)
        if event is None:
            _fail('CONTROL_EVENT')
        result['display_staff_id'] = event['display_staff_id']
    return result
