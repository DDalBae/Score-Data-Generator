"""Portable phrase choices and exact cell arithmetic, independent of events."""
from copy import deepcopy
from fractions import Fraction
import hashlib

POLICY = "phrase-variation-v1"
PIANO_POLICY = "sustained-piano-polyphony-v3"
FORMS = ("statement_contrast_return", "build_release")


def require(ok, code):
    if not ok:
        raise ValueError("PHRASE_VARIATION_" + code)


def normalize(value):
    require(type(value) is dict and set(value) == {"policy_id", "form", "variation_seed"}, "SELECTION_FIELDS")
    require(value["policy_id"] == POLICY and type(value["form"]) is str and value["form"] in FORMS
        and type(value["variation_seed"]) is int and 0 <= value["variation_seed"] <= 2**32 - 1, "SELECTION_VALUE")
    return deepcopy(value)


def selected(value):
    if not isinstance(value, dict):
        return False
    grammar = value.get("grammar", value.get("grammar_plan", {}).get("policy", {}))
    return isinstance(grammar, dict) and "phrase_variation" in grammar


def gesture_form(selection):
    from .rule_sampling import address, choose
    return choose(address(selection, 'structure', 'piano_gesture'), FORMS)


def rapid_window(selection, form, sections):
    """The rapid window belongs to the music, even when there are no marks."""
    from .score_variation import stream
    from .rule_sampling import address, choose
    length = 1 + stream(selection, 'sustained', 8, 'activity', 'rapid_length') % 3
    entries = {row['start_measure'] for row in sections[1:]}
    exits = {at - 1 for at in entries}
    starts = tuple(range(1, 10-length))
    start = choose(address(selection, 'activity', 'gesture_focus', form),
        starts, weights=[1 + 3*int(
            first + length - 1 in exits if form == 'build_release'
            else first in entries) for first in starts])
    return start, start + length - 1


def resolve(source_seed, selection, *, controlled=None):
    """Choose the bounded form once from its musical component stream."""
    selection = normalize(selection)
    require(type(source_seed) is int and source_seed >= 0, "SOURCE_SEED")
    def choose(name, count):
        value = f"{source_seed}:{POLICY}:{selection['form']}:{selection['variation_seed']}:{name}"
        return int.from_bytes(hashlib.sha256(value.encode("ascii")).digest()[:8], "big") % count
    shift = choose("rhythm", 3)
    variants = [(shift + n) % 3 for n in range(3)]
    if selection["form"] == "statement_contrast_return":
        boundaries = ((1, 2, "statement", None, "original"),
            (3, 4, "varied_answer", 0, "sequence"),
            (5, 6, "contrast", 0, "inversion"),
            (7, 8, "varied_return_cadence", 0, "original" if choose("return", 2) == 0 else "retrograde"))
        melody = [0, 1, 1, 2, 2, 0, 0, 1]
        motion = [1, 0, 1, 2, 2, 1, 1, 0]
        windows = [(3, 4)]
        if choose("second_window", 2):
            windows.append((5, 5))
    else:
        boundaries = ((1, 3, "statement", None, "original"),
            (4, 5, "build", 0, "sequence"),
            (6, 8, "release_return", 0, "original" if choose("return", 2) == 0 else "retrograde"))
        melody = [0, 1, 2, 1, 2, 0, 2, 0]
        motion = [1, 2, 0, 1, 2, 0, 2, 0]
        windows = [(4, 5)]
    sections = [dict(start_measure=a, end_measure=b, function=f, reference_section=r,
        transform=t, rhythm_variant=variants[i % 3]) for i, (a, b, f, r, t) in enumerate(boundaries)]
    grace = None if choose("grace_selected", 2) == 0 else boundaries[choose("grace_section", len(boundaries))][0]
    result = dict(policy_id=POLICY, source_seed=source_seed, form=selection["form"],
        variation_seed=selection["variation_seed"], sections=sections,
        rapid_windows=[dict(start_measure=a, end_measure=b) for a, b in windows],
        grace_measure=grace, burst_measure=windows[0][1],
        melody_variants=[variants[n] for n in melody], motion_variants=motion,
        bass_variants=[0, 1, 0, 1, 0, 2, 0, 1], inner_variants=[1, 0, 2, 0, 1, 0, 1, 0])
    if controlled is not None:
        from .score_variation import stream
        from .rule_sampling import selected as rule_selected, address, choose as weighted
        for axis in ('melody','motion','bass','inner'):
            result[axis+'_variants']=[stream(controlled,'sustained',8,'rhythm',axis,bar)%3 for bar in range(1,9)]
        if rule_selected(controlled):
            from .rule_music import sections
            from .form_variation import reference
            s = controlled.get('policy', controlled)
            result['sections'] = [dict(start_measure=row['start_measure'],
                end_measure=row['start_measure']+row['measure_count']-1,
                function=row['function'], reference_section=row.get(
                    'origin_index', reference(s['form']['kind'], i)),
                transform='original' if i == 0 or row['function'] == 'return' else
                    weighted(address(s, 'motive', 'phrase_transform', i), ('sequence', 'inversion', 'retrograde')),
                rhythm_variant=stream(s, 'sustained', 8, 'rhythm', 'section', i)%3)
                for i, row in enumerate(sections(s, 'sustained', 8))]
            start, end = rapid_window(s, selection['form'], result['sections'])
        else:
            length = 1 + stream(controlled,'sustained',8,'activity','rapid_length') % 3
            start = 1 + stream(controlled,'sustained',8,'activity','rapid_start') % (9-length)
            end = start+length-1
        result['rapid_windows'] = [dict(start_measure=start,end_measure=end)]
        result['burst_measure'] = end
    return result


