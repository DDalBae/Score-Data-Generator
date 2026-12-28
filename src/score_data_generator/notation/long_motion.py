"""Pitch obligations for distant, rhythmically related phrase material.

The unit of choice is a referenced bar, then a three- to five-attack window, then
an interval sequence and its direction. Octave placements remain free in the
ordinary complete-path sampler. No growing motif history enters its state.
"""
from fractions import Fraction

from .music_development import flexible_boundaries
from .rule_sampling import address
from .selection_law import draw, laws_for, mode_for
from .tonal_grammar import melody_edge, melody_reachable


def _windows(rows, length=3):
    """Index consecutive attacks, never a held leaf or its pedal release."""
    windows = {}
    for i in range(len(rows) - length + 1):
        events = rows[i:i + length]
        a, c = events[0], events[-1]
        bar = a['harmony']['measure_index']
        if c['harmony']['measure_index'] != bar:
            continue
        if (a.get('nonchord') or i and rows[i - 1].get('nonchord') == 'pedal'
                or any(r.get('nonchord') in ('suspension', 'retardation', 'pedal') for r in events[1:])):
            continue
        gaps = [q['onset'] - p['onset'] for p, q in zip(events, events[1:])]
        if min(gaps) > 0:
            key = tuple(dt / gaps[0] for dt in gaps[1:])
            windows.setdefault(bar, {}).setdefault(key, []).append(i)
    return windows


def _shapes(rows, domains, i, length):
    """A local shape, independent of octave. The full path checks both seams."""
    from functools import lru_cache

    @lru_cache(None)
    def suffix(j, previous, current):
        if j == i + length:
            return {()}
        result = set()
        for pitch in domains[j]:
            step = pitch[0] - current[0]
            if not 1 <= abs(step) <= 7:
                continue
            if melody_edge(current, pitch, rows[j - 1], rows[j], previous) is None:
                continue
            for tail in suffix(j + 1, current, pitch):
                result.add((step, *tail))
        return result

    shapes = {steps for p in domains[i] for steps in suffix(i + 1, None, p)}
    suffix.cache_clear()
    return shapes


def _compatible_windows(source, target, shapes):
    """Keep onset ratios with a realizable interval sequence in both harmonies.

    A local intersection is necessary but not sufficient. Cadential
    approaches and pending resolutions are checked across the entire lane
    before either window is committed. Keep indices, not pitch products.
    """
    result = {}
    for ratio in sorted(source.keys() & target.keys()):
        replies = {}
        for j in target[ratio]:
            possible = shapes(j)
            if possible:
                replies[j] = possible | {tuple(-x for x in steps) for steps in possible}
        if not replies:
            continue
        for i in source[ratio]:
            opening = shapes(i)
            targets = [j for j, response in replies.items() if not opening.isdisjoint(response)]
            if targets:
                result.setdefault(ratio, {})[i] = targets
    return result


def _references(bars, voice, windows):
    """Direct references first, then ancestors of a developed variation.

    Stop at rests without material, cross-lane borrowing or a forward
    reference. A passage may be a variation of a variation even when its
    immediate source is only two bars earlier. The rhythm and intervals
    are still tested on the two sounding windows themselves.
    """
    references = {b['measure_index']: b['development']['material_measure']
                  for b in bars if b['voice_id'] == voice and
                  b['development']['material_voice'] == voice}
    direct, ancestral = [], []
    for end in references:
        if end not in windows:
            continue
        current = end
        while current in references and references[current] < current:
            earlier = references[current]
            if end - earlier >= 4 and windows.get(earlier, {}).keys() & windows[end].keys():
                (direct if current == end else ancestral).append((earlier, end))
            current = earlier
    return direct, ancestral


def _phrase_links(selection, voice, windows, *, transformed=False):
    """The rhythmic packet can name a different bar of the same phrase.

    Only consider the exact declared material phrase, strictly earlier
    and on the same lane. Never search unrelated bars for a lookalike.
    """
    phrases = {p['phrase_id']: p for p in selection.get('development', {}).get('phrases', ())
               if p['voice_id'] == voice}
    for bar in selection['bars']:
        if bar['voice_id'] != voice:
            continue
        ref, later = bar['development'], bar['measure_index']
        phrase = phrases.get(ref.get('material_phrase_id'))
        if (not phrase or ref['material_voice'] != voice or phrase['end_measure'] >= later
                or not phrase['start_measure'] <= ref['material_measure'] <= phrase['end_measure']):
            continue
        for earlier in range(phrase['start_measure'],phrase['end_measure']+1):
            if (earlier != ref['material_measure'] and later-earlier >= 4 and
                    earlier in windows and later in windows and
                    (transformed or windows[earlier].keys() & windows[later].keys())):
                yield earlier, later


