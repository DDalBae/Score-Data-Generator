"""Exact fret occupancy for simultaneous voices and held tie leaves.

Fret choice changes neither pitch nor rhythm. The search only matches already
planned source leaves to distinct strings; an infeasible source is rejected.
"""
from fractions import Fraction


def q(value):
    return Fraction(value['numerator'], value['denominator'])


def timed_leaves(source, part_id):
    staff = {s['staff_id']: s['part_id'] for s in source['staves']}
    offset = {}; cursor = Fraction()
    for m in source['measures']:
        offset[m['number']] = cursor
        cursor += q(m['duration'])
    harmonics = {r['note_id']: r['base_sounding_midi']
        for r in source.get('instrument_techniques', {}).get('harmonics', [])}
    result = []
    for event in source['events']:
        if staff[event['semantic_staff_id']] != part_id:
            continue
        start = offset[event['measure_index']] + q(event['onset'])
        for note in event['notes']:
            result.append((start, start + q(event['duration']), event, note,
                harmonics.get(note['note_id'], note['sounding_midi'])))
    return sorted(result, key=lambda r: (r[0], r[2]['voice_id'], r[3]['note_id']))


def tie_predecessors(source):
    events = {e['event_id']: e for e in source['events']}
    result = {}
    for relation in source['relations']:
        if relation['kind'] != 'tie':
            continue
        ids = relation.get('note_ids', [])
        if ids:
            pairs = [ids]
        else:
            left, right = (events[k]['notes'] for k in relation['event_ids'])
            pairs = [[a['note_id'], b['note_id']] for a, b in zip(left, right, strict=True)]
        for a, b in pairs:
            if b in result and result[b] != a:
                raise ValueError('TAB_TIE_MULTIPLE_PREDECESSORS')
            result[b] = a
    return result


def solve_intervals(leaves, setup, predecessors=None, *, max_states=32768):
    """Exact finite string matching, including future held-string conflicts.

    Leaves are (key, absolute start, absolute end, sounding pitch). Tied leaves
    form one occupied half-open interval. All voices share the actual tuning;
    neither bass nor melody owns an artificial subset of strings. The first
    complete lexicographically fret-ranked solution is deterministic, not a
    claim of global fingering optimality. Exhaustion and infeasibility differ.
    """
    predecessors = predecessors or {}
    rows = tuple(sorted(leaves, key=lambda r: (r[1], r[0])))
    if len(rows) > 8192 or len({r[0] for r in rows}) != len(rows):
        raise ValueError('TAB_RESOURCE_LEAF_BOUND_OR_DUPLICATE')
    by_key = {r[0]: r for r in rows}
    if set(predecessors) - set(by_key):
        raise ValueError('TAB_TIE_RESOURCE_OWNER')
    roots = {}; chains = {}; successors = set()
    for key, start, end, pitch in rows:
        if start < 0 or end <= start or type(pitch) is not int:
            raise ValueError('TAB_RESOURCE_INTERVAL')
        prior = predecessors.get(key)
        if prior is not None:
            if (prior not in roots or prior in successors or
                    by_key[prior][2] != start or by_key[prior][3] != pitch):
                raise ValueError('TAB_TIE_RESOURCE_CONTINUITY')
            successors.add(prior)
            root = roots[prior]
            chains[root][2] = end
        else:
            root = key
            chains[root] = [key, start, end, pitch]
        roots[key] = root
    intervals = tuple(chains.values())
    starts = sorted({r[1] for r in intervals})
    batches = [tuple(r for r in intervals if r[1] == start) for start in starts]
    domains = {key: tuple(sorted(((n, pitch - opened - setup['capo_fret'])
        for n, opened in enumerate(setup['open_midi'], 1)
        if 0 <= pitch - opened - setup['capo_fret'] <= setup['max_fret']),
        key=lambda p: (p[1], p[0]))) for key, _, _, pitch in intervals}
    if any(not domain for domain in domains.values()):
        raise ValueError('TAB_SUSTAIN_DISTINCT_STRING_MATCHING_EXHAUSTED')

    def choices(batch, occupied):
        result = []
        def visit(i, used, chosen):
            if i == len(batch):
                result.append(tuple(chosen)); return
            for position in domains[batch[i][0]]:
                if position[0] not in used:
                    visit(i + 1, used | {position[0]}, [*chosen, position])
        visit(0, set(occupied), [])
        result.sort(key=lambda row: (sum(f for _, f in row),
            max((f for _, f in row), default=0), row))
        return iter(result)

    # Iterative DFS avoids recursion depth depending on the document length.
    stack = []; failed = set(); occupied = {}; solution = {}; index = 0
    visits = 0
    while index < len(batches):
        start = starts[index]
        occupied = {s: end for s, end in occupied.items() if end > start}
        state = (index, tuple(sorted(occupied.items())))
        if len(stack) == index:
            visits += 1
            if visits > max_states:
                raise ValueError('TAB_RESOURCE_SEARCH_LIMIT')
            stack.append((state, occupied, choices(batches[index], occupied)))
        state, entering, options = stack[index]
        option = None if state in failed else next(options, None)
        if option is None:
            failed.add(state); stack.pop()
            if index == 0:
                raise ValueError('TAB_SUSTAIN_DISTINCT_STRING_MATCHING_EXHAUSTED')
            index -= 1
            for key, *_ in batches[index]: solution.pop(key, None)
            occupied = stack[index][1]
            continue
        occupied = dict(entering)
        for (key, _, end, _), position in zip(batches[index], option, strict=True):
            solution[key] = position
            occupied[position[0]] = end
        index += 1
    return {key: solution[root] for key, root in roots.items()}