def rapid(plan, number):
    return any(row["start_measure"] <= number <= row["end_measure"] for row in plan["rapid_windows"])


def _cell(base, count=1, *, dots=0, ratio=None, rest=False, beam=False):
    return (tuple((base, dots, ratio) for _ in range(count)), (0,) if rest else (), beam and count > 1)


def cell_duration(cell):
    return sum((sum((Fraction(1, base * 2**i) for i in range(dots + 1)), Fraction(0))
        * (Fraction(ratio[1], ratio[0]) if ratio else 1) for base, dots, ratio in cell[0]), Fraction(0))


def pulse_rows(controlled, meter, roles):
    """Resolve the immutable role/bar decisions once per allocation or read."""
    from .rule_sampling import selected as rule_selected
    if not rule_selected(controlled):
        return {}
    from .rule_music import plan as rule_plan
    selection = controlled.get('policy', controlled)
    voices = [('voice_1_' + role, role) for role in roles]
    realized = rule_plan(selection, 'sustained', 8, meter, voices)
    return {(row['voice_id'],row['measure_index']):row for row in realized['bars']}


def sustained_clock(controlled):
    """Automatic sustained harmony owns exactly one full interval per bar."""
    from .rule_sampling import selected as rule_selected
    if not rule_selected(controlled):
        return False
    spec = controlled.get('policy', controlled)['sampling']
    return spec['logical_family'] == 'sustained_piano' and spec['harmony_mode'] == 'auto'


def moving_pedal(selection):
    """Only an automatic sustained request may develop an unpinned root."""
    return sustained_clock(selection) and selection.get('policy', selection)['sampling'].get(
        'selection_mode') is not None