def _subject_links(selection, voice, windows, *, transformed=False):
    """Follow an earlier declared theme even when its performer changes.

    A transformed opening can reveal its untransformed subject later.
    Neither a local filler link nor a new theme with coincident pitches
    establishes this connection. The actual pulse and pitch test follows.
    """
    sections = selection.get('development',{}).get('sections',())
    roots = {}
    for s in sections:
        owner = s.get('reference')
        if owner:
            if owner not in roots:
                raise ValueError('LONG_MOTION_SECTION_REFERENCE')
            roots[s['section_id']] = roots[owner]
        elif s.get('material_ref'):
            roots[s['section_id']] = s['material_ref']
    candidates = []
    for b in selection['bars']:
        if b['voice_id']!=voice or b.get('section_id') not in roots:
            continue
        end = b['measure_index']
        if end not in windows:
            continue
        now = b['section_id']
        for earlier,prior in candidates:
            if (now!=prior and roots[now]==roots[prior] and end-earlier>=4
                    and (transformed or windows[earlier].keys() & windows[end].keys())):
                yield earlier,end
        candidates.append((end,now))


def _rhythmic_matches(rows, gaps, grid, displaced):
    """Match a time ratio, or move only the inner attack of a three-note cell."""
    if displaced:
        span = sum(gaps)
        for starts in grid.values():
            for start in starts:
                onset = rows[start]['onset']
                first = rows[start+1]['onset'] - onset
                if (rows[start+2]['onset'] - onset == span and first != gaps[1]
                        and abs(first - gaps[0]) in (Fraction(1,32), Fraction(1,16), Fraction(1,8))):
                    yield start, 'displaced'
        return
    for rhythm, order in (('forward', gaps), ('retrograde', gaps[::-1])):
        if rhythm == 'retrograde' and order == gaps:
            continue
        ratio = tuple(t / order[0] for t in order[1:])
        for start in grid.get(ratio, ()):
            yield start, rhythm


def _fragment_choices(rows, link, grids, shapes, side, bar, law, ticket, *, displaced, reverse=False):
    """Prefer longer motifs. Draw the fragment, placement and pitch sign separately."""
    anchor = link['statement' if side == 'before' else 'answer']
    sign = 1 if side == 'before' else link['direction']
    sizes = (3,) if displaced else range(len(link['steps']) + 1, 2, -1)
    for size in sizes:
        grid = grids[size].get(bar)
        if not grid:
            continue
        offsets = list(range(len(link['steps']) + 2 - size))
        for trial in range(len(offsets)):
            offset = draw(law, [*ticket, 'fragment', size, trial], offsets)
            offsets.remove(offset)
            shared = anchor + offset
            gaps = [rows[k]['onset'] - rows[k-1]['onset']
                    for k in range(shared + 1, shared + size)]
            steps = tuple(sign * x for x in link['steps'][offset:offset + size - 1])
            order = tuple(-x for x in reversed(steps)) if reverse else steps
            if reverse and (order == steps or order == tuple(-x for x in steps)):
                continue
            choices = {}
            for start, rhythm in _rhythmic_matches(rows, gaps, grid, displaced):
                possible = shapes(start, size)
                for direction in (1, -1):
                    target = tuple(direction * x for x in order)
                    if target in possible:
                        choices.setdefault(start, []).append((direction, rhythm, target))
            attempt = 0
            while choices:
                slot = [*ticket, size, offset, attempt]
                starts = tuple(choices)
                start = draw(law, slot, starts,
                             costs=[4 * int(not rows[k]['structural']) for k in starts])
                picked = draw(law, [*slot, 'direction'], choices[start])
                choices[start].remove(picked)
                if not choices[start]:
                    del choices[start]
                attempt += 1
                yield shared, steps, start, *picked


