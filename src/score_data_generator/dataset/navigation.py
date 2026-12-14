"""Independent stored-graph visit reconstruction; no producer imports."""
from collections import Counter
from fractions import Fraction
from .contract import require
from score_data_generator.notation.navigation_policy import (
    POLICY, JUMPS, ROWS, selected, from_request, validate)


def traversal(source):
    measures, nav = source['measures'], source['navigation']
    require([m['number'] for m in measures] == list(range(1, len(measures) + 1)), 'NAVIGATION_PRINTED_ORDER')
    explicit = selected(nav)
    if explicit:
        envelopes = validate(nav, len(measures))
    else:
        require(not any(nav.get(k) for k in ROWS), 'VISIT_UNSELECTED_NAVIGATION')
        require(type(nav.get('max_steps')) is int and 1 <= nav['max_steps'] <= 256
            and type(nav.get('max_visits_per_measure')) is int and 1 <= nav['max_visits_per_measure'] <= 16,
            'NAVIGATION_BUDGET')
        envelopes = {}
    repeats = {r['repeat_id']: r for r in nav['repeats']}
    counters = {k: 1 for k in repeats}
    marks = {m['mark_id']: m for m in nav['marks']}
    by_position = {(m['measure_index'], m['kind']): m for m in marks.values()}
    visits, counts, offset, pc, steps, jumped, coda = [], Counter(), Fraction(0), 1, 0, False, False
    wire = lambda q: {'numerator': q.numerator, 'denominator': q.denominator}
    while pc <= len(measures):
        steps += 1
        require(steps <= nav['max_steps'], 'NAVIGATION_STEP_LIMIT')
        branch = next((e for e in nav['endings'] if e['start_measure'] == pc), None)
        if branch and counters[branch['repeat_id']] not in branch['passes']:
            pc = branch['end_measure'] + 1
            continue
        counts[pc] += 1
        require(counts[pc] <= nav['max_visits_per_measure'], 'NAVIGATION_VISIT_LIMIT')
        m = measures[pc - 1]
        duration = Fraction(m['duration']['numerator'], m['duration']['denominator'])
        require(duration > 0, 'NAVIGATION_DURATION')
        stack = sorted((k for k, (a, b) in envelopes.items() if a <= pc <= b), key=lambda k: envelopes[k][0])
        owner = stack[-1] if stack else None
        visit = {'visit_id': f'visit_{len(visits)+1:04d}_m{pc:03d}', 'measure_id': m['measure_id'],
            'measure_index': pc, 'offset': wire(offset), 'duration': wire(duration),
            'repeat_id': owner, 'repeat_pass': counters[owner] if owner else None, 'after_jump': jumped}
        if explicit:
            visit['repeat_stack'] = [{'repeat_id': k, 'pass': counters[k]} for k in stack]
        visits.append(visit)
        offset += duration
        if jumped and (pc, 'fine') in by_position:
            break
        if jumped and not coda and (pc, 'to_coda') in by_position:
            pc = marks[by_position[pc, 'to_coda']['target_id']]['measure_index']
            coda = True
            continue
        jump = next((by_position[pc, k] for k in sorted(JUMPS) if (pc, k) in by_position), None)
        if jump and not jumped:
            jumped = True
            counters = {k: r['times'] if nav['after_jump_repeats'] == 'skip' else 1 for k, r in repeats.items()}
            pc = marks[jump['target_id']]['measure_index'] if jump['kind'].startswith('ds_') else 1
            continue
        loop = None
        for k, r in repeats.items():
            branches = [e for e in nav['endings'] if e['repeat_id'] == k]
            ends = {e['end_measure'] for e in branches if min(e['passes']) < r['times']} if branches else {r['end_measure']}
            if pc in ends and counters[k] < r['times'] and (not jumped or nav['after_jump_repeats'] == 'perform'):
                loop = k
                break
        if loop:
            counters[loop] += 1
            a, b = envelopes[loop]
            for child, (c, d) in envelopes.items():
                if a < c and d < b:
                    counters[child] = 1
            pc = a
        else:
            pc += 1
    require(all(m['measure_index'] in counts for m in marks.values()), 'NAVIGATION_UNREACHABLE_MARK')
    if explicit:
        events = {e['event_id']: e for e in source['events']}
        order = [v['measure_index'] for v in visits]
        for relation in source['relations']:
            if relation['kind'] != 'tie':
                continue
            require(len(relation['event_ids']) == 2 and all(i in events for i in relation['event_ids']), 'NAVIGATION_TIE_ENDPOINT')
            a, b = (events[i]['measure_index'] for i in relation['event_ids'])
            if a != b:
                require(all(i + 1 < len(order) and order[i + 1] == b for i, n in enumerate(order) if n == a)
                    and all(i > 0 and order[i - 1] == a for i, n in enumerate(order) if n == b), 'NAVIGATION_TIE_VISIT')
    return {'schema_version': 'omr_playback_traversal_core_v3' if explicit else 'omr_playback_traversal_core_v2',
        'policy': POLICY if explicit else 'bounded_score_level_skip_repeats_after_jump_v1',
        'printed_order': [m['measure_id'] for m in measures], 'visits': visits,
        'printed_measure_count': len(measures), 'playback_visit_count': len(visits),
        'jump_taken': jumped, 'coda_taken': coda, 'steps': steps,
        'performance_realization': 'METRICAL_ORDER_ONLY_NOT_HUMAN_ORNAMENT_REALIZATION'}