def low_figure(selection, number, times, domain, center, root, next_root):
    """One complete bass gesture over a sustained harmony.

    First and final structural attacks stay anchored. An inversion has no
    mobile domain. A mobile interior visits another actual member, aiming
    at the following bass class when the episode is context weighted.
    """
    from .rule_sampling import address
    from .selection_law import episode, draw
    from .path_sampling import sample_paths
    if not times:
        raise ValueError('SUSTAINED_BASS_ENTRY')
    domain = tuple(sorted(set(domain)))
    anchors = tuple(p for p in domain if p % 12 == root)
    if not anchors:
        raise ValueError('SUSTAINED_BASS_REGISTER')
    anchor = min(anchors, key=lambda p: (abs(p-center), p))
    # A cadence reserves its final attack. A continuation aims for the
    # actual next bass class without displacing that anchor.
    count = len(times)
    free_end = count - int(next_root is None)
    if free_end <= 1 or all(x % 12 == root for x in domain):
        return dict.fromkeys(times, anchor)
    key = address(selection,'pitch','bass_gesture',number)
    law = episode(selection, 'bass_gesture', number)
    motion = draw(law, [*key,'motion'], (False,True), weights=(1,4))
    if not motion:
        return dict.fromkeys(times, anchor)
    mobile = tuple(p for p in domain if p % 12 != root)
    slots = ((anchor,), mobile, *((domain,)*(free_end-2)))
    if free_end != count:
        slots += ((anchor,),)
    def edge(previous, pitch, j):
        if j and j < free_end and previous == pitch:
            return None
        destination = next_root if next_root is not None else root
        proximity = abs((pitch-destination+6) % 12 - 6) if j == free_end-1 else 0
        return pitch, abs(pitch-previous) + 2*proximity
    path = sample_paths(slots, anchor, edge, law=law, address=[*key,'members']).path
    return {t: slots[j][k] for j,(t,k) in enumerate(zip(times,path,strict=True))}


def _support_spans(selection, row, count, span, *, role, fast, may_delay=False):
    """Choose releases before filling the other pulses. Do not erase attacks.

    The bass has a prescribed first member. Rearticulating that member at
    the surface rhythm of the fast voice makes the two voices move together.
    A longer note may cover several complete pulses of the same harmony.
    """
    from .phrase_flow import entry_packet
    from .rule_sampling import address
    from .selection_law import draw, episode
    law = episode(selection, 'support_activity', (role, row['reference_section']))
    entries = {}
    group = 0
    quiet = row['activity'] in ('release', 'sparse')
    if may_delay:
        choices = ('material', 'wait_eighth') + (('wait_sixteenth',) if span == Fraction(1, 4) else ())
        mode = draw(law, address(selection, 'activity', 'pickup', role, row['measure_index']),
                    choices, weights=[3, *([3 if quiet else 2] * (len(choices)-1))])
        if mode != 'material':
            entries[0] = entry_packet((mode,), 0, span)
            group = 1
    while group < count:
        key = address(selection, 'activity', 'support_span', role, row['reference_section'],
                      row['rhythm_variant'], group)
        if role == 'bass':
            # Keep every bass anchor. Even in a busy bar the bass can
            # breathe over a weak pulse while upper parts subdivide it.
            options = tuple(range(1, count - group + 1))
            width = draw(law, key, options, weights=[(n*n if quiet or fast else 5-n) for n in options])
            entries[group] = entry_packet(('span_head',), 0, span * width)
        elif role == 'inner' and group + 1 < count and draw(law, key, (False, True),
                weights=(3, 5 if quiet or fast else 2)):
            width = 2
            entries[group] = entry_packet(('span_head',), 0, span * width)
        else:
            width = 1
            if group and not fast:
                mode = draw(law, [*key, 'entry'], ('material', 'wait_eighth', 'wait_pair'),
                              weights=(4, 3 if quiet else 1, 3 if row['activity']=='response' else 1))
                if mode != 'material':
                    entries[group] = entry_packet((mode,), 0, span)
        for offset in range(1, width):
            entries[group + offset] = None
        group += width
    return entries


