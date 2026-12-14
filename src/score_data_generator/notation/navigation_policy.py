"""Portable request vocabulary and bounded navigation declaration checks."""
import re


def require(condition, reason):
    if not condition:
        raise ValueError(reason)

POLICY = 'bounded-score-navigation-v3'
JUMPS = {'dc_al_fine', 'dc_al_coda', 'ds_al_fine', 'ds_al_coda'}
FIELDS = {'policy_id', 'repeats', 'endings', 'marks', 'after_jump_repeats',
          'max_steps', 'max_visits_per_measure'}
ROWS = {'repeats': {'repeat_id', 'start_measure', 'end_measure', 'times'},
        'endings': {'ending_id', 'repeat_id', 'start_measure', 'end_measure', 'passes', 'closed'},
        'marks': {'mark_id', 'kind', 'measure_index', 'target_id'}}
IDENTITY = {'repeats': 'repeat_id', 'endings': 'ending_id', 'marks': 'mark_id'}


def selected(value):
    return type(value) is dict and value.get('policy_id') == POLICY


def from_request(value, score_id, count):
    require(type(value) is dict and set(value) == FIELDS and selected(value), 'NAVIGATION_REQUEST_FIELDS')
    result = {k: value[k] for k in FIELDS - ROWS.keys()}
    for key, fields in ROWS.items():
        require(type(value[key]) is list, 'NAVIGATION_REQUEST_ROWS')
        result[key] = []
        identity = IDENTITY[key]
        for row in value[key]:
            require(type(row) is dict and set(row) == (fields - {identity}) | {'id'}
                and type(row['id']) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}', row['id']),
                'NAVIGATION_REQUEST_ROW')
            converted = {k: v for k, v in row.items() if k != 'id'}
            converted[identity] = 'nav_' + score_id + '_' + row['id']
            for reference in ('repeat_id', 'target_id'):
                if reference == identity or reference not in converted or converted[reference] is None:
                    continue
                require(type(converted[reference]) is str, 'NAVIGATION_REQUEST_REFERENCE')
                converted[reference] = 'nav_' + score_id + '_' + converted[reference]
            result[key].append(converted)
    validate(result, count)
    return result


