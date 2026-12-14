"""Portable source authority for explicit hand-owned fingering.

The source compiler is pure and can be replayed here. Actual hand ownership,
key holds and control joins are checked from the stored leaves as well.
"""
from fractions import Fraction
from itertools import product

from .contract import canonical_digest, require
from .grouped_graph import _index, _ratio


POLICY = 'hand-aware-fingering-plan-v1'


def candidate_maps(hand, keys, locks):
    """Independent bounded enumeration, including locks before selection."""
    require(hand in {'left', 'right'} and type(keys) is list
        and 2 <= len(keys) <= 5 and keys == sorted(set(keys))
        and all(type(n) is int for n in keys) and keys[-1] - keys[0] <= 12,
        'FINGERING_AUTO_KEY_DOMAIN')
    require(type(locks) is dict and set(locks) <= set(keys)
        and all(type(digit) is int and 1 <= digit <= 5 for digit in locks.values()),
        'FINGERING_AUTO_LOCK_DOMAIN')
    result = []
    for digits in product(range(1, 6), repeat=len(keys)):
        if all((a < b if hand == 'right' else a > b) for a, b in zip(digits, digits[1:])):
            value = dict(zip(keys, digits, strict=True))
            if all(value[key] == digit for key, digit in locks.items()):
                result.append([{'midi': key, 'digit': value[key]} for key in keys])
    result.sort(key=lambda rows: tuple(r['digit'] for r in (rows if hand == 'right' else rows[::-1])))
    return result


def validate_holds(source, plan):
    """Rebuild whole chains and release-first occupancy from source rationals."""
    prefix, now = {}, Fraction(0)
    for measure in source['measures']:
        prefix[measure['number']] = now
        now += _ratio(measure['duration'])
    leaves = {n['note_id']: (e, n) for e in source['events'] for n in e.get('notes', [])}
    hands = {r['note_id']: r['hand'] for r in source['piano_hand_plan']['assignments']}
    incoming, outgoing = {}, {}
    for relation in source['relations']:
        if relation['kind'] == 'tie':
            a, b = relation['note_ids']
            require(a not in outgoing and b not in incoming, 'FINGERING_TIE_BRANCH')
            outgoing[a], incoming[b] = b, a
    rows = _index(plan['assignments'], 'note_id', 'FINGERING_ASSIGNMENT_IDS')
    holds = {}
    for note_id, row in rows.items():
        require(note_id in leaves, 'FINGERING_ASSIGNMENT_LEAF')
        event, note = leaves[note_id]
        root, seen = note_id, set()
        while root in incoming:
            require(root not in seen, 'FINGERING_TIE_CYCLE')
            seen.add(root); root = incoming[root]
        chain, tail = [root], root
        while tail in outgoing:
            tail = outgoing[tail]
            require(tail not in chain, 'FINGERING_TIE_CYCLE')
            chain.append(tail)
        first, last = leaves[root][0], leaves[tail][0]
        start = prefix[first['measure_index']] + _ratio(first['onset'])
        end = prefix[last['measure_index']] + _ratio(last['onset']) + _ratio(last['duration'])
        require(type(row['digit']) is int and 1 <= row['digit'] <= 5
            and row['hand'] in {'left', 'right'} and row['hand'] == hands[note_id]
            and row['chain_start_note_id'] == root
            and all(type(v) is int for v in (*row['start'], *row['end']))
            and row['start'] == [start.numerator, start.denominator]
            and row['end'] == [end.numerator, end.denominator]
            and all(row[k] == event[k] for k in ('event_id', 'voice_id', 'semantic_staff_id', 'display_staff_id')),
            'FINGERING_ASSIGNMENT_SOURCE_HOLD')
        require(all(member in rows and rows[member]['hand'] == row['hand']
            and rows[member]['digit'] == row['digit'] for member in chain), 'FINGERING_TIE_DIGIT')
        holds[root] = (start, end, row['hand'], row['digit'], note['sounding_midi'])
    # Strict overlap implements [start,end): release at t precedes an attack at t.
    values = list(holds.values())
    for index, a in enumerate(values):
        for b in values[index + 1:]:
            require(not (a[2:4] == b[2:4] and a[4] != b[4]
                and max(a[0], b[0]) < min(a[1], b[1])), 'FINGERING_KEY_HOLD_CONFLICT')
    return rows


