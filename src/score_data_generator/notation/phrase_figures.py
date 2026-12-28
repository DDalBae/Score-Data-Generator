"""Resolve the pulse of a piano texture before its pitch lanes are solved.

The public pattern constrains what must sound. A phrase contour, any
prescribed entries and the local harmonic duration determine when it can
sound. There is no library of completed arpeggios or bar transcriptions.
"""
from fractions import Fraction
from functools import lru_cache

from .path_sampling import sample_paths
from .rule_sampling import address
from .selection_law import laws_for, mode_for


@lru_cache(maxsize=64)
def partitions(span, limit, slots):
    """Ordered binary or dotted subdivisions, without a leftover slot."""
    if not 0 < span <= 1 or limit not in (8,16,32) or not 1 <= slots <= 5:
        raise ValueError('PIANO_FIGURE_GRID')
    result = []
    for base in (1,2,4,8,16,32):
        if base > limit:
            break
        for dots in (0,1):
            remaining = span - Fraction(2+dots, 2*base)
            if remaining == 0:
                result.append(((base,dots),))
            elif remaining > 0 and slots > 1:
                result.extend(((base,dots),*tail) for tail in partitions(remaining,limit,slots-1))
    return tuple(result)


def _split(values):
    """Beam the short runs on either side of a longer note separately."""
    from .accompaniment_patterns import GroupedCell
    pending = []
    for value in values:
        if value[0] >= 8:
            pending.append(value)
        else:
            if pending:
                yield GroupedCell(tuple(pending), len(pending) > 1)
                pending = []
            yield GroupedCell((value,))
    if pending:
        yield GroupedCell(tuple(pending), len(pending) > 1)


def _link_cells(cells, required, grid, accents, law, key):
    """Keep complete lane coverage while varying the attack clock.

    A single non-overlapping tie-free duration may cover both sides of
    an interior pulse. Do not beam across it or pass a harmonic edge.
    """
    count = sum(map(len, cells))
    if len(cells) < 2 or count <= required:
        return tuple(atom for cell in cells for atom in _split(cell))
    from .selection_law import draw
    choices = {(): 0}
    for j in range(1,len(cells)):
        left, right = cells[j-1][-1],cells[j][0]
        duration = sum(Fraction(2+d, 2*b) for b,d in (left,right))
        merged = partitions(duration,grid,1)
        if not merged:
            continue
        for prior in tuple(choices):
            if len(prior) >= count-required or prior and prior[-1][0] == j-1:
                continue
            choices[(*prior,(j,merged[0][0]))] = choices[prior]+(1 if accents[j] else 4)
    best = max(choices.values())
    picked = dict(draw(law, key, tuple(choices), costs=[2*(best-v) for v in choices.values()]))
    out = []
    for j,cell in enumerate(cells):
        if j in picked:
            out.extend(_split((picked[j],)))
        out.extend(_split(cell[int(j in picked):len(cell)-int(j+1 in picked)]))
    return tuple(out)


def shape_order(selection, row, order, lanes, durations, start):
    """Choose the phase of a gesture on its actual notes, before pitch allocation."""
    policy = selection['policy']
    d = row['development']
    law, = laws_for(mode_for(policy),policy['root_seed'],'texture_phrase',(d['phrase_id'],))
    if not durations or any(t<=0 for t in durations):
        raise ValueError('PIANO_FIGURE_CLOCK')
    phases = {}
    for shift in range(len(order)):
        sequence = tuple(order[(j+shift)%len(order)] for j in range(len(durations)))
        if len(set(sequence)) != lanes or sequence in phases:
            continue
        # In balanced position a long middle-register note reaches towards
        # the soprano. Fast passing notes may still dip down to the bass.
        exposure = sum((lanes-1-slot)*t for slot,t in zip(sequence,durations,strict=True))
        phases[sequence] = (int(24*exposure) if policy.get('register_style')=='balanced' else 0)
    if not phases:
        return None
    pressure = min(phases.values())
    from .selection_law import draw
    return draw(law,address(policy,'texture',row['voice_id'],'phase',
        d['material_phrase_id'],d['material_measure'],str(start)),tuple(phases),
        costs=[cost-pressure for cost in phases.values()])


def _entry_delays(duration, pattern):
    """Single rests and single virtual carriers, also for the rolled figure."""
    minimum = Fraction(3,8) if pattern=='voiced_arpeggio' else Fraction(1,4)
    return tuple(rest for rest in (Fraction(1,8),Fraction(1,4),Fraction(3,8),Fraction(1,2))
                 if rest*2 <= duration and duration-rest >= minimum
                 and partitions(duration-rest,8,1))


