"""Public bar-anchored piano pattern policy, without producer dependencies."""
from score_data_generator.notation.variation_context import form_graph
from dataclasses import dataclass
from fractions import Fraction

POLICY = "piano-accompaniment-patterns-v1"
ALGORITHM = "bar-anchored-piano-accompaniment-v1"
METERED_POLICY = "metered-piano-accompaniment-v1"
METERED_ALGORITHM = "metered-piano-accompaniment-v1"
GROUPED_POLICY = "grouped-piano-accompaniment-v1"
GROUPED_ALGORITHM = GROUPED_POLICY
VOICED_POLICY = "grouped-piano-accompaniment-v2"
TEXTURE_POLICY = 'planned-piano-textures-v1'
TEXTURE_V2_POLICY = 'planned-piano-textures-v2'
RULE_TEXTURE_POLICY = 'rule-planned-piano-textures-v1'
from .phrase_texture import PIANO_POLICY as PHRASE_TEXTURE_POLICY
from .difficulty import TEXTURE_POLICY as DIFFICULTY_TEXTURE_POLICY
TEXTURE_POLICIES = (TEXTURE_POLICY, TEXTURE_V2_POLICY, DIFFICULTY_TEXTURE_POLICY, RULE_TEXTURE_POLICY, PHRASE_TEXTURE_POLICY)
GROUPED_POLICIES = (GROUPED_POLICY, VOICED_POLICY, *TEXTURE_POLICIES)
POLICIES = (POLICY, METERED_POLICY, *GROUPED_POLICIES)
PATTERNS = ("broken_eighths", "offbeat_chords")


@dataclass(frozen=True, slots=True)
class GroupedCell:
    durations: tuple[tuple[int, int], ...]
    beam: bool = False
    rest_indices: tuple[int, ...] = ()


def syncopated_tails(selection, grammar):
    """Only developed metric phrases may anticipate the next pulse."""
    from .pulse_plan import selected
    from .metric_rhythm import POLICY
    return bool(selection and ((grammar or {}).get('metric_rhythm') or {}).get('policy_id') == POLICY
                and metric_beaming_selected(selection) and selected(selection))


def beam_intervals(selection, grammar, meter, groups, count):
    """Bar-indexed groups for fixed sustained phrases and timeline scores."""
    from .metric_rhythm import metric_context_from_grammar
    from .meter_timeline import group_intervals
    selection = selection or {}
    sampling = selection.get('policy', selection).get('sampling', {})
    if sampling.get('logical_family') == 'sustained_piano':
        def declared(key):
            return grammar.get(key) if isinstance(grammar, dict) else getattr(grammar, key, None)
        if count != 8 or declared('pickup_duration') is not None or declared('meter_timeline') is not None:
            raise ValueError('SUSTAINED_BEAM_METRIC_FRAME')
        intervals = group_intervals(meter, groups)
        return dict.fromkeys(range(1, count + 1), intervals)
    return {bar.measure_index: bar.group_intervals for bar in
            metric_context_from_grammar(grammar, meter, groups, count)}


def metric_beaming_selected(selection):
    """Complete unclaimed runs of the metrical phrase after Cell planning."""
    if not selection:
        return False
    sampling = selection.get('policy', selection).get('sampling', {})
    if sampling.get('logical_family') == 'sustained_piano':
        # An ordinary pulse can contain a note run followed by a rest.
        # Its cell is indivisible for allocation, not for writing the beam.
        from .rule_sampling import selected
        return selected(selection)
    from .phrase_texture import mobile_register
    from .music_development import sentence_selected
    if sampling.get('logical_family') in ('wind_string_trio', 'string_quartet',
            'solo_pitched_wind_brass', 'fretted_guitar', 'pitched_marimba'):
        return sentence_selected(selection)
    return (sampling.get('logical_family') == 'grouped_piano' and
        (bool(sampling.get('variety', {}).get('phrase_interaction'))
         or bool(sampling.get('variety', {}).get('development')) and mobile_register(selection)))