def validate_windows(source, plan):
    """Rebuild auto domains, carry-ins, locks and the seed-selected finite map."""
    prefixes, now = {}, Fraction(0)
    for measure in source['measures']:
        prefixes[measure['number']] = now
        now += _ratio(measure['duration'])
    leaves = {n['note_id']: (e, n, index) for e in source['events'] for index, n in enumerate(e['notes'])}
    incoming = {r['note_ids'][1]: r['note_ids'][0] for r in source['relations'] if r['kind'] == 'tie'}
    hands = {r['note_id']: r['hand'] for r in source['piano_hand_plan']['assignments']}
    def at(anchor):
        return prefixes[anchor['measure_index']] + Fraction(*anchor['onset'])
    def order(note_id):
        event, _, index = leaves[note_id]
        return prefixes[event['measure_index']] + _ratio(event['onset']), event['voice_id'], index, note_id
    roots, chains = {}, {}
    for note_id in leaves:
        root = note_id
        for _ in range(len(leaves)):
            if root not in incoming:
                break
            root = incoming[root]
        else:
            require(False, 'FINGERING_TIE_CYCLE')
        roots[note_id] = root
        chains.setdefault(root, []).append(note_id)
    intervals = {}
    for root, members in chains.items():
        start = min(order(n)[0] for n in members)
        end = max(order(n)[0] + _ratio(leaves[n][0]['duration']) for n in members)
        intervals[root] = (start, end, hands[root], leaves[root][1]['sounding_midi'])
    assigned = {}
    for declared in plan['selection']['declared']:
        event = next(e for e in source['events'] if e['voice_id'] == declared['voice_id']
            and e['measure_index'] == declared['at']['measure_index'] and _ratio(e['onset']) == Fraction(*declared['at']['onset']))
        assigned[roots[event['notes'][declared['leaf_index']]['note_id']]] = declared['digit']
    components = {}
    for hand in ('left', 'right'):
        end, component = Fraction(-1), -1
        for root in sorted((n for n, v in intervals.items() if v[2] == hand), key=lambda n: (intervals[n][0], n)):
            start, release = intervals[root][:2]
            if start >= end:
                component += 1
            end = max(end, release); components[root] = (hand, component)
    selections = sorted(plan['selection']['windows'], key=lambda r: (at(r['start']), r['hand'], r['id']))
    require(len(selections) == len(plan['windows']), 'FINGERING_AUTO_WINDOW_MEMBERSHIP')
    used = set()
    for selected, row in zip(selections, plan['windows'], strict=True):
        start, end = at(selected['start']), at(selected['end'])
        chosen = [n for n, value in intervals.items() if value[2] == selected['hand']
            and value[0] < end and start < value[1]]
        unknown = [n for n, value in intervals.items() if value[2] == 'UNASSIGNED'
            and value[0] < end and start < value[1]]
        active = {components[n] for n in chosen}
        require(not active.intersection(used), 'FINGERING_NEW_POSITION_REQUIRES_RELEASE')
        used.update(active)
        keys = sorted({intervals[n][3] for n in chosen}); locks = {}
        for root in chosen:
            if root in assigned:
                key, digit = intervals[root][3], assigned[root]
                require(key not in locks or locks[key] == digit, 'FINGERING_AUTO_CONFLICTING_LOCKS')
                locks[key] = digit
        candidates = candidate_maps(selected['hand'], keys, locks)
        require(bool(candidates), 'FINGERING_AUTO_UNRESOLVED')
        index = int(canonical_digest({'policy_id': POLICY, 'window_id': selected['id'],
            'hand': selected['hand'], 'finger_seed': selected['finger_seed']}), 16) % len(candidates)
        expected = {'window_id': 'finger_window_' + plan['origin_score_id'] + '_' + selected['id'],
            'hand': selected['hand'], 'start': [start.numerator, start.denominator],
            'end': [end.numerator, end.denominator],
            'note_ids': sorted((n for root in chosen for n in chains[root]), key=order),
            'carry_in_note_ids': sorted((n for n in chosen if intervals[n][0] < start), key=order),
            'unknown_note_ids': sorted((n for root in unknown for n in chains[root]), key=order),
            'coverage': 'partial_known_hand' if unknown else 'complete_hand', 'keys': keys,
            'key_fingers': candidates[index], 'candidate_count': len(candidates), 'candidate_index': index}
        require(row == expected and type(row['candidate_count']) is int and type(row['candidate_index']) is int
            and all(type(r['midi']) is int and type(r['digit']) is int for r in row['key_fingers']),
            'FINGERING_AUTO_CANONICAL_MAP')
        mapping = {r['midi']: r['digit'] for r in candidates[index]}
        for root in chosen:
            assigned.setdefault(root, mapping[intervals[root][3]])


