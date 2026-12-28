"""Conditional pitch transfer between real functional ensemble voices.

A statement is taken from the already sampled melody. The answering player
must have a matching onset profile and a legal interval sequence in its own
harmonies. Only a replacement valid at both boundaries for every old path
may become a pitch obligation. No original path or event is edited.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import pairwise

from .music_development import interlocking
from .rule_sampling import address, integer
from .selection_law import draw, laws_for, mode_for
from .tonal_coverage import required
from .tonal_grammar import resolution_valid


def _steps(pitches, axis):
    return tuple(b[axis] - a[axis] for a, b in pairwise(pitches))


def _profile(keys, length, *, backward=False):
    starts = [m * length + onset for _, m, onset in keys]
    gaps = [b - a for a, b in pairwise(starts)]
    if backward:
        gaps.reverse()
    return tuple(dt / gaps[0] for dt in gaps[1:])


def _sounding(pitch):
    return pitch[1] % 7, pitch[2]


def _safe_phrase(rows, index, choices, contexts, missing):
    """All incoming and outgoing pitches must retain a legal continuation.

    The response supplies every required spelling it could displace. Frozen
    melody and unavoidable other tones receive credit at their own attacks.
    Repetition and parallel penalties remain in the original joint solver.
    """
    actual = defaultdict(set)
    possible = defaultdict(set)
    for row, chosen in zip(rows[index:index+len(choices)], choices, strict=True):
        _, harmony, domain, floor = row
        if chosen[0] <= floor:
            return False
        actual[harmony].add(_sounding(chosen))
        possible[harmony].update(map(_sounding, domain.values()))
    if any(not missing[h].intersection(tones) <= actual[h] for h, tones in possible.items()):
        return False

    def domain(i):
        if index <= i < index + len(choices):
            return (choices[i - index],)
        return rows[i][2].values()

    for i in range(max(index, 1), min(len(rows), index + len(choices) + 1)):
        before, after = contexts[rows[i-1][1]], contexts[rows[i][1]]
        for first in domain(i-1):
            for second in domain(i):
                if abs(first[0]-second[0]) > 12 or not resolution_valid(first, second, before, after):
                    return False
    return True


def _placements(rows, index, pitches, contexts, missing):
    # Keep actual semitone intervals or a diatonic answer in the new key.
    # A diatonic reinterpretation must preserve every direction of travel.
    for axis in (0, 1):
        intervals = _steps(pitches, axis)
        if not all(intervals):
            continue
        for direction in (1, -1):
            for first, pitch in rows[index][2].items():
                indices, chosen = [first], [pitch]
                for j, step in enumerate(intervals, index+1):
                    matches = [(k, p) for k, p in rows[j][2].items()
                               if p[axis]-chosen[-1][axis] == step * direction
                               and 0 < (p[0]-chosen[-1][0]) * (1 if step*direction > 0 else -1) <= 7]
                    if len(matches) != 1:
                        break
                    idx, candidate = matches[0]
                    indices.append(idx)
                    chosen.append(candidate)
                else:
                    if _safe_phrase(rows, index, chosen, contexts, missing):
                        yield tuple(indices), direction, axis


def reserve_transfer(plan, contexts, heard, melody, decisions, masks):
    """Return an optional answer and tighten only its existing candidate masks.

    Inputs are complete legal domains, never observed support pitches. Both
    the writer and reader derive them from their respective authorities.
    """
    if (not interlocking(plan) or plan['policy']['sampling']['logical_family'] not in
            ('wind_string_trio', 'string_quartet') or not melody):
        return None
    if len({k[0] for k in melody}) != 1:
        return None
    length = Fraction(*plan['meter'])
    bars = {(r['voice_id'], r['measure_index']): r for r in plan['bars']}
    blocked = {(x['voice_id'], m) for x in plan['theory'].get('suspensions', ())
               for m in (x['from_measure'], x['from_measure']+1)}
    blocked.update((x['voice_id'], m) for x in plan['theory'].get('pedals', ())
                   for m in range(x['start_measure'], x['start_measure']+3))
    missing = {h: set(required(c)).difference(map(_sounding, heard.get(h, ())))
               for h, c in contexts.items()}
    bass, parts = [], defaultdict(list)
    for key, start, end, role, harmony, domain in decisions:
        if not masks.get(key) or any(len(c.leaves) != 1 for c in domain):
            return None
        tones = {i: domain[i].pitches[0] for i in sorted(masks[key])}
        compulsory = set(map(_sounding, tones.values()))
        if len(compulsory) == 1:
            missing[harmony] -= compulsory
        if role == 'bass':
            bass.append((start, end, max(p[0] for p in tones.values())))
        elif role == 'support':
            parts[key[0]].append((key, start, end, harmony, tones))
    lanes = {}
    for voice, events in parts.items():
        lanes[voice] = [(key, h, tones, max((top for a,b,top in bass if a < end and start < b), default=-1))
                        for key,start,end,h,tones in sorted(events)]
    keys = sorted(melody)
    options = {}
    # Keep work independent of the sampled path graph. These are optional,
    # fixed-size phrases, without a whole-score history dimension.
    # Reserve bounded work per length and answering voice. A long legal
    # quotation must not exclude every shorter or later-voice answer.
    strata = max(1, 3 * len(lanes))
    capacity, probes = 384 // strata, 2048 // strata
    for size in (5, 4, 3):
        sources = defaultdict(list)
        for i in range(len(keys) - size + 1):
            group = tuple(keys[i:i+size])
            origin = bars[group[0][:2]]['section_id']
            if any(k[:2] in blocked or bars[k[:2]]['section_id'] != origin for k in group):
                continue
            pitches = tuple(melody[k] for k in group)
            if not all(1 <= abs(d) <= 7 for d in _steps(pitches, 0)):
                continue
            # Reverse the complete attack rhythm together with its contour.
            # The original source identities stay in chronological order.
            for backward in (False,True):
                sources[origin, _profile(group, length, backward=backward)].append(
                    (group, pitches[::-1] if backward else pitches, backward))
        for voice in sorted(lanes):
            limit = len(options) + capacity
            work = 0
            rows = lanes[voice]
            count = len(rows) - size + 1
            if count <= 0:
                continue
            # When the bounded probe budget fills, later replies must still
            # be reachable across seeds. Never wrap a phrase across the end.
            first = integer(address(plan, 'motive', 'reply_start', voice, size), count)
            for offset in range(count):
                j = (first + offset) % count
                reply = tuple(r[0] for r in rows[j:j+size])
                target = bars[reply[0][:2]]
                if target['phrase_role'] not in ('lead', 'counterline', 'moving_inner'):
                    continue
                if any(k[:2] in blocked or bars[k[:2]]['section_id'] != target['section_id']
                       or bars[k[:2]]['phrase_role'] != target['phrase_role'] for k in reply):
                    continue
                origin = target['development']['material_section']
                for group, pitches, backward in sources[origin, _profile(reply, length)]:
                    if group[-1][1] >= reply[0][1]:
                        continue
                    work += 1
                    for indices, sign, axis in _placements(rows, j, pitches, contexts, missing):
                        cost = (5 * (target['phrase_role'] != 'lead') + 4 * axis
                                + 6 * (len(set(p[0] for p in pitches)) < 3)
                                + max(0, 4 - (reply[0][1] - group[0][1])))
                        options.setdefault((group, reply, indices), (sign, axis, backward, cost))
                        if len(options) >= limit:
                            break
                    if len(options) >= limit or work >= probes:
                        break
                if len(options) >= limit or work >= probes:
                    break
    if not options:
        return None
    law, = laws_for(mode_for(plan), plan['policy']['root_seed'], 'motif', ('transfer',))
    selected = draw(law, address(plan, 'motive', 'answer_voice'), tuple(options),
                    costs=[v[-1] for v in options.values()])
    chosen = []
    previous = set()
    for index in range(3):
        group, reply, indices = selected
        direction, axis, backward, _ = options[selected]
        for key, i in zip(reply, indices, strict=True):
            masks[key] = frozenset((i,))
        chosen.append(dict(statement=group,answer=reply,axis=axis,direction=direction,
                           **({'backward':True} if backward else {})))
        if index == 2:
            break
        # One answer per destination section. Each answer was tested
        # against every neighbour in the original domains. Separate
        # sections also keep their harmonic coverage obligations disjoint.
        previous.add(reply[0][0])
        section = bars[reply[0][:2]]['section_id']
        options = {k:v for k,v in options.items()
                   if bars[k[1][0][:2]]['section_id'] != section}
        if not options:
            break
        law, = laws_for(mode_for(plan),plan['policy']['root_seed'],'motif',
                        ('transfer_'+str(index+2),))
        selected = draw(law,address(plan,'motive','answer_voice',index+2),
                        (None,*options),costs=[10,*(v[-1]+5*int(k[1][0][0] in previous)
                        for k,v in options.items())])
        if selected is None:
            break
    return {**chosen[0], **({'echoes':chosen[1:]} if len(chosen)>1 else {})}
