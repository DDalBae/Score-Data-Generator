"""Phrase density on line and sonority clocks, before any pitch is committed."""

from fractions import Fraction
from functools import lru_cache

from score_data_generator.contracts.composition_strategy import StrategyRhythmWindow
from .pulse_plan import interpolate_pulses
from .selection_law import draw, laws_for

ALGORITHM = 'metric-window-pulses'


def window_lengths(remaining):
    """Expose each actual length once, without a one-bar remainder."""
    if remaining < 1:
        raise ValueError('MATERIAL_NO_PHRASE_REMAINDER')
    return tuple(k for k in range(2, min(6,remaining)+1) if remaining-k!=1) or (remaining,)


def pulses(seed, mode, windows, pacing, metric, unit):
    """Sample one curve per window. Responses echo or invert the donor's pace.

    A free knot votes over counts, followed by a conditional draw from all
    exact durations of that count. A half-filled group uses only its unclaimed
    time. Metric and harmonic edges always delimit actual filler allocations.
    """
    envelopes = {}
    references = []
    for w in windows:
        identity = (w.voice_id,w.start_measure,w.end_measure)
        law, = laws_for(mode,seed,'window_pulses',(identity,))
        times = [(bar,left,right) for bar in range(w.start_measure,w.end_measure+1)
                 for left,right in metric[bar-1].group_intervals]
        def ordinate(j):
            bar,left,right = times[j]
            if w.activity=='sustain':
                return 1
            peak = max(1,int((right-left)*unit))
            domain = tuple(range(1,peak+1))
            activity = pacing.get((w.voice_id,bar),w.activity)
            target = (1 if activity=='spare' else max(2,peak-1) if activity=='flow'
                      else max(1,(peak+1)//2))
            return draw(law,[ALGORITHM,seed,identity,'count',j],domain,
                        costs=[6*abs(k-target) for k in domain])
        def distance(j,leftover):
            bar = times[j][0]
            width = len(metric[bar-1].group_intervals)
            return draw(law,[ALGORITHM,seed,identity,'span',j],
                        tuple(range(1,min(2*width,leftover)+1)))
        line = interpolate_pulses(len(times),ordinate,distance)
        for when,n in zip(times,line,strict=True):
            envelopes[(w.voice_id,*when)] = n
        if (not isinstance(w, StrategyRhythmWindow) and w.activity not in ('sustain','rearticulate')
                and w.material_voice_id!=w.voice_id
                and w.role in ('response','counterline')):
            references.append((identity,w.material_voice_id,w.role,law,times))
    # Resolve all references from the original contours, independent of the
    # order of the voices. A response may lag one group across a barline.
    aligned = dict(envelopes)
    for identity,origin,role,law,times in references:
        delay = draw(law,[ALGORITHM,seed,identity,'reference'],(None,0,1),
                     costs=[5, 4 if role=='response' else 0, 0])
        if delay is None:
            continue
        for j,t in enumerate(times[delay:]):
            source = times[j]
            n = envelopes.get((origin,*source))
            if n is None:
                continue
            peak = max(1,int((source[2]-source[1])*unit))
            scale = (t[2]-t[1])/(source[2]-source[1])
            level = n if role=='response' else peak+1-n
            aligned[identity[0],*t] = max(1,round(level*scale))
    return aligned


def rhythm_entries(seed, mode, windows, pacing, metric, locked, intents):
    """Give an unpitched line a phrase against the actual pitched onsets.

    Select the number of participating beat groups before the hits. Adjacent
    bars may quote a preceding attack pattern or fill its gaps. A selected
    group has at least one real hit on its own time grid. No pitched slot,
    copied event, declared rest or melodic placement participates in the draw.
    """
    if not windows or not mode:
        return intents
    from collections import Counter, defaultdict
    by_bar = {(w.voice_id,m): w for w in windows
              for m in range(w.start_measure,w.end_measure+1)}
    traffic = Counter((s.measure_index,s.onset) for s in locked if not s.rest)
    free = defaultdict(lambda: defaultdict(list))
    for j,(s,rest) in enumerate(intents):
        key = s.voice_id, s.measure_index
        if key not in by_bar:
            if not rest:
                traffic[s.measure_index,s.onset] += 1
        else:
            bounds = metric[s.measure_index-1].group_intervals
            beat = next(i for i,(a,b) in enumerate(bounds) if a <= s.onset < b)
            free[key][beat].append(j)
    result = list(intents)
    memory = {}
    for (voice,bar), w in sorted(by_bar.items()):
        groups = free.get((voice,bar))
        if not groups:
            continue
        address = (voice,w.start_measure,w.end_measure)
        law, = laws_for(mode,seed,'rhythm_entries',(address,))
        key = [ALGORITHM,seed,*address,bar,'unpitched']
        activity = pacing.get((voice,bar),w.activity)
        n = len(groups)
        goal = n if activity=='flow' else 1 if activity=='spare' else (n+1)//2
        numbers = tuple(range(1,n+1))
        count = draw(law,[*key,'count'],numbers,costs=[6*abs(goal-k) for k in numbers])
        previous = memory.get(voice,set())
        chosen = set()
        for k in range(count):
            eligible = tuple(group for group in sorted(groups) if group not in chosen)
            chosen.add(draw(law,[*key,'place',k],eligible,
                costs=[3*(i in previous)+min(traffic[bar,intents[j][0].onset]
                       for j in groups[i]) for i in eligible]))
        memory[voice] = chosen
        for group, indices in groups.items():
            first = None
            if group in chosen:
                first = draw(law,[*key,'entry',group],indices,
                    costs=[2*traffic[bar,intents[j][0].onset]+2*(j-indices[0]) for j in indices])
            for j in indices:
                slot, silent = intents[j]
                result[j] = (slot, first is None or j < first or (j != first and silent))
    return result


@lru_cache(maxsize=256)
def crossing_notes(first, second, unit):
    """Ordinary, single-note crossings. Both sides still have a legal spelling.

    The accent may lie inside a longer value, never inside a primary beam.
    Each residual segment has at most two ordinary notes. In particular a
    coarser grade cannot acquire gratuitous thirty-seconds through a join.
    """
    from .strategy_materials import ORDINARY
    grid = Fraction(1, unit)
    spell = tuple(d for d in ORDINARY if (d/grid).denominator == 1)
    rests = {Fraction(), *spell, *(a+b for a in spell for b in spell)}
    return tuple((left,d) for left in sorted(rests) if left < first
                 for d in spell if d >= Fraction(1,4) and left+d > first
                 and first+second-left-d in rests)


def connected_groups(clock, seed, law, voice, bar, bounds, start, stop, unit,
                     activity, harmony_edges, *, allow_joins):
    """Partition the still-free region, keeping the melody and harmony intact.

    Each non-overlapping pair can breathe, continue on the beat or anticipate
    it. The free unit is a gesture kind and then its exact legal spelling,
    not a vote for each way to split the surrounding notes. Stressed inner
    divides (e.g. beat three in common time) remain visible. Unpaired or
    partially reserved groups revert to the same exact pulse partitions.
    """
    hard = frozenset(harmony_edges)
    edges = sorted({start, stop, *(b for _, b in bounds if start < b < stop),
                    *(b for b in hard if start < b < stop)})
    complete = frozenset(bounds)
    middle = bounds[-1][1]/2 if len(bounds) >= 4 else None
    j = 0
    while j < len(edges)-1:
        a, b = edges[j:j+2]
        if (not allow_joins or b in hard or b == middle or j+2 == len(edges)
                or (a,b) not in complete or (b,edges[j+2]) not in complete):
            yield a,b,False
            j += 1
            continue
        c = edges[j+2]
        # A generated rapid passage has its own rhythmic obligation. Do
        # not consume its peak by replacing a pair of busy groups with a hold.
        if max(clock[voice,bar,a,b],clock[voice,bar,b,c]) >= 3:
            yield a,b,False
            j += 1
            continue
        options = crossing_notes(b-a,c-b,unit)
        domain = {'pulse': ()}
        for left, duration in options:
            kind = 'anticipate' if left else 'hold'
            domain.setdefault(kind, []).append((left,duration))
        address = [ALGORITHM,seed,voice,bar,str(a),str(c),'span']
        count = clock[voice,bar,a,b]+clock[voice,bar,b,c]
        busy = max(0,count-3)
        costs = {'pulse': 4 if activity == 'spare' else 0,
                 'anticipate': 1+busy, 'hold': 2*busy+(0 if activity=='spare' else 6)}
        chosen = draw(law, address, tuple(domain), costs=[costs[k] for k in domain])
        if chosen == 'pulse':
            yield a,b,False
            j += 1
            continue
        left, span = draw(law,[*address,chosen],domain[chosen],
                          costs=[abs(int((c-a-duration)*unit)-(count-1))
                                 for _,duration in domain[chosen]])
        if left:
            yield a,a+left,False
        yield a+left,a+left+span,True
        if a+left+span < c:
            yield a+left+span,c,False
        j += 2


@lru_cache(maxsize=512)
def _counts(length, unit, activity):
    from .strategy_materials import _completion_problem
    _,domain,complete = _completion_problem(length,unit,activity)
    if not domain:
        return ()
    return tuple(n for n in range(1,int(length/min(domain))+1) if complete(length,n))


def slots_for(clock, voice, bar, bounds, start, stop, unit, activity):
    if not clock or start>=stop:
        return None
    left,right = next((a,b) for a,b in bounds if a<=start<stop<=b)
    density = clock.get((voice,bar,left,right))
    if density is None:
        return None
    domain = _counts(stop-start,unit,activity)
    if not domain:
        raise ValueError('STRATEGY_MATERIAL_RHYTHM_COMPLETION')
    # The nearest reachable count changes neither an onset nor a duration.
    # Ties resolve towards the smaller number of material attacks.
    target = Fraction(density)*(stop-start)/(right-left)
    return min(domain,key=lambda n:abs(n-target))
