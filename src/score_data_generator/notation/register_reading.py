"""Choose a readable register after music and voice membership are fixed.

The objective is local to each complete staff. Edge costs account for all
simultaneous layers and every written leaf. No printed shift affects pitch,
duration, voice ownership or the random streams that produced the notes.
"""
from collections import defaultdict

from .piano_display import (POLICY, _fail, _inventory, _mapping, _octave_members,
                            _q, ledger_count, normalize)
from .piano_engraving import POLICY as CLEARANCE


# One line-independent clef for a continuous instrumental register. Explicit
# clef changes, octave markings and player switches have their own owners.
STAFF_CLEFS = 'whole-staff-register-v1'
_READING = {'cello': ('C4', 'G2'), 'bassoon': ('C4',)}


def _written_lines(source):
    instruments = {p['part_id']: p['instrument_id'] for p in source['parts']}
    scope = {s['staff_id']: instruments[s['part_id']] for s in source['staves']
             if instruments[s['part_id']] in _READING and s['line_count'] == 5}
    if not scope:
        return
    changes = ((source.get('grammar_plan') or {}).get('policy') or {}).get('state_context') or {}
    for row in changes.get('clef_changes', ()):
        scope.pop(row['staff_id'], None)
    for row in source.get('notation_controls', ()):
        if row['kind'] == 'ottava':
            scope.pop(row['staff_id'], None)
    locked = {eid for rel in source.get('relations', ()) if rel['kind'] == 'ottava'
              for eid in rel['event_ids']}
    pitches, events = defaultdict(list), {}
    for event in source['events']:
        staff = event['display_staff_id']
        orig = event['semantic_staff_id']
        if staff != orig or event['event_id'] in locked:
            scope.pop(staff, None)
            scope.pop(orig, None)
        elif staff in scope:
            pitches[staff].extend(n['written_pitch'] for n in event['notes'])
            events[event['event_id']] = staff
    for group in source.get('grace_groups', ()):
        if (staff := events.get(group['anchor_event_id'])) is not None:
            pitches[staff].extend(n['written_pitch'] for n in group['notes'])
    for staff, instrument in scope.items():
        if pitches[staff]:
            yield staff, instrument, pitches[staff]


def staff_readings(source):
    """Rank actual written leaves, keeping every timing and pitch owner fixed."""
    if (source.get('family') != 'ensemble_score_bounded' or not source.get('composition')
            or not (source.get('score_variation') or source.get('composition_strategy'))
            or any(k in source for k in ('temporal_domain', 'ensemble_context', 'ossia_plan',
                                        'rhythm_slash', 'piano_display_plan'))):
        return {}
    def rank(clef, pitches):
        lines = [ledger_count(p, clef) for p in pitches]
        return sum(n >= 4 for n in lines), max(lines), _cost(lines), sum(lines)
    result = {}
    for staff, instrument, pitches in _written_lines(source):
        before = rank('F4', pitches)
        if before[0] < 3:
            continue
        choices = []
        for clef in _READING[instrument]:
            cost = rank(clef, pitches)
            if (cost[0]*2 <= before[0] and cost[1] < before[1]
                    and cost[2] < before[2] and cost[3] < before[3]):
                choices.append((cost, clef))
        if choices:
            result[staff] = min(choices)[1]
    return result


def check_readings(source):
    """Recompute the complete decision from notes, never from the printed clef."""
    marker = (source.get('composition') or {}).get('resolved_presentation', {})
    if 'staff_clefs' not in marker:
        return {}
    selected = staff_readings(source)
    if marker['staff_clefs'] != STAFF_CLEFS or (not selected and not source.get('view_projection')):
        raise ValueError('REGISTER_CLEF_SELECTION')
    shown = set()
    for state in source['state_timeline']:
        staff = state['staff_id']
        if staff in selected:
            if (state['clef_shape'], state['clef_line']) != (selected[staff][0], int(selected[staff][1])):
                raise ValueError('REGISTER_CLEF_ACTIVE_STATE')
            shown.add(staff)
    if shown != set(selected):
        raise ValueError('REGISTER_CLEF_STAFF')
    return selected


def _anchor(measure):
    return dict(measure_index=measure, onset=[0, 1])


def _cost(counts):
    # The first ledger line alone does not justify a new sign. Long runs
    # above three lines and distant single notes impose different costs.
    return sum(max(n - 1, 0) ** 2 for n in counts)


def _valid_octave(source, events, times, staff, start, end):
    try:
        members = _octave_members(source, events, times, staff, start, end, ())
    except ValueError as exc:
        if not str(exc).startswith(('PIANO_DISPLAY_OTTAVA_', 'PIANO_DISPLAY_EXISTING_OTTAVA_')):
            raise
        return False
    # Keep printed endpoints unambiguous across layers. A final landmark
    # at the same instant as another attack would have two candidate ends.
    onsets = [times[e['event_id']] for e in members]
    return len(set(onsets)) >= 3 and onsets.count(onsets[-1]) == 1