class CourseCapacityError(ValueError):
    """These overlapping slots cannot jointly fit their declared musical candidates."""
    def __init__(self, slots):
        super().__init__('TAB_SUSTAIN_DISTINCT_STRING_MATCHING_EXHAUSTED')
        self.slot_indices = tuple(sorted(slots))


def shared_entry_domain(domain, moving, setup):
    """Look ahead at a new hold, without changing already sounding notes.

    Prefer an entry whose course leaves a legal course for every moving
    pitch in the same window. The full interval graph still checks chords,
    ties and actual overlaps. A lookahead alone never proves infeasibility.
    """
    def courses(pitch):
        return {i for i, opened in enumerate(setup['open_midi'])
                if 0 <= pitch - opened - setup['capo_fret'] <= setup['max_fret']}
    occupied = {next(iter(options)) for pitch in moving if len(options := courses(pitch)) == 1}
    return tuple(p for p in domain if courses(p) - occupied) or domain


def first_course_obstruction(slots, setup, unlocked):
    """Return a local impossibility certificate, allowing all different-course matchings."""
    starts = sorted({r[2] for r in slots})
    positions = {}
    def masks(pitches):
        if pitches not in positions:
            used = {0}
            for pitch in pitches:
                legal = [1<<i for i,o in enumerate(setup['open_midi'])
                         if 0 <= pitch-o-setup['capo_fret'] <= setup['max_fret']]
                used = {a|b for a in used for b in legal if not a&b}
            positions[pitches] = used
        return positions[pitches]
    ordered = iter(sorted(slots,key=lambda r:r[2]))
    upcoming = next(ordered,None)
    active = []
    for start in starts:
        active = [r for r in active if r[3]>start]
        while upcoming is not None and upcoming[2]==start:
            active.append(upcoming)
            upcoming=next(ordered,None)
        occupied = {0}
        for index,_,_,_,domain,_ in active:
            shape_masks = {m for pitches in (domain if index in unlocked else domain[:1]) for m in masks(pitches)}
            occupied = {a|b for a in occupied for b in shape_masks if not a&b}
        if not occupied:
            return tuple(r[0] for r in active)
    return ()


