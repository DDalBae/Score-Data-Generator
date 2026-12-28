"""Pre-event motion in active phrases with both structural endpoints intact."""
from .rule_sampling import address
from .selection_law import draw, laws_for, mode_for
from .tonal_grammar import reachable_lanes

ALGORITHM = 'harmonic-surface-bridges'
ANCHOR_ALGORITHM = 'timed-anchor-arcs-and-harmonic-bridges'


def _advance(prefix, transitions):
    result = 0
    while prefix:
        bit = prefix & -prefix
        result |= transitions[bit.bit_length()-1]
        prefix ^= bit
    return result


def _possible(edges, j, prefix, suffix):
    """Legal motions conditional on prior choices and all remaining obligations."""
    reachable = {}
    for kind in ('approach', 'both', 'leave', None):
        middle = _advance(prefix, edges[j][kind in ('leave','both')])
        end = _advance(middle, edges[j+1][kind in ('approach','both')]) & suffix[j+2]
        if end:
            reachable[kind] = end
    return reachable


def _backward(edges):
    suffix = [0] * len(edges) + [-1]
    for j in range(len(edges)-1, -1, -1):
        suffix[j] = sum(1 << i for i, ends in enumerate(edges[j][0]) if ends & suffix[j+1])
    return suffix


def reserve_reply_motion(rows, domains, plan, voice):
    """Give an active secondary line room to leave a chordal arrival.

    An octave edge can isolate a chord root when a register window and
    a connected-line preference are chosen separately. Reserve a moving
    pair in a long continuous response first. Later span choices must
    preserve it. A stationary or quoted line, silence and tied preparation
    have no such obligation.
    """
    from .pulse_plan import selected
    if not plan.get('bars') or not selected(plan):
        return
    policy = plan['policy']
    windows = policy['sampling']['variety'].get('repetition_windows', ())
    protected = {i for w in windows if w['voice_id'] == voice
                 for i in range(w['start_measure'], w['end_measure'] + 1)}
    protected.update(a['measure_index'] for a in plan.get('development', {}).get('interactions', ())
                     if voice in (a.get('donor'), a.get('responder')))
    active = {b['measure_index']: b for b in plan['bars']
              if b['voice_id'] == voice and b['measure_index'] not in protected
              and b['phrase_role'] in ('counterline', 'moving_inner')
              and b['activity'] not in ('release', 'silence', 'sparse')
              and b.get('development', {}).get('pulse_contour')}
    bursts = []
    length = 0
    for j, row in enumerate(rows):
        h = row['harmony']
        if (h['measure_index'] not in active or row.get('nonchord')
                or 'contour_operation' in row or row.get('intentional_repetition')
                or 'material_step' in row):
            length = 0
            continue
        if length:
            before = rows[j-1]
            if (h['harmony_ref'] != before['harmony']['harmony_ref']
                    or before['onset'] + before['duration'] != row['onset']):
                length = 0
        length += 1
        if length == 4:
            bursts.append((j-3, j))
        elif length > 4:
            bursts[-1] = bursts[-1][0], j
    if not bursts:
        return
    edges = []
    if not reachable_lanes(rows, domains, edges=edges):
        return
    suffix = _backward(edges)
    prefix, cursor = suffix[0], 0
    for first, last in bursts:
        eligible = {}
        for j in range(cursor, last + 1):
            if j > first and _advance(prefix, edges[j][1]) & suffix[j+1]:
                eligible[j] = prefix
            prefix = _advance(prefix, edges[j][0])
        cursor = last+1
        if not eligible:
            continue
        h = rows[first]['harmony']
        phrase = active[h['measure_index']]['development']['phrase_id']
        law, = laws_for(mode_for(policy), policy['root_seed'], 'reply_motion', (phrase,))
        site = draw(law, address(policy, 'pitch', voice, 'departure', phrase,
                                 h['harmony_ref'], str(rows[first]['onset'])), tuple(eligible),
                    costs=[int(rows[j]['structural'])*3 for j in eligible])
        rows[site] = dict(rows[site], move_inside_chord=True, reply_departure=True)
        # Retain paths through the selected edge only. Different complete
        # musical histories are still counted by the path sampler.
        prefix = _advance(eligible[site], edges[site][1])
        for j in range(site+1, cursor):
            prefix = _advance(prefix, edges[j][0])