def validate_source(source):
    from .piano_display import music_source
    source = music_source(source)
    if 'fingering_plan' not in source:
        return None
    from score_data_generator.notation.fingering_plan import validate_source as reconstruct, print_policy
    from score_data_generator.notation.piano_hand_plan import print_policy as hand_print_policy
    reconstruct(source)
    plan = source['fingering_plan']; composition = source['composition']
    key = canonical_digest({'policy_id': POLICY, 'origin_music_content_key': plan['origin_music_content_key'],
        'selection': plan['selection']})
    document_key = canonical_digest({'policy_id': 'hand-fingering-source-v1', 'music_content_key': key,
        'piano_hands': hand_print_policy(source), 'fingering': print_policy(source)})
    stage = {'stage_id': 'fingering_plan', 'algorithm': POLICY, 'owner': 'notation.fingering_plan',
        'requires': ['piano_hand_assignments', 'piano_hand_groups'],
        'produces': ['finger_assignments', 'finger_controls', 'finger_groups']}
    stages = composition['resolved_music']['stages']
    require(composition['music_content_key'] == key and source['score_id'] == 'composition-' + document_key[:24]
        and source['document_id'] == source['score_id']
        and composition.get('principal_music_content_key') == source['piano_hand_plan']['origin_music_content_key']
        and stages[-1] == stage and sum(r['stage_id'] == 'fingering_plan' for r in stages) == 1
        and composition['resolved_music']['binding_sha256'] == canonical_digest(stages),
        'FINGERING_SOURCE_BINDING')
    assignments = validate_holds(source, plan)
    validate_windows(source, plan)
    controls = _index(plan['controls'], 'control_id', 'FINGERING_CONTROL_IDS')
    actual = {c['control_id']: c for c in source['notation_controls'] if c['kind'] == 'fingering'}
    require(controls.keys() <= actual.keys(), 'FINGERING_SOURCE_CONTROL_MEMBERSHIP')
    for identity, row in controls.items():
        assignment = assignments.get(row['note_id']); control = actual[identity]
        require(assignment is not None and all(row[k] == assignment[k] for k in (
            'note_id', 'event_id', 'voice_id', 'part_id', 'semantic_staff_id', 'display_staff_id',
            'hand', 'digit', 'provenance', 'window_id'))
            and type(row['sparse']) is bool and control['event_ids'] == [row['event_id']]
            and control['note_ids'] == [row['note_id']] and control['value'] == str(row['digit'])
            and control['staff_id'] == row['display_staff_id'] and control['voice_id'] == row['voice_id']
            and control['placement'] == row['placement'] and control['display_policy'] == 'explicit_hand_fingering_v1'
            and control['performance_policy'] == 'ordinary_metrical', 'FINGERING_SOURCE_CONTROL_OWNER')
    return plan


def validate_requested(source, selected, request):
    require(('fingering_plan' in source) == (request is not None)
        and ('fingering_plan' in selected) == (request is not None), 'FINGERING_REQUEST_SELECTION')
    if request is None:
        return None
    from score_data_generator.notation.fingering_plan import normalize
    require(request == normalize(request), 'FINGERING_REQUEST_CANONICAL')
    plan = validate_source(source)
    require(plan['selection'] == request and selected['fingering_plan'] == plan,
        'FINGERING_REQUEST_SOURCE_BINDING')
    if selected is not source:
        validate_source(selected)
    return plan


def controls(source, page_policy=None):
    """Closed selected ownership; print density never chooses an actual hand."""
    if 'fingering_plan' not in source:
        return {}
    from score_data_generator.notation.fingering_plan import print_policy
    plan = validate_source(source); policy = print_policy(source, page_policy)
    from score_data_generator.notation.piano_display import display_owner
    return {row['control_id']: {**display_owner(source, row), 'printed': policy['show']
        and (policy['density'] == 'detailed' or row['sparse'])} for row in plan['controls']}


def load(dataset, row, render, source, visual, alignment, transform, read_json, *, capture_map=None):
    from .page_policy import selected_page_policy
    policy = selected_page_policy(dataset.parents[row['parent_id']], row.get('view_id')) or {}
    if 'fingering_plan' not in source:
        require('fingering' not in policy, 'FINGERING_PRINT_REQUIRES_PLAN')
        return None
    from .fingering_geometry import validate_clean, validate_capture, validate_links
    engraving = read_json(render['engraving'])
    require(engraving['page_layout'] == policy, 'FINGERING_PAGE_POLICY_BINDING')
    clean = dataset.by_id[row['clean_parent_id']]
    require(all(clean.get(k) == row.get(k) for k in ('parent_id', 'view_id', 'font_id', 'split', 'page_id', 'page_no')),
        'FINGERING_CLEAN_PARENT')
    cv = read_json(clean['roles']['visual']); cv = cv.get('visual_truth', cv)
    cs = read_json(clean['roles']['staff_truth']); cs = cs.get('staff_truth', cs)
    ca = read_json(clean['roles']['alignment'])
    observations = validate_clean(source, engraving, cv, ca, cs)
    validate_links(source, engraving, visual, alignment)
    if transform is not None:
        validate_capture(source, cv, visual, transform, capture_map=capture_map)
    return {'policy_id': POLICY, 'status': 'PASSED', 'clean_parent_id': clean['sample_id'],
        'scope': 'SYMBOLIC_HAND_FINGER_CONSISTENCY_VERIFIED_SCOPED', 'observations': observations,
        'capture_geometry_replayed': transform is not None, 'human_playability': 'NOT_COMPUTED',
        'exact_visible_ink': 'NOT_COMPUTED'}
