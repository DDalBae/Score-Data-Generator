"""Finite support-window eligibility from actual timed bass material.

No composer, Event allocation, or reader imports. A context contains timing and
rest ownership, never selected pitches or a persisted feasibility assertion.
"""
from copy import deepcopy
from fractions import Fraction

ALGORITHM = 'timed-bass-support-register-v1'


def require(ok, reason):
    if not ok:
        raise ValueError('REGISTER_JOINT_' + reason)


def selected(instrumentation, voicing, grammar, harmony_policy):
    """Prune ordinary current material; explicit other owners keep allocation.

    This applicability choice precedes all window/domain construction. It is
    never a retry after a failed filter, and omitted context makes no joint
    feasibility claim for passing notes, tied inner/bass lanes or no-chord
    intervals. A tie on a separate single-note melody never changes the
    independent bass/support timing or their vertical order.
    """
    from .instrument_profiles import RESOURCE_PROFILE
    return (instrumentation or {}).get('range_profile') == RESOURCE_PROFILE and (
        voicing or {}).get('arrangement_order') == 'instrumental_roles' and not (
        voicing.get('passing', {}).get('windows')
        or _touches_ordered_lane(instrumentation, grammar)
        or 'relation:tie' in (grammar or {}).get('rhythm_targets', ())
        or any(row.get('bass') is None for row in (harmony_policy or {}).get('events', ())))


def _touches_ordered_lane(instrumentation, grammar):
    ties = (grammar or {}).get('state_context', {}).get('ties')
    if not ties:
        return False
    from .score_variation import voice_rows
    parts = instrumentation.get('parts', ())
    if not parts or any(p.get('voice_count', 1) != 1 for p in parts):
        return True
    roles = dict(voice_rows('ensemble_score_bounded', {'instrumentation': instrumentation}))
    return any(roles.get(t.get('voice_id')) != 'melody' or t.get('leaf_index') != 0
               for t in ties)


def ratio(value):
    require(type(value) is dict and set(value) == {'numerator', 'denominator'}
        and all(type(value[k]) is int for k in value) and value['denominator'] > 0, 'RATIONAL')
    result = Fraction(value['numerator'], value['denominator'])
    require(wire(result) == value, 'CANONICAL_RATIONAL')
    return result