def held_chord(selection, number, onset, domain, held, prior, direction, *, preceding=()):
    """Draw *distinct realized voicings* after reserving the sounding leaf.

    One continuing voice has no attack probability. Each legal combination
    of the other keys occurs exactly once, regardless of how many suggested
    roots would have given it the same close position.
    """
    from itertools import combinations
    from .rule_sampling import address, choose
    free = sorted(set(domain) - {held})
    require(held in prior and 2 <= len(prior) <= 4 and len(free) <= 12, 'HELD_CHORD_DOMAIN')
    options = tuple(tuple(sorted((held, *other)))
                    for other in combinations(free, len(prior)-1))

    def penalty(shape):
        move = shape[-1] - prior[-1]
        span = shape[-1] - shape[0]
        cycle = len(preceding) >= 2 and preceding[-2] == prior != preceding[-1] == shape
        return (32 * int(cycle) + 24 * int(shape == prior) + 6 * int(not move)
                + 5 * int(move * direction < 0) + 3 * max(0, span - 12)
                + sum(abs(a-b) for a,b in zip(shape, prior, strict=True)))

    key = address(selection, 'pitch', 'held_chord', number, onset.numerator, onset.denominator)
    from .selection_law import draw, episode
    return draw(episode(selection, 'melodic_motion', number), key, options,
                costs=tuple(map(penalty, options)))


def _moving_layers(starts, ends, domain, melody):
    """One legal pitch rank per actual attack, including every held overlap.

    A short note can pass through free space. A longer note also has to
    clear a melody entering after its onset. Exact release is not overlap.
    """
    layers = []
    for onset, end in zip(starts, ends, strict=True):
        lower_edge = min((pitch for a,b,pitch in melody if onset < b and a < end), default=None)
        options = tuple(k for k,p in enumerate(domain) if lower_edge is None or p <= lower_edge-3)
        require(options, 'ARPEGGIO_REGISTER_OVERLAP')
        layers.append(options)
    return tuple(layers)


def _continuous_figure(selection, section, key, cells, domain, target, *, melody=()):
    """Carry the previous contour through metric partitions of one harmony.

    Each complete path refers to real chord members. Separate the choice
    of an unfolding figure from the choice of individual notes. A static
    rocking figure remains legal. A travelling line must visit a third
    member if a contiguous four-note span can accommodate it.
    """
    from .selection_law import episode, draw
    from .path_sampling import sample_paths
    at, starts, ends, breaks = Fraction(), [], [], set()
    detached = True
    for durations, rests, _ in cells:
        for j, value in enumerate(durations):
            span = cell_duration(((value,), (), False))
            if j in rests:
                detached = True
            else:
                if detached:
                    breaks.add(len(starts))
                starts.append(at)
                ends.append(at + span)
                detached = False
            at += span
    if not starts:
        return {}
    law = episode(selection, 'broken_motion', section['start_measure'])
    points = sorted(breaks) + [len(starts)]
    travel = len(domain) >= 3 and any(b-a >= 4 for a, b in zip(points, points[1:]))
    spread = travel and draw(law, [*key, 'span'], (True, False), weights=(5, 1))
    direction = draw(law, [*key, 'launch'], (-1, 0, 1), weights=(2, 1, 2))
    if section['transform'] in ('inversion', 'retrograde'):
        direction = -direction
    def advance(state, rank, j):
        last, prev, before = state
        if j in breaks:
            return (rank, None, None), abs(domain[rank]-target)
        step = rank - last
        if not step or abs(step) > 2:
            return None
        rocking = before == last and prev == rank
        if spread and rocking:
            return None
        cost = 14 * int(rocking) + abs(domain[rank]-target)//3
        cost += 3 * int(abs(step) > 1)
        if prev is None:
            cost += 7 * int(direction * step < 0)
        elif abs(last-prev) > 1:
            cost += 6 * int(abs(step) != 1 or step * (last-prev) > 0)
        return (rank, last, prev), cost
    layers = _moving_layers(starts, ends, domain, melody)
    result = sample_paths(layers,
        (None, None, None), advance, law=law,
        address=[*key, 'connected', section['transform'], direction, spread],
        search_profile='role-history-exact-16k-v1')
    return {time: domain[k] for time, k in zip(starts, result.path, strict=True)}