def _coordinate_register(rows, edges, heights, index, skip, policy, voice):
    """Draw a feasible register gesture over a phrase, never a repaired pitch.

    A reserved note keeps its existing domain. Candidate masks are over
    complete state (note, pending duty, theme direction), not MIDI alone.
    Prefix plus suffix proves eligibility across both phrase boundaries.
    """
    from itertools import groupby
    suffix = _backward(edges)
    prefix = suffix[0]
    def phrase(j):
        return index[rows[j]['harmony']['measure_index']]['development']['phrase_id']
    for name, indices in groupby(range(len(rows)), key=phrase):
        positions = tuple(indices)
        costs = {}
        limits = {}
        for pos, j in enumerate(positions):
            row = rows[j]
            m = row['harmony']['measure_index']
            if (m in skip or 'inner_reference' not in row or row.get('nonchord')
                    or 'material_step' in row or 'contour_operation' in row
                    or row.get('intentional_repetition')):
                continue
            # The initial band restricts attainable height, not separation.
            # Where an exposed phrase can come back to its accompaniment
            # prefer an actual sixth. The suffix proof below keeps all
            # unresolved tendencies, thematic steps and boundary pitches.
            cap = row['inner_reference'] + (9 if index[m]['phrase_role']=='lead' else 8)
            permitted = sum(3 << (2*k) for k, midi in enumerate(heights[j]) if midi <= cap)
            if not permitted or permitted.bit_count() == 2*len(heights[j]):
                continue
            limits[j] = cap, permitted, pos
            costs[j] = 3 if index[m]['phrase_role'] == 'lead' else 4
        # Collapse coincident gestures on a one-attack or partly quoted
        # phrase. Free choice is uniform over distinct feasible gestures.
        proposals = dict.fromkeys((
            tuple(limits),
            tuple(j for j,(_,_,p) in limits.items() if 2*p >= len(positions)),
            tuple(j for j,(_,_,p) in limits.items() if 2*p < len(positions)),
            tuple(j for j,(_,_,p) in limits.items() if 4*p < len(positions) or 4*p >= 3*len(positions)),
            ()))
        eligible = {}
        end = positions[-1] + 1
        for sites in proposals:
            members = set(sites)
            trial = prefix
            for j in positions:
                trial = _advance(trial, edges[j][0]) & suffix[j+1]
                if j in members:
                    trial &= limits[j][1]
                if not trial:
                    break
            if trial:
                eligible[sites] = trial
        law, = laws_for(mode_for(policy),policy['root_seed'],'register_gesture',(name,))
        sites = draw(law, address(policy,'pitch',voice,'contact',name),tuple(eligible),
                     costs=[min(18, sum(costs[j] for j in costs.keys() - set(s)))
                            for s in eligible])
        prefix = eligible[sites] & suffix[end]
        for j in sites:
            cap, permitted, _ = limits[j]
            rows[j] = dict(rows[j], register_contact=cap)
            edges[j] = tuple([ends & permitted for ends in layer] for layer in edges[j])


def _active(bar):
    return (bar and bar.get('phrase_role') in ('lead', 'counterline', 'moving_inner')
            and bar.get('activity') not in ('release', 'silence', 'sparse')
            and bar.get('development', {}).get('pulse_contour'))


