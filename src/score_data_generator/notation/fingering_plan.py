"""Explicit and bounded automatic fingers over verified piano hand leaves.

This owner neither composes notes nor imports a native or image dependency.
Public selection, tied holds, source controls and annotation lineage share one
canonical reconstruction. Printed density never changes this source plan.
"""
from copy import deepcopy
from fractions import Fraction
import re

from score_data_generator.contracts import canonical_sha256
from .fixed_position_fingering import POLICY, choose_map, validate_occupancy

PRINT_POLICY = 'hand-fingering-display-v1'
DISPLAY_POLICY = 'explicit_hand_fingering_v1'
STAGE = {'stage_id': 'fingering_plan', 'algorithm': POLICY, 'owner': 'notation.fingering_plan',
    'requires': ['piano_hand_assignments', 'piano_hand_groups'],
    'produces': ['finger_assignments', 'finger_controls', 'finger_groups']}


def _fail(reason):
    raise ValueError('FINGERING_' + reason)


def _id(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,119}', value)


def _enum(value, values):
    return type(value) is str and value in values


def _f(value):
    return Fraction(value['numerator'], value['denominator']) if type(value) is dict else Fraction(*value)


def _pair(value):
    return [value.numerator, value.denominator]


def _anchor(row):
    if (type(row) is not dict or set(row) != {'measure_index', 'onset'}
            or type(row['measure_index']) is not int or not 1 <= row['measure_index'] <= 64
            or type(row['onset']) is not list or len(row['onset']) != 2
            or any(type(v) is not int for v in row['onset'])
            or row['onset'][0] < 0 or row['onset'][1] <= 0):
        _fail('ANCHOR')
    return {'measure_index': row['measure_index'], 'onset': _pair(_f(row['onset']))}


def normalize(value):
    fields = {'policy_id', 'coverage', 'part_id', 'declared', 'windows', 'brackets'}
    if (type(value) is not dict or set(value) != fields or value['policy_id'] != POLICY
            or not _enum(value['coverage'], ('selected', 'complete')) or not _id(value['part_id'])
            or any(type(value[k]) is not list for k in ('declared', 'windows', 'brackets'))
            or not value['declared'] and not value['windows']
            or len(value['declared']) > 512 or len(value['windows']) > 16 or len(value['brackets']) > 32):
        _fail('SELECTION')
    result = {**value, 'declared': [], 'windows': [], 'brackets': []}
    seen = set()
    for row in value['declared']:
        if (type(row) is not dict or set(row) != {'id', 'voice_id', 'at', 'leaf_index', 'hand', 'digit', 'placement'}
                or not _id(row['id']) or row['id'] in seen or not _id(row['voice_id'])
                or type(row['leaf_index']) is not int or not 0 <= row['leaf_index'] <= 4
                or not _enum(row['hand'], ('left', 'right')) or type(row['digit']) is not int
                or not 1 <= row['digit'] <= 5 or not _enum(row['placement'], ('above', 'below'))):
            _fail('DECLARED_SELECTION')
        seen.add(row['id'])
        result['declared'].append({**row, 'at': _anchor(row['at'])})
    for row in value['windows']:
        if (type(row) is not dict or set(row) != {'id', 'mode', 'hand', 'start', 'end', 'finger_seed', 'placement'}
                or not _id(row['id']) or row['id'] in seen or row['mode'] != 'fixed_position_auto'
                or not _enum(row['hand'], ('left', 'right')) or type(row['finger_seed']) is not int
                or not 0 <= row['finger_seed'] < 2 ** 63 or not _enum(row['placement'], ('above', 'below'))):
            _fail('WINDOW_SELECTION')
        seen.add(row['id'])
        result['windows'].append({**row, 'start': _anchor(row['start']), 'end': _anchor(row['end'])})
    for row in value['brackets']:
        if (type(row) is not dict or set(row) != {'id', 'voice_id', 'at', 'hand', 'leaf_indices', 'side'}
                or not _id(row['id']) or row['id'] in seen or not _id(row['voice_id'])
                or not _enum(row['hand'], ('left', 'right')) or not _enum(row['side'], ('left', 'right'))
                or type(row['leaf_indices']) is not list or not 2 <= len(row['leaf_indices']) <= 4
                or any(type(i) is not int or not 0 <= i <= 4 for i in row['leaf_indices'])
                or row['leaf_indices'] != sorted(set(row['leaf_indices']))):
            _fail('BRACKET_SELECTION')
        seen.add(row['id'])
        result['brackets'].append({**row, 'at': _anchor(row['at']), 'leaf_indices': list(row['leaf_indices'])})
    return result


