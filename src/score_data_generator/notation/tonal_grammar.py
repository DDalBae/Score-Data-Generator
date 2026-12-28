"""Finite functional grammar over existing harmony, metric and spelled-pitch owners.

This module plans intervals before events. It never constructs a Score, renders,
reads task paths or changes an explicit harmony/key authority.
"""
from fractions import Fraction

POLICY = 'contextual-tonal-grammar-v1'
SAMPLER = 'rule-sampled-tonal-music-v1'
STYLES = ('tonal-instrumental-v1', 'guitar-pop-v1')
CADENCES = ('PAC', 'IAC', 'HC', 'deceptive', 'plagal')
# A half cadence needs a new dominant arrival. Its approach need not
# always be ii (IV in the reduced pop vocabulary). V–V is a prolongation.
CADENTIAL_MOTIONS = {
    'PAC': ((5, 1),), 'IAC': ((5, 1),), 'HC': ((2, 5), (4, 5), (1, 5), (6, 5)),
    'deceptive': ((5, 6),), 'plagal': ((4, 1),),
}
FUNCTIONS = {1: 'tonic', 2: 'predominant', 3: 'tonic_substitute',
             4: 'predominant', 5: 'dominant', 6: 'tonic_substitute', 7: 'dominant'}
TRANSITIONS = {1: (1, 2, 3, 4, 5, 6), 2: (2, 5, 7), 3: (3, 4, 6),
               4: (1, 2, 4, 5, 7), 5: (1, 5, 6), 6: (2, 4, 5, 6), 7: (1, 3)}


def degree_path(length, *, previous, terminal, select, transitions=TRANSITIONS):
    """Exact finite backward reachability shared by tonal and section owners."""
    if (type(length) is not int or not len(terminal) <= length <= 256
            or not terminal or any(d not in transitions for d in terminal)
            or any(b not in transitions[a] for a,b in zip(terminal,terminal[1:]))):
        raise ValueError('TONAL_GRAMMAR_PATH_DOMAIN')
    remaining = length-len(terminal)
    reachable = [{terminal[0]}]
    for _ in range(remaining):
        reachable.append({d for d in transitions if set(transitions[d]) & reachable[-1]})
    result=[]
    for position in range(remaining):
        left=remaining-position
        legal=tuple(d for d in transitions[previous] if d in reachable[left])
        if not legal:
            raise ValueError('NO_FEASIBLE_DOMAIN:tonal_phrase_goal')
        chosen=select(position,legal,previous)
        if chosen not in legal:
            raise ValueError('TONAL_GRAMMAR_SELECTED_EDGE')
        result.append(chosen);previous=chosen
    if terminal[0] not in transitions[previous]:
        raise ValueError('NO_FEASIBLE_DOMAIN:tonal_terminal_edge')
    return (*result,*terminal)


def selected(value):
    if not isinstance(value, dict):
        return False
    return value.get('policy', value).get('policy_id') in (SAMPLER,'rule-sampled-development-music-v1',
        'rule-sampled-advanced-tonal-music-v1', 'rule-sampled-varied-tonal-music-v1', 'rule-sampled-varied-tonal-music-v2','rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4')


def q(value):
    return [value.numerator, value.denominator]


def spelled_interval(a, b):
    """MIDI/absolute-diatonic/alter triples; retain compound distance and spelling."""
    chromatic, diatonic = b[0] - a[0], b[1] - a[1]
    direction = 1 if diatonic > 0 or diatonic == 0 and chromatic > 0 else -1 if diatonic < 0 or chromatic < 0 else 0
    generic = abs(diatonic) + 1
    simple = (generic - 1) % 7 + 1
    octaves = (generic - 1) // 7
    expected = (0, 2, 4, 5, 7, 9, 11)[simple - 1] + 12 * octaves
    delta = chromatic * (direction or 1) - expected
    if simple in (1, 4, 5):
        quality = 'P' if delta == 0 else 'A' * delta if delta > 0 else 'd' * -delta
    else:
        quality = 'M' if delta == 0 else 'm' if delta == -1 else 'A' * delta if delta > 0 else 'd' * (-delta - 1)
    return dict(generic=generic, simple=simple, semitones=chromatic,
                direction=direction, octaves=octaves, quality=quality)


def metric_groups(meter):
    meter = tuple(meter)
    if meter == (6, 8):
        return (Fraction(3, 8), Fraction(3, 8))
    if meter in ((3, 4), (4, 4)):
        return (Fraction(1, 4),) * meter[0]
    raise ValueError('TONAL_GRAMMAR_METRIC_SCOPE')


def harmonic_pace(count, grade, *, pick):
    """One harmonic rate over a run of real bars, regardless of form cuts.

    Its unit of choice is a length, then a rate. A voice with a separate
    authority (roll, held root or boundary) reserves its attacks afterwards.
    Callers supply their existing, addressed selection laws and metric cuts.
    """
    result = []
    previous = None
    while len(result) < count:
        start = len(result) + 1
        durations = tuple(range(1, min(5, count-start+1) + 1))
        span = pick(start, 'dwell', durations, [abs(n-3) for n in durations])
        rates = ('broad', 'accelerate', 'relax', 'moving') if span > 1 else ('broad','moving')
        rate = pick(start, 'pace', rates, [
            3*int(r==previous) + abs(grade - {'broad':1,'moving':5}.get(r,3))
            for r in rates])
        previous = rate
        for local in range(span):
            active = (rate == 'moving' or rate == 'accelerate' and 2*local >= span
                      or rate == 'relax' and 2*local < span)
            result.append((start, active))
    return tuple(result)


def _harmonic_clock(selection, count, groups):
    """Keep the exact split and cut addresses of the tonal score."""
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    cuts = tuple(sum(groups[:i], Fraction()) for i in range(1, len(groups)))
    laws = {}
    def pick(start, stage, choices, costs):
        if start not in laws:
            laws[start], = laws_for(mode_for(selection), selection['root_seed'],
                                     'harmonic_clock', (start,))
        return draw(laws[start], address(selection,'harmony',stage,start), choices,costs=costs)
    pace = harmonic_pace(count, int(selection['difficulty'][1]), pick=pick)
    costs = [abs(2*i-len(groups)) for i in range(1, len(groups))]
    return [(active, draw(laws[start], address(selection, 'harmony', 'metric_cut', m),
                          cuts, costs=costs)) for m,(start,active) in enumerate(pace,1)]


def _reachable_goals(purpose, final, count, previous, transitions):
    """One class per gesture, populated only with reachable approaches."""
    if count < 2:
        return {}
    if final and purpose == 'closure':
        domain = ('PAC','IAC','plagal')
    elif purpose == 'transition':
        domain = ('HC','deceptive','IAC')
    elif purpose == 'introduction':
        domain = ('HC','plagal','IAC')
    else:
        domain = CADENCES
    reachable = {previous}
    for _ in range(count-1):
        reachable = {n for d in reachable for n in transitions[d]}
    groups = {}
    for kind in domain:
        motions = tuple((a,b) for a,b in CADENTIAL_MOTIONS[kind]
                        if a in reachable and b in transitions[a])
        if motions:
            groups.setdefault(motions, []).append(kind)
    return groups


def _destination(selection, law, token, purpose, final, groups, history, past):
    """Neither PAC/IAC nor the number of approaches to V multiplies its mass."""
    from .rule_sampling import address
    from .selection_law import draw
    if not groups:
        raise ValueError('NO_FEASIBLE_DOMAIN:tonal_phrase_goal')
    def repetition(pair):
        return 6*int(bool(past) and past[-1][-2:]==pair) + 2*sum(m[-2:]==pair for m in past)
    def cost(motions):
        # Repeating HC with a fresh approach can serve a different gesture.
        repeat = min(repetition(pair) for pair in motions)
        pressure = motions[0][-1] != 1
        if final:
            return repeat + 4*int(pressure) + 2*int(motions[0]==(4,1))
        return repeat + 3*int(pressure != (purpose in ('exposition','transition','development','climax')))
    if final and purpose != 'closure':
        # A contrast, return or answer may serve as a hinge to more music.
        # Count *destinations*, not a binary closed/open flag. Previously
        # the dominant and deceptive arrival split a single vote while the
        # tonic had a vote to itself even for an unfinished answer.
        intents = tuple(dict.fromkeys(m[0][-1] for m in groups))
        preferred = {'return': 1, 'response': 5, 'contrast': 6}.get(purpose)
        arrival = draw(law, address(selection,'harmony','terminal_intent',token), intents,
                       costs=[int(d != preferred)*5 for d in intents])
        groups = {m: variants for m, variants in groups.items() if m[0][-1] == arrival}
    motions = draw(law, address(selection,'harmony','cadential_path',token),tuple(groups),
                   costs=[cost(m) for m in groups])
    pair = draw(law, address(selection,'harmony','cadential_approach',token), motions,
                costs=[repetition(p) + 2*int(p[0] not in (2,4)) for p in motions])
    kind = draw(law, address(selection,'harmony','cadential_soprano',token), groups[motions],
                costs=[3*int(k=='PAC' and not final) + 3*int(k=='IAC' and final)
                       + 2*int(bool(history) and history[-1]['kind']==k) for k in groups[motions]])
    return kind, pair


