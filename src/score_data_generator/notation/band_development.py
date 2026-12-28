"""Exact, pre-event choices for a full-kit line and its answering parts."""
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache

from .selection_law import draw, laws_for


def _pick(policy, axis, bar, address, domain, costs=None):
    law, = laws_for(policy.selection_mode, policy.form_seed, axis, (bar,))
    return draw(law, ['band', policy.form_seed, axis, bar, address], domain, costs=costs)


@dataclass(frozen=True, slots=True)
class ChordSlot:
    bar: int
    onset: Fraction
    duration: Fraction
    degree: int
    quality: str
    inversion: bool


@lru_cache(maxsize=64)
def chord_slots(policy):
    """Choose the harmonic clock independently of the melodic exchange.

    At most two chords per bar, both on actual anchors of the bass grid.
    The available public qualities admit diatonic triads I through vi and V7.
    """
    from .rhythm_section import phrase_section
    from .tonal_grammar import TRANSITIONS, CADENTIAL_MOTIONS, degree_path, harmonic_pace
    span = Fraction(3, 4) if policy.groove == 'compound_backbeat' else Fraction(1)
    rate = harmonic_pace(policy.form_measures,
                         2 if policy.phrase_activity == 'reduced' else 3,
                         pick=lambda start, tag, values, costs: _pick(
                             policy, 'harmony', start, tag, values, costs))
    grid = []
    for bar in range(1, policy.form_measures + 1):
        function = phrase_section(policy, bar)
        split = (bar < policy.form_measures and function != 'break'
                 and rate[bar-1][1])
        width = span / (2 if split else 1)
        grid.append((bar, Fraction(), width))
        if split:
            grid.append((bar, width, width))
    transitions = {d: tuple(t for t in targets if t != 7)
                   for d, targets in TRANSITIONS.items() if d != 7}
    goals = tuple(dict.fromkeys(pair for motions in CADENTIAL_MOTIONS.values() for pair in motions))
    targets = tuple(dict.fromkeys(pair[-1] for pair in goals))
    arrival = _pick(policy, 'harmony', policy.form_measures, 'arrival', targets,
                    [0 if goal == 1 else 5 for goal in targets])
    cadence = _pick(policy, 'harmony', policy.form_measures, 'preparation',
                    tuple(pair for pair in goals if pair[-1] == arrival))
    history = []

    def select(index, legal, previous):
        bar, onset, _ = grid[index]
        choice = _pick(policy, 'harmony', bar, ('degree', str(onset)), legal,
                       [6 * history[-4:].count(d) + 10 * (d == previous) for d in legal])
        history.append(choice)
        return choice

    degrees = degree_path(len(grid), previous=1, terminal=cadence, select=select,
                          transitions=transitions)
    result = []
    for (bar, onset, width), degree in zip(grid, degrees, strict=True):
        quality = 'major' if degree in (1, 4, 5) else 'minor'
        if degree == 5:
            quality = _pick(policy, 'harmony', bar, ('quality', str(onset)), ('major', 'dominant7'))
        invert = bar < policy.form_measures and _pick(
            policy, 'harmony', bar, ('third', str(onset)), (False, True), (0, 9))
        result.append(ChordSlot(bar, onset, width, degree, quality, invert))
    return tuple(result)


def redevelop(policy, bar, law, atoms, unit):
    """One vote per distinct rhythmic variation retaining order and pitches."""
    from .strategy_materials import ORDINARY
    legal = tuple(x for x in ORDINARY if x >= Fraction(1, unit)
                  and (x * unit).denominator == 1)
    patterns = {tuple(a.duration for a in atoms): atoms}
    for i, (left, right) in enumerate(zip(atoms, atoms[1:])):
        if left.rank_offset is None or right.rank_offset is None:
            continue
        for length in legal:
            tail = left.duration + right.duration - length
            if tail not in legal:
                continue
            variant = (*atoms[:i], replace(left, duration=length), replace(right, duration=tail),
                       *atoms[i+2:])
            patterns[tuple(a.duration for a in variant)] = variant
    return draw(law, ['band', policy.form_seed, 'reshape', bar], tuple(patterns.values()),
                costs=[4 * int(v == atoms) for v in patterns.values()])


def line_keys(policy, bar, atoms, legal_pitches, center, chord, *, keyboard):
    """Anchor one complete transformed contour, preferring a chordal entry."""
    # The keyboard's two staves share one register cut. No such split applies
    # to the vocalist. Distance from the preferred center is a soft cost.
    degrees = sorted({n for n in legal_pitches if not keyboard or n >= KEYBOARD_SPLIT})
    motion = [a.rank_offset for a in atoms if a.rank_offset is not None]
    feasible = tuple(i for i in range(len(degrees))
                     if 0 <= i + min(motion) and i + max(motion) < len(degrees))
    if not feasible:
        raise ValueError('BAND_LINE_REGISTER_AND_CONTOUR')
    anchor = _pick(policy, 'band_register', bar, 'anchor', feasible,
                   [abs(degrees[i]-center) + 9 * (degrees[i+motion[0]] % 12 not in chord)
                    for i in feasible])
    return tuple(None if a.rank_offset is None else degrees[anchor + a.rank_offset] for a in atoms)