# A motivic answer is a chord re-attack too, even after its own opening
# rest. Skipping it would connect two unrelated harmonies in the lane graph.
BLOCK_CARRIERS = ('offbeat_chords','sustained_chords','motivic_chords')


def _top(notes, lane):
    return max(p[0] for p in notes) if lane is None else notes[lane][0]


def _ordered_inversions(layers, valid):
    """Project viable accompaniment domains through every directed edge.

    A layer is (harmony, ordered lane identifiers, candidate pitch tuples).
    Each rolled figure is one decision even if its leaves have different
    attack times. Distinct re-attacks of a block chord are distinct layers.
    Only states with a reachable prefix and a complete suffix can reserve
    register. The final joint graph still owns all costs and selection.
    """
    if not layers:
        return ()
    domains = []
    edges = []
    for i, (h, lanes, options) in enumerate(layers):
        if not options:
            raise ValueError('PIANO_BLOCK_REGISTER_DOMAIN')
        if i:
            before, names, _ = layers[i-1]
            if before['harmony_id'] == h['harmony_id']:
                edges.append(None)
            else:
                # Keep the alignment by logical lane even for a new doubling.
                shared = [(a,lanes.index(k)) for a,k in enumerate(names) if k in lanes]
                arcs = [tuple(b for b, target in enumerate(options)
                              if all(valid(prior[u],target[v],before,h) for u,v in shared))
                        for prior in domains[-1]]
                viable = sorted({b for choices in arcs for b in choices})
                if not viable:
                    raise ValueError('PIANO_BLOCK_REGISTER_DOMAIN')
                remap = {old:new for new,old in enumerate(viable)}
                edges.append(tuple(tuple(remap[b] for b in choices) for choices in arcs))
                options = tuple(options[k] for k in viable)
        domains.append(options)
    live = set(range(len(domains[-1])))
    for i in range(len(edges)-1,-1,-1):
        arcs = edges[i]
        if arcs is None:
            live = set(range(len(domains[i])))
        else:
            live = {j for j, targets in enumerate(arcs) if live.intersection(targets)}
            domains[i] = tuple(p for j,p in enumerate(domains[i]) if j in live)
    return tuple(domains)


def _sounding_envelopes(intervals, registers, voicing, harmony_policy, contexts):
    """Resolve harmonic authority at the sounding carrier, not a nearby melody."""
    from collections import defaultdict
    from .constrained_voicing import candidates, slot_for
    from .register_plan import window_for
    from .register_feasibility import ratio
    from .tonal_grammar import resolution_valid
    by_bar = defaultdict(list)
    for h in contexts.values():
        onset = ratio(h['anchor']['onset'])
        by_bar[h['measure_index']].append((onset, onset+ratio(h['duration']), h))
    records = defaultdict(list)
    options = {}
    for v, m, start, end, lane in sorted(intervals):
        matches = [r for a,b,r in by_bar[m] if a <= start < end <= b]
        if len(matches)!=1:
            raise ValueError('PIANO_CARRIER_HARMONIC_BOUNDARY')
        h, = matches
        ref = h['harmony_ref']
        if (v,ref) not in options:
            slot = slot_for(voicing, v, ref)
            window = window_for(registers, v, m)
            values = candidates(h['root_step'], h['root_alter'], h['recipe'],
                                harmony_policy['policy_id'], slot)
            domain = tuple(c.pitches for c in values if all(
                window['sounding_min']<=p[0]<=window['sounding_max'] for p in c.pitches))
            options[v,ref] = h,tuple(slot['lane_order']),domain
        grouped = records[v]
        if (lane is None or not grouped or grouped[-1][0][0]['harmony_ref'] != ref
                or grouped[-1][1][-1][2] is None):
            grouped.append((options[v,ref], []))
        grouped[-1][1].append((start,end,lane))
    active = defaultdict(list)
    for layers in records.values():
        survivors = _ordered_inversions([r[0] for r in layers],resolution_valid)
        for ((h,_,_), spans), choices in zip(layers,survivors,strict=True):
            for start,end,lane in spans:
                tops = tuple(sorted({_top(p,lane) for p in choices}))
                active[h['measure_index']].append((start,end,tops))
    return active