def arpeggio_motion(selection, plan, number, cells, legal, center, *, melody=()):
    """Read the reference in chord ranks. Revoice it on the current harmony.

    Each group receives a finite contour, then the local transform acts on
    its order or orientation. The sounding domain has already been filtered
    by the active chord and the actual written register. Rests keep time but
    have no rank. Nothing here depends on clef or displayed staff.
    """
    from .phrase_tones import rank_path
    from .rule_sampling import address, choose
    section = next(sec for sec in plan['sections'] if sec['start_measure'] <= number <= sec['end_measure'])
    origin = section['reference_section']
    ref = section if origin is None else plan['sections'][origin]
    key = address(selection, 'motive', 'arpeggio', ref['start_measure'], number-section['start_measure'])
    domain = sorted(set(legal))
    require(len(domain) >= 2, 'ARPEGGIO_REGISTER_CAPACITY')
    # This lane bridges the bass and the lead. Choose a connected subset
    # near its upper half rather than taking the first four chord members.
    balanced = selection.get('policy', selection).get('register_style') == 'balanced'
    target = (center + domain[-1]) // 2 if balanced else center
    if selection.get('policy', selection)['sampling'].get('selection_mode') is not None:
        return _continuous_figure(selection, section, key, cells, domain, target, melody=melody)
    previous, position, result = None, Fraction(0), {}
    for group, (durations, rests, _) in enumerate(cells):
        attacks = [j for j in range(len(durations)) if j not in rests]
        frame = [*key, group]
        if attacks:
            first = choose([*frame, 'contact'], tuple(range(len(domain))),
                costs=[3*abs(p-target) + (abs(p-previous) + 9*int(p == previous)
                       if previous is not None else 0) for p in domain])
            size = min(5, len(domain))
            start = min(max(0, first - size//2), len(domain) - size)
            ranks = tuple(k - first for k in range(start, start+size))
            path = [first]
            if len(attacks) > 1:
                times = tuple(j-attacks[0] for j in attacks)
                draw = rank_path(ranks, times, law='context_weighted', address=[*frame, 'path'],
                                 broken_chord=True)
                path.extend(first + ranks[index] for index in draw.path)
            if section['transform'] == 'inversion':
                path = [2*start + size-1-k for k in path]
            elif section['transform'] == 'retrograde':
                path.reverse()
            # Resolve the entire transformed figure at one rank offset.
            # A reprise may rearticulate the arrival of the previous figure.
            shifts = tuple(range(-min(path), len(domain)-max(path)))
            def contact(shift):
                pitches = [domain[k+shift] for k in path]
                cost = 3 * abs(sum(pitches)//len(pitches) - target)
                if previous is not None:
                    cost += abs(previous-pitches[0]) + 16 * int(previous == pitches[0])
                return cost
            sequence = section['transform'] == 'sequence'
            shift = choose([*frame, 'voice'], shifts, costs=[contact(k) for k in shifts],
                           weights=[3 if k and sequence else 1 for k in shifts])
            path = [k+shift for k in path]
            notes = {j:domain[k] for j,k in zip(attacks,path,strict=True)}
            previous = notes[attacks[-1]]
        for j, duration in enumerate(durations):
            if j not in rests:
                result[position] = notes[j]
            position += cell_duration(((duration,), (), False))
    return result


def _rapid_pulse(selection, number, group, span):
    """A longer articulating note can displace two fast subdivisions.

    Select a length before a location. Two 32nd units consume at most a
    quarter of a pulse. Bursts already own that allowance on their bar.
    """
    from .rule_sampling import address, choose
    ticks = span * 32
    require(ticks.denominator == 1 and ticks >= 8, 'FAST_METRIC_SPAN')
    size = int(ticks)
    key = address(selection, 'rhythm', 'rapid_gesture', number, group)
    from .selection_law import draw, episode
    law = episode(selection, 'rapid_pulse', number)
    if not draw(law, key, (False, True), weights=(2, 3)):
        return _cell(32, size, beam=True)
    offset = draw(law, [*key,'offset'], range(size-1),
                    weights=[3 if i % 4 == 0 or i == size-2 else 1 for i in range(size-1)])
    bases = (32,)*offset + (16,) + (32,)*(size-2-offset)
    return (tuple((d,0,None) for d in bases), (), True)


def planned_cells(role, number, meter, policy, plan, *, target=None, controlled=None, rows=None):
    """Complete-bar cells; later callers may slice only at cell boundaries."""
    from .rule_sampling import selected as rule_selected
    meter = tuple(meter)
    require(role in {"melody", "arpeggio", "bass", "inner"} and 1 <= number <= 8
        and meter in {(3, 4), (4, 4), (6, 8)}, "PIANO_CELL_SCOPE")
    compound = meter == (6, 8)
    count, span = (2, Fraction(3, 8)) if compound else (meter[0], Fraction(1, 4))
    variant = plan[("motion" if role == "arpeggio" else role) + "_variants"][number - 1]
    is_fast = role == "arpeggio" and rapid(plan, number)
    target_set = set(target if isinstance(target, tuple) else [target] if target else [])
    require(not target_set or role == "melody" and target_set == {"rhythm:tuplet_3_2"}, "PIANO_REQUIRED_PACKET")
    selection = controlled.get('policy', controlled) if rule_selected(controlled) else None
    support = {}
    if selection and not is_fast:
        if rows is None:
            rows = pulse_rows(selection, meter, (role,))
        row = rows['voice_1_' + role, number]
        if role != 'melody' and sustained_clock(selection):
            fast = rapid(plan, number)
            # A fast window and its sustained partners keep their protected
            # occupancy. Elsewhere one real bass anchor may follow a rest.
            movable = (selection['sampling'].get('selection_mode') is not None
                       and not fast and number not in (1, 8))
            support = _support_spans(selection, row, count, span, role=role,
                                     fast=fast, may_delay=movable)
    cells = []
    for group in range(count):
        if group == 0 and target_set:
            cells.append(_cell(8, 3, ratio=(3, 2), beam=True))
            if compound:
                cells.append(_cell(8))
        elif is_fast:
            if policy["climax_64"] and number == plan["burst_measure"] and group == 0:
                # Exactly one quarter-or-eighth burst for the entire excerpt.
                burst = Fraction(1, 8) if compound or meter == (3, 4) else Fraction(1, 4)
                cells.append(_cell(64, int(burst * 64), beam=True))
                if span > burst:
                    cells.append(_cell(policy["fast_base"], int((span - burst) * policy["fast_base"]), beam=True))
            elif selection and policy['fast_base'] == 32 and not (
                    policy["climax_64"] and number == plan["burst_measure"]):
                cells.append(_rapid_pulse(selection, number, group, span))
            else:
                cells.append(_cell(policy["fast_base"], int(span * policy["fast_base"]), beam=True))
        elif group in support:
            if support[group] is not None:
                cells.append(support[group])
        elif selection:
            from .rule_sampling import packet
            # Support remains sounding through the fast window: the existing
            # 750 overlap requirement is a hard construction constraint.
            cells.append(packet(selection, row, span, group, role=role,
                force_attacks=rapid(plan, number) or group == 0 or
                    role == 'melody' and group == count-1
                    and any(s['end_measure'] == number for s in plan['sections'])))
        elif role == "melody":
            local = (variant + group) % 3
            if local == 0:
                cells.append(_cell(4, dots=int(compound)))
            elif local == 1:
                cells.extend((_cell(4), _cell(8)) if compound else (_cell(8, 2, beam=True),))
            else:
                cells.append(_cell(8, 3, beam=True) if compound else
                    (((8, 1, None), (16, 0, None)), (), True))
        elif variant == 0:
            cells.append(_cell(4, dots=int(compound)))
        elif variant == 1:
            cells.append(_cell(8, int(span * 8), beam=True))
        else:
            cells.append(_cell(8, rest=True))
            cells.append(_cell(8, int(span * 8) - 1, beam=True))
    require(sum((cell_duration(c) for c in cells), Fraction(0)) == Fraction(*meter), "PIANO_BAR_CLOSURE")
    return tuple(cells)