def validate(nav, count):
    require(selected(nav) and set(nav) == FIELDS and type(count) is int and count > 0,
            'NAVIGATION_POLICY_OR_COUNT')
    require(nav['after_jump_repeats'] in ('skip', 'perform'), 'NAVIGATION_AFTER_JUMP')
    for key, cap in (('max_steps', 256), ('max_visits_per_measure', 16)):
        require(type(nav[key]) is int and 1 <= nav[key] <= cap, 'NAVIGATION_BUDGET')
    identities = []
    for key, cap in (('repeats', 16), ('endings', 32), ('marks', 5)):
        require(type(nav[key]) is list and len(nav[key]) <= cap, 'NAVIGATION_LIST_CAP')
        for row in nav[key]:
            require(type(row) is dict and set(row) == ROWS[key], 'NAVIGATION_ROW_FIELDS')
            identity = row[IDENTITY[key]]
            require(type(identity) is str and bool(identity), 'NAVIGATION_ID')
            identities.append(identity)
            bounds = ('measure_index',) if key == 'marks' else ('start_measure', 'end_measure')
            require(all(type(row[k]) is int and 1 <= row[k] <= count for k in bounds), 'NAVIGATION_BOUNDARY')
    require(len(identities) == len(set(identities)), 'NAVIGATION_DUPLICATE_ID')
    repeats = {r['repeat_id']: r for r in nav['repeats']}
    endings = nav['endings']
    for e in endings:
        require(type(e['repeat_id']) is str and e['repeat_id'] in repeats
            and e['start_measure'] <= e['end_measure'] and type(e['closed']) is bool,
            'NAVIGATION_ENDING_OWNER')
        passes = e['passes']
        require(type(passes) is list and bool(passes) and all(type(p) is int for p in passes)
            and sorted(set(passes)) == passes, 'NAVIGATION_ENDING_PASSES')
    envelopes = {}
    for identity, r in repeats.items():
        require(r['start_measure'] < r['end_measure'] and type(r['times']) is int
            and 2 <= r['times'] <= 8, 'NAVIGATION_REPEAT_RANGE')
        branches = sorted((e for e in endings if e['repeat_id'] == identity), key=lambda e: e['start_measure'])
        if branches:
            require(2 <= len(branches) <= r['times'] and r['start_measure'] < branches[0]['start_measure']
                and branches[0]['end_measure'] == r['end_measure']
                and all(x['end_measure'] + 1 == y['start_measure'] for x, y in zip(branches, branches[1:])),
                'NAVIGATION_ENDING_BOUNDARIES')
            passes = [p for e in branches for p in e['passes']]
            require(sorted(passes) == list(range(1, r['times'] + 1)), 'NAVIGATION_PASS_PARTITION')
        envelopes[identity] = (r['start_measure'], max([r['end_measure']] + [e['end_measure'] for e in branches]))
    for identity, (a, b) in envelopes.items():
        depth = 1
        for other, (c, d) in envelopes.items():
            if identity == other or b < c or d < a:
                continue
            require((a < c and d < b) or (c < a and b < d), 'NAVIGATION_CROSSING_BOUNDARY')
            depth += int(c < a and b < d)
        require(depth <= 3, 'NAVIGATION_REPEAT_DEPTH')
    ordered = sorted(endings, key=lambda e: e['start_measure'])
    require(all(a['end_measure'] < b['start_measure'] for a, b in zip(ordered, ordered[1:])),
            'NAVIGATION_ENDING_OVERLAP')
    marks = {r['mark_id']: r for r in nav['marks']}
    require(all(type(m['kind']) is str and m['kind'] in JUMPS | {'segno', 'coda', 'fine', 'to_coda'}
                for m in marks.values()), 'NAVIGATION_MARK_KIND')
    kinds = {m['kind']: m for m in marks.values()}
    require(len(kinds) == len(marks), 'NAVIGATION_AMBIGUOUS_MARK')
    for m in marks.values():
        target_kind = 'coda' if m['kind'] == 'to_coda' else 'segno' if m['kind'].startswith('ds_') else None
        if target_kind:
            require(type(m['target_id']) is str and m['target_id'] in marks
                and marks[m['target_id']]['kind'] == target_kind, 'NAVIGATION_TARGET_KIND')
        else:
            require(m['target_id'] is None, 'NAVIGATION_UNEXPECTED_TARGET')
    jump_rows = [m for m in marks.values() if m['kind'] in JUMPS]
    require(len(jump_rows) <= 1, 'NAVIGATION_MULTIPLE_JUMPS')
    if not jump_rows:
        require(not marks, 'NAVIGATION_UNREACHABLE_MARK')
    else:
        j = jump_rows[0]
        start = marks[j['target_id']]['measure_index'] if j['kind'].startswith('ds_') else 1
        require(start < j['measure_index'], 'NAVIGATION_BACKWARD_JUMP')
        if j['kind'].endswith('fine'):
            require('fine' in kinds and start <= kinds['fine']['measure_index'] < j['measure_index']
                and not {'to_coda', 'coda'} & kinds.keys(), 'NAVIGATION_FINE_ORDER')
        else:
            require({'to_coda', 'coda'} <= kinds.keys()
                and start <= kinds['to_coda']['measure_index'] < j['measure_index'] < kinds['coda']['measure_index']
                and ('fine' not in kinds or kinds['fine']['measure_index'] >= kinds['coda']['measure_index']),
                'NAVIGATION_CODA_ORDER')
        require(j['kind'].startswith('ds_') or 'segno' not in kinds, 'NAVIGATION_UNUSED_SEGNO')
    return envelopes