def _staff_path(source, staff, inv, min_lines):
    _, prefix, durations, _, events, times = inv
    states = [s for s in source['state_timeline'] if s['staff_id'] == staff]
    clefs = {s['clef_shape'] + str(s['clef_line']) for s in states}
    if len(clefs) != 1 or not clefs <= {'F4', 'G2'}:
        return ()  # Respect a pre-existing clef timeline.
    default, = clefs
    locked = {rid for rel in source['relations'] if rel['kind'] == 'ottava'
              for rid in rel['event_ids']}
    groups = [rel['event_ids'] for rel in source['relations'] if rel['kind'] in ('beam', 'tie', 'tuplet')]
    grace = {g['anchor_event_id']: g['notes'] for g in source.get('grace_groups', ())}
    pitches = defaultdict(list)
    for key, event in events.items():
        if event['display_staff_id'] != staff:
            continue
        if key in locked:
            return ()
        if event.get('notes'):
            pitches[event['measure_index']].extend(
                n['written_pitch'] for n in (*event['notes'], *grace.get(key, ())))
    end = len(durations) + 1
    busy = set()
    for ids in groups:
        indices = [events[i]['measure_index'] for i in ids if events[i]['display_staff_id'] == staff]
        if indices:
            busy.update(range(min(indices) + 1, max(indices) + 1))
    normal = {bar: tuple(ledger_count(p, default) for p in pitches[bar]) for bar in durations}
    if not any(max(v, default=0) >= min_lines for v in normal.values()):
        return ()

    # Each edge is one bar or one complete octave span of up to four bars.
    # Preflight the same tied notes, releases and reserved techniques as bind().
    # Cost, sign count and then bar order resolve ties without a music RNG.
    paths = defaultdict(dict)
    paths[1][default, False] = (0, 0, ())
    for first in range(1, end):
        edges = []
        last_bar = min(end, first + 4)
        for clef in ('G2', 'F4'):
            lines = tuple(ledger_count(p, clef) for p in pitches[first])
            if clef == default or not pitches[first] or max(lines) <= max(normal[first]):
                edges.append((first + 1, clef, 0, _cost(lines)))
            if not pitches[first]:
                continue
            direction = 1 if clef == 'G2' else -1
            before, after = [], []
            for stop in range(first + 1, last_bar + 1):
                bar = stop - 1
                before.extend(ledger_count(p, clef) for p in pitches[bar])
                after.extend(ledger_count(p, clef, direction) for p in pitches[bar])
                if not pitches[bar] or sum(n >= min_lines for n in before) < 3:
                    continue
                if max(after) >= max(before) or _cost(before) - _cost(after) <= 14:
                    continue
                if any(max((ledger_count(p, clef, direction) for p in pitches[i]), default=0)
                       > max(normal[i], default=0) for i in range(first, stop)):
                    continue
                if _valid_octave(source, events, times, staff, prefix[first], prefix[stop]):
                    edges.append((stop, clef, direction, _cost(after) + 14))
        for (previous, shifted), (base, signs, path) in paths.pop(first).items():
            for stop, clef, shift, amount in edges:
                changed = clef != previous
                if (changed and first in busy) or (shifted and shift):
                    continue
                # Avoid gratuitous clefs and never change for an empty bar.
                if changed and not pitches[first]:
                    continue
                marker = (clef, bool(shift))
                total = base + amount + (12 if first == 1 else 18) * changed
                candidate = (total, signs + changed + bool(shift),
                             path + ((first, stop, clef, shift),))
                pool = paths[stop]
                if marker not in pool or candidate < pool[marker]:
                    pool[marker] = candidate
    return min(paths[end].values())[2]