def _prepare_cadence(selection, law, token, count, previous, transitions, pair, past):
    """Reserve the preparatory function before filling the phrase prefix.

    A forward walk can leave only a repeated dominant as the last legal
    preparation. Give each reachable degree one vote independent of how
    many prefixes reach it. Keep a shared or short opening intact.
    """
    if count <= 3:
        return pair
    from .rule_sampling import address
    from .selection_law import draw
    reachable = {previous}
    for _ in range(count-2):
        reachable = {n for d in reachable for n in transitions[d]}
    domain = tuple(d for d in transitions if d in reachable and pair[0] in transitions[d])
    lead = draw(law, address(selection,'harmony','cadential_preparation',token), domain,
        costs=[5*int(d==pair[0]) + 3*int(pair[0]==5 and d not in (2,4))
               + 5*past.count((d,*pair)) for d in domain])
    return (lead, *pair)


def functional_plan(selection, sections, count, meter, voices=(), *, development=None, grammar=None):
    from .rule_sampling import address, choose
    from .music_development import movable_phrases
    from .selection_law import draw, laws_for, mode_for
    from .music_development import selected as development_selected, intent as development_intent
    if development is None and development_selected(selection):
        development=development_intent(selection,sections,voices)
    style = selection['sampling']['music_style']
    from .advanced_tonality import selected as advanced_selected, STYLES as ADVANCED_STYLES
    advanced=advanced_selected(selection)
    from .advanced_tonality import surface_windows
    surface=surface_windows(selection,sections,voices)
    pedal_bars={bar for r in surface if r['kind']=='pedal' for bar in range(r['start_measure'],r['start_measure']+3)}
    if style not in (ADVANCED_STYLES if advanced else STYLES):
        raise ValueError('TONAL_GRAMMAR_STYLE')
    pop=style=='guitar-pop-v1'
    transitions=({d:tuple(t for t in TRANSITIONS[d] if t in (1,4,5,6)) for d in (1,4,5,6)}
        if pop else TRANSITIONS)
    if (development or advanced) and not pop:
        # The mandatory vii root is the leading tone. The chosen iii arrival
        # has no tonic leaf, so that production cannot fulfill this profile.
        transitions={**transitions,7:(1,)}
    groups = metric_groups(meter)
    from .functional_dialogue import requested
    dialogue = requested(selection) is not None
    intervals, cadences = [], []
    from .music_development import evolving, flexible_boundaries
    adaptive = flexible_boundaries(selection)
    outline = (selection['sampling'].get('variety') or {}).get('form_scope') == 'outline'
    clock = _harmonic_clock(selection, count, groups) if evolving(selection) else None
    previous_motions = []
    overlap = False
    for index, section in enumerate(sections):
        purpose=development['sections'][index] if development else None
        first, length = section['start_measure'], section['measure_count']
        # A drawn formal outline requires a tonic close, but need not end
        # on V-I with a tonic soprano. First allocate the real time grid.
        open_close = (outline and index == len(sections)-1 and purpose is not None
                      and purpose['purpose'] == 'closure')
        kind = None
        if adaptive or open_close:
            law, = laws_for(mode_for(selection), selection['root_seed'], 'tonal_span', (section['section_id'],))
        join = 'cadence'
        if clock and index + 1 < len(sections):
            # A structural boundary need not interrupt harmonic motion.
            # A shared triad across this boundary reserves the next opening,
            # never a one-bar close or a selected chromatic production.
            joins = ['cadence', 'continue']
            if sections[index+1]['measure_count'] >= 2 and not advanced:
                joins.append('overlap')
            moving = purpose['purpose'] in ('development','transition','introduction','climax')
            join = draw(law, address(selection,'harmony','join',section['section_id']), joins,
                        costs=[5*int((j=='cadence') == moving) + 2*int(j=='overlap') for j in joins])
        if adaptive and not clock and not open_close:
            # Decide the goal before allocating its approach. A reply leaves
            # the dominant open, a return can turn back or delay resolution.
            name = purpose['purpose']
            options = {'response': ('HC',), 'closure': ('PAC',),
                       'return': ('PAC','IAC','plagal','deceptive'),
                       'transition': ('HC','deceptive')}.get(name, CADENCES)
            kind = draw(law, address(selection, 'harmony', 'phrase_destination', section['section_id']),
                        options, costs=[2 * int(bool(cadences) and cadences[-1]['kind'] == c)
                            + int(c == 'PAC' and name not in ('return','closure')) for c in options])
        # At most two changes per measure, including a two-group one-bar phrase.
        # Every cut is a real metric-group boundary. The 256-event owner stays bounded.
        grid = []
        for bar in range(first, first + length):
            if clock:
                split, cut = clock[bar-1]
                # Reserve a complete exchange at the opening. With only
                # two bars we need a separate approach after that exchange.
                if dialogue and bar == first and length > 1:
                    split = False
                if bar == first+length-1 and length <= 2 and join == 'cadence':
                    split = True
                if bar in pedal_bars:
                    split = False
                if split:
                    grid.extend(((bar, Fraction(0), cut), (bar, cut, Fraction(*meter)-cut)))
                else:
                    grid.append((bar, Fraction(0), Fraction(*meter)))
                continue
            split = bar == first + length - 1
            if not adaptive and not split:
                split = choose(address(selection, 'harmony', 'harmonic_rhythm', section['section_id'], bar),
                    (False, True), weights=(6-purpose['harmonic_activity'],purpose['harmonic_activity']) if purpose
                        else (3, int(selection['difficulty'][1])))
            if adaptive and bar < first + length - 1:
                pressure = purpose['harmonic_activity'] + int(kind in ('HC','deceptive'))
                split = draw(law, address(selection, 'harmony', 'approach_rate', section['section_id'], bar),
                             (False, True), weights=(7-pressure, pressure))
            if bar in pedal_bars:split=False
            cut = sum(groups[:max(1, len(groups)//2)], Fraction(0))
            if dialogue:
                # Leave room for a phrase across an unchanging harmony near
                # each opening. The hard cadence still owns the last interval.
                if bar == first and length > 1:
                    split = False
                if split:
                    cuts = tuple(sum(groups[:n], Fraction(0)) for n in range(1, len(groups)))
                    cut_law = laws_for(mode_for(selection), selection['root_seed'],
                        'dialogue_harmonic_rhythm', (section['section_id'],))[0]
                    cut = draw(cut_law, address(selection, 'harmony', 'dialogue_cut', bar),
                        cuts, costs=[abs(2*i - len(groups)) for i in range(1, len(groups))])
            starts = (Fraction(0), cut) if split else (Fraction(0),)
            for a, b in zip(starts, (*starts[1:], Fraction(*meter))):
                grid.append((bar, a, b-a))
        if not adaptive and not open_close:
            kind = choose(address(selection, 'harmony', 'cadence', section['section_id']),
                ('PAC', 'IAC') if index == len(sections)-1 else CADENCES,
                weights=(4, 1) if index == len(sections)-1 else (2, 2, 4, 2, 1))
        previous = 1 if not intervals else intervals[-1]['degree']
        if clock and join != 'cadence':
            kind = None
            terminal = ()
        elif clock or open_close:
            final = index == len(sections)-1
            def reachable():
                return _reachable_goals(purpose['purpose'], final, len(grid)-int(overlap),
                                        previous, transitions)
            goals = reachable()
            if overlap and not any(k!='HC' for variants in goals.values() for k in variants):
                # The previous harmony still owns the first slot. Reserve a
                # bridge on a real beat before the approach if needed, keeping
                # dialogue openings and sustained pedal windows intact.
                for j,(bar, onset, duration) in enumerate(grid):
                    if (bar not in pedal_bars and not (dialogue and bar == first)
                            and not onset and duration == Fraction(*meter)):
                        cut = clock[bar-1][1]
                        grid[j:j+1] = [(bar, onset, cut), (bar, cut, duration-cut)]
                        goals = reachable()
                        break
            kind, pair = _destination(selection, law, section['section_id'], purpose['purpose'],
                final, goals, cadences, previous_motions)
            terminal = _prepare_cadence(selection, law, section['section_id'], len(grid)-int(overlap),
                                        previous, transitions, pair, previous_motions)
        else:
            if purpose and purpose['purpose']=='response':kind='HC'
            elif purpose and purpose['purpose']=='closure':kind='PAC'
            # Fixed forms retain their original single approach.
            terminal = next(pair for pair in CADENTIAL_MOTIONS[kind] if pair[0] in transitions)
        # Exact backward reachability eliminates choices that cannot meet the
        # phrase's already selected goal; no last-minute progression overwrite.
        def next_degree_for_span(position, legal, prior):
            key = address(selection,'harmony','functional_degree',section['section_id'],position)
            if not adaptive and not open_close:
                return choose(key, legal, costs=[3*(d==prior) for d in legal])
            # Prefer a retained chord member across a quick change. In free
            # episodes every suffix-feasible next function is equally likely.
            # The initial virtual tonic limits the entry vocabulary. It is
            # neither a played chord nor an audible step into the first bar.
            if not intervals and not position:
                return draw(law, key, legal)
            quick = grid[position][2] < Fraction(*meter)
            return draw(law, key, legal, costs=[
                3 * (d == prior) + int(quick and (d-prior) % 7 in (1,6))
                + int(bool(terminal) and position == len(grid)-len(terminal)-1
                      and d == terminal[0]) for d in legal])
        if terminal:
            suffix = degree_path(len(grid)-int(overlap),previous=previous,terminal=terminal,
                                  transitions=transitions,
                                  select=lambda pos,legal,prev: next_degree_for_span(pos+int(overlap),legal,prev))
            degrees = (previous, *suffix) if overlap else suffix
        else:
            # No obligatory two-chord suffix. Preserve one legal continuation
            # into the following section, including a possible one-bar close.
            degrees = [previous] if overlap else []
            for pos in range(len(degrees),len(grid)):
                prior = degrees[-1] if degrees else previous
                legal = transitions[prior]
                if pos == len(grid)-1:
                    short_close = sections[index+1]['measure_count'] == 1
                    legal = tuple(d for d in legal if (not short_close or 5 in transitions[d])
                                  and (join != 'overlap' or d in transitions[d]))
                degrees.append(next_degree_for_span(pos, legal, prior))
        for position, ((bar, onset, duration), degree) in enumerate(zip(grid, degrees, strict=True)):
            next_degree = degrees[position+1] if position+1 < len(degrees) else None
            # Chordal sevenths require a declared next functional interval.
            # Root motion by fifth supplies a diatonic downward seventh target.
            seventh = bool(not (overlap and position==0) and (not pop or degree==5) and next_degree is not None
                and (next_degree == (degree+2) % 7+1 or degree==7 and next_degree==1)
                and draw(law if clock else 'context_weighted',
                         address(selection, 'harmony', 'seventh', section['section_id'], position),
                         (False, True), weights=(2, 3)))
            intervals.append(dict(harmony_ref='h'+str(len(intervals)+1), section_ref=section['section_id'],
                measure_index=bar, onset=q(onset), duration=q(duration), degree=degree, seventh=seventh,
                function=FUNCTIONS[degree], production='prolongation' if (
                    position and degree==degrees[position-1] or overlap and position==0)
                    else 'cadential' if kind and position >= len(grid)-2 else 'functional_transition'))
        if kind:
            previous_motions.append(terminal)
            cadences.append(dict(section_ref=section['section_id'], kind=kind,
                from_harmony=intervals[-2]['harmony_ref'], to_harmony=intervals[-1]['harmony_ref']))
        overlap = join == 'overlap'
    if len(intervals) > 256 or sum(Fraction(*r['duration']) for r in intervals) != count*Fraction(*meter):
        raise ValueError('TONAL_GRAMMAR_INTERVAL_BOUND_OR_CLOSURE')
    suspensions=[]
    primary=next((v for v,r in voices if r=='melody'),None)
    possible=prepared_suspension_candidates(intervals,cadences,development=bool(development))
    # A fourth must fall by a semitone or tone in *every* phrase form.
    # A clock changes the sites, never the spelling of the preparation.
    if grammar:
        possible = [(a,b) for a,b in possible if suspension_step(a,b,grammar)]
    possible = [(a,b) for a,b in possible if suspension_capacity(selection,b,cadences,meter)]
    if primary and style=='tonal-instrumental-v1' and possible:
        if movable_phrases(selection) and dialogue:
            # A preparation consumes two bars of the donor. Keep an opening
            # for every linked statement if a legal suspension permits it.
            possible = _preserve_exchanges(possible, sections, development, intervals, meter)
        a,b=choose(address(selection,'harmony','prepared_suspension'),possible)
        from .rule_music import roll_measure
        roll = roll_measure(selection)
        if b['measure_index'] == roll:
            # The roll reserves the first fresh attack of this bar. A tied
            # suspension arrival would make the occurrence owner skip that
            # ungrouped carrier and select a later, possibly beamed attack.
            # Keep an already compatible preference and the harmonic plan;
            # resolve only this competing automatic intent before any events.
            feasible = [pair for pair in possible if pair[1]['measure_index'] != roll]
            if feasible:
                a,b=choose(address(selection,'harmony','prepared_suspension'),feasible)
            # A unique preparation owns its tied arrival. In this case the
            # movable roll is placed on a fresh beat by rule_music.plan.
        suspensions.append(dict(voice_id=primary,from_measure=a['measure_index'],
            from_harmony=a['harmony_ref'],to_harmony=b['harmony_ref']))
    result=dict(policy_id=POLICY, style=style, intervals=intervals, cadences=cadences,suspensions=suspensions)
    if advanced:
        from .advanced_tonality import plan
        return plan(selection,result,surface=surface)
    return result


def _preserve_exchanges(pairs, sections, development, intervals, meter):
    whole = {h['measure_index'] for h in intervals if Fraction(*h['duration']) == Fraction(*meter)}
    windows = {s['section_id']: whole.intersection(range(s['start_measure'],
               s['start_measure'] + s['measure_count'] - 1)) for s in sections}
    obligations = [(p['reference'], p['section_id']) for p in development['sections']
                   if p['purpose'] in ('response', 'return') and p['reference']]
    def intact(pair):
        occupied = {h['measure_index'] for h in pair}
        available = {key for key, bars in windows.items() if bars - occupied}
        return sum(a in available and b in available for a, b in obligations), len(available)
    best = max(map(intact, pairs))
    return [pair for pair in pairs if intact(pair) == best]


def suspension_step(preparation, arrival, grammar):
    """A diatonic fourth can descend an augmented second in minor.

    Compare the two vertical spellings before reserving a tie. Interval size
    is invariant under transposition within this single-key functional plan.
    Actual register, held key and direction are still checked at allocation.
    """
    mode = grammar.get('mode','major')
    minor = grammar.get('minor_policy','natural')
    third = 28 + (5 if mode == 'minor' else 0) + arrival['degree'] - 1 + 2
    def member(diatonic, chord):
        collection = 'harmonic' if mode == 'minor' and (
            chord['degree'] in (5,7) or minor != 'natural') else minor
        return scale_spell(diatonic, 0, mode, collection)[0]
    return member(third+1, preparation) - member(third, arrival) in (1,2)


def needs_departure(arrival, cadences, meter):
    """The third of V must leave before an IAC which cannot take the tonic."""
    return (arrival['degree'] == 5 and arrival['onset'] == [0, 1]
            and Fraction(*arrival['duration']) == metric_groups(meter)[0]
            and any(c['kind'] in ('IAC', 'modal_IAC') and
                    c['from_harmony'] == arrival['harmony_ref'] for c in cadences))


def suspension_capacity(selection, arrival, cadences, meter):
    """Reject a site before the draw if hold, resolution and exit cannot fit."""
    from .music_development import sentence_selected
    from .rule_sampling import RHYTHM_LIMITS
    if not sentence_selected(selection) or not needs_departure(arrival, cadences, meter):
        return True
    return Fraction(*arrival['duration']) * RHYTHM_LIMITS[int(selection['difficulty'][1])-1] >= 3


def prepared_suspension_candidates(intervals, cadences, *, development):
    """Existing ordered structural candidates, before an optional range filter."""
    destinations={c['to_harmony'] for c in cadences}
    possible=[]
    for a,b in zip(intervals,intervals[1:]):
        fourth=(b['degree']+2)%7+1
        old={(a['degree']+d-1)%7+1 for d in (0,2,4)}
        if (a['measure_index']+1==b['measure_index'] and b['onset']==[0,1]
                and b['harmony_ref'] not in destinations and fourth in old
                and (not development or a['harmony_ref'] not in destinations)
                and not a['seventh'] and a['degree']!=7 and a['degree']!=b['degree']):
            possible.append((a,b))
    return possible


def scale_spell(diatonic, fifths, mode, minor, ascending=True):
    """Portable equivalent of existing scale spelling; absolute diatonic index."""
    from .voicing import pitch
    step = 'cdefgab'[diatonic % 7]
    order = 'fcgdaeb' if fifths > 0 else 'beadgcf'
    alter = (1 if fifths > 0 else -1) if step in order[:abs(fifths)] else 0
    tonic = (4*fifths + (5 if mode == 'minor' else 0)) % 7
    degree = (diatonic-tonic) % 7+1
    if mode == 'minor' and (minor == 'harmonic' and degree == 7 or minor == 'melodic' and ascending and degree in (6, 7)):
        alter += 1
    return pitch(step, diatonic//7, alter)


def diatonic_recipe(degree, *, fifths, mode, minor, seventh=False):
    """Triad/seventh spelled from the active scale; functional V/vii raise 7.

    Melodic minor's directional 6/7 governs melody, not every vertical chord.
    Its functional harmony uses the harmonic minor collection explicitly.
    """
    from .structured_harmony import BASE_DEGREES
    tonic = (4*fifths + (5 if mode == 'minor' else 0)) % 7
    root_dia = 28 + tonic + degree-1
    harmony_minor = 'harmonic' if mode == 'minor' and (degree in (5, 7) or minor != 'natural') else minor
    tones = [scale_spell(root_dia+i, fifths, mode, harmony_minor) for i in ((0, 2, 4, 6) if seventh else (0, 2, 4))]
    signature = tuple((1+2*i, p[0]-tones[0][0]) for i, p in enumerate(tones))
    quality = next((name for name, values in BASE_DEGREES.items() if tuple(values) == signature), None)
    if quality is None:
        # Harmonic-minor III+ is present; i(maj7) uses the existing absolute
        # alter convention instead of substituting a different sonority.
        if signature == ((1, 0), (3, 3), (5, 7), (7, 11)):
            recipe = dict(kind='chord', quality='minor7', degrees=[dict(operation='alter', degree=7, alteration=0)])
        elif signature == ((1, 0), (3, 4), (5, 8), (7, 11)):
            recipe = dict(kind='chord', quality='augmented', degrees=[dict(operation='add', degree=7, alteration=0)])
        else:
            raise ValueError('TONAL_GRAMMAR_DIATONIC_RECIPE_UNSUPPORTED')
    else:
        recipe = dict(kind='chord', quality=quality, degrees=[])
    # Timeline roots use the active scale owner. Apply only the difference.
    nominal = scale_spell(root_dia, fifths, mode, minor)
    return recipe, tones[0][2]-nominal[2]


def harmony_policy(theory, music, *, display, development=False):
    from .harmony_timeline import normalize
    grammar = music.get('grammar', {})
    fifths = music.get('concert_fifths', [0])[0]
    advanced=theory.get('policy_id')=='advanced-contextual-tonal-grammar-v1'
    if grammar.get('key_changes') and not advanced:
        raise ValueError('TONAL_GRAMMAR_KEY_CHANGE_REQUIRES_DEVELOPMENT')
    mode, minor = grammar.get('mode', 'major'), grammar.get('minor_policy', 'natural')
    if advanced:
        from .advanced_tonality import key_context,active_key
        initial,changes=key_context(theory,music)
    symbols, events = [], []
    for row in theory['intervals']:
        if advanced:fifths,mode,minor=active_key(initial,changes,row['measure_index'])
        bass_degree=1
        if advanced:
            from .advanced_tonality import recipe as advanced_recipe
            recipe,alteration,bass_degree=advanced_recipe(row,fifths=fifths,mode=mode,minor=minor)
        else:
            recipe, alteration = diatonic_recipe(row['degree'], fifths=fifths, mode=mode, minor=minor, seventh=row['seventh'])
        if recipe not in symbols:
            symbols.append(recipe)
        octave=2 if theory['style']=='guitar-pop-v1' or music.get('polyphony') else 3
        if theory['style']=='strict-four-part-v1':
            from .voicing import pitch
            root=scale_spell((4*fifths+(5 if mode=='minor' else 0))%7+row['degree']-1,fifths,mode,minor)
            legal=[o for o in range(2,5) if 43<=pitch('cdefgab'[root[1]%7],o,root[2]+alteration)[0]<=55]
            if not legal:raise ValueError('NO_FEASIBLE_DOMAIN:strict_structural_bass')
            octave=min(legal,key=lambda o:(abs(pitch('cdefgab'[root[1]%7],o,root[2]+alteration)[0]-48),o))
        if development:
            # The automatic request has not specified an absolute bass yet.
            # Select its octave inside every actual bass instrument before
            # register windows and events are built. Never correct a saved pitch.
            declared=music.get('instrumentation')
            if declared is not None:
                from .instrumentation import normalize_declaration
                declared=normalize_declaration(declared)
            bass_parts=[p for p in (declared or {}).get('parts',[]) if p['role']=='bass']
            if bass_parts:
                from .voicing import pitch
                bounds=[p['sounding_range'] for p in bass_parts]
                root=scale_spell((4*fifths+(5 if mode=='minor' else 0))%7+row['degree']-1,fifths,mode,minor)
                legal=[o for o in range(2,6) if all(lo<=
                    pitch('cdefgab'[root[1]%7],o,root[2]+alteration)[0]<=hi for lo,hi in bounds)]
                if not legal:raise ValueError('NO_FEASIBLE_DOMAIN:development_structural_bass')
                octave=legal[0]
        events.append(dict(event_id=row['harmony_ref'], measure_index=row['measure_index'],
            onset=row['onset'], duration=row['duration'], root_degree=row['degree'], root_alter=alteration,
            recipe_ref=symbols.index(recipe), bass=dict(degree=bass_degree,octave=octave)))
    return normalize(dict(policy_id='structured-harmony-timeline-v1', symbols=symbols, events=events,
        display=display, suffix_convention='letters', slash_bass=False))


def mobile_support(row):
    """Can an inner lane choose chord degrees without a reserved attack?"""
    return row['phrase_role'] in ('lead', 'counterline', 'moving_inner')


def _support_lines(role_plan, voices, events):
    """Resolve movement on the actual chord clock, including quiet responses.

    A delayed pair or a coverage entry needs a choice of *degrees* too.
    Pinning both inner voices to motivic background notes can make the
    third of a triad impossible even with several registered attacks.
    Preserve the other lane's stable tone when a player already moves.
    """
    from .music_development import interlocking
    from .phrase_flow import PAIR_ENTRIES
    parts = [v for v, role in voices if role == 'support']
    if not role_plan or len(parts) < 2:
        return set()
    bars = {(b['voice_id'], b['measure_index']):b for b in role_plan['bars']}
    flexible = interlocking(role_plan)
    groups = metric_groups(role_plan['meter']) if flexible else ()
    active = set()
    for h in events:
        m, ref = h['measure_index'], h['event_id']
        available = []
        for v in parts:
            row = bars[v, m]
            if mobile_support(row):
                active.add((v, ref))
            if not flexible or row['activity'] == 'silence':
                continue
            entries = row['development'].get('entry_plan', ())
            if entries and entries[0] == 'sustain':
                continue
            t = Fraction(*h['onset'])
            end = t + Fraction(*h['duration'])
            if any(mode in (*PAIR_ENTRIES, 'cover') and t <= sum(groups[:j], Fraction()) < end
                   for j, mode in enumerate(entries)):
                active.add((v, ref))
            available.append(v)
        if available and not any((v, ref) in active for v in available):
            # Choose a non-held background part only when no other inner
            # attack has a degree choice at this harmonic interval.
            v = min(available, key=lambda v: (
                bars[v, m]['phrase_role'] == 'held_inner',
                -sum(bars[v, m]['development'].get('pulse_contour', ()))))
            active.add((v, ref))
    return active


def _background_domain(allowed, tones, h, theory, music, span, bass_spans):
    """Check the automatic singleton before reserving a background degree.

    A role need not belong to the lowest or highest instrument. An octave
    offered in the automatic bass's full concert domain is a lower bound.
    The timed register and voice graph must still satisfy all actual notes.
    """
    if not bass_spans or not h.get('bass') or h['bass']['degree'] != 1:
        return allowed
    from .advanced_tonality import key_context, active_key
    fifths, mode, minor = active_key(*key_context(theory or {}, music), h['measure_index'])
    tonic = (4*fifths + (5 if mode=='minor' else 0)) % 7
    root = scale_spell(tonic + h['root_degree'] - 1, fifths, mode, minor)[0] + h['root_alter']
    floor = max(low + (root-low) % 12 for low,_ in bass_spans)
    lo,hi = span
    lo = max(lo, floor+1)
    return [d for d in allowed if lo + (root+tones[d]-lo) % 12 <= hi]


def voicing_policy(harmony, voices, ranges, *, algorithm=None, voice_ranges=None, development=None, form=None, theory=None, role_plan=None, joint=False, auto_context=None):
    """Plan independent ordered accompaniment lanes before pitch selection.

    Three upper tones plus the separate structural bass. In a seventh chord
    the fifth is optional; root/third/seventh are mandatory in this profile.
    """
    from .constrained_voicing import POLICY as VP, TONAL_ALGORITHM, normalize as normalized
    from .structured_harmony import recipe_tones
    from .advanced_tonality import strict as is_strict
    strict=is_strict(theory)
    if theory is not None:
        from .constrained_voicing import ADVANCED_ALGORITHM,STRICT_ALGORITHM
        algorithm=STRICT_ALGORITHM if theory['style']=='strict-four-part-v1' else ADVANCED_ALGORITHM
    applied_targets = {r['advanced']['target_harmony']: r['harmony_ref']
                       for r in (theory or {}).get('intervals', ())
                       if r.get('advanced', {}).get('kind') in ('applied_V', 'applied_V7')}
    moving_lines = _support_lines(role_plan, voices, harmony['events']) if development else set()
    bass_spans = [voice_ranges[v] for v,role in voices if role=='bass' and v in (voice_ranges or {})]
    slots=[]
    for voice_index,(voice,role) in enumerate(voices):
        if role in (('bass','rhythm') if strict else ('melody','bass','rhythm')):
            continue
        for h in harmony['events']:
            recipe=harmony['symbols'][h['recipe_ref']]
            if recipe['kind']=='no_chord':
                continue
            tones=dict(recipe_tones(recipe,policy_id=harmony['policy_id']))
            degrees=(1,3,7 if 7 in tones else 5) if role=='broken_chord' else (1,)
            if theory is not None and role=='broken_chord':
                from .advanced_tonality import upper_degrees,tendency_arrival
                row=next(r for r in theory['intervals'] if r['harmony_ref']==h['event_id'])
                degrees=upper_degrees(row,recipe)
                arrival=tendency_arrival(theory,h['event_id'])
                if arrival:degrees=(1,3,1) if arrival=='applied_vii_dim' else (1,3,5)
            else:arrival=None
            options=sorted(tones)
            if strict:
                degrees=(1,3) if role=='broken_chord' else (1,)
            if development and role=='support' and sum(r=='support' for _,r in voices)>1:
                section=next(s for s in form['sections'] if s['start_measure']<=h['measure_index']<s['start_measure']+s['measure_count'])
                purpose=next(p for p in development['sections'] if p['section_id']==section['section_id'])
                moving_role = (voice, h['event_id']) in moving_lines
                if purpose['lead_voice']!=voice and not moving_role:
                    # Background lanes realize a declared consonant degree,
                    # while the responding lead owns the full chord domain.
                    # Do this before the finite pitch graph, never prune states.
                    allowed=[d for d in options if d!=7 and not (
                        h['root_degree']==5 and d==3 or h['root_degree']==7 and d==1)]
                    if (joint and not strict and auto_context is not None
                            and voice in (voice_ranges or {})):
                        allowed = _background_domain(allowed, tones, h, theory, auto_context,
                                                     voice_ranges[voice], bass_spans)
                        if not allowed:
                            raise ValueError('NO_FEASIBLE_DOMAIN:background_above_bass')
                    material=form['motives']['develop_'+section['section_id']]
                    ordinal=h['measure_index']-section['start_measure']
                    options=[allowed[(material[ordinal%len(material)]+voice_index)%len(allowed)]]
                    # The third of an applied dominant is the leading
                    # tone of its declared destination. Do not reserve
                    # another unrelated singleton for the same support.
                    # The graph still requires a spelled rising step at
                    # the actual attack, within the selected register.
                    if (joint and not strict and slots and slots[-1]['voice_id']==voice
                            and slots[-1]['harmony_ref']==applied_targets.get(h['event_id'])
                            and slots[-1]['degree_options']==[3] and 1 in tones):
                        options=[1]
            lanes=['lane_'+str(i+1) for i in range(len(degrees))]
            if len(degrees)==2:lanes=['lane_1','lane_3']
            if strict:lanes=['T','A'] if role=='broken_chord' else ['S']
            doubled=arrival=='applied_vii_dim'
            slots.append(dict(voice_id=voice,harmony_ref=h['event_id'],placement='open' if doubled else 'close' if len(degrees)==3 else 'inner_pair' if len(degrees)==2 else 'single',
                occurrences=[dict(lane_id='degree_'+str(d)+('_'+str(i) if doubled else ''),degree=d,
                    octave_offset=1 if doubled and i==2 else 0) for i,d in enumerate(degrees)],
                lane_order=lanes,required_degrees=sorted(set(degrees)) if role=='broken_chord' and not strict else [],register=(voice_ranges or {}).get(voice,ranges[role]),
                **({'degree_options':options} if role!='broken_chord' or strict else {})))
            if joint and not strict and role=='broken_chord' and theory is None:
                # Allocate defining tones across the real harmonic interval,
                # including its frozen melody and structural bass. Resolution
                # remains a same-lane obligation; no emitted pitch is repaired.
                from itertools import combinations
                slots[-1].update(degree_allocations=[list(ds) for ds in combinations(sorted(tones),len(degrees))],
                    placement_options=['close','drop2'],coverage_scope='harmonic_interval',required_degrees=[])
    return normalized(dict(policy_id=VP,algorithm=algorithm or TONAL_ALGORITHM,principal={},slots=slots,
        passing=dict(policy_id='anchored-passing-bass-v1',windows=[])),harmony)


def tone_map(harmony):
    """Spelled sounding chord tones as (letter, alteration) -> degree."""
    recipe=harmony['recipe']
    key=(recipe['kind'],recipe.get('quality'),tuple((v['operation'],v['degree'],v['alteration'])
        for v in recipe.get('degrees',[])))
    return dict(_tone_items(harmony['root_step'],harmony['root_alter'],key))


from functools import lru_cache


@lru_cache(maxsize=1024)
def _tone_items(step, alteration, recipe_key):
    """Only immutable pure spelling results; never a cached validation claim."""
    from .voicing import pitch
    root=pitch(step,4,alteration)
    from .structured_harmony import recipe_tones
    kind,quality,operations=recipe_key
    recipe=dict(kind=kind,quality=quality,degrees=[dict(operation=o,degree=d,alteration=a) for o,d,a in operations])
    values=recipe_tones(recipe,policy_id='structured-harmony-timeline-v1')
    result={}
    for degree,semitones in values:
        dia=root[1]+degree-1; natural=pitch('cdefgab'[dia%7],dia//7,0)
        result[dia%7,root[0]+semitones-natural[0]]=degree
    return tuple(result.items())


def resolution_valid(previous, current, before, after):
    """Hard tendency contract for the selected instrumental style only.

    Rearticulation in the same interval is not a resolution. Across a rest,
    the last actual lane pitch and its harmonic authority remain in the DP.
    """
    from .advanced_tonality import tendency
    verdict=tendency(previous,current,before,after)
    if verdict is not None:return verdict
    if before['harmony_id']==after['harmony_id'] or all(before[k]==after[k] for k in ('root_step','root_alter','recipe')):
        return True
    degree=tone_map(before).get((previous[1]%7,previous[2]))
    delta=current[1]-previous[1]
    if degree==7 and not (delta==-1 and -2<=current[0]-previous[0]<=-1):
        return False
    if before['function']=='dominant':
        leading=(before['degree']==5 and degree==3 or before['degree']==7 and degree==1)
        if leading and not (delta==1 and 1<=current[0]-previous[0]<=2):
            return False
    return True


def harmonic_context(theory, harmonies, harmony, *, selection=None):
    """Bind public references to the existing realized harmony IDs."""
    rows = theory['intervals']
    if len(rows) != len(harmonies) or len(rows) != len(harmony['events']):
        raise ValueError('TONAL_HARMONIC_CONTEXT_COUNT')
    result={}
    for row,h,declared in zip(rows,harmonies,harmony['events'],strict=True):
        if row['harmony_ref'] != declared['event_id']:
            raise ValueError('TONAL_HARMONIC_CONTEXT_REFERENCE')
        if any(row[k] != declared[k] for k in ('measure_index','onset','duration')) or row['degree'] != declared['root_degree']:
            raise ValueError('TONAL_HARMONIC_CONTEXT_TIME_OR_DEGREE')
        result[h['harmony_id']]={**row,**h,'recipe':harmony['symbols'][declared['recipe_ref']]}
        from .selection_law import mode_for
        if mode_for(selection) is not None:
            result[h['harmony_id']]['coverage_scope']='harmonic_interval'
        if (selection or {}).get('policy', selection or {}).get('policy_id') == 'rule-sampled-varied-tonal-music-v4':
            result[h['harmony_id']]['resolution_policy'] = 'functional-prolongation-v1'
        if theory.get('policy_id')=='advanced-contextual-tonal-grammar-v1':
            result[h['harmony_id']]['functional_scope']=theory['policy_id']
            from .advanced_tonality import tendency_arrival
            arrival=tendency_arrival(theory,row['harmony_ref'])
            if arrival:result[h['harmony_id']]['tendency_arrival']=arrival
    modulation=theory.get('modulation')
    if modulation and modulation['kind'].startswith('enharmonic_'):
        before=next(c for c in result.values() if c['harmony_ref']==modulation['before_harmony'])
        before['reinterpret_to']=modulation['after_harmony']
    return result


def nonchord_domain(row, kind, following):
    """Actual spelled candidates; a new harmony ID alone gives no new tone."""
    from .voicing import pitch
    h=row['harmony'];state=row['state']
    from .advanced_tonality import collection_pitch
    possible={(collection_pitch(d,h['collection'],state['concert_key_fifths'],state['key_mode'],state['minor_policy'])
        if h.get('collection') else scale_spell(d,state['concert_key_fifths'],state['key_mode'],state['minor_policy'],a))
        for d in range(7,63) for a in (False,True)}
    domain=tuple(sorted(p for p in possible if row['low']<=p[0]<=row['high']
        and (p[1]%7,p[2]) not in tone_map(h)))
    if kind=='anticipation':
        next_tones=tone_map(following['harmony'])
        domain=tuple(p for p in domain if (p[1]%7,p[2]) in next_tones)
    if kind=='suspension':
        root=pitch(h['root_step'],4,h['root_alter'])
        domain=tuple(p for p in domain if (p[1]-root[1])%7==3)
    if kind=='retardation':
        root=pitch(h['root_step'],4,h['root_alter'])
        domain=tuple(p for p in domain if (p[1]-root[1])%7==6)
    return domain


def melody_domains(rows, theory):
    """Finite actual harmonic tones and phrase arrivals, before events exist."""
    from .voicing import pitch
    goals={c['to_harmony']:c['kind'] for c in theory['cadences']}
    by_h={}
    for index,row in enumerate(rows):
        by_h.setdefault(row['harmony']['harmony_ref'],[]).append(index)
    domains=[]
    for index,row in enumerate(rows):
        h=row['harmony']; tones=tone_map(h); target=goals.get(h['harmony_ref'])
        if h.get('advanced',{}).get('kind')=='augmented_dominant7':
            tones={k:d for k,d in tones.items() if d==7}
        if h.get('tendency_arrival'):
            # Inner lanes realize the arrival triad. A seventh belongs to the
            # actual melody; the doubled-root leading triad also needs its fifth.
            needed=7 if 7 in tones.values() else 5 if h['tendency_arrival']=='applied_vii_dim' else None
            if needed is not None:tones={k:d for k,d in tones.items() if d==needed}
        if target and index in (by_h[h['harmony_ref']][0],by_h[h['harmony_ref']][-1]):
            degrees=(3,5) if target in ('IAC','modal_IAC') else (3,) if target in ('deceptive','modal_deceptive') else (1,)
            tones={k:d for k,d in tones.items() if d in degrees}
            if index==by_h[h['harmony_ref']][0] and row['onset']!=Fraction(*h['onset']):
                raise ValueError('TONAL_CADENCE_ARRIVAL_ATTACK_MISSING')
        if row.get('nonchord'):
            domain=nonchord_domain(row,row['nonchord'],rows[index+1])
        else:
            domain=tuple(sorted(pitch('cdefgab'[step],octave,alter)
                for (step,alter) in tones for octave in range(1,9)
                if row['low']<=pitch('cdefgab'[step],octave,alter)[0]<=row['high']))
        if not domain:
            raise ValueError('TONAL_MELODY_EMPTY_DOMAIN', dict(index=index,
                harmony=h, role=row.get('nonchord'), window=(row['low'],row['high']),
                state=row['state']))
        domains.append(domain)
    return tuple(domains)


def interior_step(previous, current):
    return previous is not None and 1 <= abs(current[0] - previous[0]) <= 7


def melody_edge(previous, current, before, row, ancestor=None):
    """No widening, clipping or fallback: invalid edges are absent."""
    if 'register_contact' in row and current[0] > row['register_contact']:
        return None
    if previous is not None:
        if ('surface_direction' in row
                and not 1 <= row['surface_direction'] * (current[0] - previous[0]) <= 7):
            return None
        if row.get('move_inside_chord') and not interior_step(previous, current):
            return None
        if 'material_step' in row and current[0]-previous[0]!=row['material_step']:
            return None
        if 'connected_span' in row and abs(current[0]-previous[0]) > row['connected_span']:
            return None
        if row.get('nonchord') in ('suspension','retardation','pedal') and current!=previous:return None
        if before.get('nonchord')=='suspension' and not (current[1]-previous[1]==-1 and -2<=current[0]-previous[0]<=-1):return None
        if before.get('nonchord')=='retardation' and not (current[1]-previous[1]==1 and 1<=current[0]-previous[0]<=2):return None
        if before.get('nonchord')=='pedal' and current!=previous:return None
        if row.get('nonchord'):
            state=row['state']
            if 'scalar_direction' in row and current[1]-previous[1] != row['scalar_direction']:
                return None
            if row['nonchord'] in ('passing','neighbor') and current!=scale_spell(current[1],
                    state['concert_key_fifths'],state['key_mode'],state['minor_policy'],current[1]>previous[1]):
                return None
            degree=tone_map(before['harmony']).get((previous[1]%7,previous[2]))
            if row['nonchord']!='retardation' and (degree==7 or before['harmony']['function']=='dominant' and (
                    before['harmony']['degree']==5 and degree==3 or before['harmony']['degree']==7 and degree==1)):
                return None
            if row['nonchord']=='appoggiatura' and not (abs(current[1]-previous[1])>=2 and abs(current[0]-previous[0])>=3):return None
            if row['nonchord']=='escape' and not (abs(current[1]-previous[1])==1 and 1<=abs(current[0]-previous[0])<=2):return None
            if row['nonchord'] in ('passing','neighbor') and not (
                    abs(current[1]-previous[1])==1 and 1<=abs(current[0]-previous[0])<=2):
                return None
        if before.get('nonchord') in ('passing','neighbor'):
            if ancestor is None:return None
            if before['nonchord']=='neighbor' and current!=ancestor:return None
            if before['nonchord']=='passing' and not (current[1]-previous[1]==previous[1]-ancestor[1]
                    and abs(current[1]-previous[1])==1 and 1<=abs(current[0]-previous[0])<=2):return None
        if before.get('nonchord')=='anticipation' and current!=previous:return None
        if before.get('nonchord') in ('appoggiatura','escape'):
            if ancestor is None:return None
            incoming=previous[1]-ancestor[1];outgoing=current[1]-previous[1]
            if incoming*outgoing>=0:return None
            if before['nonchord']=='appoggiatura' and not (abs(outgoing)==1 and 1<=abs(current[0]-previous[0])<=2):return None
            if before['nonchord']=='escape' and not (abs(outgoing)>=2 and abs(current[0]-previous[0])>=3):return None
        delayed=row.get('nonchord')=='retardation' and current==previous
        if abs(current[0]-previous[0])>12 or not delayed and not resolution_valid(previous,current,before['harmony'],row['harmony']):
            return None
        motion=2*abs(current[0]-previous[0])+3*abs(current[1]-previous[1])+6*(current==previous)
    else:
        motion=0
    if 'exposed_register_cost' in row:
        motion += row['exposed_register_cost'][current[0] - row['low']]
    # The motif is a contour/degree preference in this explicit new owner;
    # historical sectional-form exact motif realization is unchanged.
    target=row['target']
    if 'development_section' in row:
        from .music_development import motive_cost
        return motion+abs(current[0]-row['center'])+motive_cost(current,target,previous,row['motive_delta'])
    return motion+abs(current[0]-row['center'])+3*abs((current[1]-target+3)%7-3)


def reserve_prepared_nonchords(rows, selection, voice):
    """Shared exact preparation/hold/resolution reservation on actual attacks."""
    used=set()
    for declaration in selection['theory']['suspensions']:
        if declaration['voice_id']!=voice:continue
        index=next((i for i,r in enumerate(rows) if r['harmony']['harmony_ref']==declaration['to_harmony']),None)
        if index is None or not 0<index<len(rows)-1:
            raise ValueError('TONAL_SUSPENSION_ATTACKS_MISSING')
        a,b,c=rows[index-1:index+2]
        if (a['harmony']['harmony_ref']!=declaration['from_harmony'] or b['onset']!=0
                or b['time']!=a['time']+a['duration'] or c['time']!=b['time']+b['duration']
                or b['harmony']['harmony_id']!=c['harmony']['harmony_id']):
            raise ValueError('TONAL_SUSPENSION_PREPARATION_TIME')
        b['nonchord']=declaration.get('kind','suspension');used.update(range(index-1,index+2))
    for declaration in selection['theory'].get('pedals',()):
        if declaration['voice_id']!=voice:continue
        indices=[i for i,r in enumerate(rows) if r['harmony']['harmony_ref']==declaration['harmonies'][1]]
        if len(indices)!=1 or not 0<indices[0]<len(rows)-1:raise ValueError('TONAL_PEDAL_HELD_EVENT_REQUIRED')
        index=indices[0];a,b,c=rows[index-1:index+2]
        if ([r['harmony']['harmony_ref'] for r in (a,b,c)]!=declaration['harmonies']
                or a['time']+a['duration']!=b['time'] or b['time']+b['duration']!=c['time']):
            raise ValueError('TONAL_PEDAL_PREPARATION_RELEASE_TIME')
        b['nonchord']='pedal';used.update(range(index-1,index+2))
    return used


def _reserve_scalar_link(rows, eligible, selection, voice, section, used):
    """Two passing notes may share their structural middle chord tone.

    Each weak attack has already cleared the local meter, spelling and
    preparation guards. Both passing edges must continue in one direction
    through a complete path. This is an optional intent before pitch sampling.
    """
    from .phrase_texture import mobile_register
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    if not mobile_register(selection):
        return False
    positions = set(eligible)
    starts = [i for i in eligible if i+2 in positions]
    if not starts:
        return False
    law, = laws_for(mode_for(selection), selection['policy']['root_seed'], 'scalar_link', (section,))
    key = address(selection, 'pitch', 'scale', voice, section)
    direction = draw(law, key, (1, -1, None), costs=(0, 0, 4))
    if direction is None:
        return False
    i = draw(law, [*key, 'entry'], starts)
    proposal = rows.copy()
    for j in (i, i+2):
        proposal[j] = dict(rows[j], nonchord='passing', scalar_direction=direction)
    if not melody_reachable(proposal, selection['theory']):
        return False
    rows[i], rows[i+2] = proposal[i], proposal[i+2]
    used.update(range(i-1, i+4))
    return True


def _connect_motion(rows, selection, voice):
    """Choose local close motion or an open line before sampling pitches.

    An entrance after silence may leap. A connected passage spans chord
    boundaries but never forces an escape, cadence or prescribed contour.
    Feasibility includes the incoming and outgoing edges of the whole lane.
    """
    from .phrase_texture import mobile_register
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    if not mobile_register(selection):
        return
    from .surface_motion import reserve_reply_motion
    domains = melody_domains(rows, selection['theory'])
    reserve_reply_motion(rows, domains, selection, voice)
    phrases = {}
    for i in range(1, len(rows)):
        a, b = rows[i-1:i+1]
        if (a['time'] + a['duration'] == b['time'] and
                a['harmony']['section_ref'] == b['harmony']['section_ref'] and
                not b.get('intentional_repetition') and
                not any(x.get('nonchord') in ('escape', 'appoggiatura') for x in (a, b))):
            phrases.setdefault(b['harmony']['section_ref'], []).append(i)
    for section, indices in phrases.items():
        if len(indices) < 2:
            continue
        law, = laws_for(mode_for(selection), selection['policy']['root_seed'],
                        ['connected_line', voice], (section,))
        distance = draw(law, address(selection, 'pitch', voice, 'connected', section),
                        (4, 5, 7, None), costs=(0, 0, 2, 3))
        if distance is None:
            continue
        # A proposed span is a style choice. Keep it if possible. If a
        # developing reply would be trapped, try the next connected span
        # before leaving the section open. No stated pitch limit changes.
        for span in (4, 5, 7):
            if span < distance:
                continue
            proposed = rows.copy()
            for j in indices:
                proposed[j] = dict(rows[j], connected_span=span)
            if reachable_lanes(proposed, domains):
                rows[:] = proposed
                break
            if not any(rows[j].get('reply_departure') for j in indices):
                break


def _surface_jobs(selection, voice, sid):
    """Draw an approach intent independently of the order of melody events.

    An optional dissonance still needs both adjacent attacks, the correct
    metric phase, room in the harmony, and a path through later obligations.
    Explicit compulsory types are allocated separately and always first.
    """
    from .music_development import evolving, movable_phrases, section_arrival
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    policy = selection['policy']
    common = ('passing', 'neighbor', 'anticipation')
    family = policy['sampling']['logical_family']
    mobile = evolving(selection) and family != 'fretted_guitar'
    if not (mobile or movable_phrases(selection)):
        return common
    law, = laws_for(mode_for(selection), policy['root_seed'], 'tonal_span', (sid,))
    goal = section_arrival(selection['theory'], sid)
    types = common
    costs = [1, int(goal != 'PAC'), 2 * int(goal != 'HC')]
    if mobile and policy['difficulty'] in ('D3', 'D4', 'D5'):
        types += ('appoggiatura', 'escape')
        costs.extend([1 + int(goal == 'HC'), 1 + int(goal == 'PAC')])
    preferred = draw(law, address(policy,'pitch','surface_intent',voice,sid),
                     (*types, None), costs=(*costs, 2))
    if preferred is None:
        return ()
    if not mobile:
        return (preferred, *(k for k in common if k != preferred))
    # A turn does not prescribe every other decoration. Draw the amount of
    # optional surface separately from its identity. Fixed theory jobs remain
    # exact and occupy the interval before any of these soft intentions.
    grade = int(policy['difficulty'][1])
    sizes = tuple(range(1, min(3, (grade+1)//2)+1))
    n = draw(law, address(policy, 'pitch', 'surface_budget', voice, sid), sizes,
             costs=[2*abs(grade-2*k) for k in sizes])
    jobs = [preferred]
    for j in range(1,n):
        available = tuple(k for k in common if k not in jobs)
        jobs.append(draw(law, address(policy, 'pitch', 'continuation', voice, sid, j), available))
    return tuple(jobs)


def reserve_nonchords(rows, selection, meter, voice):
    """Reserve eligible surface roles on real cells, never after pitch output."""
    from .rule_sampling import address, integer
    from .music_development import selected as development_selected
    development=development_selected(selection)
    groups=metric_groups(meter)
    strong={sum(groups[:i],Fraction(0)) for i in range(len(groups))}
    goals={c['to_harmony'] for c in selection['theory']['cadences']} | {c['from_harmony'] for c in selection['theory']['cadences']}
    used=reserve_prepared_nonchords(rows,selection,voice)
    domains=melody_domains(rows,selection['theory'])
    required=[k for k in selection['policy'].get('sampling',{}).get('advanced_harmony',{}).get('nonchords',())
        if k in ('appoggiatura','escape')]
    from .musical_variety import selected as varied_selected
    jobs=[(kind,None) for kind in (*required,'passing','neighbor','anticipation')]
    if varied_selected(selection):
        jobs=[(kind,None) for kind in required]
        for s in selection['sections']:
            sid = s['section_id']
            jobs.extend((kind,sid) for kind in _surface_jobs(selection, voice, sid))
        if any(row.get('phrase_surface') for row in rows):
            jobs.insert(len(required), ('phrase_surface', None))
    for kind,section in jobs:
        if kind == 'phrase_surface':
            from .selection_law import mode_for, laws_for, draw
            for i in range(1,len(rows)-1):
                b = rows[i]
                phrase = b.get('phrase_surface')
                if not phrase or set(range(i-1,i+2)) & used or b['harmony']['harmony_ref'] in goals:
                    continue
                a,c = rows[i-1],rows[i+1]
                if (a['time']+a['duration'] != b['time'] or b['time']+b['duration'] != c['time']
                        or len({r['harmony']['harmony_id'] for r in (a,b,c)}) != 1):
                    continue
                # The unornamented chord tone and each actually realizable
                # approach are separate musical outcomes. Motive direction
                # and tendency resolution still constrain the complete path.
                candidates = [None]
                for surface in ('passing', 'neighbor'):
                    proposed = rows.copy()
                    proposed[i] = {**b, 'nonchord': surface}
                    if nonchord_domain(proposed[i], surface, c) and melody_reachable(proposed, selection['theory']):
                        candidates.append(surface)
                law = laws_for(mode_for(selection), selection['policy']['root_seed'],
                               'call_surface', (phrase,))[0]
                surface = draw(law, address(selection, 'pitch', 'call_surface', voice, phrase,
                    b['harmony']['measure_index'], list(b['onset'].as_integer_ratio())), candidates)
                if surface:
                    b['nonchord'] = surface
                    used.update(range(i-1,i+2))
            continue
        eligible=[]
        for i in range(1,len(rows)-1):
            a,b,c=rows[i-1:i+2]
            if section is not None and b['harmony']['section_ref']!=section:continue
            if (b.get('phrase_anchor') or (b.get('phrase_surface') and kind not in required)
                    or set(range(i-1,i+2))&used or b['harmony']['harmony_ref'] in goals) or (
                    b['onset'] not in strong if kind=='appoggiatura' else b['onset'] in strong):
                continue
            if not (a['time']+a['duration']==b['time'] and b['time']+b['duration']==c['time']):continue
            if kind in ('passing','neighbor','appoggiatura','escape'):
                if len({r['harmony']['harmony_id'] for r in (a,b,c)})!=1:continue
            elif a['harmony']['harmony_id']!=b['harmony']['harmony_id'] or b['harmony']['harmony_id']==c['harmony']['harmony_id']:
                continue
            middle={**b,'nonchord':kind}
            choices=nonchord_domain(middle,kind,c)
            if not any(melody_edge(left,inner,a,middle) is not None
                    and melody_edge(inner,right,middle,c,left) is not None
                    for left in domains[i-1] for inner in choices for right in domains[i+1]):
                continue
            proposed=[{**r} for r in rows]
            proposed[i]=middle
            if not development and not melody_reachable(proposed,selection['theory']):
                continue
            eligible.append(i)
        if development:
            if kind == 'passing' and section is not None and _reserve_scalar_link(
                    rows, eligible, selection, voice, section, used):
                continue
            # Addressed finite order, then an exact whole-excerpt feasibility
            # check. Do not enumerate every feasible optional placement merely
            # to select one. Historical T1's enumeration and draw are unchanged.
            eligible.sort(key=lambda i:(integer(address(selection['policy'],'pitch','nonchord_order',voice,kind,i),2**64),i))
            for index in eligible:
                proposed=[{**r} for r in rows];proposed[index]={**rows[index],'nonchord':kind}
                if melody_reachable(proposed,selection['theory']):
                    rows[index]['nonchord']=kind;used.update(range(index-1,index+2));break
            else:
                if kind in required:raise ValueError('NO_FEASIBLE_DOMAIN:advanced_nonchord:'+kind)
            continue
        if eligible:
            index=eligible[integer(address(selection['policy'],'pitch','nonchord',voice,kind),len(eligible))]
            rows[index]['nonchord']=kind
            used.update(range(index-1,index+2))
        elif kind in required:raise ValueError('NO_FEASIBLE_DOMAIN:advanced_nonchord:'+kind)
    if development:
        _connect_motion(rows, selection, voice)
    return rows


def melody_reachable(rows,theory):
    """Exact finite feasibility before reserving an optional surface role.

    A locally legal anticipation can carry a seventh into a cadence where its
    obligatory resolution is impossible. Keep the complete future obligation.
    These are the existing graph's bounds, never a beam or a relaxed fallback.
    """
    return reachable_lanes(rows, melody_domains(rows,theory))


def reachable_lanes(rows, domains, *, edges=None, heights=None):
    """Decide existence, optionally retaining the exact signed adjacency.

    Each tone/approach has two bit positions for pending theme directions.
    These bitsets describe connectivity only. Probabilities and distinct
    musical histories belong to the subsequent complete-path draw.
    """
    from .functional_dialogue import contour_memory
    if len(rows)>1024:raise ValueError('TONAL_MELODY_LAYER_BOUND')
    # This pass answers existence only. Identical harmonic states have the
    # same legal outgoing edges. Two reachable theme directions can therefore
    # share one entry and one edge evaluation. The sampler still counts the
    # distinct complete paths and their probabilities separately.
    states={():3};checks=total=0
    for index,(row,domain) in enumerate(zip(rows,domains,strict=True)):
        following={}
        if edges is not None:
            ordinary = [0] * (2 * len(states))
            moving = [0] * len(ordinary)
            positions = {}
        for source,(state,directions) in enumerate(states.items()):
            for current in domain:
                checks+=1
                if checks>8388608:raise ValueError('TONAL_TRANSITION_BOUND')
                previous=state[0] if state else None
                if melody_edge(previous,current,rows[index-1] if index else None,row,
                        state[1] if state else None) is not None:
                    reachable=directions
                    if 'contour_operation' in row:
                        reachable=0
                        routes = [0,0]
                        for sign,bit in ((-1,1),(1,2)):
                            if directions & bit:
                                memory=contour_memory((sign,),previous,current,row)
                                if memory is not None:
                                    routes[bit-1] = 3 if not memory else 1 if memory[0]<0 else 2
                                    reachable |= routes[bit-1]
                    if reachable:
                        # Only these four pending resolutions ever consult the
                        # approach pitch in melody_edge on the following row.
                        approach=previous if row.get('nonchord') in (
                            'passing','neighbor','appoggiatura','escape') else None
                        key=current,approach
                        following[key]=following.get(key,0) | reachable
                        if edges is not None:
                            offset = positions.setdefault(key, 2 * len(positions))
                            step = interior_step(previous, current)
                            for slot,bit in enumerate((1,2)):
                                if directions & bit:
                                    result = routes[slot] if 'contour_operation' in row else bit
                                    ordinary[2*source+slot] |= result << offset
                                    if step:
                                        moving[2*source+slot] |= result << offset
        if not following:return False
        total+=len(following)
        if len(following)>64 or total>65536:raise ValueError('TONAL_MELODY_FINITE_GRAPH_BOUND')
        if edges is not None:
            edges.append((ordinary, moving))
        if heights is not None:
            heights.append(tuple(note[0] for note, _ in following))
        states=following
    return True


def melody_state(current, previous, row, theory):
    """Exact sufficient state; retain an ancestor only for its pending duty.

    An ordinary row's future edge only reads current. A passing/neighbor/
    appoggiatura/escape resolution additionally reads its approach pitch.
    No candidate is removed, no cap enlarged; historical graph states stay exact.
    """
    needed=theory.get('policy_id')!='advanced-contextual-tonal-grammar-v1' or row.get('nonchord') in (
        'passing','neighbor','appoggiatura','escape')
    return current,previous if needed else None