def _extension_order(adjacent, law, key):
    """Exhaust proportional and reversed matches across all bars before displacement."""
    ordered = []
    for visit in range(len(adjacent)):
        ticket = [*key, 'extension', visit]
        choice = draw(law, ticket, adjacent)
        adjacent.remove(choice)
        ordered.append(choice)
        yield (*choice, ticket, False)
    for visit, choice in enumerate(ordered):
        yield (*choice, [*key, 'displacement', visit], True)


def _extend_return(rows, selection, link, grids, shapes, law, key, remaining):
    """Continue a realized motif, or recover its earlier model on this lane.

    The primary draw is fixed. A further structural reference must share at
    least three of its actual attacks, not just the same material name.
    Pitch direction and the order of the rhythmic gaps vary independently.
    """
    if not remaining or selection['policy']['sampling']['variety'].get('phrase_form') != 'evolving':
        return
    voice = link['voice_id']
    adjacent = []
    for bar in selection['bars']:
        ref = bar['development']
        if bar['voice_id'] != voice or ref['material_voice'] != voice:
            continue
        a, b = ref['material_measure'], bar['measure_index']
        if b - a < 4:
            continue
        if b == link['statement_bar']:
            adjacent.append(('before', a))
        if a == link['answer_bar']:
            adjacent.append(('after', b))
    # A transformed phrase can name another packet of the original
    # subject. Retain literal links even when their rhythm is displaced.
    # Inherited links must pass the same origin and fresh-interval tests.
    for links in (_references(selection['bars'], voice, grids[3])[1],
                  _phrase_links(selection, voice, grids[3], transformed=True),
                  _subject_links(selection, voice, grids[3], transformed=True)):
        for a, b in links:
            if b == link['statement_bar']:
                adjacent.append(('before', a))
            if a == link['answer_bar']:
                adjacent.append(('after', b))
    adjacent = list(dict.fromkeys(adjacent))
    # Preserve the literal echo/inversion when possible. A pitch
    # retrograde reverses AND negates intervals and can fit a different
    # harmonic progression. Its onset transform is an independent axis.
    order = list(_extension_order(adjacent, law, key))
    for side, bar, ticket, displaced, reverse in (
            (*trial, rev) for rev in (False, True) for trial in order):
        before = side == 'before'
        options = _fragment_choices(rows, link, grids, shapes, side, bar, law, ticket,
                                    displaced=displaced, reverse=reverse)
        for shared, steps, start, direction, rhythm, target in options:
            candidate = rows.copy()
            for k, step in enumerate(target, start + 1):
                candidate[k] = dict(rows[k], material_step=step)
            remaining -= 1
            if melody_reachable(candidate, selection['theory']):
                rows[:] = candidate
                edge = dict(side=side, rhythm=rhythm, voice_id=voice,
                    statement=start if before else shared, answer=shared if before else start,
                    steps=list(target if before else steps), direction=direction,
                    statement_bar=bar if before else link['answer_bar'],
                    answer_bar=link['statement_bar'] if before else bar)
                if reverse:
                    edge['pitch_order'] = 'retrograde'
                if displaced:
                    i, j = edge['statement'], edge['answer']
                    delta = (rows[j+1]['onset'] - rows[j]['onset']
                             - (rows[i+1]['onset'] - rows[i]['onset']))
                    edge['middle_shift'] = [delta.numerator, delta.denominator]
                link['connected'] = edge
                return
            if not remaining:
                return