KEYBOARD_SPLIT = 55


def bass_keys(policy, bar, onset, role, pitches, center, anchor_class, structural):
    """Fixed root or slash on structural attacks, chordal motion between them."""
    pool = sorted({key for key in pitches if (role != 'piano' or key < KEYBOARD_SPLIT)
                   and (not structural or key % 12 == anchor_class)})
    if not pool:
        raise ValueError('BAND_BASS_REGISTER')
    return _pick(policy, 'band_bass', bar, (role, str(onset)), pool,
                 [abs(k-center) + 7 * (not structural and k % 12 == anchor_class) for k in pool])


def backing_line(policy, bar, answer):
    """Yield the foreground to the keyboard, quoting its contour at longer values."""
    span = sum(a.duration for a in answer)
    first, *_, last = (a for a in answer if a.rank_offset is not None)
    gestures = [('hold', span), ('echo', span / 2), ('release', span / 2)]
    if bar > 1 or policy.form == 'auto' and policy.selection_mode:
        gestures.append(('enter', span / 2))
    kind, length = _pick(policy, 'backing_voice', bar, 'gesture', gestures)
    start = replace(first, duration=length)
    if kind == 'hold':
        return (start,)
    rest = replace(first, duration=length, rank_offset=None, emphasis=False)
    tail = replace(last, duration=length)
    if kind == 'release':
        return start, rest
    if kind == 'enter':
        return rest, tail
    return start, tail


def keyboard_slots(policy, bar):
    """Allow the pianist to sustain while the electric bass moves."""
    from .strategy_materials import ORDINARY
    slots = []
    for h in chord_slots(policy):
        if h.bar != bar:
            continue
        options = [(h.duration,)]
        for left in (Fraction(1, 4), Fraction(3, 8), Fraction(1, 2)):
            right = h.duration - left
            if right >= Fraction(1, 8) and right in ORDINARY:
                options.append((left, right))
        durations = _pick(policy, 'keyboard', bar, str(h.onset), options,
                          [0 if len(d) == 1 else 6 for d in options])
        onset = h.onset
        for duration in durations:
            slots.append((onset, duration))
            onset += duration
    return tuple(slots)