def _unison_routes(source, inv):
    """Separate coincident independent attacks without splitting a beam or tie.

    There are just six non-empty partitions of three lines over two staves.
    Only consider these when *actual* simultaneous unisons share a staff.
    No post-hoc nudging of noteheads or hiding their stem contacts.
    """
    from itertools import product
    from statistics import median
    staves, _, bars, _, events, _ = inv
    numbers = {sid: n for n, sid in staves.items()}
    home = {v['voice_id']: numbers[v['semantic_staff_id']] for v in source['voices']
            if v['semantic_staff_id'] in numbers}
    if (len(home) != 3 or source.get('piano_hand_plan') or source.get('fingering_plan')
            or any(r['kind'] == 'ottava' for r in source['relations'])):
        return []
    voices = sorted(home)
    origin = tuple(home[v] for v in voices)
    rows = defaultdict(lambda: defaultdict(list))
    attacks = defaultdict(set)
    beamed = set()
    for e in events.values():
        v, bar = e['voice_id'], e['measure_index']
        if v not in home:
            continue
        if e['display_staff_id'] != e['semantic_staff_id']:
            return []
        for n in e['notes']:
            p = n['written_pitch']
            rows[bar][v].append(p)
            key = (bar, _q(e['onset']), p['step'], p['octave'])
            attacks[key].add(v)
            if e.get('beam_group_id'):
                beamed.add(key)
    conflicts = defaultdict(list)
    coupled = False
    for key, names in attacks.items():
        if len(names) > 1:
            conflicts[key[0]].append(tuple(voices.index(v) for v in names))
            if key in beamed and len({home[v] for v in names}) < len(names):
                coupled = True
    if not coupled:
        return []
    locked = defaultdict(set)
    for r in source['relations']:
        if r['kind'] in ('beam', 'tie', 'tuplet'):
            linked = [events[key] for key in r['event_ids'] if events[key]['voice_id'] in home]
            if linked:
                numbers_ = [e['measure_index'] for e in linked]
                for i in range(min(numbers_) + 1, max(numbers_) + 1):
                    locked[i].update(e['voice_id'] for e in linked)
    choices = [lane for lane in product((1, 2), repeat=3) if len(set(lane)) == 2]
    paths = {origin: (0, ())}
    for bar in bars:
        next_paths = {}
        for lane in choices:
            if any(len({lane[j] for j in ids}) != len(ids) for ids in conflicts[bar]):
                continue
            pitch_sets = [[p for v, n in zip(voices, lane) if n == side for p in rows[bar][v]]
                          for side in (1, 2)]
            # Estimate both clefs before committing. The complete staff path
            # then accounts for actual signs, octave endpoints and turn costs.
            amount = sum(min(_cost(ledger_count(p, clef) for p in pitches)
                             for clef in ('F4', 'G2')) for pitches in pitch_sets)
            if all(pitch_sets):
                high, low = [median(7*p['octave'] + 'cdefgab'.index(p['step']) for p in pp)
                             for pp in pitch_sets]
                amount += 3 * max(0, low - high)
            amount += 4 * sum(a != b for a, b in zip(origin, lane))
            for prior, (base, prefix) in paths.items():
                changes = {v for v, a, b in zip(voices, prior, lane) if a != b}
                if changes & locked[bar] or any(not rows[bar][v] for v in changes):
                    continue
                proposal = (base + amount + 16 * len(changes), prefix + (lane,))
                if lane not in next_paths or proposal < next_paths[lane]:
                    next_paths[lane] = proposal
        paths = next_paths
    if not paths:
        return []
    _, path = min(paths.values())
    routes = []
    for slot, v in enumerate(voices):
        first = None
        for bar, lane in enumerate((*path, origin), 1):
            if lane[slot] != origin[slot]:
                first = first or bar
            elif first is not None:
                routes.append(dict(id=f'lane_{slot}_{first}', voice_id=v, start=_anchor(first),
                                   end=_anchor(bar), staff_number=3-origin[slot]))
                first = None
    return routes if len(routes) <= 32 else []


def automatic_display(score, display_seed, *, min_lines=4):
    """Return an ordinary concrete selection or None when the staff stays unchanged."""
    source = _mapping(score)
    # The clearance marker is a prerequisite of the resulting concrete request.
    # Work with a local projection until a beneficial plan actually exists.
    binding = source['composition']
    page = dict(binding['resolved_presentation'], piano_engraving={'policy_id': CLEARANCE})
    projected = dict(source, composition=dict(binding, resolved_presentation=page))
    inv = _inventory(projected)
    routes = _unison_routes(projected, inv)
    if routes:
        from .piano_display import _program
        projected, *_ = _program(projected, dict(routes=routes, clefs=[], ottavas=[]))
        inv = _inventory(projected)
    clefs, octaves = [], []
    for number, staff in inv[0].items():
        prior = next(row for row in source['state_timeline'] if row['staff_id'] == staff
                     and row['measure_index'] == 1 and _q(row['onset']) == 0)
        previous = prior['clef_shape'] + str(prior['clef_line'])
        for first, stop, clef, shift in _staff_path(projected, staff, inv, min_lines):
            key = f'reg_{number}_{first}'
            if clef != previous:
                clefs.append(dict(id=key, staff_number=number, at=_anchor(first), clef=clef))
                previous = clef
            if shift:
                octaves.append(dict(id=key + '_oct', staff_number=number, start=_anchor(first),
                                    end=_anchor(stop), octaves=shift))
    if not (clefs or octaves or routes):
        return None
    if len(clefs) > 64 or len(octaves) > 16:
        _fail('AUTOMATIC_SIGN_CAP')
    return normalize(dict(policy_id=POLICY, mode='declared', display_seed=display_seed,
                          clefs=clefs, routes=routes, ottavas=octaves, windows=[]))