def reserve_chord_room(rows, plan, registers, voicing, harmony_policy, intervals, contexts):
    """Reserve the actual sounding footprint of reachable inversions.

    At each overlap, every surviving accompaniment attack requires at
    least this height below the lead. Only the sounding member of a
    rolled figure counts. This is a necessary bound, not a choice of path.
    """
    if not voicing or plan.get('kind')!='grouped' or not local_texture_selected(plan):
        return
    from .phrase_texture import mobile_register
    if not mobile_register(plan) or plan['theory']['style']=='strict-four-part-v1':
        return
    active = _sounding_envelopes(intervals, registers, voicing, harmony_policy, contexts)
    for row in rows:
        spans = []
        for left, right, tops in active[row['harmony']['measure_index']]:
            if right <= row['onset'] or left >= row['onset'] + row['duration']:
                continue
            row['low'] = max(row['low'], tops[0] + 1)
            overlap = min(right, row['onset']+row['duration']) - max(left, row['onset'])
            spans.append((tops, overlap))
        if spans and plan['policy'].get('register_style') == 'balanced':
            # A downstream voicing draw cannot bring a high melody back
            # within an octave if *every* legal sounding lane is too low.
            # Feed this optimistic lower bound into the melody preference
            # before that draw. It never eliminates an octave or substitutes
            # for the complete voicing graph's duration and order checks.
            costs = _exposure_costs(row['low'], row['high'], spans)
            row['exposed_register_cost'] = [costs.get(n, 0) for n in range(row['low'], row['high']+1)]
            # A figure has a sounding lane, not a constant upper chord.
            # Use the lower median of that lane's distinct legal heights.
            # Weight by overlap so a brief low passing member cannot pull
            # every long melodic note towards the bottom register.
            ranks = sorted((tops[(len(tops)-1)//2], dt) for tops, dt in spans)
            halfway = sum(dt for _, dt in ranks) / 2
            for representative, dt in ranks:
                halfway -= dt
                if halfway <= 0:
                    row['inner_reference'] = representative
                    break


def _exposure_costs(low, high, spans):
    """Charge only the unavoidable part of an exposed melodic interval."""
    result = {}
    for pitch in range(low, high+1):
        pressure = Fraction()
        for tops, duration in spans:
            closest = next((top for top in reversed(tops) if top < pitch), None)
            if closest is not None:
                pressure += duration * max(0, pitch - closest - 11)
        if pressure:
            result[pitch] = int(pressure * 24)
    return result


def piano_spacing(candidates, start, end, melody, attacks=()):
    """Hard voice order and a soft, duration-weighted upper-part distance.

    Attacks are (lane, duration) on the actual arpeggio clock. A block chord
    instead holds every member. No objective changes the free sampling law.
    """
    length = end - start
    if length <= 0 or not candidates:
        raise ValueError('PIANO_SPACING_DOMAIN')
    intervals = []
    cursor = start
    for lane, duration in attacks or ((None, length),):
        if duration <= 0:
            raise ValueError('PIANO_SPACING_DURATION')
        stop = cursor + duration
        for a, b, pitches in melody:
            if a < stop and cursor < b:
                intervals.append((lane, min(pitches), min(stop,b)-max(cursor,a)))
        cursor = stop
    if cursor != end:
        raise ValueError('PIANO_SPACING_CLOSURE')
    occupied = {lane for lane, _ in attacks}
    allowed, costs = [], []
    for pitches in candidates:
        if attacks and occupied != set(range(len(pitches))):
            raise ValueError('PIANO_SPACING_LANE_COVERAGE')
        pressure = Fraction()
        valid = True
        for lane, ceiling, overlap in intervals:
            distance = ceiling - (max(pitches) if lane is None else pitches[lane])
            if distance <= 0:
                valid = False
                break
            # Prefer an inner line within an octave. A wider voicing is
            # still legal, and silence contributes no vertical pressure.
            # Charge the exposed part of a moving chord, with a
            # steeper shoulder above a twelfth. Keep exact overlap before
            # integer quantization. This cost is not a hard pitch bound.
            pressure += overlap * (6*max(0, distance-11)
                                    + 6*max(0, distance-18) + 2*max(0, 3-distance))
        allowed.append(valid)
        # Do not give a full-bar exposed gap the same weight as a
        # fleeting subdivision. Keep the single attack cost for short
        # slots, then integrate each additional quarter of exposure.
        costs.append(int(pressure/min(length, Fraction(1, 4))))
    return tuple(allowed), tuple(costs)


def occupancy_key(windows):
    """Bind graph reuse to exact local attack order, clocks and ownership."""
    return [[voice, bar, list(onset.as_integer_ratio()),
             [[lane, *duration.as_integer_ratio()] for lane, duration in attacks]]
            for (voice, bar, onset), attacks in sorted(windows.items())]


def local_texture_selected(selection):
    from .selection_law import mode_for
    from .phrase_texture import selected
    from .musical_variety import options
    return selected(selection) and mode_for(selection) is not None and options(selection)['accompaniment'] == 'auto'


def interval_texture_choice(selection, meter, groups, measure, start, duration, intent_pattern):
    """Choose only feasible existing cells before a harmonic interval is fixed.

    Explicit accompaniment never enters this automatic local domain. A short
    interval can use a complete chord while longer intervals still arpeggiate;
    no chord tone is discarded or carried past its harmony by this decision.
    """
    if not local_texture_selected(selection):
        return None
    from .selection_law import mode_for, laws_for, draw
    from .musical_variety import options
    from .rule_sampling import address
    owned = next((row for row in selection.get('development', {}).get('interactions', ())
        if row['measure_index'] == measure and row['responder_role'] == 'broken_chord'), None)
    if owned is not None:
        if start != 0 or duration != Fraction(*meter):
            raise ValueError('FUNCTIONAL_DIALOGUE_HARMONY_SPLIT')
        law = laws_for(mode_for(selection), selection['policy']['root_seed'],
            'phrase_dialogue', (owned['section_id'],))[0]
        return dict(measure_index=measure, onset=start, duration=duration,
            intent_pattern=intent_pattern, pattern='motivic_chords',
            candidate_patterns=('motivic_chords',), selection_law=law)
    from .rule_sampling import RHYTHM_LIMITS
    policy = selection.get('policy', selection)
    shortest = RHYTHM_LIMITS[int(policy['difficulty'][1])-1]
    candidates = []
    for pattern in options(selection)['texture_palette']:
        specs = grouped_cells(meter, groups, role='accompaniment', measure=measure,
            start=start, duration=duration, pattern=pattern, texture_selected=True)
        # A single beat can carry three attacks only by going beyond
        # eighths. Check rests and attacks against the same grade ceiling
        # before drawing from this interval's palette.
        if any(base > shortest for c in specs for base, _ in c.durations):
            continue
        attacks = sum(len(c.durations)-len(c.rest_indices) for c in specs)
        if attacks >= (3 if pattern == 'voiced_arpeggio' else 1):
            candidates.append(pattern)
    if not candidates:
        raise ValueError('LOCAL_TEXTURE_NO_FEASIBLE_PATTERN')
    episode = (measure, str(start), str(duration))
    law = laws_for(mode_for(selection), policy['root_seed'], 'accompaniment_interval', (episode,))[0]
    from .music_development import evolving
    # The multi-bar draw already committed this gesture. Use a local draw
    # only if a short harmony cannot host the gesture's complete chord.
    if 'development' in selection and evolving(selection) and intent_pattern in candidates:
        candidates = [intent_pattern]
        law, = laws_for(mode_for(selection),policy['root_seed'],'texture_phrase',(
            next(b['development']['phrase_id'] for b in selection['bars']
                 if b['texture']==intent_pattern and b['measure_index']==measure),))
        pattern = intent_pattern
    else:
        pattern = draw(law, address(selection,'texture','interval',*episode), tuple(candidates),
            costs=[0 if candidate == intent_pattern else 8 for candidate in candidates])
    return dict(measure_index=measure,onset=start,duration=duration,intent_pattern=intent_pattern,
        pattern=pattern,candidate_patterns=tuple(candidates),selection_law=law)


def interval_pattern_at(intent_pattern, intervals, measure, onset):
    def fraction(value):
        return value if isinstance(value,Fraction) else Fraction(value['numerator'],value['denominator'])
    selected = [row for row in intervals or () if row['measure_index'] == measure
        and fraction(row['onset']) <= onset < fraction(row['onset'])+fraction(row['duration'])]
    if len(selected) > 1:
        raise ValueError('LOCAL_TEXTURE_OVERLAPPING_INTERVALS')
    return selected[0]['pattern'] if selected else intent_pattern


def group_intervals(meter, groups):
    from .meter_timeline import normalize_groups
    normalized = normalize_groups(meter, groups)
    cursor, result = Fraction(0), []
    for group in normalized:
        end = cursor + Fraction(group, meter[1])
        result.append((cursor, end))
        cursor = end
    return tuple(result)


def carried_figure(selection, voice, measure, start, duration, pattern):
    """One weak eighth crosses the declared interior beat in a whole-bar figure."""
    if not selection or pattern!='voiced_arpeggio':
        return None
    entries = next(((b.get('development') or {}).get('entry_plan')
                    for b in selection.get('bars', ())
                    if b['voice_id']==voice and b['measure_index']==measure), None)
    if not entries or 'carry_eighth' not in entries:
        return None
    if (tuple(selection['meter']) not in ((3,4),(4,4)) or start
            or duration != Fraction(*selection['meter']) or len(entries)!=selection['meter'][0]
            or entries.count('carry_eighth')!=1 or entries[0]!='material'
            or set(entries)-{'material','carry_eighth'}):
        raise ValueError('PHRASE_CARRY_GRID')
    beat = entries.index('carry_eighth')
    result = []
    for i in range(len(entries)):
        if i == beat-1:
            result.extend((GroupedCell(((8,0),)), GroupedCell(((4,0),))))
        elif i == beat:
            result.append(GroupedCell(((8,0),)))
        else:
            result.append(GroupedCell(((8,0),(8,0)), True))
    return tuple(result)


def grouped_cells(meter, groups, *, role, measure, start, duration, pattern=None, texture_selected=False, virtual=False,
                  pickup_phase=None):
    """Closed exact-time recipes; no pitches, randomness or completed events."""
    intervals = group_intervals(meter, groups)
    if pickup_phase is not None:
        nominal = Fraction(*meter)
        actual = nominal - pickup_phase if type(pickup_phase) is Fraction else None
        if (tuple(meter) not in {(4, 4), (6, 8)} or actual not in
                {Fraction(1, 8), Fraction(1, 4), Fraction(3, 8)} or pickup_phase <= 0
                or type(measure) is not int or measure != 1 or type(start) is not Fraction
                or type(duration) is not Fraction or duration <= 0
                or start not in {max(a, pickup_phase) - pickup_phase for a, b in intervals if b > pickup_phase}
                or start + duration not in {b - pickup_phase for a, b in intervals if b > pickup_phase}
                or not 0 <= start < start + duration <= actual
                or role == 'melody' and (start != 0 or duration != actual)):
            raise ValueError('GROUPED_ACCOMPANIMENT_PICKUP_CONTEXT')
        # Compile the same nominal pattern, then intersect its pre-event cells
        # with the explicit pickup window. No source time is added or shifted.
        nominal_cells = grouped_cells(meter, groups, role=role, measure=measure,
            start=Fraction(0), duration=nominal, pattern=pattern,
            texture_selected=texture_selected, virtual=virtual)
        from .binary_rhythm import split_binary
        first, last = pickup_phase + start, pickup_phase + start + duration
        cursor, result = Fraction(0), []
        for cell in nominal_cells:
            values, rests = [], []
            for index, (base, dots) in enumerate(cell.durations):
                end = cursor + Fraction(2 ** (dots + 1) - 1, base * 2 ** dots)
                left, right = max(cursor, first), min(end, last)
                if left < right:
                    selected = ((base, dots),) if (left, right) == (cursor, end) else tuple(
                        (b, d) for b, d, _ in split_binary(right - left))
                    if index in cell.rest_indices:
                        rests.extend(range(len(values), len(values) + len(selected)))
                    values.extend(selected)
                cursor = end
            if values:
                result.append(GroupedCell(tuple(values), cell.beam and len(values) > 1
                    and all(b >= 8 for b, _ in values), tuple(rests)))
        if sum((Fraction(2 ** (d + 1) - 1, b * 2 ** d) for c in result for b, d in c.durations), Fraction(0)) != duration:
            raise ValueError('GROUPED_ACCOMPANIMENT_PICKUP_CLOSURE')
        return tuple(result)
    if (type(measure) is not int or measure < 1 or type(start) is not Fraction
            or type(duration) is not Fraction or duration <= 0
            or start not in {a for a, _ in intervals}
            or start + duration not in {b for _, b in intervals}
            or role not in {"melody", "accompaniment"}
            or role == "melody" and (start != 0 or duration != Fraction(*meter))
            or role == "accompaniment" and pattern not in (PATTERNS + ('voiced_arpeggio', 'sustained_chords') if texture_selected else PATTERNS)):
        raise ValueError("GROUPED_ACCOMPANIMENT_SPAN_CONTEXT")
    result = []
    if texture_selected and role == 'accompaniment' and pattern in {'voiced_arpeggio', 'sustained_chords'}:
        if pattern == 'voiced_arpeggio' and not virtual:
            count = duration * 8
            if count.denominator != 1:
                raise ValueError('PLANNED_TEXTURE_EIGHTH_GRID')
            if tuple(meter) == (3, 4) and count == 2:
                # A 2+1 or 1+2 beat harmonic split still needs the three
                # upper members in its short interval. Keep the downbeat
                # and the next chord boundary fixed.
                return (GroupedCell(((8, 0), (16, 0), (16, 0)), True),)
            group = 3 if tuple(meter) == (6, 8) and len(intervals) == 2 else 2
            return tuple(GroupedCell(((8, 0),) * min(group, int(count)-i), min(group, int(count)-i) > 1)
                for i in range(0, int(count), group))
        from .binary_rhythm import split_binary
        return tuple(GroupedCell(((base, dots),)) for base, dots, ratio in split_binary(duration))
    holds = {Fraction(1, 4): (4, 0), Fraction(3, 8): (4, 1), Fraction(1, 2): (2, 0)}
    for index, (left, right) in enumerate(intervals):
        if not start <= left < right <= start + duration:
            continue
        length = right - left
        if role == "melody":
            if (measure + index) % 2 == 0:
                result.append(GroupedCell((holds[length],)))
            elif length == Fraction(1, 4):
                result.append(GroupedCell(((8, 0), (8, 0)), True))
            elif length == Fraction(3, 8):
                result.extend((GroupedCell(((4, 0),)), GroupedCell(((8, 0),))))
            else:
                result.extend((GroupedCell(((4, 0),)), GroupedCell(((8, 0), (8, 0)), True)))
        elif pattern == "broken_eighths":
            count = int(length * 8)
            result.append(GroupedCell(((8, 0),) * count, count > 1))
        else:
            rest = (4, 0) if length == Fraction(1, 2) else (8, 0)
            attack = (8, 0) if length == Fraction(1, 4) else (4, 0)
            result.append(GroupedCell((rest, attack), False, (0,)))
    return tuple(result)


def grouped_offbeat_rest(meter, groups, onset, duration, *, pickup_phase=None):
    """Exact prescribed rest immediately before this group's offbeat attack."""
    if pickup_phase is not None:
        if (type(pickup_phase) is not Fraction or pickup_phase <= 0
                or tuple(meter) not in {(4, 4), (6, 8)}
                or Fraction(*meter) - pickup_phase not in {Fraction(1, 8), Fraction(1, 4), Fraction(3, 8)}):
            raise ValueError('GROUPED_ACCOMPANIMENT_PICKUP_CONTEXT')
        onset += pickup_phase
    for start, end in group_intervals(meter, groups):
        rest = Fraction(1, 4) if end - start == Fraction(1, 2) else Fraction(1, 8)
        if onset == start + rest and onset + duration == end:
            return rest
    return None


def normalize_policy(value):
    defaults = {"policy_id": POLICY, "piano_voice_count": 3,
                "patterns": ["broken_eighths"], "chord_size": 3}
    if type(value) is not dict or set(value) - set(defaults):
        raise ValueError("ACCOMPANIMENT_POLICY_FIELDS")
    row = {**defaults, **value}
    if row.get('policy_id') in TEXTURE_POLICIES:
        if (row['piano_voice_count'] not in ((3,4) if row['policy_id']==PHRASE_TEXTURE_POLICY else (3,)) or type(row['piano_voice_count']) is not int
                or type(row['chord_size']) is not int or row['chord_size'] not in
                    ((3,) if row['policy_id'] == RULE_TEXTURE_POLICY else (3, 4) if row['policy_id'] == DIFFICULTY_TEXTURE_POLICY else (4,))
                or type(row['patterns']) is not list or not 8 <= len(row['patterns']) <= (64 if row['policy_id'] in (TEXTURE_V2_POLICY,PHRASE_TEXTURE_POLICY) else 32)
                or any(type(p) is not str or p not in {'offbeat_chords','voiced_arpeggio','sustained_chords'} for p in row['patterns'])):
            raise ValueError('PLANNED_TEXTURE_POLICY')
        return {**row, 'patterns': list(row['patterns'])}
    if (type(row["policy_id"]) is not str or row["policy_id"] not in POLICIES
            or type(row["piano_voice_count"]) is not int
            or row["piano_voice_count"] != 3 or type(row["chord_size"]) is not int
            or row["chord_size"] != (4 if row['policy_id'] == VOICED_POLICY else 3) or type(row["patterns"]) is not list
            or not 1 <= len(row["patterns"]) <= 2
            or any(type(p) is not str or p not in PATTERNS for p in row["patterns"])
            or len(set(row["patterns"])) != len(row["patterns"])):
        raise ValueError("ACCOMPANIMENT_POLICY_VALUE")
    if row['policy_id'] == VOICED_POLICY and row['patterns'] != ['offbeat_chords']:
        raise ValueError('ACCOMPANIMENT_FOUR_NOTE_OFFBEAT_REQUIRED')
    return {**row, "patterns": list(row["patterns"])}


def pattern_for_measure(patterns, phrase_measures, measure, *, policy_id=None):
    """Use the requested order and C1 block length; never restart at a span."""
    if policy_id in TEXTURE_POLICIES:
        if type(measure) is not int or not 1 <= measure <= len(patterns):
            raise ValueError('PLANNED_TEXTURE_BAR')
        return patterns[measure-1]
    if (type(phrase_measures) is not int or phrase_measures not in {2, 4}
            or type(measure) is not int or measure < 1
            or type(patterns) not in {list, tuple} or not 1 <= len(patterns) <= 2
            or any(type(p) is not str or p not in PATTERNS for p in patterns)
            or len(set(patterns)) != len(patterns)):
        raise ValueError("ACCOMPANIMENT_PATTERN_PHASE")
    return patterns[((measure - 1) // phrase_measures) % len(patterns)]


def supports_planned_piano(policy):
    """Supported piano policies; the request owner checks their conjunctions."""
    if type(policy) is not dict:
        return False
    if policy.get("policy_id") in POLICIES:
        try:
            return policy == normalize_policy(policy)
        except ValueError:
            return False
    return (policy.get("policy_id") == "sustained-piano-polyphony-v1"
            and policy.get("texture") == "melody_arpeggio_bass"
            and policy.get("partial_ties") is False)


def check_context(*, family, meter, grammar, register_profile, rest_plan, policy_id=POLICY, music_context=None):
    metered = policy_id == METERED_POLICY
    grouped = policy_id in GROUPED_POLICIES
    if policy_id == PHRASE_TEXTURE_POLICY:
        from .phrase_texture import selected
        if not isinstance(music_context, dict) or not selected(music_context.get('score_variation')):
            raise ValueError('PHRASE_TEXTURE_EXPLICIT_CONTEXT_REQUIRED')
    if policy_id == RULE_TEXTURE_POLICY:
        from .rule_sampling import selected
        if (not isinstance(music_context, dict) or not selected(music_context.get('score_variation'))
                or any(k in music_context for k in ('voicing', 'piano_layout'))):
            raise ValueError('RULE_TEXTURE_EXPLICIT_SAMPLER_REQUIRED')
    if policy_id in {VOICED_POLICY, *TEXTURE_POLICIES} - {RULE_TEXTURE_POLICY} and (type(music_context) is not dict
            or 'voicing' not in music_context or 'piano_layout' in music_context):
        raise ValueError('ACCOMPANIMENT_FOUR_NOTE_VOICING_REQUIRED')
    if policy_id in TEXTURE_POLICIES and 'score_variation' not in music_context:
        raise ValueError('PLANNED_TEXTURE_VARIATION_REQUIRED')
    if policy_id == TEXTURE_V2_POLICY and not form_graph(music_context['score_variation']):
        raise ValueError('PLANNED_TEXTURE_V2_CONTEXT')
    from .variation_context import part_complexity
    if policy_id == DIFFICULTY_TEXTURE_POLICY or policy_id == TEXTURE_V2_POLICY and part_complexity(music_context.get('score_variation')):
        from .difficulty import selected, grade
        selection = music_context.get('score_variation')
        if not selected(selection):
            raise ValueError('DIFFICULTY_TEXTURE_CONTEXT')
        if grade(selection) <= 2 and any(len(slot.get('occurrences', ())) > 3
                for slot in music_context['voicing'].get('slots', ())):
            raise ValueError('DIFFICULTY_EXPLICIT_CHORD_CARDINALITY')
    from .meter_timeline import GROUPED_METERS, selected
    if (policy_id not in POLICIES or family != "piano_grand_staff"
            or tuple(meter) not in (GROUPED_METERS if grouped else {(4, 4), (3, 4)} if metered else {(4, 4)})
            or register_profile != "normal" or rest_plan != "none"):
        raise ValueError("ACCOMPANIMENT_PIANO_FRAME_SCOPE")
    if (type(grammar) is not dict or grammar.get("policy_id") != "planned-tonal-rhythm-v1"
            or type(grammar.get("continuity")) is not dict
            or type(grammar["continuity"].get("phrase_measures")) is not int
            or grammar["continuity"]["phrase_measures"] not in {2, 4}):
        raise ValueError("ACCOMPANIMENT_C1_PHRASE_REQUIRED")
    if grouped and grammar.get('mode') == 'minor' and music_context is not None:
        if 'tonal_context' in grammar:
            from .tonal_context import check_context as check_tonal_context
            check_tonal_context(family, music_context)
        else:
            from .composable_minor import check_context as check_minor_context
            check_minor_context(family, music_context, grammar=grammar)
        if ((music_context['meter_count'], music_context['meter_unit']) != tuple(meter)
                or music_context['register_profile'] != register_profile or music_context['rest_plan'] != rest_plan
                or music_context['polyphony']['policy_id'] != policy_id):
            raise ValueError('COMPOSABLE_MINOR_CONTEXT_SCOPE')
    if grouped and (grammar['continuity'].get('policy_id') != 'role-aware-phrase-continuity-v3'
            or not selected(grammar) or grammar.get('mode') != 'major'
                and (grammar.get('mode') != 'minor' or music_context is None)):
        raise ValueError("GROUPED_ACCOMPANIMENT_COMBINATION_REQUIRED")
    if metered and (grammar['continuity'].get('policy_id') != 'role-aware-phrase-continuity-v2'
            or type(grammar.get('meter_timeline')) is not dict
            or grammar['meter_timeline'].get('policy_id') != 'bar-meter-timeline-v1'
            or grammar.get('mode') != 'major'):
        raise ValueError("METERED_ACCOMPANIMENT_COMBINATION_REQUIRED")