def lead_marks(policy, density, part_ids, bars):
    """Select gestures on the actual wordless and keyboard lead statements.

    The material owner supplies rests and attacks in performance order.
    No new notes, tempo events or text slots arise from this decision.
    """
    from fractions import Fraction
    from .phrase_expression import choose_touch, occurrence_notation
    from .selection_law import draw, laws_for

    marks, marked = [], set()
    # Draw change points from across the form. Chronological
    # regions keep long exchanges bounded without cutting off the ending.
    entries = {i for i, (name, _) in enumerate(bars, 1)
               if i == 1 or name != bars[i-2][0]}
    exits = {i for i, (name, _) in enumerate(bars, 1)
             if i == len(bars) or name != bars[i][0]}
    sites = sorted(entries | exits)
    if len(sites) > 16:
        from .rule_sampling import choose
        first = {next(i for i in sites if bars[i-1][0] == name)
                 for name in ('voice_soprano', 'piano')}
        others = [i for i in sites if i not in first]
        sites = sorted(first | {choose(['lead_placement', policy.form_seed, n],
                others[n*len(others)//14:(n+1)*len(others)//14]) for n in range(14)})
    for bar in sites:
        speaker, atoms = bars[bar-1]
        start, end = bar in entries, bar in exits
        pulse = Fraction()
        attacks = []
        for atom in atoms:
            if atom.rank_offset is not None:
                attacks.append((pulse, atom.duration, atom.rank_offset))
            pulse += atom.duration
        if not attacks:
            continue
        def anchor(index):
            return dict(part_id=part_ids[speaker], voice_role=(
                'vocal_melody' if speaker == 'voice_soprano' else 'block_chord'),
                measure_index=bar, event_selector='pitched_attack', index=index)

        first, last = attacks[0], attacks[-1]
        pressure = ((last[2] > first[2]) - (last[2] < first[2])
                    + (last[1] < first[1]) - (last[1] > first[1])
                    + int(first[0] > 0) - int(last[0]+last[1] < pulse))
        key = ['phrase_inflection', policy.form_seed, speaker, bar]
        law, = laws_for(policy.selection_mode, policy.form_seed, 'band_inflection', ((bar,speaker),))
        ident = f'line_{bar}_'
        entry = speaker not in marked
        if start and (entry or draw(law, [*key, 'entry'], (False, True), costs=[0,2])):
            choice = draw(law, [*key,'level'], ('p','mp','mf','f'),
                          costs=[pressure*3,pressure,-pressure,-3*pressure])
            marks.append(dict(id=ident+'dynamic', target='dynamic:'+choice,
                              placement='below', anchors=[anchor(0)]))
            marked.add(speaker)
        if density == 'sparse':
            continue
        # Place the attack on a delayed entry, release or interior peak.
        if end or first[0]:
            index = max(range(len(attacks)), key=lambda j: (
                attacks[j][2], attacks[j][1], -j)) if pressure > 0 else len(attacks)-1
            onset, duration, _ = attacks[index]
            following = attacks[index+1][0] if index+1 < len(attacks) else pulse
            mark = choose_touch(law, [*key, 'peak'], duration, pressure,
                lifted=bool(index == 0 and first[0]), separated=following > onset+duration,
                available={'articulation:marcato','articulation:staccatissimo'})
            if mark:
                marks.append(dict(id=ident+'touch', target='articulation:'+mark, anchors=[anchor(index)]))
        # Never bridge a rest or a change of speaker. Two distinct fresh
        # attacks following any entry dynamic are needed for a local wedge.
        if not end or len(attacks) < 3 or last[0]-attacks[1][0] < Fraction(1,4):
            continue
        if any(a[0]+a[1] != b[0] for a,b in zip(attacks[1:],attacks[2:])):
            continue
        line = draw(law,[*key,'arc'],(None,'cres','dim'),costs=[0,-3*pressure,3*pressure])
        if line:
            marks.append(dict(id=ident+'arc',target='hairpin:'+line,attachment='span',
                placement='below',anchors=[anchor(1),anchor(len(attacks)-1)]))

    if marked != {'voice_soprano', 'piano'}:
        raise ValueError('BAND_PHRASE_RESPONSE_REQUIRED')
    return occurrence_notation(marks, len(bars))


def hat_gaps(policy, bar, density, size, backbeats, subdivision):
    """Open room in the upper groove without removing a kick or backbeat."""
    step = subdivision // 8
    options = [()]
    for i in range(1, size):
        if i in {beat * step for beat in backbeats} or i == size // 2:
            continue
        if density == 'sparse' and i not in (4, 5):
            continue
        options.append((i,))
    return _pick(policy, 'hat_space', bar, 'gap', options)


@lru_cache(maxsize=12)
def _pulse_words(units):
    """Every ordinary, individually writable subdivision of this beat."""
    if not units:
        return ((),)
    return tuple((head,*tail) for head in (1,2,3,4,6) if head<=units
                 for tail in _pulse_words(units-head))


def hat_trajectory(policy, density, bar, cells):
    """Derive the inner pulse from real lead attacks before making hits.

    The primary hit and every prescribed silence, snare, fill and kick are
    fixed. Only runs of ordinary hats can expand or contract. A complete
    beat pattern is drawn after choosing its attack count.
    """
    from .rhythm_section import band_line_materials, phrase_section
    if (not policy.selection_mode or policy.form != 'auto' or policy.melody_strategy != 'line_first'
            or density == 'sparse' or policy.phrase_activity == 'reduced'
            or bar % policy.fill_every_measures == 0 or phrase_section(policy,bar) in ('fill','break')):
        return cells
    from itertools import groupby, accumulate
    width = 6 if policy.groove == 'compound_backbeat' else 4
    player, line = band_line_materials(policy,density)[bar-1]
    foreground = {a*16 for a,c in zip(accumulate((n.duration for n in line),initial=Fraction()),line)
                  if c.rank_offset is not None}
    result = []
    last = None
    hats = ('closed_hi_hat',)
    for group, run in groupby(cells,key=lambda c: c[0]*16//width):
        pulse = tuple(run)
        start = width * group
        if (any(e[2] or e[4] for e in pulse) or any(e[3]!=hats for e in pulse[1:])
                or pulse[0][0]*16 != start or sum(e[1]*16 for e in pulse)!=width):
            result.extend(pulse)
            continue
        onset = pulse[0][0]
        packets = _pulse_words(width)
        # A dense phrase can recede here. Even a free draw keeps a
        # recognizable underlying pulse and the caller's density bounds.
        domain = (range(2,width+1) if density=='dense' else range(1,width//2+2))
        lengths = tuple(n for n in domain if any(len(w)==n for w in packets))
        internal = sum(start<t<start+width for t in foreground)
        aim = max(1, (width if density=='dense' else width//2+1) - internal)
        count = _pick(policy,'band_pulse',bar,(player,group,'count'),lengths,
                      [4*abs(n-aim)+2*int(last is not None and len(last)==n) for n in lengths])
        choices = tuple(w for w in packets if len(w)==count)
        def cost(w):
            overlap = sum(start+x in foreground for x in accumulate(w[:-1]))
            return (4*int(w==last) + 3*overlap + 2*int(len(set(w))==1)
                    + 5*sum(unit==3 and offset%2 for unit,offset in
                            zip(w,accumulate(w,initial=0))))
        last = _pick(policy,'band_pulse',bar,(player,group,'figure'),choices,list(map(cost,choices)))
        for k, n in enumerate(last):
            result.append((onset,Fraction(n,16),False,pulse[0][3] if k==0 else hats,False))
            onset += Fraction(n,16)
    return tuple(result)


def guitar_members(policy, density, bar, start, onsets):
    """The first grip fixes a chord, later notes can answer in subsets.

    The draw is by arity then by distinct lanes of that exact grip. The
    root/slash and connecting bass, chord identity and the speaker's line
    do not depend on the guitar's articulation. A bend is a separate owner.
    """
    from itertools import combinations, accumulate
    from .rhythm_section import band_line_materials
    full = (0,1,2)
    if not policy.selection_mode or policy.form!='auto' or policy.melody_strategy!='line_first':
        return (full,)*len(onsets)
    speaker, material = band_line_materials(policy,density)[bar-1]
    accents = {t for t,a in zip(accumulate((n.duration for n in material),initial=Fraction()),material)
               if a.rank_offset is not None}
    prior = []
    for at in onsets:
        if not prior:
            prior.append(full)
            continue
        address = (speaker, str(start), str(at))
        target = 1 if at in accents else 3 if speaker=='voice_soprano' else 2
        size = _pick(policy,'guitar_answer',bar,(*address,'size'),(1,2,3),
                     [4*abs(k-target)+6*int(len(prior[-1])==k) for k in (1,2,3)])
        choices = tuple(combinations(full,size))
        lane = _pick(policy,'guitar_answer',bar,(*address,'lanes'),choices,
                     [8*int(row==prior[-1])+3*sum(i in prior[-1] for i in row)
                      +4*int(len(prior)>=2 and row==prior[-2]) for row in choices])
        prior.append(lane)
    return tuple(prior)


def answer_pulse(policy, density, bar, role, cells):
    """Place at most one answering attack inside an existing pair.

    The unit of selection is a complete local displacement or the intact
    bar. Keep the speaker, all pulse anchors, rests, hit identities, bass,
    kick and fill fixed. The choice is made before events and strings exist.
    """
    from .rhythm_section import band_line_materials, phrase_section
    if (not policy.selection_mode or policy.form != 'auto' or policy.melody_strategy != 'line_first'
            or density == 'sparse' or policy.phrase_activity == 'reduced'
            or role not in ('guitar', 'kit_upper') or bar == 1
            or not bar % policy.fill_every_measures or phrase_section(policy, bar) in ('fill','break')):
        return cells
    pulse = Fraction(3,8) if policy.groove == 'compound_backbeat' else Fraction(1,4)
    speaker, material = band_line_materials(policy, density)[bar-1]
    accents = set()
    cursor = Fraction()
    for atom in material:
        if atom.rank_offset is not None:
            accents.add(cursor)
        cursor += atom.duration
    options = [None]
    costs = [1 if len(accents)<2 else 4]
    eighth = Fraction(1,8)
    for j,(first,last) in enumerate(zip(cells,cells[1:])):
        start = first[0]
        if (first[1]!=eighth or last[1]!=eighth or first[2] or last[2]
                or first[4] or last[4] or last[0]!=start+eighth
                or last[0]//pulse!=start//pulse
                or role=='kit_upper' and last[3] != ('closed_hi_hat',)):
            continue
        for length in (Fraction(1,16), Fraction(3,16)):
            options.append((j,length))
            # Answer around the foreground. Preserve a previously aligned
            # onset on the hats and allow the guitar to occupy the gap.
            aligned = last[0] in accents
            costs.append(5*int(start+length in accents)
                         + 3*int(aligned == (role=='kit_upper'))
                         + int((length<eighth) == (speaker=='piano')))
    if len(options)==1:
        return cells
    choice = _pick(policy,'offbeat_answer',bar,(speaker,role),options,costs)
    if choice is None:
        return cells
    j,length = choice
    a,b = cells[j:j+2]
    pair = ((a[0], length, *a[2:]), (a[0]+length, 2*eighth-length, *b[2:]))
    return cells[:j] + pair + cells[j+2:]