def choose_shapes(slots, setup, *, max_states=32768):
    """Complete actual pitch-shape domains on a shared fretboard before issuing notes.

    A slot is (key, voice, start, end, candidate pitch tuples, tied from preceding
    voice event when pitches match). All alternatives keep the original carrier
    and musical obligations. Search the addressed proposal first then feasible
    alternatives; the resulting physical assignment is only a feasibility witness.
    """
    from itertools import groupby
    rows = sorted(slots, key=lambda row: (row[2],row[0]))
    if len(rows)>8192 or len({r[0] for r in rows})!=len(rows):
        raise ValueError('TAB_RESOURCE_LEAF_BOUND_OR_DUPLICATE')
    # Freeze the common tones, not the complete chord shape. The lower leaf
    # may be a fresh attack below a held upper voice. Both ends of each link
    # keep all originally tied pitches. At the transition we also check that
    # no new shared tone has silently turned into another tie.
    before, carried, required = {}, {}, {}
    for key, voice, start, end, domain, tied in rows:
        prior = before.get(voice)
        if not domain:
            raise ValueError('TAB_RESOURCE_INTERVAL')
        if tied and prior is not None and prior[1] == start:
            left, _, pitches = prior
            common = frozenset(pitches).intersection(domain[0])
            carried[key] = common
            for k in (left, key):
                required.setdefault(k, set()).update(common)
        before[voice] = (key, end, domain[0])
    rows = [(key, v, t, z,
             tuple(notes for notes in domain if required[key].issubset(notes))
             if key in required else domain, tie)
            for key, v, t, z, domain, tie in rows]
    eligible = {r[0] for r in rows if len(r[4])>1}
    unlocked = set()
    while conflict := first_course_obstruction(rows,setup,unlocked):
        choices = eligible.intersection(conflict)-unlocked
        if not choices:
            raise CourseCapacityError(conflict)
        unlocked.update(choices)
    batches = [tuple(rs) for _,rs in groupby(rows,key=lambda row:row[2])]
    courses = {}
    for _,_,start,end,domain,_ in rows:
        if start<0 or end<=start or not domain:
            raise ValueError('TAB_RESOURCE_INTERVAL')
        for pitches in domain:
            if not pitches or tuple(sorted(set(pitches))) != pitches:
                raise ValueError('TAB_RESOURCE_CHORD_DOMAIN')
            for pitch in pitches:
                if pitch not in courses:
                    courses[pitch] = tuple(sorted((pitch-opened-setup['capo_fret'],n)
                         for n,opened in enumerate(setup['open_midi'],1)
                         if 0 <= pitch-opened-setup['capo_fret'] <= setup['max_fret']))

    def possibilities(batch, old, allowed):
        start = batch[0][2]
        occupied = {n:(end,v,p) for n,end,v,p in old if end>start}
        released = {(v,p):n for n,end,v,p in old if end==start}
        def next_slot(i, used, chosen):
            if i == len(batch):
                yield tuple(sorted((n,*record) for n,record in used.items())), tuple(chosen)
                return
            key,voice,_,end,domain,tie = batch[i]
            for pitches in (domain if key in allowed else domain[:1]):
                if (key in carried and
                        {p for p in pitches if (voice, p) in released} != carried[key]):
                    continue
                def match(j):
                    if j == len(pitches):
                        yield from next_slot(i+1, used, (*chosen,(key,pitches)))
                        return
                    pitch = pitches[j]
                    locked = released.get((voice,pitch)) if tie else None
                    for _,number in courses[pitch]:
                        if number in used or locked is not None and locked!=number:
                            continue
                        used[number] = (end,voice,pitch)
                        yield from match(j+1)
                        del used[number]
                yield from match(0)
        yield from next_slot(0,occupied,())

    visits = 0
    def solve(allowed):
        nonlocal visits
        index, active = 0, ()
        frontier = 0
        failed, stack, result = set(), [], {}
        while index<len(batches):
            frontier = max(frontier, index)
            start = batches[index][0][2]
            active = tuple(r for r in active if r[1]>=start)
            if len(stack)==index:
                state = (index,active)
                visits += 1
                if visits>max_states:
                    raise ValueError('TAB_RESOURCE_SEARCH_LIMIT')
                stack.append((state,possibilities(batches[index],active,allowed)))
            state,options = stack[index]
            item = None if state in failed else next(options,None)
            if item is None:
                failed.add(state)
                stack.pop()
                if not index:
                    # A succession of local matchings may still force a held
                    # note to change course. Return the impossible prefix from
                    # the last independent cut to its furthest reachable batch.
                    # Only the owning automatic anchors can be reconsidered.
                    if allowed == eligible:
                        first = 0
                        latest = 0
                        for n, batch in enumerate(batches[:frontier+1]):
                            if latest <= batch[0][2] and not any(b[0] in carried for b in batch):
                                first = n
                            latest = max(latest, max(b[3] for b in batch))
                        raise CourseCapacityError(row[0] for batch in batches[first:frontier+1]
                                                  for row in batch)
                    return None
                index -= 1
                active = stack[index][0][1]
                continue
            active,choice = item
            result.update(choice)
            index += 1
        return result

    local = solve(unlocked)
    if local is not None:
        return local
    return solve(eligible)


def assign(source, setup):
    rows = timed_leaves(source, setup['part_id'])
    ids = {row[3]['note_id'] for row in rows}
    predecessors = {k: v for k, v in tie_predecessors(source).items() if k in ids}
    assigned = solve_intervals(tuple((note['note_id'], start, end, pitch)
        for start, end, _, note, pitch in rows), setup, predecessors)
    return [dict(note_id=note['note_id'], event_id=event['event_id'],
        part_id=setup['part_id'], string_number=assigned[note['note_id']][0],
        fret=assigned[note['note_id']][1]) for _, _, event, note, _ in rows]


def validate(source):
    """Portable interval validation; never recompose or choose new positions."""
    tab = source.get('tablature', {})
    if tab.get('policy_id') != 'modern-string-tab-v2':
        return
    assignments = {a['note_id']: a for a in tab['assignments']}
    predecessors = tie_predecessors(source)
    parts = {p['part_id'] for p in source['parts']}
    for setup in tab['setups']:
        if setup['part_id'] not in parts:
            continue
        rows = timed_leaves(source, setup['part_id'])
        occupied = {}
        for start, end, event, note, pitch in rows:
            occupied = {s: r for s, r in occupied.items() if r[0] > start}
            row = assignments.get(note['note_id'])
            if row is None or row['event_id'] != event['event_id'] or row['part_id'] != setup['part_id']:
                raise ValueError('TAB_SUSTAIN_ASSIGNMENT_OWNER')
            number, fret = row['string_number'], row['fret']
            if (type(number) is not int or not 1 <= number <= len(setup['open_midi'])
                    or type(fret) is not int or not 0 <= fret <= setup['max_fret']
                    or setup['open_midi'][number-1]+setup['capo_fret']+fret != pitch or number in occupied):
                raise ValueError('TAB_SUSTAIN_STRING_OCCUPANCY')
            prior = predecessors.get(note['note_id'])
            if prior is not None and any(assignments[prior][k] != row[k] for k in ('string_number','fret')):
                raise ValueError('TAB_TIE_STRING_FRET_CHANGED')
            occupied[number] = end, note['note_id']