def _contour_spans(rows, index, skip, statements):
    '''Active harmonic runs where an anchor can move, including just two notes.

    Preserve the two free endpoints of an isolated weak-note bridge. A held,
    quoted or nonchord attack can never be recruited as a point of departure.
    '''
    from itertools import groupby
    for _, segment in groupby(range(len(rows)), key=lambda j: rows[j]['harmony']['harmony_ref']):
        attacks = tuple(segment)
        if len(attacks) < 2:
            continue
        m = rows[attacks[0]]['harmony']['measure_index']
        bar = index.get(m)
        statement = m in statements
        # A short call with exactly two attacks still has an interval.
        # Do not turn an ordinary sparse two-note background into a call.
        sparse = (bar and bar.get('activity') == 'sparse' and (statement or len(attacks) >= 3)
                  and bar.get('phrase_role') in ('lead', 'counterline', 'moving_inner')
                  and bar.get('development', {}).get('pulse_contour'))
        if m in skip or not (sparse or _active(bar)):
            continue
        if any(rows[j].get('nonchord') or 'material_step' in rows[j]
               or 'contour_operation' in rows[j] or rows[j].get('intentional_repetition')
               for j in attacks):
            continue
        if not statement and len(attacks) == 3 and not rows[attacks[1]]['structural'] and not any(
                'inner_reference' in rows[j] for j in attacks):
            continue
        pairs = tuple(j for j in attacks[1:]
                      if rows[j-1]['onset'] + rows[j-1]['duration'] == rows[j]['onset'])
        if pairs:
            yield pairs, bar, statement


def _directional(edges, heights, j):
    '''Keep signed near-neighbour edges, including both pending contour states.'''
    low, high = [], []
    for p, midi in enumerate(heights[j-1]):
        ascending = sum(3 << (2*k) for k, end in enumerate(heights[j]) if end > midi)
        for dest in edges[j][1][2*p:2*p+2]:
            low.append(dest & ~ascending)
            high.append(dest & ascending)
    return {-1: low, 1: high}


def _articulate(rows, edges, heights, spans, policy, voice):
    '''Choose extent, direction and place on complete feasible paths.

    Reserve a single short gesture before a register preference can collapse a
    beat onto one pitch. An open run can still keep a reciting tone. No full
    notes or phrase templates are drawn here. Bidirectional reachability keeps
    every interval conditional on the exact obligations outside the run.
    '''
    if not spans:
        return []
    suffix = _backward(edges)
    prefix, cursor = suffix[0], 0
    evidence = []
    for sites, bar, statement in spans:
        signed = {j: _directional(edges, heights, j) for j in sites}
        choices = {0: {(): [()]}}
        possible = prefix
        end = sites[-1] + 1
        for j in range(cursor, end):
            for sign, layer in signed.get(j, {}).items():
                one = _advance(possible, layer) & suffix[j+1]
                if not one:
                    continue
                choices.setdefault(1, {}).setdefault((sign,), []).append((j,))
                for other, second in signed.get(j+1, {}).items():
                    if _advance(one, second) & suffix[j+2]:
                        choices.setdefault(2, {}).setdefault((sign, other), []).append((j, j+1))
            possible = _advance(possible, edges[j][0]) & suffix[j+1]
        if len(choices) > 1:
            # An articulated theme in a handoff should offer an interval
            # to the listener when there is a complete continuation. This
            # excludes a flat *call*, never a reciting tone in general.
            if statement:
                del choices[0]
            phrase = bar['development']['phrase_id']
            site = rows[sites[0]]
            key = address(policy, 'pitch', voice, 'anchor_arc', phrase, site['harmony']['harmony_ref'])
            law, = laws_for(mode_for(policy), policy['root_seed'], 'anchor_arc', (phrase,))
            costs = (10, 4, 0) if bar['activity'] == 'dense' else (7, 0, 1)
            n = draw(law, key, tuple(choices), costs=[costs[k] for k in choices])
            directions = draw(law, [*key, 'direction'], tuple(choices[n]))
            starts = choices[n][directions]
            where = draw(law, [*key, 'placement'], starts,
                         costs=[0 if not w or rows[w[-1]]['structural'] else 2 for w in starts])
            for j, sign in zip(where, directions, strict=True):
                row = signed[j][sign]
                edges[j] = (row, row)
                rows[j] = dict(rows[j], surface_direction=sign)
                evidence.append(dict(center=j, motion='rise' if sign > 0 else 'fall'))
        for j in range(cursor, end):
            prefix = _advance(prefix, edges[j][0]) & suffix[j+1]
        cursor = end
    return evidence