def selected(source):
    return source.get('fingering_plan') is not None


def print_policy(source, page_policy=None):
    if page_policy is None:
        page_policy = source.get('composition', {}).get('resolved_presentation', {}).get('fingering')
    if page_policy is None:
        return {'policy_id': PRINT_POLICY, 'show': True, 'density': 'detailed'}
    if (type(page_policy) is not dict or set(page_policy) != {'policy_id', 'show', 'density'}
            or page_policy['policy_id'] != PRINT_POLICY or type(page_policy['show']) is not bool
            or not _enum(page_policy['density'], ('sparse', 'detailed'))):
        _fail('PRINT_SELECTION')
    if source and not selected(source):
        _fail('PRINT_REQUIRES_PLAN')
    return dict(page_policy)


def control_selection(source, control_id, page_policy=None):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    rows = [r for r in source.get('fingering_plan', {}).get('controls', []) if r['control_id'] == control_id]
    if not rows:
        return None
    if len(rows) != 1:
        _fail('DUPLICATE_CONTROL')
    policy = print_policy(source, page_policy)
    result = {**rows[0], 'printed': policy['show'] and (policy['density'] == 'detailed' or rows[0]['sparse'])}
    if 'piano_display_plan' in source:
        from .piano_display import display_owner
        result = display_owner(source, result)
    return result


def printed_groups(source, page_policy=None):
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    if not selected(source):
        return []
    rows = [{**group, 'printed': all(control_selection(source, identity, page_policy)['printed']
        for identity in group['control_ids'])} for group in source['fingering_plan']['groups']]
    if 'piano_display_plan' in source:
        from .piano_display import display_owner
        rows = [display_owner(source, row) for row in rows]
    return rows


def notation_controls(plan):
    return [{'control_id': row['control_id'], 'kind': 'fingering', 'value': str(row['digit']),
        'event_ids': [row['event_id']], 'note_ids': [row['note_id']],
        'staff_id': row['display_staff_id'], 'voice_id': row['voice_id'], 'placement': row['placement'],
        'strokes': None, 'performance_policy': 'ordinary_metrical', 'display_policy': DISPLAY_POLICY}
        for row in plan['controls']]


def music_projection(source):
    """Exact predecessor music and hand plan, with only this annotation removed."""
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    row = origin_source(source) if selected(source) else deepcopy(source)
    return {key: value for key, value in row.items() if key not in {
        'score_id', 'document_id', 'input_plan_id', 'composition'}}


def _release_components(chains, hand):
    """Strict overlap joins holds; simultaneous release then attack is a boundary."""
    components, end = {}, None
    component = -1
    for root, row in sorted(chains.items(), key=lambda item: (item[1]['start'], item[1]['end'], item[0])):
        if row['hand'] != hand:
            continue
        if end is None or row['start'] >= end:
            component += 1
            end = row['end']
        else:
            end = max(end, row['end'])
        components[root] = component
    return components