def reserve_return(rows, domains, selection, voice):
    """Bind a feasible echo/inversion before drawing any concrete pitches."""
    if not flexible_boundaries(selection):
        return None
    sampling = selection['policy']['sampling']
    # Pitch recall does not require permission to move piano rhythm
    # boundaries. A moving wind/string melody has the same finite pitch
    # graph. A fretted line instead requires a joint string allocation.
    if sampling['body_measures'] < 12 or not (
            sampling['logical_family'] == 'grouped_piano' or
            sampling['logical_family'] in ('wind_string_trio', 'string_quartet',
                                          'solo_pitched_wind_brass', 'pitched_marimba')
            and sampling['variety'].get('phrase_form') == 'evolving'):
        return None
    windows = _windows(rows)
    by_size = {3: windows, 4: _windows(rows, 4), 5: _windows(rows, 5)}
    direct, ancestors = _references(selection['bars'], voice, windows)
    pools = [group for group in (direct, ancestors) if group]
    seen = set(direct + ancestors)
    phrase = [pair for pair in _phrase_links(selection, voice, windows) if pair not in seen]
    if phrase:
        pools.append(phrase)
    if sampling['variety'].get('phrase_form') == 'evolving':
        seen.update(phrase)
        related = [pair for pair in _subject_links(selection,voice,windows) if pair not in seen]
        if related:
            pools.append(related)
    if not pools:
        return None
    seed = selection['policy']['root_seed']
    law, = laws_for(mode_for(selection), seed, ['motif', voice], ('return',))
    key = address(selection, 'motive', voice, 'long_return')
    shape_cache = {}

    def shapes(start, size):
        if (start, size) not in shape_cache:
            shape_cache[start, size] = _shapes(rows, domains, start, size)
        return shape_cache[start, size]

    # Bounded optional development. Try distinct bar links; never replace
    # a failed path with different music, spelling or a looser cadence.
    probes = 0
    for visit in range(min(8, sum(map(len, pools)))):
        origins = [k for k, candidates in enumerate(pools) if candidates]
        # On an extended form a direct reference may coexist with a
        # remote ancestor. Select the class, not a flat list in which a
        # single long subject can multiply its own probability.
        if sampling['body_measures'] > 16 and sampling['variety'].get('phrase_form') == 'evolving':
            origin = draw(law, [*key, visit, 'origin'], origins, costs=[2*j for j in origins])
        else:
            origin = origins[0]
        links = pools[origin]
        if len(links)>512:
            # Choose an answer bar, then a declared antecedent. Neither
            # a candidate truncation nor an unbounded Cartesian draw.
            bars = sorted({end for _,end in links})
            end = draw(law,[*key,visit,'answer_bar'],bars)
            options = [pair for pair in links if pair[1]==end]
        else:
            options = links
        earlier, later = draw(law, [*key, visit], options,
            costs=[max(0, 12 - (end - start)) for start, end in options])
        links.remove((earlier, later))
        # Prefer a longer shared rhythm over an incidental two-step match.
        # Build pitch domains only for windows with matching onset profiles.
        for size in (5, 4, 3):
            grid = by_size[size]
            pairs = _compatible_windows(grid.get(earlier, {}), grid.get(later, {}),
                                        lambda k: shapes(k, size))
            if pairs:
                break
        else:
            continue
        ratio = draw(law, [*key, visit, 'ratio'], tuple(pairs))
        starts = tuple(pairs[ratio])
        i = draw(law, [*key, visit, 'statement'], starts,
                 costs=[int(not rows[k]['structural']) * 4 for k in starts])
        replies = pairs[ratio][i]
        j = draw(law, [*key, visit, 'return'], replies,
                 costs=[int(not rows[k]['structural']) * 4 for k in replies])
        recurrences = shapes(j, size)
        choices = [(steps, sign) for steps in sorted(shapes(i, size))
                   for sign in (1, -1) if tuple(sign * x for x in steps) in recurrences]
        # Large chromatic domains: condition on an opening interval before
        # drawing the rest. Two remaining signed steps have at most 392
        # continuations, within the public 512-candidate selection contract.
        prefix = 0
        while len(choices) > 512:
            starts = sorted({path[prefix] for path, _ in choices})
            head = draw(law, [*key, visit, 'interval', prefix], starts,
                        costs=[abs(x) for x in starts])
            choices = [(path, sign) for path, sign in choices if path[prefix] == head]
            prefix += 1
        for attempt in range(min(2, len(choices))):
            steps, sign = draw(law, [*key, visit, 'shape', attempt], choices,
                costs=[sum(map(abs, path)) + 10 * sum(x == -y for x, y in zip(path, path[1:]))
                       for path, _ in choices])
            choices.remove((steps, sign))
            proposed = rows.copy()
            for start, direction in ((i, 1), (j, sign)):
                for k, step in enumerate(steps, start + 1):
                    proposed[k] = dict(rows[k], material_step=direction * step)
            probes += 1
            if melody_reachable(proposed, selection['theory']):
                rows[:] = proposed
                link = dict(statement=i, answer=j, steps=list(steps), direction=sign,
                            voice_id=voice, statement_bar=earlier, answer_bar=later)
                _extend_return(rows, selection, link, by_size, shapes, law, key, 8 - probes)
                return link
            if probes == 8:
                return None
    return None