def plan_motion(rows, domains, plan, voice):
    """Reserve motion before sampling notes. Structural notes may be constrained
    by other phrases and cadence resolutions, including beyond this fragment.
    A single backward pass and a running prefix avoid re-solving the lane for
    every gesture. Intentional repeats and tied or quoted notes stay reserved.
    """
    from .pulse_plan import selected
    if not plan.get('bars') or not selected(plan):
        return []
    s = plan['policy']
    if s['sampling']['logical_family'] not in ('grouped_piano','wind_string_trio',
                                             'string_quartet','solo_pitched_wind_brass','pitched_marimba'):
        return []
    static = {n for w in s['sampling']['variety'].get('repetition_windows',())
              if w['voice_id']==voice for n in range(w['start_measure'],w['end_measure']+1)}
    index = {b['measure_index']:b for b in plan['bars'] if b['voice_id']==voice}
    reserved = {c['measure_index'] for c in plan.get('development',{}).get('interactions',())
                if c.get('donor')==voice or c.get('responder')==voice}
    centers = {}
    for j in range(1,len(rows)-1):
        l,mid,r = rows[j-1:j+2]
        m = mid['harmony']['measure_index']
        bar = index.get(m)
        if (mid['structural'] or m in reserved or m in static or not _active(bar)):
            continue
        if (len({x['harmony']['harmony_ref'] for x in (l,mid,r)})!=1
                or any(x.get('nonchord') or 'contour_operation' in x
                       or 'material_step' in x or x.get('intentional_repetition') for x in (l,mid,r))
                or l['onset']+l['duration']!=mid['onset']
                or mid['onset']+mid['duration']!=r['onset']):
            continue
        centers[j] = bar
    contact = any('inner_reference' in row for row in rows)
    # A rhythmic handoff owns timing and register; it need not freeze
    # every pitch. Protect prescribed contour relations, a held answer,
    # the actual response, and any explicit ostinato.
    statements = {c['measure_index'] for c in plan.get('development',{}).get('interactions',())
                  if c.get('donor') == voice and c.get('mode') == 'handoff'
                  and len(c.get('atom_lengths', ())) >= 2 and 'contour_operation' not in c
                  and c.get('arrival_function') in ('common_tone', 'bass_anchor', 'chord_member')
                  and 'answer_atoms' not in c}
    spans = tuple(_contour_spans(rows, index, (reserved - statements) | static, statements))
    if not centers and not contact and not spans:
        return []
    edges, heights = [], []
    if not reachable_lanes(rows, domains, edges=edges, heights=heights if contact or spans else None):
        return []  # The pitched graph will report the original domain failure.
    seen = _articulate(rows, edges, heights, spans, s, voice)
    if contact:
        _coordinate_register(rows, edges, heights, index, reserved | static, s, voice)
    suffix = _backward(edges)
    prefix = suffix[0]
    j = 0
    while j < len(rows):
        bar = centers.get(j)
        options = _possible(edges, j, prefix, suffix) if bar else {}
        if len(options) <= 1:
            prefix = _advance(prefix, edges[j][0]) & suffix[j+1]
            j += 1
            continue
        if bar['activity']=='dense':
            del options[None]
        phrase = bar['development']['phrase_id']
        m = bar['measure_index']
        law, = laws_for(mode_for(s),s['root_seed'],'surface_motion',(phrase,))
        kind = draw(law,address(s,'pitch',voice,'bridge',phrase,m,str(rows[j]['onset'])),
                    tuple(options),costs=[0 if x=='both' else 6 if x else 9 for x in options])
        prefix = options[kind]
        if kind in ('leave','both'):
            rows[j] = dict(rows[j], move_inside_chord=True)
        if kind in ('approach','both'):
            rows[j+1] = dict(rows[j+1], move_inside_chord=True)
        if kind:
            seen.append(dict(center=j, motion=kind))
        j += 2
    return seen