def bind(source, selection, *, origin_score_id, origin_music_content_key):
    from .piano_hand_plan import validate_source as validate_hands, leaf_inventory
    if selected(source) or not source.get('piano_hand_plan'):
        _fail('VERIFIED_HAND_ORIGIN_REQUIRED')
    validate_hands(source)
    selection = normalize(selection)
    if (source.get('score_id') != origin_score_id
            or source.get('composition', {}).get('music_content_key') != origin_music_content_key
            or selection['part_id'] != source['piano_hand_plan']['selection']['part_id']):
        _fail('ORIGIN_IDENTITY_OR_PART')
    _, prefix, events, notes, closure, incoming = leaf_inventory(source, source['piano_hand_plan']['selection'])
    hand_rows = {r['note_id']: r for r in source['piano_hand_plan']['assignments']}
    order = lambda n: (notes[n][2], notes[n][0]['voice_id'], notes[n][4], n)
    roots = {n: min(closure[n], key=order) for n in notes}
    chains = {}
    for root in sorted(set(roots.values()), key=order):
        members = sorted(closure[root], key=order)
        if len({hand_rows[n]['hand'] for n in members}) != 1:
            _fail('TIE_HAND_CONFLICT')
        chains[root] = {'notes': members, 'hand': hand_rows[root]['hand'], 'key': notes[root][1]['sounding_midi'],
            'start': min(notes[n][2] for n in members), 'end': max(notes[n][3] for n in members)}

    def absolute(anchor):
        index, onset = anchor['measure_index'], _f(anchor['onset'])
        if index > len(source['measures']) or onset > _f(source['measures'][index - 1]['duration']):
            _fail('ANCHOR_OUTSIDE_MEASURE')
        return prefix[index - 1] + onset

    def event_at(anchor, voice):
        absolute(anchor)
        found = [e for e in source['events'] if e['voice_id'] == voice
            and e['measure_index'] == anchor['measure_index'] and _f(e['onset']) == _f(anchor['onset'])]
        if len(found) != 1 or found[0]['kind'] not in ('note', 'chord') or not found[0].get('notes'):
            _fail('EXACT_PITCHED_ATTACK_REQUIRED')
        return found[0]

    assigned = {}
    for row in selection['declared']:
        event = event_at(row['at'], row['voice_id'])
        if row['leaf_index'] >= len(event['notes']):
            _fail('DECLARED_LEAF_ABSENT')
        note = event['notes'][row['leaf_index']]['note_id']
        if note not in roots:
            _fail('GRACE_TARGET_UNSUPPORTED')
        root = roots[note]
        if chains[root]['hand'] != row['hand']:
            _fail('DECLARED_HAND_CONFLICT')
        if root in assigned:
            _fail('DUPLICATE_OR_TIE_DIGIT_OVERRIDE')
        assigned[root] = {'digit': row['digit'], 'provenance': 'request_declared',
            'window_id': None, 'placement': row['placement'], 'sparse': True}

    windows, used_components = [], {'left': set(), 'right': set()}
    components = {hand: _release_components(chains, hand) for hand in ('left', 'right')}
    for row in sorted(selection['windows'], key=lambda r: (absolute(r['start']), r['hand'], r['id'])):
        a, b = absolute(row['start']), absolute(row['end'])
        if a >= b:
            _fail('ORDERED_WINDOW')
        chosen = [root for root, c in chains.items() if c['hand'] == row['hand'] and c['start'] < b and a < c['end']]
        unknown = [root for root, c in chains.items() if c['hand'] == 'UNASSIGNED' and c['start'] < b and a < c['end']]
        active_components = {components[row['hand']][root] for root in chosen}
        if active_components & used_components[row['hand']]:
            _fail('NEW_POSITION_REQUIRES_RELEASE')
        used_components[row['hand']].update(active_components)
        if unknown and selection['coverage'] == 'complete':
            _fail('UNKNOWN_CONCURRENT_HAND')
        for grace in source.get('grace_groups', []):
            event = events[grace['anchor_event_id']]
            at = prefix[event['measure_index'] - 1] + _f(event['onset'])
            if a <= at < b:
                _fail('AUTO_GRACE_WINDOW_UNSUPPORTED')
        for control in source.get('notation_controls', []):
            if control['kind'] not in ('pedal', 'glissando', 'tremolo_single', 'tremolo_pair'):
                continue
            members = [events[e] for e in control['event_ids']]
            lo = min(prefix[e['measure_index'] - 1] + _f(e['onset']) for e in members)
            hi = max(prefix[e['measure_index'] - 1] + _f(e['onset']) + _f(e['duration']) for e in members)
            if lo < b and a < hi:
                _fail('AUTO_' + control['kind'].upper() + '_WINDOW_UNSUPPORTED')
        keys = sorted({chains[root]['key'] for root in chosen})
        locks = {}
        for root in chosen:
            if root not in assigned:
                continue
            key, digit = chains[root]['key'], assigned[root]['digit']
            if key in locks and locks[key] != digit:
                _fail('AUTO_CONFLICTING_KEY_LOCKS')
            locks[key] = digit
        mapping, count, index = choose_map(keys, row['hand'], locks,
            window_id=row['id'], finger_seed=row['finger_seed'])
        key_map = {r['midi']: r['digit'] for r in mapping}
        identity = 'finger_window_' + origin_score_id + '_' + row['id']
        first_key = {}
        for root in sorted(chosen, key=order):
            key = chains[root]['key']
            if root not in assigned:
                assigned[root] = {'digit': key_map[key], 'provenance': 'bounded_planner_selected',
                    'window_id': identity, 'placement': row['placement'], 'sparse': key not in first_key}
            first_key.setdefault(key, root)
        windows.append({'window_id': identity, 'hand': row['hand'], 'start': _pair(a), 'end': _pair(b),
            'note_ids': sorted((n for root in chosen for n in chains[root]['notes']), key=order),
            'carry_in_note_ids': sorted((root for root in chosen if chains[root]['start'] < a), key=order),
            'unknown_note_ids': sorted((n for root in unknown for n in chains[root]['notes']), key=order),
            'coverage': 'partial_known_hand' if unknown else 'complete_hand', 'keys': keys,
            'key_fingers': mapping, 'candidate_count': count, 'candidate_index': index})
    if selection['coverage'] == 'complete' and set(assigned) != set(chains):
        _fail('INCOMPLETE_COVERAGE')
    validate_occupancy([(chains[n]['hand'], r['digit'], chains[n]['key'], chains[n]['start'], chains[n]['end'])
        for n, r in assigned.items()])
    assigned_leaves = {n for root in assigned for n in chains[root]['notes']}
    if any(c['kind'] == 'fingering' and assigned_leaves.intersection(c['note_ids'])
            for c in source.get('notation_controls', [])):
        _fail('DUPLICATE_FINGER_OWNER')
    assignments, controls = [], []
    for root in sorted(assigned, key=order):
        chosen, chain = assigned[root], chains[root]
        for n in chain['notes']:
            event = notes[n][0]
            assignments.append({'note_id': n, 'event_id': event['event_id'], 'voice_id': event['voice_id'],
                'part_id': selection['part_id'], 'semantic_staff_id': event['semantic_staff_id'],
                'display_staff_id': event['display_staff_id'], 'hand': chain['hand'], 'digit': chosen['digit'],
                'chain_start_note_id': root, 'start': _pair(chain['start']), 'end': _pair(chain['end']),
                'provenance': chosen['provenance'], 'window_id': chosen['window_id']})
        event = notes[root][0]
        controls.append({'control_id': 'fing_' + origin_score_id + '_' + root,
            'note_id': root, 'event_id': event['event_id'], 'voice_id': event['voice_id'],
            'part_id': selection['part_id'], 'semantic_staff_id': event['semantic_staff_id'],
            'display_staff_id': event['display_staff_id'], 'hand': chain['hand'], 'digit': chosen['digit'],
            'placement': chosen['placement'], 'provenance': chosen['provenance'],
            'window_id': chosen['window_id'], 'sparse': chosen['sparse']})
    assignments.sort(key=lambda row: order(row['note_id']))
    by_note, groups, used_subset = {r['note_id']: r for r in controls}, [], set()
    for row in selection['brackets']:
        event = event_at(row['at'], row['voice_id'])
        indices = row['leaf_indices']
        if event['kind'] != 'chord' or max(indices) >= len(event['notes']) or len(indices) == len(event['notes']):
            _fail('BRACKET_CHORD_SUBSET')
        ids = [event['notes'][i]['note_id'] for i in indices]
        if any(n not in by_note or by_note[n]['hand'] != row['hand'] for n in ids) or used_subset.intersection(ids):
            _fail('BRACKET_ASSIGNED_ATTACK_MEMBERSHIP')
        pitch_order = sorted(event['notes'], key=lambda n: (n['written_pitch']['octave'],
            'cdefgab'.index(n['written_pitch']['step']), n['written_pitch']['alter'], n['note_id']))
        ranks = sorted(i for i, n in enumerate(pitch_order) if n['note_id'] in ids)
        if ranks != list(range(ranks[0], ranks[-1] + 1)):
            _fail('BRACKET_NONCONTIGUOUS_PITCH_SUBSET')
        ids = [n['note_id'] for n in pitch_order if n['note_id'] in ids]
        used_subset.update(ids)
        groups.append({'group_id': 'finger_group_' + origin_score_id + '_' + row['id'],
            'event_id': event['event_id'], 'note_ids': ids, 'control_ids': [by_note[n]['control_id'] for n in ids],
            'hand': row['hand'], 'voice_id': event['voice_id'], 'part_id': selection['part_id'],
            'semantic_staff_id': event['semantic_staff_id'], 'display_staff_id': event['display_staff_id'], 'side': row['side']})
    return {'policy_id': POLICY, 'selection': selection, 'origin_score_id': origin_score_id,
        'origin_music_content_key': origin_music_content_key, 'origin_music_sha256': canonical_sha256(music_projection(source)),
        'assignments': assignments, 'windows': windows, 'controls': controls, 'groups': groups}