def _stagger(selection, row, start, duration, pattern, law):
    """Delay an inner statement behind the bass and the top line.

    The decision and performed cells use the same audible window. A true
    arrival, quoted entry or tied surface takes precedence. The first bass
    attack still declares the start of the harmony.
    """
    from .selection_law import draw
    from .advanced_tonality import held_measure
    m = row['measure_index']
    theory = selection.get('theory')
    if (not theory or m == 1 or row['texture'] != pattern
            or duration not in (Fraction(3,8),Fraction(1,2),Fraction(3,4),Fraction(1))
            or row['development'].get('entry_plan')
            or selection['policy']['sampling']['variety'].get('repetition_windows')
            or selection['policy']['sampling']['harmony_mode'] != 'auto'
            or any(i['measure_index']==m for i in selection['development'].get('interactions',()))
            or any(m in (h['from_measure'], h['from_measure']+1) for h in theory.get('suspensions',()))
            or held_measure(theory, row['voice_id'], m)):
        return Fraction()
    first = next(h for h in theory['intervals'] if h['measure_index']==m and Fraction(*h['onset'])==start)
    if (first['harmony_ref'] in {c['to_harmony'] for c in theory['cadences']}
            or first['harmony_ref'] in {h['advanced']['target_harmony']
                                        for h in theory['intervals'] if h.get('advanced')}):
        return Fraction()
    # Leave a new bass and top voice exposed for a short time only when
    # the other line has not itself been given a late or silent entry.
    from .tonal_grammar import metric_groups
    group = int(start / metric_groups(selection['meter'])[0])
    def available(b):
        if b['measure_index']!=m or b['voice_id']==row['voice_id'] or b['activity']=='silence':
            return False
        entries = b['development'].get('entry_plan')
        if not entries or entries[0]=='sustain':
            return not entries or not group
        return entries[group] in ('material','span_head')
    delays = _entry_delays(duration, pattern)
    if not delays or sum(map(available,selection['bars']))<2:
        return Fraction()
    # Independent foreground and answering positions on the same clock.
    # Leave a full opening available at any unprotected change.
    lead = row['phrase_role']=='lead'
    return draw(law, address(selection['policy'], 'rhythm', row['voice_id'],
                   'after_outer_voices',row['development']['phrase_id'],m,*([str(start)] if start else [])),
                (Fraction(),*delays),costs=[2 if lead else 9,
                    *(int(12*t) if lead else 0 for t in delays)])


def figure(selection, voice, measure, start, duration, pattern, groups, *, virtual=False):
    from .accompaniment_patterns import (
        GroupedCell, carried_figure, group_intervals, local_texture_selected)
    from .pulse_plan import selected
    if (pattern not in ('offbeat_chords','voiced_arpeggio','sustained_chords')
            or not selection or not local_texture_selected(selection)):
        return None
    fixed = (None if virtual else carried_figure(selection, voice, measure, start, duration, pattern))
    if fixed or not selected(selection):
        return fixed
    plan = next(b for b in selection['bars']
                if b['voice_id'] == voice and b['measure_index'] == measure)
    d = plan['development']
    policy = selection['policy']
    grade = int(policy['difficulty'][1])
    bounds = group_intervals(selection['meter'],groups)
    beats = [(j,a,b) for j,(a,b) in enumerate(bounds) if start<=a<b<=start+duration]
    if not beats or beats[0][1] != start or beats[-1][2] != start+duration:
        raise ValueError('PIANO_FIGURE_INTERVAL')
    offbeat = pattern == 'offbeat_chords'
    if len(d['pulse_contour']) != len(bounds):
        raise ValueError('PIANO_FIGURE_PULSES')
    law, = laws_for(mode_for(policy),policy['root_seed'],'texture_phrase',(d['phrase_id'],))
    delay = Fraction() if offbeat else _stagger(selection,plan,start,duration,pattern,law)
    prefix = ()
    if delay:
        prefix = (GroupedCell(partitions(delay,8,1)[0],False,(0,)),)
        beats = [(j,max(a,start+delay),b) for j,a,b in beats if b>start+delay]
    if pattern=='sustained_chords' or virtual and not offbeat:
        if not delay:
            return None
        return (*prefix, GroupedCell(partitions(duration-delay,8,1)[0]))
    # 3/4 short harmonic cells already require three lanes. Never narrow
    # the previously available arpeggio for a short harmony.
    grid = 8 if grade == 1 and (offbeat or duration >= Fraction(3,8)) else 16
    layers = []
    for j,left,right in beats:
        domain = partitions(right-left,grid,2 if offbeat else max(3,min(grade+1,4)))
        if offbeat:
            # The initial explicit entry (including the rest leading into
            # it) remains bound by the general phrase-continuity owner.
            first = measure == 1 and left == 0
            domain = tuple(x for x in domain if len(x)==2 and (
                not first or x[0]==((4,0) if right-left==Fraction(1,2) else (8,0))))
        if not domain:
            raise ValueError('PIANO_FIGURE_NO_SUBDIVISION')
        layers.append(domain)

    required = 1 if offbeat else 3
    def advance(state, cell, index):
        covered, previous = state
        n = 1 if offbeat else len(cell)
        pressure = d['pulse_contour'][beats[index][0]]
        if offbeat:
            # A quiet phrase can sustain the chord longer, while a busy
            # one can leave the space to a foreground voice.
            preferred = 3 if plan['activity'] in ('sparse','release') else 2
            attack = Fraction(2+cell[-1][1], 2*cell[-1][0])
            cost = abs(int(attack*16)-preferred) * 2
        else:
            cost = 6*abs(n-min(3,pressure)) + 2*sum(dots for _,dots in cell)
        if previous == cell and plan['activity'] in ('dense','response'):
            cost += 4
        return (min(required,covered+n),cell),cost

    path = sample_paths(tuple(layers),(0,None),advance,
        law=law, address=address(policy,'rhythm','texture_subdivision',voice,
            d['material_phrase_id'],d['material_measure'],pattern,str(start),str(duration)),
        terminal=lambda state:state[0]==required)
    cells = tuple(layers[j][choice] for j,choice in enumerate(path.path))
    if offbeat:
        return tuple(GroupedCell(cell, False, (0,)) for cell in cells)
    return prefix + _link_cells(cells, required, grid, [j==0 or len(bounds)==4 and j==2 for j,_,_ in beats],
        law,address(policy,'rhythm','texture_connection',voice,d['material_phrase_id'],
                    d['material_measure'],str(start),str(duration)))