def wire(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def prepare(schedule, voices, *, silent_measures=(), measures=()):
    """Project the already prepared common Cells without choosing rhythm again."""
    owners = [dict(voice_id=v.voice_id, part_id=v.part_id, role=v.role)
        for v in voices if v.role in {'melody', 'support', 'bass'}]
    ids = {v['voice_id'] for v in owners}
    silent = {(v, m) for v, rows in silent_measures for m in rows}
    rows = []
    for span in schedule:
        if span.voice_id not in ids or (span.voice_id, span.measure_index) in silent:
            continue
        onset = span.start
        for cell in span.cells:
            for index, duration in enumerate(cell.durations):
                rows.append(dict(voice_id=span.voice_id, measure_index=span.measure_index,
                    onset=wire(onset), duration=wire(duration.effective), rest=index in cell.rest_indices))
                onset += duration.effective
    durations = {m.number: m.duration for m in measures}
    rows.extend(dict(voice_id=v, measure_index=m, onset=wire(Fraction(0)),
        duration=wire(durations[m]), rest=True) for v, m in silent if v in ids)
    order = {v['voice_id']: i for i, v in enumerate(owners)}
    rows.sort(key=lambda r: (order[r['voice_id']], r['measure_index'], ratio(r['onset'])))
    return dict(algorithm=ALGORITHM, owners=owners, cells=rows)


def topology(context, instrumentation, policy, measures):
    """Rebuild complete declared owners even for a complete-part projection."""
    from .instrumentation import normalize_declaration
    require(type(context) is dict and set(context) == {'algorithm', 'owners', 'cells'}
        and context['algorithm'] == ALGORITHM and type(context['owners']) is list
        and type(context['cells']) is list, 'CONTEXT')
    declared = normalize_declaration(instrumentation)
    require(declared == instrumentation, 'DECLARATION_CANONICAL')
    by_part = {p['part_id']: p for p in declared['parts']}
    registered = {r['voice_id']: r for r in policy['voices']}
    owners = context['owners']
    require(len(owners) == len(registered) and all(type(v) is dict
        and set(v) == {'voice_id', 'part_id', 'role'}
        and all(type(v[k]) is str for k in v) for v in owners), 'OWNERS')
    require([v['voice_id'] for v in owners] == [r['voice_id'] for r in policy['voices']], 'OWNER_ORDER')
    parts, voices = [], []
    for owner in owners:
        voice, part_id = owner['voice_id'], owner['part_id']
        require(part_id in by_part and registered[voice]['part_id'] == part_id, 'PART_BINDING')
        part = by_part[part_id]
        require(owner['role'] == part['role'] and owner['role'] in {'melody', 'support', 'bass'}
            and part['voice_count'] == 1, 'ROLE_BINDING')
        offset = part['chromatic_transposition'] + 12 * part['octave_transposition']
        parts.append(dict(part_id=part_id, instrument_id=part['instrument_id'], sound_kind='pitched',
            transposition_semitones=offset, declared_range=dict(
                written_min=part['written_range'][0], written_max=part['written_range'][1],
                sounding_min=part['sounding_range'][0], sounding_max=part['sounding_range'][1],
                policy='conservative_synthetic_profile_not_universal_instrument_range')))
        voices.append(deepcopy(owner))
    lengths = {m['number']: ratio(m['duration']) for m in measures}
    require(set(lengths) == set(range(1, len(measures) + 1)), 'MEASURES')
    cursor = {(v['voice_id'], m): Fraction(0) for v in owners for m in lengths}
    order = {v['voice_id']: i for i, v in enumerate(owners)}
    previous = None
    for row in context['cells']:
        require(type(row) is dict and set(row) == {'voice_id', 'measure_index', 'onset', 'duration', 'rest'}
            and type(row['voice_id']) is str and row['voice_id'] in registered
            and type(row['measure_index']) is int and row['measure_index'] in lengths
            and type(row['rest']) is bool, 'CELL')
        start, duration = ratio(row['onset']), ratio(row['duration'])
        key = row['voice_id'], row['measure_index']
        marker = order[key[0]], key[1], start
        require((previous is None or previous < marker) and cursor[key] == start
            and duration > 0 and start + duration <= lengths[key[1]], 'CELL_PARTITION')
        cursor[key] += duration
        previous = marker
    require(all(value == lengths[m] for (_, m), value in cursor.items()), 'COMPLETE_CELLS')
    return parts, voices


def _intervals(harmonies, policy):
    by_bar = {}
    for h, decl in zip(harmonies, policy['events'], strict=True):
        a = h['anchor']
        begin = ratio(a['onset'])
        by_bar.setdefault(a['measure_index'], []).append((begin, begin + ratio(h['duration']), h, decl))
    return by_bar


def _at(intervals, number, onset):
    return next((h, decl) for a, b, h, decl in intervals[number] if a <= onset < b)


def _bass_choices(cells, roles, selection, intervals, windows, cadences, lengths):
    """Exact sounding options per cell, with original fixed pitches intact."""
    from .developed_bass import selected as developed, joint_member_domain
    from .voicing import pitch
    from .register_plan import window_for
    counts = {}
    for cell in cells:
        voice = cell['voice_id']
        if cell['rest'] or roles[voice] != 'bass':
            continue
        bar, t = cell['measure_index'], ratio(cell['onset'])
        end = t + ratio(cell['duration'])
        harmony, declaration = _at(intervals, bar, t)
        window = window_for({'windows': windows}, voice, bar)
        if developed(selection):
            key = voice, harmony['harmony_id']
            members = joint_member_domain(selection, voice, bar, counts.get(key, 0),
                harmony, declaration, window, cadence=(voice, bar) in cadences and end == lengths[bar])
            values = tuple(p[0] for _, p in members)
            counts[key] = counts.get(key, 0) + 1
        else:
            spec = declaration['bass']
            require(spec is not None and 'octave' in spec, 'FIXED_BASS_AUTHORITY')
            values = (pitch(harmony['bass_step'] or harmony['root_step'], spec['octave'],
                harmony['bass_alter'] if harmony['bass_step'] else harmony['root_alter'])[0],)
        offset = window['sounding_min'] - window['written_min']
        candidates = [v for v in values if window['sounding_min'] <= v <= window['sounding_max']
                      and window['written_min'] <= v - offset <= window['written_max']]
        require(bool(candidates), 'BASS_DOMAIN_EMPTY')
        yield window, bar, t, end, candidates


def _bass_clock(cells, roles, selection, intervals, windows, cadences, lengths):
    """Lower envelope on half-open cells. A release at onset does not overlap."""
    result = {}
    for _, bar, t, end, pitches in _bass_choices(
            cells, roles, selection, intervals, windows, cadences, lengths):
        result.setdefault(bar, []).append((t, end, min(pitches)))
    return result


def _reserve_background(windows, regions, limits, cells, roles, selection, intervals, cadences, lengths):
    """Condition only a blocked bass register on the other parts' ceilings.

    The union below is a search domain for existing legal centers. Intersect
    those centers over the entire region before choosing one. Never enlarge
    the selected width, reassign degrees or bypass the final voice graph.
    """
    from .register_plan import choose_center
    search = []
    domains = {}
    for index, (centers, *_) in regions.items():
        w = windows[index]
        shift = w['sounding_min'] - w['written_min']
        radius = w['center_midi'] - w['written_min']
        low, high = min(centers)-radius, max(centers)+radius
        search.append(dict(w, written_min=low, written_max=high,
                           sounding_min=low+shift, sounding_max=high+shift))
        domains[w['voice_id'], w['start_measure']] = (index, list(centers), radius, shift)
    for w, number, t, end, pitches in _bass_choices(
            cells, roles, selection, intervals, search, cadences, lengths):
        _, centers, radius, shift = domains[w['voice_id'], w['start_measure']]
        ceiling = min((cap for a,b,cap in limits.get(number, ()) if a < end and t < b),
                      default=None)
        legal = [p-shift for p in pitches if ceiling is None or p < ceiling]
        centers[:] = [c for c in centers if any(abs(c-x) <= radius for x in legal)]
        require(centers, 'SUPPORT_WINDOW_EMPTY')
    for index, centers, _, _ in domains.values():
        w = windows[index]
        if w['center_midi'] not in centers:
            _, lo, hi, band, seed = regions[index]
            center = choose_center(centers, lo, hi, band, seed, w['part_id'],
                                   w['voice_id'], w['start_measure'])
            _shift(w, center-w['center_midi'])


def _floor(bass, number, start, end):
    return max((m for a, b, m in bass.get(number, ()) if a < end and start < b), default=None)


def _auto_tonal(selection):
    return (selection.get('theory') and selection.get('policy', selection)
            .get('sampling', {}).get('harmony_mode') == 'auto')


def reserve_bass_room(rows, register, selection, harmony_policy, contexts, cadences, lengths):
    """Constrain pitches before ornament and motion selection in both readers."""
    if not (register or {}).get('joint_context') or not _auto_tonal(selection):
        return
    context = register['joint_context']
    roles = {v['voice_id']: v['role'] for v in context['owners']}
    where = {h['harmony_ref']: h for h in contexts.values()}
    intervals = _intervals([where[d['event_id']] for d in harmony_policy['events']], harmony_policy)
    bass = _bass_clock(context['cells'], roles, selection, intervals,
                       register['windows'], set(cadences), lengths)
    for row in rows:
        t = row['onset']
        floor = _floor(bass, row['harmony']['measure_index'], t, t + row['duration'])
        if floor is not None:
            row['low'] = max(row['low'], floor + 1)


def support_domains(context, selection, harmony_policy, harmonies, voicing, parts, voices,
                    measures, phrases, bass_windows, *, guides=None, tracks=None, bass_regions=None):
    """Necessary local order domains; the full voice-leading graph stays final."""
    from .constrained_voicing import (attack_slot, candidates, displaced_inner_turns,
                                     slot_for, requires_melody_ceiling)
    owners = {v['voice_id']: v for v in voices}
    by_part = {p['part_id']: p for p in parts}
    lengths = {m['number']: ratio(m['duration']) for m in measures}
    intervals = _intervals(harmonies, harmony_policy)
    cadences = {(p['voice_id'], p['end_measure']) for p in phrases if p['cadence'] != 'continuation'}
    roles = {voice: v['role'] for voice, v in owners.items()}
    bass = _bass_clock(context['cells'], roles, selection, intervals, bass_windows, cadences, lengths)
    guide_pair = (guides is not None and sum(v['role'] == 'support' for v in voices) >= 2
        and selection.get('policy', selection).get('sampling', {}).get('harmony_mode') == 'auto')
    clock = ((c['voice_id'], c['measure_index'], ratio(c['onset']), ratio(c['duration']), c['rest'])
             for c in context['cells'] if roles[c['voice_id']] == 'support')
    displaced = displaced_inner_turns(voicing, harmony_policy, clock)
    result = {}
    limits, domains, melody = {}, [], []
    blocked = False
    for cell in context['cells']:
        if cell['rest']:
            continue
        v = cell['voice_id']
        role = roles[v]
        if role not in {'melody', 'support'}:
            continue
        number, t, duration = cell['measure_index'], ratio(cell['onset']), ratio(cell['duration'])
        harmony, declaration = _at(intervals, number, t)
        hid = harmony['harmony_id']
        if role == 'melody':
            melody.append((v, number, hid, t, t+duration))
            continue
        spec = slot_for(voicing, v, declaration['event_id'])
        if 'interior_degrees' in spec:
            spec = attack_slot(spec, declaration, t, duration, displaced=displaced)
        part = by_part[owners[v]['part_id']]
        recipe = harmony_policy['symbols'][declaration['recipe_ref']]
        values = candidates(harmony['root_step'], harmony['root_alter'], recipe, harmony_policy['policy_id'], spec)
        bounds, offset = part['declared_range'], part['transposition_semitones']
        possible = tuple(candidate for candidate in values if all(
            bounds['sounding_min'] <= p[0] <= bounds['sounding_max']
            and bounds['written_min'] <= p[0] - offset <= bounds['written_max'] for p in candidate.pitches))
        domains.append((v,number,hid,t,t+duration,possible,spec,part))
        if bass_regions and possible and _auto_tonal(selection):
            cap = max(min(p[0] for p in c.pitches) for c in possible)
            limits.setdefault(number, []).append((t, t+duration, cap))
            floor = _floor(bass, number, t, t+duration)
            blocked |= floor is not None and floor >= cap
    if blocked:
        _reserve_background(bass_windows, bass_regions, limits, context['cells'], roles,
                            selection, intervals, cadences, lengths)
        bass = _bass_clock(context['cells'], roles, selection, intervals, bass_windows, cadences, lengths)
    if tracks is not None:
        for v, number, hid, t, end in melody:
            tracks.setdefault(v, []).append((number, hid, t, _floor(bass, number, t, end)))
    for v, number, hid, t, end, possible, spec, part in domains:
        floor = _floor(bass, number, t, end)
        valid = tuple(c for c in possible if floor is None or all(p[0] > floor for p in c.pitches))
        eligible = tuple(tuple(p[0] for p in candidate.pitches) for candidate in valid)
        result.setdefault(v, []).append((number, eligible))
        if spec['placement'] == 'single':
            if tracks is not None:
                tracks.setdefault(v, []).append((number, hid, tuple(c.pitches[0] for c in valid)))
            if (guide_pair and floor is not None
                    and not requires_melody_ceiling(voicing, roles[v], part['instrument_id'])):
                notes = {(degree, p[0]) for candidate in valid
                         for _, degree, p in candidate.leaves if degree in (3, 7)}
                if notes:
                    guides.setdefault((number, hid), {}).setdefault(v, set()).update(notes)
    return result


def _shift(w, delta):
    for key in ('written_min', 'written_max', 'sounding_min', 'sounding_max', 'center_midi'):
        w[key] += delta


def _regions(windows, legal, voice):
    return [(w, tuple(center-w['center_midi'] for center in legal[i]))
            for i, w in enumerate(windows) if i in legal and w['voice_id'] == voice]


def _melody_centers(regions, track, contexts, theory):
    """An automatic register must leave space for an arrival above the bass."""
    from .tonal_grammar import melody_domains
    exposed = [(w, shifts) for w, shifts in regions if any(
        w['start_measure'] <= bar <= w['end_measure'] and floor is not None and floor >= w['sounding_min']
        for bar, _, _, floor in track)]
    if not exposed:
        return
    # All chord spellings are considered. The actual written limits and
    # transposition remain those of each existing candidate in the region.
    rows = [dict(harmony=contexts[hid], onset=onset, low=0, high=127, state={})
            for _, hid, onset, _ in track]
    domains = melody_domains(rows, theory)
    for w, shifts in exposed:
        active = [tuple(p[0] for p in notes if floor is None or p[0] > floor)
                  for (bar, _, _, floor), notes in zip(track, domains, strict=True)
                  if w['start_measure'] <= bar <= w['end_measure']]
        def fits(shift):
            return all(any(w['sounding_min']+shift <= midi <= w['sounding_max']+shift
                           for midi in pitches) for pitches in active)
        if not fits(0):
            choices = [s for s in shifts if fits(s)]
            # Unreserved surface tones need not be chord members. Leave an
            # unresolved region to the exact melody graph if this stronger
            # look-ahead finds no witness.
            if choices:
                _shift(w, min(choices, key=lambda s: (abs(s), -s)))


def _connected_centers(regions, track, contexts):
    """Nearest register path with a spelled, reachable single support line.

    The frontier is only (center, last spelled pitch). Keep the center through
    every attack of its phrase and carry the last pitch across silence. This
    optimization changes no sampling mass within a pitch domain. It precedes
    the independent joint pitch draw and cannot certify its coverage or order.
    """
    from .constrained_voicing import transition_cost
    from .tonal_grammar import resolution_valid

    def connect(pinned):
        # Prefix order minimizes changed windows, then total displacement.
        previous, before = {None: (0, 0, ())}, None
        for w, shifts in regions:
            current = {0: previous} if pinned else {s: previous for s in shifts}
            for bar, hid, notes in track:
                if not w['start_measure'] <= bar <= w['end_measure']:
                    continue
                after = contexts[hid]
                old = {p for values in current.values() for p in values}
                follows = {q: [p for p in old if p is None or (
                    transition_cost({'x': p}, {'x': q}, {'x': 'accompaniment'}) is not None
                    and resolution_valid(p, q, before, after))] for q in notes}
                next_layer = {}
                for shift, values in current.items():
                    valid = {}
                    for q in notes:
                        if w['sounding_min']+shift <= q[0] <= w['sounding_max']+shift:
                            best = min((values[p] for p in follows[q] if p in values), default=None)
                            if best is not None:
                                valid[q] = best
                    if valid:
                        next_layer[shift] = valid
                if not next_layer:
                    return None
                current, before = next_layer, after
            previous = {}
            for shift, costs in current.items():
                for p, (count, total, steps) in costs.items():
                    key = count + int(bool(shift)), total + abs(shift), steps + (shift,)
                    if p not in previous or key < previous[p]:
                        previous[p] = key
        return min(previous.values())[2]

    if connect(True) is not None:
        return
    chosen = connect(False)
    require(chosen is not None, 'SUPPORT_CONNECTION_EMPTY')
    for (window, _), shift in zip(regions, chosen, strict=True):
        _shift(window, shift)


def connect_registers(joint, windows, support, melody, tracks):
    """Condition auto windows on actual reserves, never on a failed sample."""
    if not tracks:
        return
    from .tonal_grammar import harmonic_context
    selection = joint['selection']
    contexts = harmonic_context(selection['theory'], joint['harmonies'],
                                joint['harmony_policy'], selection=selection)
    for v, track in tracks.items():
        regions = _regions(windows, melody, v)
        if regions:
            _melody_centers(regions, track, contexts, selection['theory'])
        elif (regions := _regions(windows, support, v)):
            _connected_centers(regions, track, contexts)


def prefer_support_pairs(windows, legal, guides):
    """Keep a third and seventh reachable on distinct lanes before allocation.

    The melody has not sounded yet, so this is a preference, never a new
    coverage requirement. Try only a single existing legal window at a time.
    Keep earlier reachable pairs and leave all actual resolutions to the graph.
    """
    pairs = []
    for (number, _), lanes in guides.items():
        group = {i: lanes[w['voice_id']] for i, w in enumerate(windows)
            if i in legal and w['voice_id'] in lanes and w['start_measure'] <= number <= w['end_measure']}
        if len(group) >= 2 and any(d == 7 for notes in group.values() for d, _ in notes):
            pairs.append(group)

    def reachable(group, moved=None, delta=0):
        owners = {3: set(), 7: set()}
        for i, notes in group.items():
            w = windows[i]
            shift = delta if i == moved else 0
            for degree, midi in notes:
                if w['sounding_min'] + shift <= midi <= w['sounding_max'] + shift:
                    owners[degree].add(i)
        return bool(owners[3] and owners[7] and len(owners[3] | owners[7]) >= 2)

    for group in pairs:
        if reachable(group):
            continue
        protected = [other for other in pairs if reachable(other)]
        moves = []
        for i in group:
            for center in legal[i]:
                delta = center - windows[i]['center_midi']
                if (delta and reachable(group, i, delta) and
                        all(reachable(other, i, delta) for other in protected if i in other)):
                    moves.append((abs(delta), i, delta))
        if moves:
            _, index, delta = min(moves)
            _shift(windows[index], delta)


def filter_centers(centers, width, offset, region, domains):
    active = [values for measure, values in domains
        if region['start_measure'] <= measure <= region['end_measure']]
    result = [center for center in centers if all(any(all(
        center - width // 2 <= value - offset <= center + width // 2 for value in candidate)
        for candidate in values) for values in active)]
    require(bool(result), 'SUPPORT_WINDOW_EMPTY')
    return result