def _origin_source(source):
    plan = source['fingering_plan']
    composition = source['composition']
    from .music_features import fingering_music_key, fingering_source_identity
    key = fingering_music_key(plan['origin_music_content_key'], plan['selection'])
    presentation = composition['resolved_presentation']
    stages = composition['resolved_music']['stages']
    if (composition['music_content_key'] != key
            or composition['principal_music_content_key'] != source['piano_hand_plan']['origin_music_content_key']
            or source['score_id'] != fingering_source_identity(key, presentation.get('piano_hands'), presentation.get('fingering'))
            or source['document_id'] != source['score_id'] or not stages or stages[-1] != STAGE
            or sum(s.get('stage_id') == 'fingering_plan' for s in stages) != 1
            or composition['resolved_music']['binding_sha256'] != canonical_sha256(stages)):
        _fail('SOURCE_LINEAGE_OR_STAGE')
    row = deepcopy(source)
    row.pop('fingering_plan')
    own = {r['control_id'] for r in plan['controls']}
    row['notation_controls'] = [r for r in row['notation_controls'] if r['control_id'] not in own]
    comp = row['composition']
    comp['resolved_music']['stages'].pop()
    comp['resolved_music']['binding_sha256'] = canonical_sha256(comp['resolved_music']['stages'])
    comp['resolved_presentation'].pop('fingering', None)
    comp['music_content_key'] = plan['origin_music_content_key']
    comp['principal_music_content_key'] = row['piano_hand_plan']['origin_music_content_key']
    row['score_id'] = row['document_id'] = plan['origin_score_id']
    return row


def validate_source(source):
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    if 'fingering_plan' not in source:
        return
    plan = source['fingering_plan']
    if type(plan) is not dict:
        _fail('TYPED_PLAN')
    try:
        base = _origin_source(source)
        expected = bind(base, plan['selection'], origin_score_id=plan['origin_score_id'],
            origin_music_content_key=plan['origin_music_content_key'])
        if (plan != expected or source['notation_controls'] != base['notation_controls'] + notation_controls(expected)):
            _fail('SOURCE_RECONSTRUCTION')
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError('FINGERING_SOURCE_STRUCTURE') from exc


def origin_source(source):
    """Verify and peel only this annotation, retaining the predecessor hand plan."""
    if 'piano_display_plan' in source:
        from .piano_display import origin_source as display_origin
        source = display_origin(source)
    if not selected(source):
        return deepcopy(source)
    validate_source(source)
    return _origin_source(source)
