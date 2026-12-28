"""Finite material and interaction planning for the current section strategy.

This module allocates no Score events. It fixes ordinary Fraction rhythm slots,
material provenance and pitch-domain ranks before the existing Cell owner runs.
"""
from dataclasses import replace
from bisect import insort
from fractions import Fraction
from functools import lru_cache
from itertools import combinations

from score_data_generator.contracts.composition_strategy import (
    ProceduralStrategyPlan, ProceduralStrategySelection, StrategyContact,
    StrategyField, StrategyInteraction, StrategyLine, StrategyMaterial,
    StrategyMaterialOperation, StrategyMaterialOrigin, StrategyMotifAtom,
    StrategyAnswerEnding, StrategyPercussionAttack, StrategyPlacement, StrategyRhythmSlot,
    StrategyEpisodeMember, StrategyPitchEpisode,
    StrategyRhythmWindow, StrategySection, StrategySectionTarget, StrategyWindow,
)

# Stable address namespace used by current frozen music, not an accepted policy.
MATERIAL_SEED_DOMAIN = 'bounded-composition-strategy-v4'
ALGORITHM = 'independent-field-finite-pitch-episodes'
ORDINARY = tuple(sorted({Fraction(n, d) for d in (1, 2, 4, 8, 16, 32)
    for n in (1, 3) if n == 1 or d >= 2}))


def _draw(seed, *address, values, costs=None):
    from .composition_strategy import pick
    return pick(seed, *address, values=values, costs=costs, policy=MATERIAL_SEED_DOMAIN)


def transform_atoms(atoms, operations):
    """Ordered bounded transformations; never clamp pitch or round duration."""
    result = tuple(atoms)
    if not 2 <= len(result) <= 16 or len(operations) > 3:
        raise ValueError('STRATEGY_MATERIAL_BOUNDS')
    for operation in operations:
        kind, arg = operation.kind, operation.argument
        if type(arg) is not int:
            raise ValueError('STRATEGY_MATERIAL_OPERATION')
        if kind == 'identity' and arg == 0:
            pass
        elif kind == 'inversion' and arg == 0:
            result = tuple(replace(a, rank_offset=None if a.rank_offset is None else -a.rank_offset) for a in result)
        elif kind == 'retrograde' and arg == 0:
            result = tuple(reversed(result))
        elif kind == 'rotate' and 0 <= arg < len(result):
            result = result[arg:] + result[:arg]
        elif kind == 'shift' and -3 <= arg <= 3:
            result = tuple(replace(a, rank_offset=None if a.rank_offset is None else a.rank_offset + arg) for a in result)
        elif kind in ('augment', 'diminish') and arg == 2:
            ratio = Fraction(2) if kind == 'augment' else Fraction(1, 2)
            result = tuple(replace(a, duration=a.duration * ratio) for a in result)
        elif kind == 'compound_to_simple' and arg == 0:
            result = tuple(replace(a, duration=a.duration * Fraction(2, 3)) for a in result)
        else:
            raise ValueError('STRATEGY_MATERIAL_OPERATION')
    if (any(type(a.duration) is not Fraction or a.duration not in ORDINARY or type(a.emphasis) is not bool
            or a.rank_offset is not None and type(a.rank_offset) is not int
            or a.rank_offset is None and a.emphasis for a in result)
            or sum(a.rank_offset is not None for a in result) < 2):
        raise ValueError('STRATEGY_MATERIAL_ATOMS')
    return result


def replay_material(material, earlier):
    """Replay earlier slices and transforms without a composer or native import."""
    if not material.origins:
        if material.operations:
            raise ValueError('STRATEGY_MATERIAL_FRESH_OPERATIONS')
        return transform_atoms(material.atoms, ())
    if not 1 <= len(material.origins) <= 2:
        raise ValueError('STRATEGY_MATERIAL_ORIGINS')
    atoms = ()
    for origin in material.origins:
        parent = earlier.get(origin.material_id)
        if (parent is None or type(origin.start_atom) is not int
                or type(origin.stop_atom) is not int
                or not 0 <= origin.start_atom < origin.stop_atom <= len(parent.atoms)):
            raise ValueError('STRATEGY_MATERIAL_EARLIER_REFERENCE')
        atoms += parent.atoms[origin.start_atom:origin.stop_atom]
    return transform_atoms(atoms, material.operations)


def _structure_seed(seed, selection, parts, voices):
    """Independent compositions share form within a roster, not across rosters.

    Names, display staves, generated IDs and layout do not take part. A fixed
    form or an arrangement keeps its original section address.
    """
    if selection.get('development_scope') != 'independent' or selection['form'] != 'auto':
        return seed
    from .rule_sampling import integer
    roster = [(part.instrument_id, [v.role for v in voices if v.part_id == part.part_id])
              for part in parts]
    return integer([MATERIAL_SEED_DOMAIN, seed, 'form_for_roster', roster], 2**63)


def _sections(seed, count, form, complexity=None, *, minimum_sections=1, mode=None,
              independent=False, arc=None):
    if form != 'auto':
        from .composition_strategy import _sections as named_sections
        return named_sections(seed, count, form, policy=MATERIAL_SEED_DOMAIN, mode=mode)
    # One sustained organization is a legitimate automatic simple form. A
    # declared authority transition still requires at least two sections.
    maximum = min(complexity.max_auto_sections if complexity else 8, count // 2)
    if arc is not None:
        minimum_sections = max(3, minimum_sections)
    cardinalities = tuple(range(max(minimum_sections, (count+31)//32), maximum + 1))
    k = _law_draw(seed, mode, 'structure', 'section_count', values=cardinalities,
        costs=[abs(4*n-count)//2 for n in cardinalities]) if mode else _draw(
            seed, 'structure', 'section_count', values=cardinalities)
    remaining = count
    lengths = []
    if mode:
        from .rule_sampling import choose
        from .selection_law import laws_for
        law, = laws_for(mode,seed,'structure',('partition',))
    for i in range(k - 1):
        domain = tuple(n for n in range(2, remaining - 2 * (k - i - 1) + 1)
            if n <= 32 and remaining - n <= 32 * (k - i - 1))
        costs = [abs(n - Fraction(count, k)) for n in domain]
        if mode:
            from .development_arc import suffix_count
            # Drawing a uniform prefix heavily compressed the last section.
            # One free unit is the complete ordered partition given k.
            n = choose([MATERIAL_SEED_DOMAIN, seed, 'structure','length',i],
                       domain, weights=[suffix_count(remaining-n, (2,)*(k-i-1)) for n in domain],
                       costs=None if law=='free' else costs)
        else:
            n = _draw(seed, 'structure', 'length', i, values=domain, costs=costs)
        lengths.append(n)
        remaining -= n
    lengths.append(remaining)
    links = {}
    if arc is not None:
        from .development_arc import reserve_links
        law, = laws_for(mode,seed,'structure',('subject_links',))
        links = reserve_links(law,[MATERIAL_SEED_DOMAIN,seed,'structure','subject_links'],lengths,arc)
    result = []
    start = 1
    for i, length in enumerate(lengths):
        reference = None
        if i in links:
            reference = links[i][0]
        elif i and not mode:
            reference = _draw(seed, 'structure', 'reference', i, values=(None, *range(i)))
        elif i:
            from .development_arc import earlier_source
            law, = laws_for(mode, seed, 'phrase_link', (i,))
            reference = earlier_source(law, [MATERIAL_SEED_DOMAIN, seed, 'phrase_link', i],
                lengths, [s.reference for s in result], can_start=True, prefer_return=i == k-1)
        transform = 'identity'
        if i in links:
            transform = links[i][1]
        elif reference is not None:
            options = ('identity', 'inversion', 'retrograde', 'rotate')
            if independent:
                parent = result[reference]
                # Two successive inversions or reversals can cancel the
                # development. Allow the literal recall, but prefer a new
                # treatment if the previous transformation was involutive.
                transform = _law_draw(seed, mode, 'development', i, 'transform',
                    values=options, costs=[
                        7*int(op == parent.transformation and op in ('inversion', 'retrograde'))
                        + 4*int(op == 'identity' and i-reference == 1)
                        + 4*int(op != 'identity' and i == k-1 and reference == 0)
                        for op in options])
            else:
                transform = _draw(seed, 'structure', 'transform', i, values=options)
        function = ('statement' if i == 0 else 'contrast' if reference is None else
                    'return' if transform == 'identity' else 'development')
        if independent and mode and not i:
            from .development_arc import opening
            law, = laws_for(mode, seed, 'structure', ('opening',))
            function = opening(law, [MATERIAL_SEED_DOMAIN, seed, 'structure', 'opening'],
                               has_following=k >= 2)
        elif mode and not i and k >= 2:
            function = _law_draw(seed, mode, 'structure', 'opening',
                values=('statement', 'introduction'), costs=(0, 2))
        elif mode and reference is None and 0 < i < k-1:
            deferred = independent and not any(s.function == 'statement' for s in result)
            function = _law_draw(seed, mode, 'structure', ('bridge', i),
                values=('contrast', 'transition', 'statement') if deferred else ('contrast', 'transition'),
                costs=(3, length, 0) if deferred else (0, length))
        result.append(StrategySection('section_' + str(i + 1), start,
            start + length - 1, function, reference, transform))
        start += length
    return tuple(result)


@lru_cache(maxsize=96)
def _completion_problem(length, unit, activity, final_lengths=None):
    """Share only exact suffix counts on this immutable rhythm domain.

    No RNG choices, pitch, slot or parent data enter the table. A passage
    with a different held-tail obligation cannot hit the same cache key.
    """
    minimum = Fraction(1, min(32, unit))
    domain = tuple(x for x in ORDINARY if minimum <= x <= length
        and (activity == 'spare' or x <= Fraction(3, max(4, unit))))
    # A fine duration is admitted only when the exact interval cannot lie on
    # the selected grid. Merely being representable at 1/32 is not a reason to
    # put 1/32 into every ordinary completion domain.
    if (length / minimum).denominator != 1:
        from math import lcm
        required_unit = lcm(length.denominator, minimum.denominator)
        if required_unit > 32:
            raise ValueError('STRATEGY_MATERIAL_RHYTHM_GRID')
        domain = tuple(x for x in ORDINARY if Fraction(1, required_unit) <= x <= length
            and (activity == 'spare' or x <= Fraction(3, max(4, unit))))
    @lru_cache(maxsize=None)
    def completions(rest, count):
        if rest == 0:
            return int(count in (None, 0))
        if rest < 0 or count is not None and count <= 0:
            return 0
        return sum(completions(rest - x, None if count is None else count - 1)
            for x in domain if x <= rest and (x != rest or final_lengths is None or x in final_lengths))
    return minimum, domain, completions


def _partition(seed, address, length, unit, activity, *, atoms=None, final_lengths=None, law=None):
    """Free draws give each legal duration sequence of the chosen length one vote."""
    minimum, domain, feasible = _completion_problem(length, unit, activity, final_lengths)
    if not feasible(length, atoms):
        raise ValueError('STRATEGY_MATERIAL_RHYTHM_COMPLETION')
    result = []
    remaining = length
    while remaining:
        count = None if atoms is None else atoms - len(result)
        legal = tuple(x for x in domain if x <= remaining and
            (x != remaining or final_lengths is None or x in final_lengths)
            and feasible(remaining - x, None if count is None else count - 1))
        if law == 'rest':
            # A reserved silence is one musical decision. Prefer its longest
            # legal notation without adding probability mass for rest spellings.
            value = max(legal)
        elif law == 'free':
            from .rule_sampling import integer
            masses = [feasible(remaining-x, None if count is None else count-1) for x in legal]
            ticket = integer([MATERIAL_SEED_DOMAIN, seed, *address, len(result), str(remaining)], sum(masses))
            for value, mass in zip(legal, masses, strict=True):
                if ticket < mass:
                    break
                ticket -= mass
        else:
            value = _draw(seed, *address, len(result), str(remaining), values=legal,
                costs=[(-int(x * 32) if activity == 'spare' else 0) + (12 if x < minimum else 0) for x in legal])
        result.append(value)
        remaining -= value
    return tuple(result)


def _fresh_material(seed, section, length, unit, activity, rank_width=4, *, max_atoms=16,
                    final_lengths=None, mode=None, independent=False, moving_call=False, subject=False):
    # Probe completion, not discarded random realizations. Addressed draws do
    # not advance a stream; the selected count and its sampling remain exact.
    _, _, feasible = _completion_problem(length, unit, activity, final_lengths)
    minimum = 3 if subject else 2
    possible = tuple(n for n in range(minimum, max_atoms + 1) if feasible(length, n))
    if not possible:
        raise ValueError('STRATEGY_MATERIAL_RHYTHM_DOMAIN')
    from .selection_law import draw, laws_for
    law = laws_for(mode or 'context_weighted', seed, 'material_rhythm', (section.section_id,))[0]
    if mode and independent:
        focus = {'spare': 0, 'punctuated': 1, 'flow': 2}[activity]
        if section.function == 'development':
            # A fragment leaves space for continuation and dialogue.
            focus = min(focus, 1)
        goal = possible[focus*(len(possible)-1)//2]
        count = draw(law, [MATERIAL_SEED_DOMAIN, seed, 'material', section.section_id, 'length'],
                     possible, costs=[5*abs(n-goal) for n in possible])
    else:
        count = _draw(seed, 'material', section.section_id, 'length', values=possible)
    durations = _partition(seed, ('material', section.section_id, 'rhythm'),
        length, unit, activity, atoms=count, final_lengths=final_lengths, law=law)
    atoms = []
    previous = 0
    offsets = tuple(range(-(rank_width // 2), rank_width - rank_width // 2 + 1))
    if mode and independent:
        # Sample one number of internal breaths then their positions. Long
        # materials cannot collapse to two notes separated by filler rests.
        positions = list(range(1, count-1))
        limit = min(count-minimum, count//3)
        focus = {'spare': limit, 'punctuated': (limit+1)//2, 'flow': 0}[activity]
        base_address = [MATERIAL_SEED_DOMAIN, seed, 'material', section.section_id, 'breath']
        breaths = draw(law, [*base_address, 'count'], tuple(range(limit+1)),
                       costs=[8*abs(n-focus) for n in range(limit+1)])
        gaps = set()
        for step in range(breaths):
            j = draw(law, [*base_address, step], positions,
                     costs=[7*int(k-1 in gaps or k+1 in gaps) for k in positions])
            gaps.add(j)
            positions.remove(j)
        rests = tuple(j in gaps for j in range(count))
    else:
        rests = tuple(0 < j < count-1 and _draw(seed, 'material', section.section_id,
                      'rest', j, values=(False, False, False, True)) for j in range(count))
    sounding = tuple(j for j in range(count) if not rests[j])
    # Accent intent precedes the pitch path. A moving call can reiterate
    # an accent, articulate a new entry after a rest or be quoted literally.
    # A string of unaccented repetitions is not its only interval material.
    emphasis = tuple(not rest and (j == 0 or _draw(seed, 'material', section.section_id,
        'emphasis', j, values=(False, False, True))) for j, rest in enumerate(rests))
    contour = {}
    if independent and len(sounding) > 2:
        from .phrase_tones import rank_path
        law, = laws_for(mode or 'context_weighted', seed, 'material_motion', (section.section_id,))
        moving = tuple(j for j in sounding[1:] if moving_call and not emphasis[j])
        sampled = rank_path(offsets, sounding, law=law, moving=moving, subject=subject,
            address=[MATERIAL_SEED_DOMAIN, seed, 'material_motion', section.section_id, 'contour'])
        contour = {index:offsets[rank] for index,rank in zip(sounding[1:],sampled.path,strict=True)}
    for index, duration in enumerate(durations):
        rest = rests[index]
        if index == 0 or rest:
            offset = 0
        elif contour:
            offset = contour[index]
        elif index == count - 1 and all(a.rank_offset in (None, 0) for a in atoms):
            offset = _draw(seed, 'material', section.section_id, 'motion', index, values=tuple(n for n in offsets if n != 0))
        else:
            domain = tuple(n for n in offsets if abs(n - previous) <= 2)
            motion_costs = [2 if n == previous else 0 for n in domain]
            offset = (_law_draw(seed, mode, 'material_motion', section.section_id, index,
                values=domain, costs=motion_costs) if mode in ('mixed', 'free') else
                _draw(seed, 'material', section.section_id, 'motion', index,
                    values=domain, costs=motion_costs))
        atoms.append(StrategyMotifAtom(duration, None if rest else offset, emphasis[index]))
        if not rest:
            previous = offset
    return StrategyMaterial('material_' + section.section_id, section.section_id, (), (), tuple(atoms))


def _held_final_lengths(figure_length, bar_remaining):
    """Limit the original final atom before sampling a rhythm for a held answer.

    The responding figure lasts as long as the original call. The caller's
    final attack must cover both its original tail and that answer in one
    notatable held duration, within its own bar.
    """
    return frozenset(tail for tail in ORDINARY if tail < figure_length and any(
        tail + figure_length <= held <= bar_remaining - figure_length + tail for held in ORDINARY))


def _derived_time_fits(atoms, maximum, minimum):
    """The existing time or one legal diminution must fit before allocation."""
    duration = sum(a.duration for a in atoms)
    return duration <= maximum or (duration / 2 <= maximum
        and all(a.duration / 2 in ORDINARY and a.duration / 2 >= minimum for a in atoms))


def _reference_time_error(section, parent, maximum, minimum, partial):
    from json import dumps
    from score_data_generator.contracts.composition_strategy import plan_mapping
    error = ValueError('STRATEGY_MATERIAL_REFERENCE_TIME_DOMAIN')
    error.add_note('material_reference_context=' + dumps(dict(
        section=plan_mapping(section), parent=plan_mapping(parent),
        maximum=plan_mapping(maximum), minimum=plan_mapping(minimum), partial=partial),
        sort_keys=True, separators=(',', ':')))
    return error


def _compound_to_simple_fits(atoms, maximum, minimum, source_metric, target_metric, origin_end):
    if source_metric is None or target_metric is None:
        return False
    groups = source_metric.beat_groups
    # An additive measure can start with one compound beat. Establish the
    # position of the complete quote, including any skipped prefix. A later
    # group of three cannot confer the same authority on a duple opening.
    if (not groups or groups[0] != 3
            or any(g != 3 for g in groups) and origin_end > Fraction(3, source_metric.meter[1])
            or not target_metric.beat_groups or any(g != 1 for g in target_metric.beat_groups)
            or sum(source_metric.beat_groups) != source_metric.meter[0]
            or sum(target_metric.beat_groups) != target_metric.meter[0]
            or Fraction(1, target_metric.meter[1]) / Fraction(3, source_metric.meter[1]) != Fraction(2, 3)):
        return False
    scaled = tuple(a.duration * Fraction(2, 3) for a in atoms)
    return sum(scaled) <= maximum and all(d in ORDINARY and d >= minimum for d in scaled)


def _derived_material(seed, section, parent, maximum, *, partial=True, earlier=(), minimum=Fraction(1, 32),
        source_metric=None, target_metric=None, source_onset=Fraction(0), vary_time=False):
    origins = [StrategyMaterialOrigin(parent.material_id, 0, len(parent.atoms))]
    if partial and len(parent.atoms) > 2:
        slices = tuple((a, b) for a in range(len(parent.atoms) - 1)
            for b in range(a + 2, len(parent.atoms) + 1)
            if sum(x.rank_offset is not None for x in parent.atoms[a:b]) >= 2
            and parent.atoms[a].rank_offset is not None and parent.atoms[b - 1].rank_offset is not None)
        a, b = _draw(seed, 'material_slice', section.section_id, values=slices)
        origins = [StrategyMaterialOrigin(parent.material_id, a, b)]
    if partial and len(earlier) > 1 and _draw(seed, 'material_recombine', section.section_id, values=(False, False, True)):
        other_domain = tuple(m for m in earlier if m.material_id != parent.material_id)
        other = _draw(seed, 'material_recombine', section.section_id, 'other', values=other_domain)
        # Two earlier segments form one new material, not two simultaneous
        # authorities. Retain actual pitched endpoints in each finite segment.
        left = tuple((a, b) for a in range(len(parent.atoms)) for b in range(a + 1, len(parent.atoms) + 1)
            if parent.atoms[a].rank_offset is not None and parent.atoms[b - 1].rank_offset is not None and b - a <= 4)
        right = tuple((a, b) for a in range(len(other.atoms)) for b in range(a + 1, len(other.atoms) + 1)
            if other.atoms[a].rank_offset is not None and other.atoms[b - 1].rank_offset is not None and b - a <= 4)
        combinations = tuple((a, b, c, d) for a, b in left for c, d in right
            if 2 <= b - a + d - c <= 16
            and sum(x.duration for x in parent.atoms[a:b] + other.atoms[c:d]) <= maximum)
        if combinations:
            from .rule_sampling import integer
            index = integer([MATERIAL_SEED_DOMAIN, seed, 'material_recombine', section.section_id, 'slices'],
                len(combinations))
            a, b, c, d = combinations[index]
            origins = [StrategyMaterialOrigin(parent.material_id, a, b), StrategyMaterialOrigin(other.material_id, c, d)]
    arg = 1 if section.transformation == 'rotate' else 0
    op = StrategyMaterialOperation(section.transformation, arg)
    by_id = {m.material_id: m for m in (*earlier, parent)}
    initial = tuple(a for origin in origins for a in by_id[origin.material_id].atoms[origin.start_atom:origin.stop_atom])
    ordinary_fits = _derived_time_fits(initial, maximum, minimum)
    contract_metric = (not ordinary_fits and partial and len(origins) == 1
        and _compound_to_simple_fits(initial, maximum, minimum, source_metric, target_metric,
            source_onset + sum(a.duration for a in parent.atoms[:origins[0].stop_atom])))
    if not ordinary_fits and not contract_metric:
        # Preserve an already feasible addressed choice exactly. Only an
        # impossible, still pre-event partial reference chooses from the finite
        # legal origin domain; do not divide a 1/32 atom into an illegal 1/64.
        if not partial:
            raise _reference_time_error(section, parent, maximum, minimum, partial)
        legal = tuple((a, b) for a in range(len(parent.atoms) - 1)
            for b in range(a + 2, len(parent.atoms) + 1)
            if parent.atoms[a].rank_offset is not None and parent.atoms[b - 1].rank_offset is not None
            and sum(x.rank_offset is not None for x in parent.atoms[a:b]) >= 2
            and _derived_time_fits(parent.atoms[a:b], maximum, minimum))
        if not legal:
            raise _reference_time_error(section, parent, maximum, minimum, partial)
        a, b = _draw(seed, 'material_slice_feasible', section.section_id, values=legal)
        origins = [StrategyMaterialOrigin(parent.material_id, a, b)]
        initial = parent.atoms[a:b]
    transformed = transform_atoms(initial, (op,))
    # Keep actual attacks at both interaction endpoints. A rotation ending in a
    # rest is not silently repaired; only legal ordered transformations enter.
    if transformed[0].rank_offset is None or transformed[-1].rank_offset is None:
        legal = tuple(i for i in range(len(initial))
            if initial[i].rank_offset is not None and initial[i - 1].rank_offset is not None)
        if section.transformation != 'rotate' or not legal:
            raise ValueError('STRATEGY_MATERIAL_INTERACTION_ENDPOINT')
        op = StrategyMaterialOperation('rotate', _draw(seed, 'material_rotate', section.section_id, values=legal))
        transformed = transform_atoms(initial, (op,))
    operations = (op,)
    if contract_metric:
        # One referenced material keeps every attack/rest and their relative
        # time. Only its exact compound beat contracts to the target simple
        # beat; this is explicit material lineage, not a tempo or meter rewrite.
        operation = StrategyMaterialOperation('compound_to_simple', 0)
        operations += (operation,)
        transformed = transform_atoms(transformed, (operation,))
    if partial or vary_time:
        temporal = []
        for kind in ('augment', 'diminish'):
            try:
                altered = transform_atoms(transformed, (StrategyMaterialOperation(kind, 2),))
            except ValueError as error:
                if str(error) != 'STRATEGY_MATERIAL_ATOMS':
                    raise
            else:
                if sum(a.duration for a in altered) <= maximum and all(a.duration >= minimum for a in altered):
                    temporal.append((kind, altered))
        selected = _draw(seed, 'material_time_transform', section.section_id,
            values=(None, *(kind for kind, _ in temporal)))
        if selected is not None:
            operations += (StrategyMaterialOperation(selected, 2),)
            transformed = next(atoms for kind, atoms in temporal if kind == selected)
    if sum(a.duration for a in transformed) > maximum:
        if not _derived_time_fits(transformed, maximum, minimum):
            raise _reference_time_error(section, parent, maximum, minimum, partial)
        diminished = transform_atoms(transformed, (StrategyMaterialOperation('diminish', 2),))
        if sum(a.duration for a in diminished) > maximum:
            raise _reference_time_error(section, parent, maximum, minimum, partial)
        operations += (StrategyMaterialOperation('diminish', 2),)
        transformed = diminished
    return StrategyMaterial('material_' + section.section_id, section.section_id,
        tuple(origins), operations, transformed)


def performed_atoms(material, placement):
    """Apply the selected variation to this occurrence, preserving its origin."""
    atoms = material.atoms
    if placement.contour_transform == 'inversion':
        atoms = transform_atoms(atoms, (StrategyMaterialOperation('inversion'),))
    if placement.answer_ending is not None:
        ending = placement.answer_ending
        approach, arrival = atoms[-2:]
        atoms = (*atoms[:-2], replace(approach, duration=ending.penultimate_duration),
            replace(arrival, duration=ending.terminal_duration,
                rank_offset=arrival.rank_offset + ending.terminal_rank_shift))
    if placement.final_duration is not None:
        atoms = (*atoms[:-1], replace(atoms[-1], duration=placement.final_duration))
    return atoms


def placement_domain(plan, placement, *, center=None):
    """Public finite rank domain; the portable reader reconstructs it separately."""
    line = next(l for l in plan.lines if l.voice_id == placement.voice_id)
    window = next(w for w in plan.windows if w.voice_id == line.voice_id
        and w.start_measure <= placement.measure_index <= w.end_measure)
    if center is None:
        center = window.center
    field = next((f for f in plan.fields if f.start_measure <= placement.measure_index <= f.end_measure), None)
    material = next((m for m in plan.materials or () if m.material_id == placement.material_id), None)
    end = placement.onset + (sum(a.duration for a in performed_atoms(material, placement)) if material else Fraction(0))
    harmonies = tuple(h for h in plan.harmonic_intervals or () if h.measure_index == placement.measure_index
        and (h.onset <= placement.onset < h.onset+h.duration if material is None else
            h.onset < end and placement.onset < h.onset+h.duration))
    return tuple(n for n in range(max(line.sounding_min, center - 12),
        min(line.sounding_max, center + 12) + 1)
        if (line.allowed_pitches is None or n in line.allowed_pitches)
        and (field is None or n % 12 in field.pitch_classes)
        and all(n % 12 in harmony.pitch_classes for harmony in harmonies))


def _prefix(metric):
    result = [Fraction(0)]
    for measure in metric:
        result.append(result[-1] + measure.duration)
    return tuple(result)


def _position(prefix, value):
    for index, (begin, end) in enumerate(zip(prefix, prefix[1:]), 1):
        if begin <= value < end:
            return index, value - begin
    raise ValueError('STRATEGY_PLACEMENT_TIME_DOMAIN')


def placement_atoms(plan, placement, metric=None):
    """One atom owns one ordinary event; no atom crosses a source bar."""
    if metric is None:
        from .strategy_meter import metrics
        metric = metrics(plan, plan.sections[-1].end_measure)
    prefix = _prefix(metric)
    material = next(m for m in plan.materials if m.material_id == placement.material_id)
    section = next(s for s in plan.sections if s.section_id == material.section_id)
    cursor = prefix[placement.measure_index - 1] + placement.onset
    result = []
    for index, atom in enumerate(performed_atoms(material, placement)):
        bar, onset = _position(prefix, cursor)
        if (not section.start_measure <= bar <= section.end_measure
                or onset + atom.duration > metric[bar - 1].duration):
            raise ValueError('STRATEGY_PLACEMENT_BAR_BOUNDARY')
        result.append((bar, onset, atom.duration, atom.rank_offset, index))
        cursor += atom.duration
    return tuple(result)


def _placement_context_fits(plan, placement, metric):
    material = next(m for m in plan.materials if m.material_id == placement.material_id)
    section = next(s for s in plan.sections if s.section_id == material.section_id)
    window = next(w for w in plan.windows if w.voice_id == placement.voice_id
        and w.start_measure <= placement.measure_index <= w.end_measure)
    field = next((f for f in plan.fields
        if f.start_measure <= placement.measure_index <= f.end_measure), None)
    limit = min(window.end_measure, section.end_measure,
        field.end_measure if field is not None else len(metric))
    prefix = _prefix(metric)
    end = prefix[placement.measure_index-1] + placement.onset + sum(a.duration for a in performed_atoms(material, placement))
    return end <= prefix[limit]


def _placement_anchors(plan, candidate, material, domain, setup, atoms):
    """Rank anchors must admit the actual chord below every emphasized carrier.

    This is local necessity, not the assignment. The joint course search still
    owns simultaneous voices, held leaves and true interval boundaries.
    """
    performed = performed_atoms(material, candidate)
    offsets = tuple(a.rank_offset for a in performed if a.rank_offset is not None)
    anchors = tuple(i for i in range(len(domain)) if all(0 <= i+x < len(domain) for x in offsets))
    if not setup:
        return anchors
    line = next(l for l in plan.lines if l.voice_id == candidate.voice_id)
    for bar, at, _, offset, j in atoms:
        if offset is None or not performed[j].emphasis:
            continue
        field = next((f for f in plan.fields if f.start_measure <= bar <= f.end_measure), None)
        harmonies = tuple(h for h in plan.harmonic_intervals or ()
                          if h.measure_index == bar and h.onset <= at < h.onset+h.duration)
        anchors = tuple(i for i in anchors
                        if _chord_partners(line, domain[i+offset], field, setup, harmonies))
    return anchors


def _placement_candidates(plan, material, voice_id, bar, onset, name, metric, *,
                          contour_transform=None, final_duration=None, courses=None):
    candidate = StrategyPlacement(name, material.material_id, voice_id, bar, onset, 0,
        contour_transform=contour_transform, final_duration=final_duration)
    if material not in plan.materials:
        plan = replace(plan, materials=(*plan.materials, material))
    atoms = placement_atoms(plan, candidate, metric)
    if not _placement_context_fits(plan, candidate, metric):
        raise ValueError('STRATEGY_MATERIAL_PLACEMENT_CONTEXT_END')
    domain = placement_domain(plan, candidate)
    offsets = tuple(a.rank_offset for a in performed_atoms(material, candidate) if a.rank_offset is not None)
    setup = courses.get(voice_id) if courses else None
    anchors = _placement_anchors(plan, candidate, material, domain, setup, atoms)
    if not anchors:
        raise ValueError('STRATEGY_MATERIAL_REGISTER_DOMAIN')
    window = next(w for w in plan.windows if w.voice_id == voice_id and w.start_measure <= bar <= w.end_measure)
    return [(replace(candidate, anchor_rank=i), sum(abs(domain[i+x]-window.center) for x in offsets))
        for i in anchors]


def _place(seed, plan, material, voice_id, bar, onset, name, metric, **options):
    rows = _placement_candidates(plan, material, voice_id, bar, onset, name, metric, **options)
    return _law_draw(seed, plan.selection.selection_mode, 'placement_anchor', name,
        values=[p for p, _ in rows], costs=[cost for _, cost in rows])


def _opening_dialogue(seed, plan, section, material, original, responders, requested,
                      metric, prefix, boundary_slots, part_by_voice, *, courses=None):
    """Select a feasible performing relation, then a pitch class and realization.

    Give the sounding relationship a vote before selecting a voice/time for
    a held reply. Extra rhythmic spellings and octaves are not extra votes.
    """
    start = prefix[original.measure_index - 1] + original.onset
    length = sum(atom.duration for atom in material.atoms)
    earliest = start + length
    limit = min([prefix[section.end_measure], *(prefix[c.measure_index - 1] + c.onset
        for c in plan.contacts if c.measure_index == section.end_measure)])
    if earliest + length > limit:
        raise ValueError('PHRASE_INTERACTION_TIME_DOMAIN')
    grade = plan.selection.difficulty
    starts = [earliest]
    # Dense phrases may syncopate the answer or delay it to a following beat.
    # The donor must actually cover the whole chosen answer in every case.
    starts.extend(prefix[bar-1]+beat for bar in range(original.measure_index, section.end_measure+1)
        for beat, _ in metric[bar-1].group_intervals
        if earliest < prefix[bar-1]+beat <= min(earliest+length, limit-length))
    if grade in ('D4', 'D5'):
        for left, right in metric[original.measure_index-1].group_intervals:
            middle = prefix[original.measure_index-1] + (left+right)/2
            if earliest < middle <= min(earliest+length, limit-length) and ((middle-start)*32).denominator == 1:
                starts.append(middle)

    domains = {}
    for kind in (('handoff', 'held_answer', 'ostinato') if requested == 'auto' else (requested,)):
        classes = {}
        for voice in ((original.voice_id,) if kind == 'ostinato' else responders):
            for entry in sorted(set(starts if kind == 'held_answer' else [earliest])):
                quiet = responders[0] if responders and kind == 'ostinato' else voice if kind != 'ostinato' else None
                rows = _opening_placements(seed, plan, material, original, voice, quiet, kind,
                    metric, prefix, boundary_slots, start, length, entry, limit,
                    between_players=part_by_voice[voice] != part_by_voice[original.voice_id], courses=courses)
                for call, reply, rests, function, pitch, cost in rows:
                    by_pitch = classes.setdefault((voice, entry, function), {})
                    by_pitch.setdefault(pitch % 12, []).append((call, reply, rests, cost))
        if classes:
            domains[kind] = classes
    if not domains:
        raise ValueError('PHRASE_INTERACTION_FEASIBILITY:' + requested)
    return _choose_exchange(seed, plan.selection, section.section_id, domains, earliest,
                            sounding=(plan, material))


def _arrival_function(call_pitch, response_pitch):
    distance = (response_pitch - call_pitch) % 12
    if distance == 0:
        return 'common_tone'
    return 'consonant_arrival' if distance in (3, 4, 5, 7, 8, 9) else 'open_tension'


def _response_routes(plan, material, classes):
    """Partition actual playable answers by pitch-class motion and arrival.

    A rank step of two on a two-note field can be an octave. Keep this
    permissible echo distinct from a moving reply, including register jumps
    that leave the ending pitch class unchanged. There is no pitch rewrite.
    """
    routes = {}
    pitch_domains = {}
    for relation, by_pc in classes.items():
        for pc, variants in by_pc.items():
            for row in variants:
                reply = row[1]
                # The intersection of active harmony and register depends on
                # the entire time span, but not on its rhythmic subdivision.
                atoms = performed_atoms(material, reply)
                window = (reply.voice_id, reply.measure_index, reply.onset,
                          sum(a.duration for a in atoms))
                if window not in pitch_domains:
                    pitch_domains[window] = placement_domain(plan, reply)
                pitches = pitch_domains[window]
                phrase = [pitches[reply.anchor_rank + a.rank_offset] for a in atoms
                          if a.rank_offset is not None]
                motion = ('echo' if len({p % 12 for p in phrase}) == 1 else
                          'return' if phrase[0] % 12 == phrase[-1] % 12 else 'departure')
                key = (motion, relation[2])
                routes.setdefault(key, {}).setdefault(relation, {}).setdefault(pc, []).append(row)
    return routes


def response_entry(seed, mode, section, entries, stage):
    """One vote per feasible time, independent of owner, pitch and fingering counts."""
    times = tuple(sorted(set(entries)))
    if not times:
        raise ValueError('STRATEGY_INTERACTION_TIME_DOMAIN')
    if len(times) == 1:
        return times[0]
    # Prefer prompt returns and more space before contrasting answers. Scale
    # to the actual window, whether its units are bars or fractional onsets.
    early = section.function in ('return', 'coda', 'transition')
    late = section.function in ('introduction', 'contrast')
    target = 0 if early else 4 if late else 2
    span = times[-1] - times[0]
    return _law_draw(seed, mode, 'phrase_interaction', section.section_id, 'entry', stage,
        values=times, costs=[round(abs(4 * (at - times[0]) - target * span) / Fraction(span))
                            for at in times])


def _choose_exchange(seed, selection, section_id, domains, earliest, *,
                     previous=None, next_lead=None, returning=False, sounding=None, section=None):
    def pick(name, values, costs=None):
        return _law_draw(seed, selection.selection_mode, 'phrase_interaction', section_id, name,
            selection.difficulty, values=tuple(values), costs=costs)
    def continuity(voice, function):
        # An answer can take the next statement. A return can settle a
        # previously open arrival. These are preferences, never extra gates.
        return (2 * int(bool(previous) and voice == previous.response_voice_id)
                + 3 * int(next_lead is not None and voice != next_lead)
                + 2 * int(returning and function == 'open_tension'))
    kind = pick('timing', domains, [
        int(k != 'held_answer') + 2*int(bool(previous) and previous.timing_kind == k)
        + min(continuity(v, f) for v, _, f in domains[k]) for k in domains])
    classes = domains[kind]
    if sounding and selection.selection_mode and kind == 'held_answer':
        plan, material = sounding
        routes = _response_routes(plan, material, classes)
        # An articulated change and an octave echo are both legal. Uniform
        # selection is conditional on *motion and goal*, not on the count
        # of ways to play a repeated note in the current tessitura.
        route = pick('sounding_motion_and_arrival', routes,
            [3*int(motion == 'echo') + 2*int(goal == 'open_tension')
             for motion, goal in routes])
        classes = routes[route]
    if section is not None:
        entry = response_entry(seed, selection.selection_mode, section,
                               (t for _, t, _ in classes), 'material')
        owners = tuple(dict.fromkeys(v for v, t, _ in classes if t == entry))
        owner = pick('response_owner', owners, [continuity(v, None) for v in owners])
        arrivals = [k for k in classes if k[:2] == (owner, entry)]
        key = pick('response_arrival', arrivals, [
            3*int(f == 'open_tension') + continuity(v, f) for v, _, f in arrivals])
    else:
        key = pick('responding_relation', classes, [int(16*abs(entry-earliest))
            + 3*int(f == 'open_tension') + continuity(v, f) for v, entry, f in classes])
    by_pitch = classes[key]
    pc = pick('arrival_pitch_class', by_pitch)
    choices = by_pitch[pc]
    by_anchor = {}
    for row in choices:
        by_anchor.setdefault(row[1].anchor_rank, []).append(row)
    anchor = pick('register_anchor', by_anchor, [min(r[3] for r in rows) for rows in by_anchor.values()])
    candidates = by_anchor[anchor]
    call, reply, rests, _ = pick('performed_answer', candidates, [row[3] for row in candidates])
    return call, reply, kind, rests, key[2]


def _answer_endings(plan, material, call, reply, metric, prefix, boundary_slots, limit):
    """Legal rhythmic distributions and terminal ranks before an answer is chosen."""
    from .ensemble_strategy import available
    from .music_complexity import for_difficulty

    atoms = performed_atoms(material, reply)
    if sum(a.rank_offset is not None for a in atoms) < 3 or atoms[-2].rank_offset is None:
        return ()
    approach, terminal = atoms[-2:]
    locations = placement_atoms(plan, reply, metric)
    bar, onset = locations[-2][:2]
    if locations[-1][0] != bar:
        return ()
    start = prefix[bar-1] + onset
    call_end = prefix[call.measure_index-1] + call.onset + sum(a.duration for a in performed_atoms(material, call))
    horizon = min([call_end, limit, prefix[bar], *(prefix[bar-1]+slot.onset for slot in boundary_slots
        if slot.voice_id == reply.voice_id and slot.measure_index == bar and slot.onset >= onset)])
    domain = placement_domain(plan, reply)
    approach_pitch = domain[reply.anchor_rank + approach.rank_offset]
    base_rank = reply.anchor_rank + terminal.rank_offset
    pair_length = approach.duration + terminal.duration
    grade = plan.selection.difficulty
    minimum = for_difficulty(grade).ordinary_minimum
    rows = []
    for length in (pair_length, pair_length + minimum):
        if start + length > horizon or not available(plan, reply.voice_id, bar, onset, length):
            continue
        for first in ORDINARY:
            last = length - first
            if first < minimum or last < minimum or last not in ORDINARY or first == approach.duration:
                continue
            # Every playable structural pitch can be the arrival. The original
            # opening and approach still belong to the selected inverted motif.
            test = replace(reply, answer_ending=StrategyAnswerEnding(first, last, 1))
            if length != pair_length and placement_domain(plan, test) != domain:
                continue
            for rank, pitch in enumerate(domain):
                if rank == base_rank or pitch == approach_pitch:
                    continue
                ending = StrategyAnswerEnding(first, last, rank-base_rank)
                cost = abs(pitch-approach_pitch) + 3*int(last < first and grade in ('D1', 'D2'))
                rows.append((replace(reply, answer_ending=ending), pitch, cost))
    return rows


def _opening_placements(seed, plan, material, original, voice, quiet_voice, kind, metric,
                        prefix, boundary_slots, start, length, reply_at, limit, *, between_players, courses=None):
    from .ensemble_strategy import available
    end = reply_at + length
    bar, onset = _position(prefix, reply_at)
    call = original
    try:
        if kind == 'held_answer':
            needed = end - (start + length - material.atoms[-1].duration)
            extension = next((d for d in ORDINARY if d >= needed), None)
            if extension is None:
                return
            call = _place(seed, plan, material, original.voice_id, original.measure_index,
                original.onset, original.placement_id, metric, final_duration=extension, courses=courses)
        placements = _placement_candidates(plan, material, voice, bar, onset,
            'response_' + material.section_id, metric,
            contour_transform=None if kind == 'ostinato' else 'inversion', courses=courses)
    except ValueError as error:
        if str(error) not in ('STRATEGY_PLACEMENT_BAR_BOUNDARY', 'STRATEGY_MATERIAL_PLACEMENT_CONTEXT_END',
                              'STRATEGY_MATERIAL_REGISTER_DOMAIN'):
            raise
        return
    rests = [(quiet_voice, start, reply_at)] if quiet_voice is not None else []
    if kind == 'handoff':
        rests.append((call.voice_id, reply_at, end))
    # All anchors have identical ordinary atom timings. Longer endings are
    # checked against both score boundaries and resource availability below.
    sample = placements[0][0]
    atoms = [(p.voice_id, b, t, d) for p in (call, sample)
             for b, t, d, _, _ in placement_atoms(plan, p, metric)]
    if any(prefix[b-1] + t + d > limit or not available(plan, v, b, t, d) for v, b, t, d in atoms):
        return
    occupied = [(v, prefix[b-1] + t, prefix[b-1] + t+d) for v, b, t, d in atoms]
    if any(s.voice_id == v and a < prefix[s.measure_index-1]+s.onset+s.duration
           and prefix[s.measure_index-1]+s.onset < z for s in boundary_slots for v, a, z in occupied + rests):
        return
    call_domain = placement_domain(plan, call)
    call_pitch = call_domain[call.anchor_rank + material.atoms[-1].rank_offset]
    domain = placement_domain(plan, sample)
    offsets = [a.rank_offset for a in material.atoms if a.rank_offset is not None]
    for reply, center_cost in placements:
        if kind == 'ostinato' and any(domain[reply.anchor_rank + n] != call_domain[call.anchor_rank+n]
                for n in offsets):
            continue
        endings = _answer_endings(plan, material, call, reply, metric, prefix, boundary_slots,
            limit) if kind == 'held_answer' and between_players else ()
        if not endings:
            terminal = performed_atoms(material, reply)[-1]
            endings = [(reply, domain[reply.anchor_rank+terminal.rank_offset], 0)]
        for result, pitch, motion_cost in endings:
            function = _arrival_function(call_pitch, pitch)
            yield call, result, rests, function, pitch, center_cost+motion_cost


def _phrase_return(seed, plan, section, material, call, reply, metric, prefix, reserved, *, later=False, courses=None):
    """Bring back the original contour at a legal later metric arrival."""
    from .ensemble_strategy import available
    release = max(prefix[p.measure_index - 1] + p.onset
                  + sum(atom.duration for atom in performed_atoms(material, p)) for p in (call, reply) if p)
    limit = min((prefix[c.measure_index - 1] + c.onset for c in plan.contacts
                 if c.measure_index == section.end_measure), default=prefix[section.end_measure])
    length = sum(atom.duration for atom in material.atoms)
    choices = []
    for bar in range(section.start_measure, section.end_measure + 1):
        if later and bar <= (section.start_measure + section.end_measure) // 2:
            continue
        for onset, _ in metric[bar - 1].group_intervals:
            start = prefix[bar - 1] + onset
            if start < release or start + length > min(limit, prefix[bar]):
                continue
            window = next(w for w in plan.windows if w.voice_id == call.voice_id
                          and w.start_measure <= bar <= w.end_measure)
            if window.activity == 'sustain' or not available(plan, call.voice_id, bar, onset, length):
                continue
            if any(s.voice_id == call.voice_id and s.measure_index == bar
                   and s.onset < onset + length and onset < s.onset + s.duration for s in reserved):
                continue
            position = StrategyPlacement('return_' + section.section_id, material.material_id,
                call.voice_id, bar, onset, 0)
            domain = placement_domain(plan, position)
            offsets = [a.rank_offset for a in material.atoms if a.rank_offset is not None]
            setup = courses.get(position.voice_id) if courses else None
            if (max(0, *offsets) - min(0, *offsets) < len(domain) and
                    (not setup or _placement_anchors(plan, position, material, domain, setup,
                                                     placement_atoms(plan, position, metric)))):
                choices.append((bar, onset))
    if not choices:
        return None
    bar, onset = _law_draw(seed, plan.selection.selection_mode, 'phrase_return', section.section_id,
        values=tuple(choices), costs=[section.end_measure - b for b, _ in choices])
    return _place(seed, plan, material, call.voice_id, bar, onset, 'return_' + section.section_id, metric, courses=courses)


def _material_capacity(plan, voice_id, section, entry, maximum=5):
    """Capacity belongs to playable tessitura, not a tentative phrase center."""
    probe = StrategyPlacement('', '', voice_id, section.start_measure, entry, 0)
    line = next(line for line in plan.lines if line.voice_id == voice_id)
    capacity = 0
    for center in _register_candidates(line):
        capacity = max(capacity, len(placement_domain(plan, probe, center=center)))
        if capacity >= maximum:
            return maximum
    return capacity


def _window_goal(selection, line, contact, end, index):
    """Connect automatic independent lines. Disjoint course, divisi, state
    and harmonic domains retain their own feasibility owners.
    """
    if (contact is not None and contact.reference_voice is not None
            and contact.measure_index == end and selection.form == 'auto'
            and selection.strategy == 'line_first' and line.allowed_pitches is None):
        return contact.sounding_pitches[index]
    return None


def _phrase_centers(line, goal):
    allowed = _register_candidates(line)
    if goal is None:
        return allowed
    # Same +/-12 domain as placement_domain. The contact is already drawn
    # over the complete instrument domains and is itself a possible centre.
    return tuple(n for n in allowed if abs(n-goal) <= 12)


def _fit_material_windows(seed, plan, material, leader, responders, section, entry, *, courses=None, metric=None):
    """Joint finite register choice before any pitch or event is allocated."""
    windows = list(plan.windows)
    offsets = tuple(a.rank_offset for a in material.atoms if a.rank_offset is not None)
    width = max(0, *offsets) - min(0, *offsets) + 1
    for voice_id in (leader, *responders):
        line = next(l for l in plan.lines if l.voice_id == voice_id)
        index = next(i for i, w in enumerate(windows) if w.voice_id == voice_id
            and w.start_measure == section.start_measure)
        current = windows[index]
        probe = StrategyPlacement('', material.material_id, voice_id, section.start_measure, entry, 0)
        setup = courses.get(voice_id) if courses else None
        # A response may enter later or invert the material. Its own placement
        # pass below tests its actual accents. Do not assign the call's harmony
        # or orientation to another bar or voice.
        atoms = placement_atoms(plan, probe, metric) if setup and voice_id == leader else None
        def admits(center):
            domain = placement_domain(plan, probe, center=center)
            return len(domain) >= width and (not atoms or bool(_placement_anchors(
                plan, probe, material, domain, setup, atoms)))
        contact = next((c for c in plan.contacts if c.measure_index == current.end_measure), None)
        goal = _window_goal(plan.selection, line, contact, current.end_measure, plan.lines.index(line))
        if (voice_id != leader or goal is not None) and admits(current.center):
            continue
        legal = [center for center in _phrase_centers(line, goal) if admits(center)]
        if not legal:
            if voice_id == leader:
                raise ValueError('STRATEGY_MATERIAL_REGISTER_DOMAIN')
            continue  # The actual response-entry feasibility owner examines every available player.
        center = _law_draw(seed, plan.selection.selection_mode, 'material_register', section.section_id, voice_id, values=tuple(legal),
            costs=[abs(n - current.center) for n in legal])
        windows[index] = replace(current, center=center)
    return replace(plan, windows=tuple(windows))


def _sounding_intervals(material, start):
    result = []
    cursor = start
    for atom in material.atoms:
        if atom.rank_offset is not None:
            result.append((cursor, cursor + atom.duration))
        cursor += atom.duration
    return result


def _reserve_breaths(plan, slots, metric, prefix, minimum):
    """Reserve a real release after a wind or vocal answer when the player is free."""
    from .ensemble_strategy import available
    resources = {v: r for r in plan.instrument_resources or () for v in r.voice_ids
                 if r.family in ('wind', 'vocal')}
    if not resources:
        return
    placements = {p.placement_id: p for p in plan.placements}
    for section, interaction in zip(plan.sections, plan.interactions, strict=True):
        resource = resources.get(interaction.response_voice_id)
        if resource is None or interaction.timing_kind == 'ostinato':
            continue
        release = max(prefix[b - 1] + onset + duration for b, onset, duration, pitch, _ in
            placement_atoms(plan, placements[interaction.response_placement_id], metric) if pitch is not None)
        if release + minimum > prefix[section.end_measure]:
            continue
        bar, onset = _position(prefix, release)
        if (onset + minimum > metric[bar - 1].duration
                or not all(available(plan, v, bar, onset, minimum) for v in resource.voice_ids)
                or any(s.voice_id in resource.voice_ids and s.measure_index == bar
                       and s.onset < onset + minimum and onset < s.onset + s.duration for s in slots)):
            continue
        slots.extend(StrategyRhythmSlot(v, bar, onset, minimum, True) for v in resource.voice_ids)


def _can_wait(plan, voice, begin, end, prefix):
    """The response's written silence cannot replace a unison or instrument release."""
    if not plan.ensemble_rules:
        return True
    from .ensemble_strategy import available
    while begin < end:
        bar, onset = _position(prefix, begin)
        stop = min(prefix[bar], end)
        if not available(plan, voice, bar, onset, stop - begin):
            return False
        begin = stop
    return True


def _material_exchange(seed, plan, section, material, call, voices, metric, prefix, complexity, reserved,
                       *, previous=None, next_lead=None, courses=None):
    """Develop an earlier material in any jointly playable response and role."""
    from .ensemble_strategy import available
    start = prefix[call.measure_index-1]+call.onset
    length = sum(a.duration for a in material.atoms)
    latest = min([prefix[section.end_measure], *(prefix[c.measure_index-1]+c.onset
        for c in plan.contacts if c.measure_index == section.end_measure)])
    delays = {length, length+complexity.ordinary_minimum, length+2*complexity.ordinary_minimum}
    delays.update(prefix[bar-1]+beat-start
        for bar in range(call.measure_index, min(call.measure_index+1, section.end_measure)+1)
        for beat, _ in metric[bar-1].group_intervals if start+length <= prefix[bar-1]+beat <= latest-length)
    # A delayed player may wait until the third or fourth bar, but the wait
    # must not consume an entire earlier phrase window or a field duty.
    extended = (plan.selection.development_scope == 'independent'
                and section.pitch_authority == 'line_first')
    if extended:
        delays.update(prefix[bar-1]+beat-start for bar in range(call.measure_index+2,
            min(section.end_measure, call.measure_index+3)+1)
            for beat, _ in metric[bar-1].group_intervals if prefix[bar-1]+beat+length <= latest)
    if complexity.category != 'simple':
        delays.add(length/2)
    call_pitch = placement_domain(plan, call)[call.anchor_rank+material.atoms[-1].rank_offset]
    domains = {}
    for delay in sorted(delays):
        entry, end = start+delay, start+delay+length
        if delay < complexity.ordinary_minimum or (delay*32).denominator != 1 or end > latest:
            continue
        kind = 'overlap' if delay < length else 'handoff' if delay == length else 'delayed'
        if kind == 'overlap' and not any(max(a, c) < min(b, d)
                for a, b in _sounding_intervals(material, start) for c, d in _sounding_intervals(material, entry)):
            continue
        bar, onset = _position(prefix, entry)
        transforms = (None, 'inversion') if any(
            atom.rank_offset not in (None, 0) for atom in material.atoms) else (None,)
        for voice, transform in ((v, t) for v in voices for t in transforms):
            if extended and bar > call.measure_index+1 and not all(any(
                    w.voice_id == player and w.start_measure == call.measure_index
                    and w.end_measure >= bar for w in plan.windows)
                    for player in (voice, call.voice_id)):
                continue
            try:
                candidates = _placement_candidates(plan, material, voice, bar, onset,
                    'response_'+section.section_id, metric, contour_transform=transform, courses=courses)
            except ValueError as error:
                if str(error) not in ('STRATEGY_PLACEMENT_BAR_BOUNDARY', 'STRATEGY_MATERIAL_REGISTER_DOMAIN',
                                      'STRATEGY_MATERIAL_PLACEMENT_CONTEXT_END'):
                    raise
                continue
            sample = candidates[0][0]
            atoms = placement_atoms(plan, sample, metric)
            if (section.pitch_authority == 'functional' and atoms[-1][0] != bar
                    or not all(available(plan, voice, b, t, d) for b, t, d, _, _ in atoms)):
                continue
            rests = [(voice, start, entry)]
            if kind in ('handoff', 'delayed'):
                rests.append((call.voice_id, start+length, end))
            if not all(_can_wait(plan, v, a, z, prefix) for v, a, z in rests):
                continue
            occupied = [(voice, entry, end), *rests]
            if any(s.voice_id == v and a < prefix[s.measure_index-1]+s.onset+s.duration
                   and prefix[s.measure_index-1]+s.onset < z for s in reserved for v, a, z in occupied):
                continue
            pitch_domain = placement_domain(plan, sample)
            terminal = performed_atoms(material, sample)[-1].rank_offset
            for reply, cost in candidates:
                pitch = pitch_domain[reply.anchor_rank+terminal]
                relation = (voice, entry, _arrival_function(call_pitch, pitch))
                pcs = domains.setdefault(kind, {}).setdefault(relation, {})
                pcs.setdefault(pitch % 12, []).append((call, reply, rests, cost))
    if not domains:
        raise ValueError('STRATEGY_INTERACTION_TIME_DOMAIN')
    automatic = (plan.selection.form == 'auto' and plan.selection.selection_mode
                 and plan.selection.development_scope == 'independent')
    return _choose_exchange(seed, plan.selection, section.section_id, domains, start+length,
        previous=previous, next_lead=next_lead, returning=section.function == 'return',
        section=section if automatic else None)


def _field_matching(pcs, candidates, rest_preferences):
    """Exact small PC/slot matching, minimizing additional automatic attacks."""
    # Fields have at most four selected PCs. Each slot can carry one missing
    # member; masks avoid exploring a Cartesian product of all rhythm slots.
    states = {0: (0, ())}
    for index, legal_pcs in candidates.items():
        for mask, (cost, assignment) in tuple(states.items()):
            for bit, pc in enumerate(pcs):
                if mask & (1 << bit) or pc not in legal_pcs:
                    continue
                key = mask | (1 << bit)
                candidate = (cost + int(rest_preferences.get(index, False)),
                    tuple(sorted((*assignment, (pc, index)))))
                if key not in states or candidate < states[key]:
                    states[key] = candidate
    result = states.get((1 << len(pcs)) - 1)
    return None if result is None else dict(result[1])


def _field_entry_windows(plan, metric, reserved):
    """Keep a new field realizable when all drawn background roles would hold.

    Before sampling filler rhythm, each free metric group guarantees at least
    one slot. A moving voice must cover the whole field and admit an injective
    assignment of its PCs on these slots. This only conditions automatic roles.
    The exact post-partition check still rejects insufficient or locked slots.
    """
    from .ensemble_strategy import available
    mode = plan.selection.selection_mode
    if not mode or not plan.fields or len(plan.lines) < 2:
        return plan.windows
    windows = list(plan.windows)
    for field in plan.fields:
        start, end = field.start_measure, field.end_measure
        overlapping = [i for i, w in enumerate(windows)
                       if w.start_measure <= end and start <= w.end_measure]
        if any(windows[i].activity != 'sustain' for i in overlapping):
            continue
        choices = []
        for i in overlapping:
            w = windows[i]
            if (w.role not in ('sustain', 'pedal') or w.start_measure > start
                    or w.end_measure < end or w.silent_measure is not None):
                continue
            groups = {}
            for bar in range(start, end + 1):
                for a, b in metric[bar-1].group_intervals:
                    if not available(plan, w.voice_id, bar, a, b-a) or any(
                            s.voice_id == w.voice_id and s.measure_index == bar
                            and a < s.onset + s.duration and s.onset < b for s in reserved):
                        continue
                    probe = StrategyPlacement('', '', w.voice_id, bar, a, 0)
                    groups[bar, a] = {n % 12 for n in placement_domain(plan, probe)}
            if _field_matching(field.pitch_classes, groups, {}) is not None:
                choices.append(i)
        if choices:
            index = _law_draw(plan.component_seed, mode, 'field_entry', (start, end),
                values=choices, costs=[windows[i].end_measure - windows[i].start_measure
                                       - (end - start) for i in choices])
            section = next(s for s in plan.sections if s.start_measure <= start <= s.end_measure)
            target = next(t for t in plan.section_targets if t.section_id == section.section_id)
            windows[index] = replace(windows[index], role='counterline', activity=target.activity)
    return tuple(windows)


def _reserve_field_attacks(plan, metric, fixed_slots, filler_intents):
    """Resolve auto-rest preferences jointly, before creating source events.

    Fixed rests, material atoms and sustain windows never enter the selectable
    attack pool. A feasible previous draft keeps its exact greedy assignments.
    """
    from .ensemble_strategy import independent
    slots = list(fixed_slots) + [slot for slot, _ in filler_intents]
    preferences = {len(fixed_slots)+i: rest for i, (_, rest) in enumerate(filler_intents)}
    required = {}
    line_ids = {line.voice_id for line in plan.lines}
    attacked = {}
    if plan.fields:
        for placement in plan.placements:
            domain = placement_domain(plan, placement)
            for bar, _, _, offset, _ in placement_atoms(plan, placement, metric):
                if offset is not None:
                    attacked.setdefault(bar, set()).add(domain[placement.anchor_rank+offset] % 12)
    for field in plan.fields:
        seen = set().union(*(attacked.get(bar, ()) for bar in range(field.start_measure, field.end_measure+1)))
        pcs = tuple(sorted(set(field.pitch_classes) - seen))
        candidates = {}
        for index, slot in enumerate(slots):
            if (slot.rest or slot.placement_id is not None or slot.required_pitch_class is not None
                    or slot.required_sounding_pitch is not None or index in required
                    or not field.start_measure <= slot.measure_index <= field.end_measure
                    or slot.voice_id not in line_ids or not independent(plan, slot.voice_id, slot.measure_index)):
                continue
            window = next(w for w in plan.windows if w.voice_id == slot.voice_id
                and w.start_measure <= slot.measure_index <= w.end_measure)
            if window.activity == 'sustain':
                continue
            probe = StrategyPlacement('', '', slot.voice_id, slot.measure_index, slot.onset, 0)
            candidates[index] = {n % 12 for n in placement_domain(plan, probe)} & set(pcs)
        # First preserve the established result, including its exact assignment
        # order, when the addressed rest preferences already satisfy the field.
        assignment = {}
        for pc in pcs:
            legal = [i for i, domain in candidates.items() if pc in domain
                and not preferences.get(i, False) and i not in assignment.values()]
            if not legal:
                assignment = _field_matching(pcs, candidates, preferences)
                break
            assignment[pc] = min(legal, key=lambda i:
                (slots[i].measure_index, slots[i].onset, slots[i].voice_id))
        if assignment is None:
            from json import dumps
            from score_data_generator.contracts.composition_strategy import plan_mapping
            error = ValueError('STRATEGY_FIELD_ATTACK_CAPACITY')
            error.add_note('field_attack_capacity=' + dumps(dict(field=field,
                material_pitch_classes=tuple(sorted(seen)), missing_pitch_classes=pcs,
                candidates={str(i):sorted(domain) for i,domain in candidates.items()},
                auto_rest_preferences=preferences,
                slots=tuple(s for s in slots if field.start_measure <= s.measure_index <= field.end_measure),
                windows=tuple(w for w in plan.windows if w.start_measure <= field.end_measure
                    and field.start_measure <= w.end_measure), lines=plan.lines,
                metric=metric[field.start_measure-1:field.end_measure]),
                sort_keys=True, separators=(',', ':'), default=plan_mapping))
            raise error
        required.update((index, pc) for pc,index in assignment.items())
    if plan.harmonic_intervals:
        by_bar = {}
        for index, slot in enumerate(slots):
            if slot.voice_id in line_ids:
                by_bar.setdefault(slot.measure_index, []).append((index, slot))
        for harmony in plan.harmonic_intervals:
            end = harmony.onset + harmony.duration
            overlapping = [(i, s) for i, s in by_bar.get(harmony.measure_index, ())
                if s.onset < end and harmony.onset < s.onset + s.duration]
            if any(not s.rest and (i in required or not preferences.get(i, False))
                   and (s.required_sounding_pitch is None or s.required_sounding_pitch % 12 in harmony.pitch_classes)
                   for i, s in overlapping):
                continue
            # Only unbound filler may change its addressed rest preference.
            # Fixed rests, breaths, motif atoms and ensemble silence stay fixed.
            eligible = [i for i, s in overlapping if i in preferences and not s.rest
                        and harmony.onset <= s.onset and s.onset + s.duration <= end
                        and placement_domain(plan, StrategyPlacement('', '', s.voice_id, s.measure_index, s.onset, 0))]
            if not eligible:
                raise ValueError('STRATEGY_FUNCTIONAL_ATTACK_CAPACITY')
            selected = _law_draw(plan.component_seed, plan.selection.selection_mode,
                'functional_attack', harmony.section_id, harmony.measure_index, str(harmony.onset),
                values=eligible, costs=[int(slots[i].onset != harmony.onset) for i in eligible])
            preferences[selected] = False
    return [replace(slot, required_pitch_class=required[index]) if index in required
        else replace(slot, rest=preferences[index]) if index in preferences else slot
        for index,slot in enumerate(slots)]


def _reserve_role_entries(plan, windows, slots, intents):
    """A preferred rest may not silence a moving line for its entire phrase.

    Reserve after required field tones and contact decisions, before events.
    Neither silence in the owner's material nor another player's part is free
    time. Unison followers take their events from their own leader later.
    """
    if not intents or not windows:
        return
    from .ensemble_strategy import available
    first = len(slots) - len(intents)
    grid = {}
    for i, slot in enumerate(slots):
        grid.setdefault((slot.voice_id, slot.measure_index), []).append(i)
    for w in windows:
        start = w.start_measure if w.silent_measure is None else w.silent_measure + 1
        indices = [i for m in range(start, w.end_measure + 1)
                   for i in grid.get((w.voice_id, m), ())]
        if any(not slots[i].rest for i in indices):
            continue
        optional = []
        for i in indices:
            if i < first:
                continue
            s, prefers_rest = intents[i-first]
            if (prefers_rest and not s.rest and s.placement_id is None
                    and s.required_sounding_pitch is None and s.required_pitch_class is None
                    and available(plan, s.voice_id, s.measure_index, s.onset, s.duration)):
                optional.append(i)
        if optional:
            # A role is the unit of the obligation. Do not let a bar with a
            # finer partition win more often solely because it has more notes.
            address = (plan.component_seed, plan.selection.selection_mode, 'role_entry',
                       w.voice_id, w.start_measure, w.end_measure)
            bars = tuple(sorted({slots[i].measure_index for i in optional}))
            bar = _law_draw(*address, 'bar', values=bars)
            at = _law_draw(*address, 'onset', bar,
                           values=[i for i in optional if slots[i].measure_index == bar])
            slots[at] = replace(slots[at], rest=False)


def _law_draw(seed, mode, scope, episode, *address, values, costs=None):
    from .selection_law import draw, laws_for
    law = laws_for(mode or 'context_weighted', seed, scope, (episode,))[0]
    return draw(law, [MATERIAL_SEED_DOMAIN, seed, scope, episode, *address], values, costs=costs)


def _register_candidates(line):
    return (line.allowed_pitches if line.allowed_pitches is not None else
            range(line.sounding_min, line.sounding_max + 1))


def _rank_contact_vectors(domains, centers, *, distinct=True, bass_last=False, limit=512):
    """First legal rows by (total distance, pitch tuple), with bounded storage."""
    if any(not domain for domain in domains):
        return ()
    options = [sorted(domain, key=lambda n: (abs(n - center), n))
               for domain, center in zip(domains, centers, strict=True)]
    minimum = [0] * (len(domains) + 1)
    for i in reversed(range(len(domains))):
        minimum[i] = minimum[i + 1] + abs(options[i][0] - centers[i])
    ranked = []

    def visit(i, prefix, cost):
        if i == len(options):
            key = (cost, prefix)
            if len(ranked) < limit or key < ranked[-1]:
                insort(ranked, key)
                if len(ranked) > limit:
                    ranked.pop()
            return
        for note in options[i]:
            next_cost = cost + abs(note - centers[i])
            if len(ranked) == limit and next_cost + minimum[i + 1] > ranked[-1][0]:
                break
            if distinct and note in prefix:
                continue
            if bass_last and i == len(options) - 1 and note >= min(prefix):
                continue
            visit(i + 1, (*prefix, note), next_cost)

    visit(0, (), 0)
    return tuple(row for _, row in ranked)


def _contact_rows(domains, centers, radius, *, bass_last):
    """Admit a lead-conditioned contact only if all voices can take distinct pitches."""
    lanes = [tuple(n for n in domain if abs(n-center) <= radius)
             for domain, center in zip(domains, centers, strict=True)]
    for lead in lanes[0]:
        rows = [(lead,), *(tuple(n for n in lane if n != lead and (lead-n) % 12 in (0,3,4,5,7,8,9))
                            for lane in lanes[1:])]
        if any(not row for row in rows):
            continue
        match = rows[1:]
        if bass_last:
            # Using the lowest admissible bass leaves every possible upper
            # assignment available. A higher bass cannot create a new match.
            lowest = min(rows[-1])
            if lowest >= lead:
                continue
            rows = [rows[0], *(tuple(n for n in row if n > lowest) for row in rows[1:-1]),
                    tuple(n for n in rows[-1] if n < lead)]
            match = rows[1:-1]
        # Hall's condition for at most five remaining chamber voices. This
        # establishes existence without materializing their Cartesian product.
        if all(len(set().union(*subset)) >= count for count in range(1,len(match)+1)
               for subset in combinations(match,count)):
            yield rows


def _chamber_contact_candidates(domains, centers, *, bass_last):
    """Keep the existing register preference wherever it admits a complete contact."""
    radius = 3
    choices = list(_contact_rows(domains, centers, radius, bass_last=bass_last))
    if not choices:
        if any(not domain for domain in domains):
            raise ValueError('STRATEGY_SECTION_CONTACT_DOMAIN')
        maximum = max(abs(p-center) for domain, center in zip(domains, centers, strict=True)
                      for p in domain)
        if maximum <= radius or not any(_contact_rows(domains, centers, maximum, bass_last=bass_last)):
            raise ValueError('STRATEGY_SECTION_CONTACT_DOMAIN')
        # Feasibility is monotone as the available distance grows. Find the
        # first feasible radius without changing a register, seed or pitch domain.
        lower, upper = radius, maximum
        while upper-lower > 1:
            middle = (upper+lower)//2
            if any(_contact_rows(domains, centers, middle, bass_last=bass_last)):
                upper = middle
            else:
                lower = middle
        choices = list(_contact_rows(domains, centers, upper, bass_last=bass_last))
    best = []
    for rows in choices:
        best.extend(_rank_contact_vectors(rows, centers, bass_last=bass_last))
        # A row outside a lead's top 512 cannot enter the global top 512.
        best.sort(key=lambda row: (sum(abs(p-c) for p,c in zip(row,centers)), row))
        del best[512:]
    return best


def _contact_assignment_table(rows, bass_last):
    """Count distinct voice assignments, scanning each available pitch once.

    A bit in the remaining mask denotes an unassigned owner. A pitch can be
    skipped or taken by one owner. In a single piano texture the first taken
    pitch must belong to the bass. The table has at most 128 x 64 states.
    """
    lanes = {}
    for i, row in enumerate(rows):
        for pitch in row:
            lanes[pitch] = lanes.get(pitch, 0) | (1 << i)
    pitches = sorted(lanes)
    full = (1 << len(rows)) - 1
    ways = [[0] * (full+1) for _ in range(len(pitches)+1)]
    ways[-1][0] = 1
    for i in reversed(range(len(pitches))):
        current, suffix = ways[i], ways[i+1]
        for mask in range(full+1):
            current[mask] = suffix[mask]
            remaining = lanes[pitches[i]] & mask
            if bass_last and mask == full:
                remaining &= 1 << (len(rows)-1)
            while remaining:
                bit = remaining & -remaining
                current[mask] += suffix[mask ^ bit]
                remaining ^= bit
    return pitches, lanes, ways


def _free_contact(domains, *, bass_last, address, groups=None, reference=0):
    """Uniform over full legal tuples. Separate groups may double a pitch."""
    from math import prod
    from .rule_sampling import integer
    groups = groups or (tuple(range(len(domains))),)
    # One disjoint stratum per lead, including pitches far from a preferred
    # register. Only the selected stratum needs its full unranking table.
    strata = []
    for lead in sorted(set(domains[reference])):
        tables = []
        for owners in groups:
            rows = tuple((lead,) if i == reference else tuple(n for n in domains[i]
                if (reference not in owners or n != lead) and (lead-n) % 12 in (0,3,4,5,7,8,9))
                for i in owners)
            tables.append((rows, _contact_assignment_table(rows, bass_last)[2][0][-1]))
        count = prod(n for _, n in tables)
        if count:
            strata.append((tables, count))
    if not strata:
        raise ValueError('STRATEGY_SECTION_CONTACT_DOMAIN')
    rank = integer(address, sum(n for _, n in strata))
    for tables, n in strata:
        if rank < n:
            break
        rank -= n
    result = [None] * len(domains)
    for owners, (rows, count) in zip(groups, tables, strict=True):
        rank, local_rank = divmod(rank, count)
        assignment = _unrank_contact(rows, bass_last, local_rank)
        for owner, pitch in zip(owners, assignment, strict=True):
            result[owner] = pitch
    return tuple(result)


def _unrank_contact(rows, bass_last, rank):
    pitches, lanes, ways = _contact_assignment_table(rows, bass_last)
    result = [None] * len(rows)
    mask = full = (1 << len(rows)) - 1
    for i, pitch in enumerate(pitches):
        suffix = ways[i+1]
        if rank < suffix[mask]:
            continue
        rank -= suffix[mask]
        options = lanes[pitch] & mask
        if bass_last and mask == full:
            options &= 1 << (len(rows)-1)
        while options:
            bit = options & -options
            if rank < suffix[mask ^ bit]:
                result[bit.bit_length()-1] = pitch
                mask ^= bit
                break
            rank -= suffix[mask ^ bit]
            options ^= bit
        if not mask:
            return tuple(result)
    raise AssertionError('STRATEGY_CONTACT_COUNT_MISMATCH')


def _lower_members(line, pitch, field=None):
    return tuple(n for n in range(max(line.sounding_min, pitch - 12), pitch)
                 if (line.allowed_pitches is None or n in line.allowed_pitches)
                 and (n % 12 in field.pitch_classes if field else (pitch - n) % 12 in (3, 4, 7, 8, 9)))


def _fretted_contact(seed, section, lines, previous, mode, setup, chord_voices):
    """Select an arrival pair with a simultaneous fingering, before locking it.

    Each feasible pair counts once, independent of the number of lower leaves
    or course assignments. The full resource planner still checks actual ties.
    """
    from .string_positions import first_course_obstruction
    admitted = [tuple(_register_candidates(line)) for line in lines]
    domains = [{p: (tuple((n, p) for n in _lower_members(line, p))
                    if line.voice_id in chord_voices else ((p,),)) for p in pitches}
               for line, pitches in zip(lines, admitted, strict=True)]
    def feasible(pair):
        slots = [(j, line.voice_id, 0, 1, domains[j][pitch], False)
                 for j, (line, pitch) in enumerate(zip(lines, pair, strict=True))]
        return not first_course_obstruction(slots, setup, {0, 1})
    choices = [(a,b) for a in admitted[0] for b in admitted[1]
               if a != b and (a-b)%12 in (0,3,4,5,7,8,9) and feasible((a,b))]
    if not choices:
        raise ValueError('STRATEGY_SHARED_CONTACT_COURSES_EMPTY')
    from .selection_law import laws_for
    from .rule_sampling import choose
    law = laws_for(mode or 'context_weighted', seed, 'joint_contact', (section.section_id,))[0]
    costs = [sum(abs(p-q) for p,q in zip(row, previous)) for row in choices]
    best = min(costs)
    # Factor the joint mass by lead pitch. A lead with many completions
    # has correspondingly more mass, even in the uniform law.
    lanes = {}
    for (a,b), cost in zip(choices, costs, strict=True):
        lanes.setdefault(a, {})[b] = 1 if law == 'free' else Fraction(12,12+cost-best)**2
    key = [MATERIAL_SEED_DOMAIN, seed, 'joint_contact', section.section_id, 'courses']
    a = choose(key, lanes, weights=[sum(row.values()) for row in lanes.values()])
    return a, choose([*key,a], lanes[a], weights=lanes[a].values())


def _contact_vector(seed, section, lines, parts, voices, previous, mode, *, reference=0):
    """Chamber contacts follow the section selection law. Larger scores share an
    arrival and realize bounded instrumental groups conditioned on that pitch.
    Unisons between groups still have distinct performing owners.
    """
    centers = tuple(line.center for line in lines)
    admitted = [tuple(_register_candidates(line)) for line in lines]
    if len(lines) <= 6:
        from .selection_law import laws_for
        bass_last = len(parts) == 1 and len(lines) >= 3
        if mode and laws_for(mode, seed, 'joint_contact', (section.section_id,))[0] == 'free':
            return _free_contact(admitted, bass_last=bass_last, reference=reference,
                address=[MATERIAL_SEED_DOMAIN, seed, 'joint_contact', section.section_id])
        order = sorted(range(len(lines)), key=lambda i: i != reference)
        vectors = _chamber_contact_candidates([admitted[i] for i in order],
            [centers[i] for i in order], bass_last=bass_last)
        inverse = [order.index(i) for i in range(len(lines))]
        choices = [tuple(row[i] for i in inverse) for row in vectors]
        return _draw(seed, 'joint_contact', section.section_id, values=choices,
            costs=[sum(abs(p-q) for p,q in zip(row, previous)) for row in choices])

    consonances = (0, 3, 4, 5, 7, 8, 9)
    from .instrument_registry import INSTRUMENTS
    part_by_id = {part.part_id: part for part in parts}
    part_by_voice = {voice.voice_id: part_by_id[voice.part_id] for voice in voices}
    families = {}
    for i, line in enumerate(lines):
        family = INSTRUMENTS[part_by_voice[line.voice_id].instrument_id][2]
        families.setdefault(family, []).append(i)
    groups = [members[start:start+3] for members in families.values()
              for start in range(0, len(members), 3)]
    from .selection_law import laws_for
    if mode and laws_for(mode, seed, 'joint_contact', (section.section_id,))[0] == 'free':
        return _free_contact(admitted, bass_last=False, groups=groups, reference=reference,
            address=[MATERIAL_SEED_DOMAIN, seed, 'joint_contact', section.section_id])
    # A family group has at most three players. Test distinct-pitch
    # feasibility by subset, and rank tuples only for the selected lead.
    radius = _law_draw(seed, mode, 'arrival_spread', section.section_id,
                       values=(3, 5, 7), costs=(0, 1, 3))
    feasible = {}
    for distance in (radius, None):
        domains = [tuple(n for n in lane if distance is None or abs(n-center) <= distance)
                   for lane, center in zip(admitted, centers, strict=True)]
        for lead in domains[reference]:
            by_group = []
            for members in groups:
                local = [(lead,) if i == reference else tuple(n for n in domains[i] if (lead-n)%12 in consonances)
                         for i in members]
                if any(len(set().union(*subset)) < count for count in range(1,len(local)+1)
                       for subset in combinations(local, count)):
                    break
                by_group.append(local)
            else:
                feasible[lead] = by_group
        if feasible:
            break
    if not feasible:
        raise ValueError('STRATEGY_SECTION_CONTACT_DOMAIN')
    lead = _law_draw(seed, mode, 'joint_contact', section.section_id, 'lead',
        values=tuple(feasible), costs=[abs(n-previous[reference]) for n in feasible])
    result = list(centers)
    for members, local in zip(groups, feasible[lead], strict=True):
        rows = _rank_contact_vectors(local, [centers[i] for i in members])
        owners = tuple(lines[i].voice_id for i in members)
        choice = _law_draw(seed, mode, 'joint_contact', section.section_id, owners, values=rows,
            costs=[sum(abs(n-previous[i]) for i,n in zip(members,row)) for row in rows])
        for i, pitch in zip(members, choice, strict=True):
            result[i] = pitch
    return tuple(result)


def _ensemble_field(seed, mode, episode, rows, previous, width):
    """A field is one PC set, not one spelling, order or octave realization.

    Conditioning on a single cardinality for the entire score gave each of
    the 66 dyads more mass than each of the 495 four-note collections.
    Draw directly from the distinct sets in this dwell. Weighted music can
    prefer a shared tone, a stepwise entrance and a differentiated sonority.
    """
    from .selection_law import laws_for, draw
    from .rule_sampling import integer
    law = laws_for(mode, seed, 'field_clock', (episode,))[0]
    address = [MATERIAL_SEED_DOMAIN, seed, 'field_clock', episode, 'ensemble_content']
    if law == 'free':
        return rows[integer(address, len(rows))]
    # A single cardinality has at most C(12,4)=495 candidates. This two-
    # level weighted draw leaves space for transparent and static textures.
    groups = {}
    for row in rows:
        groups.setdefault(len(row), []).append(row)
    size = draw(law, address+['size'], tuple(groups),
        costs=[12 * abs(width-n) for n in groups])
    def cost(row):
        # Counting EVERY isolated class as bad rewarded semitone clusters
        # over triads. A sonority can contain both close steps and wide spans.
        spectrum = {min((a-b)%12, (b-a)%12) for a,b in combinations(row,2)}
        # A dyad has only one interval. Preserve its preference for a
        # neighbouring tone, with no triadic spacing criterion.
        spread = (2*int(min(spectrum)>2) + 4*int(max(spectrum)<3)
                  + 2*max(0, len(row)-1-len(spectrum))) if len(row)>2 else 8*int(min(spectrum) > 2)
        return (spread + (0 if previous is None else
            _field_motion(previous, row) + 8*int(row == previous)))
    return draw(law, address, groups[size], costs=[cost(row) for row in groups[size]])


def field_clock(plan, selection, *, voice_count=1):
    """Independent measure clock inside contiguous sonority-authority runs.

    Form boundaries neither force a change nor reset its dwell. Static intent
    is static within each authority run; a functional departure retains its
    separately reserved preparation/resolution obligations.
    """
    from .authority_boundaries import field_requirements, tonal_at
    from .tonal_grammar import scale_spell
    seed, mode = plan.component_seed, selection.get('selection_mode')
    runs = []
    for section in plan.sections:
        if section.pitch_authority != 'sonority_process_first':
            continue
        if runs and runs[-1][-1].end_measure + 1 == section.start_measure:
            runs[-1].append(section)
        else:
            runs.append([section])
    if not runs:
        return None, ()
    longest = max(run[-1].end_measure-run[0].start_measure+1 for run in runs)
    density = None
    if voice_count > 1:
        # A score-level rate, independent of form boundaries. One dwell is
        # static. Additional dwells may differ both in length and cardinality.
        grade = int(selection['difficulty'][1])
        counts = tuple(range(1, max(1, longest//2)+1))
        density = _law_draw(seed, mode, 'field_clock', 'density', grade, values=counts,
            costs=[abs(n*(7-grade)-longest) for n in counts])
        intent = 'static' if density == 1 else 'developing'
    else:
        intent = _law_draw(seed, mode, 'field_clock', 'intent', values=(
            'static', 'developing') if longest >= 4 else ('static',))
    fields = []
    for run_index, run in enumerate(runs):
        start, stop = run[0].start_measure, run[-1].end_measure
        spans = []
        if density is not None:
            bars = stop-start+1
            count = (1 if density == 1 or bars < 4 else
                     min(bars//2, max(2, (bars*density+longest//2)//longest)))
        while start <= stop:
            remaining = stop-start+1
            if density is not None:
                pending = count-len(spans)
                # Count actual completions of the remaining positive
                # composition (minimum two measures per dwell).
                from math import comb
                from .rule_sampling import choose
                from .selection_law import laws_for
                law = laws_for(mode, seed, 'field_dwell', (run_index,))[0]
                lengths = range(2, remaining-2*(pending-1)+1)
                length = remaining if pending == 1 else choose(
                    [MATERIAL_SEED_DOMAIN, seed, 'field_dwell', run_index, start],
                    lengths, weights=[comb(remaining-n-pending, pending-2) for n in lengths],
                    costs=None if law == 'free' else [abs(n*pending-remaining) for n in lengths])
            elif intent == 'static' or remaining < 4:
                length = remaining
            else:
                legal = tuple(n for n in range(2, min(8, remaining)+1)
                    if remaining-n != 1 and (spans or n < remaining))
                length = _law_draw(seed, mode, 'field_clock', run_index,
                    'dwell', start, values=legal)
            spans.append((start, start+length-1))
            start += length
        span_material = []
        for start, stop in spans:
            requirements = field_requirements(plan.sections, plan.concert_fifths, selection,
                                              interval=(start, stop))
            required = set()
            for section in run:
                if (start <= section.start_measure <= stop
                        or start <= section.end_measure <= stop):
                    required.update(requirements.get(section.section_id, ()))
            palette = set(range(12))
            if selection.get('surface_policy') == 'tonal_steps':
                # Structural anchors have no direction yet. They must remain
                # legal throughout the dwell in either melodic-minor direction.
                keys = {tonal_at(selection, plan.concert_fifths, bar) for bar in range(start, stop+1)}
                for key in keys:
                    for ascending in (False, True):
                        palette.intersection_update(scale_spell(28+i, *key, ascending)[0] % 12 for i in range(7))
                # A separately required leading tone can be chromatic in the
                # declared local scale. Keep its real preparation/resolution.
                palette.update(required)
            span_material.append((tuple(sorted(palette)), required))
        def can_develop(n):
            fixed = []
            for palette, req in span_material:
                size = max(n, len(req))
                if size > min(4, len(palette)):
                    return False
                fixed.append(palette if size == len(palette) else tuple(sorted(req)) if size == len(req) else None)
            return len(fixed) == 1 or any(a is None or b is None or a != b for a, b in zip(fixed, fixed[1:]))
        sizes = tuple(n for n in (2, 3, 4) if can_develop(n))
        if not sizes:
            raise ValueError('STRATEGY_FIELD_CLOCK_TONAL_DOMAIN')
        sizes_here = sizes if density is not None else (
            _law_draw(seed, mode, 'field_clock', run_index, 'cardinality', values=sizes),)
        domains = []
        for palette, required in span_material:
            widths = sorted({max(cardinality, len(required)) for cardinality in sizes_here})
            # The finite field domain remains musical PCs, not instrument or
            # spelling representations of the same PC set.
            domains.append(tuple(pcs for size in widths for pcs in combinations(palette, size)
                                 if required <= set(pcs)))
        change = None
        if len(spans) > 1:
            eligible = tuple(i for i in range(1, len(spans)) if not (
                len(domains[i-1]) == len(domains[i]) == 1 and domains[i-1] == domains[i]))
            if not eligible:
                raise ValueError('STRATEGY_FIELD_CLOCK_TONAL_CHANGE_DOMAIN')
            change = _law_draw(seed, mode, 'field_clock', run_index, 'required_change', values=eligible)
        previous = None
        for index, (start, stop) in enumerate(spans):
            candidates = domains[index]
            if change == index+1 and len(domains[index+1]) == 1:
                candidates = tuple(pcs for pcs in candidates if pcs != domains[index+1][0])
            if index == change:
                candidates = tuple(pcs for pcs in candidates if pcs != previous)
            if previous is not None and intent == 'static':
                candidates = (previous,) if previous in candidates else ()
            if not candidates:
                raise ValueError('STRATEGY_FIELD_CLOCK_DOMAIN')
            if density is not None:
                width = min(4, max(2, voice_count+int(grade >= 4)-int(grade <= 2)))
                pcs = _ensemble_field(seed, mode, (run_index, index), candidates, previous, width)
            else:
                pcs = _law_draw(seed, mode, 'field_clock', (run_index, index),
                    'content', values=candidates, costs=None if previous is None else
                    [_field_motion(previous, row) for row in candidates])
            operation = 'establish' if previous is None else 'hold' if pcs == previous else 'replace'
            fields.append(StrategyField(start, stop, pcs, operation, None))
            previous = pcs
    return intent, tuple(fields)


def _field_motion(previous, following):
    """Common tones and nearest chromatic approach, independent of spelling."""
    def step(a, b):
        return min((a-b) % 12, (b-a) % 12)
    return (len(set(previous) ^ set(following))
            + sum(min(step(a, b) for a in previous) for b in following)
            + sum(min(step(a, b) for b in following) for a in previous))


def _arrival_span(seed, mode, section, bar, minimum):
    """An arrival can occupy a fine subdivision or the last metric group."""
    last = bar.duration - bar.group_intervals[-1][0]
    start = min(minimum, bar.duration / 2)
    if not mode or last <= start or section.start_measure == section.end_measure:
        return start
    choices = tuple(d for d in ORDINARY if start <= d <= min(bar.duration/2, last)
                    and (d/start).denominator == 1)
    if not choices:
        return start
    goal = (max(choices) if section.function in ('return', 'coda') else
            min(choices) if section.function in ('introduction', 'transition') else last/2)
    return _law_draw(seed, mode, 'arrival_duration', section.section_id, values=choices,
                     costs=[int(4 * abs(d-goal)/start) for d in choices])


def _ensemble_releases(plan, slots, *, response_bars=()):
    """Rest a subset of background lines before sampling any filler rhythm.

    Existing material, contacts, tie windows, technique states and unison
    authorities stay outside this domain. Re-entry is a real fresh attack.
    """
    mode = plan.selection.selection_mode
    if (not mode or len(plan.lines) < 3 or plan.ensemble_rules or plan.selection.technique_state_plan
            or plan.selection.tuplet == 'triplet'):
        return set()
    occupied = {(s.voice_id, s.measure_index) for s in slots}
    sounding = {(s.voice_id, s.measure_index) for s in slots if not s.rest}
    used = set()
    pauses = set()
    prior = set()
    for section in plan.sections:
        if section.pitch_authority != 'line_first':
            continue
        for m in range(section.start_measure, section.end_measure):
            candidates = {w.voice_id: w.start_measure for w in plan.windows if w.start_measure <= m < w.end_measure
                        and (w.voice_id, w.start_measure) not in used
                        and ((w.voice_id, m+1) not in occupied or (w.voice_id, m+1) in sounding)
                        and w.role not in ('lead', 'response') and w.activity not in ('sustain','rearticulate')
                        and (w.voice_id, m) not in occupied and w.voice_id not in prior}
            eligible = list(candidates)
            if not eligible:
                prior = set()
                continue
            limit = min(len(eligible), len(plan.lines)//2)
            if m in response_bars:
                # The donor is resting, and a held pedal is not a fresh
                # entrance. Leave a moving support available for the handoff.
                limit = min(limit, len(eligible)-1)
            preferred = 0 if section.function == 'return' else limit if section.function == 'introduction' else (limit+1)//2
            size = _law_draw(plan.component_seed, mode, 'orchestration', section.section_id, m, 'rests',
                values=tuple(range(limit+1)), costs=[4*abs(n-preferred) for n in range(limit+1)])
            prior = set()
            for i in range(size):
                voice = _law_draw(plan.component_seed, mode, 'orchestration', section.section_id, m, 'owner', i,
                                  values=tuple(eligible))
                pauses.add((voice, m))
                used.add((voice, candidates[voice]))
                prior.add(voice)
                eligible.remove(voice)
    return pauses


def _filler_entry_phases(plan, metric, fixed, slots, minimum, *, supporting=()):
    """Let supporting players answer a shared pulse inside their time slots.

    Choose the owner before the offset so a longer value has no extra votes.
    Contact, return, field witnesses, ties and exchanges are already reserved.
    Delaying a filler keeps its attack and its release, including at changes
    of harmony. Only unreserved supporting parts can yield a downbeat.
    """
    mode = plan.selection.selection_mode
    if (not mode or len(plan.lines) < 2 or plan.selection.development_scope != 'independent'):
        return slots
    # Before reservation, an ordinary filler may be the only viable tuplet.
    # Once the group exists, exclude its members rather than the whole piece.
    if plan.selection.tuplet == 'triplet' and not any(s.tuplet_group for s in fixed):
        return slots
    windows = {(w.voice_id, m): w for w in plan.windows
               for m in range(w.start_measure, w.end_measure + 1)}
    # In a duet the lower line can yield an attack without a third player
    # carrying the meter. Preserve both the window entry and the resolution.
    duet = len(plan.lines) == 2 and plan.selection.instrumental_polyphony
    pulse = {(m, begin) for m, measure in enumerate(metric, 1)
             for begin, _ in measure.group_intervals if begin or supporting or duet}
    sounding = {}
    for slot in (*fixed, *slots):
        key = slot.measure_index, slot.onset
        if not slot.rest:
            sounding.setdefault(key, set()).add(slot.voice_id)
    eligible = {}
    for index, slot in enumerate(slots):
        key = slot.measure_index, slot.onset
        if (key not in pulse or slot.rest or slot.tuplet_group or len(sounding.get(key, ())) < 2
                or slot.required_pitch_class is not None or slot.required_sounding_pitch is not None
                or slot.placement_id is not None or slot.source_voice_id is not None
                or slot.duration < 2 * minimum):
            continue
        w = windows.get((slot.voice_id, slot.measure_index))
        if not w or w.role == 'lead' or w.activity in ('sustain', 'rearticulate'):
            continue
        interior = duet and w.start_measure < slot.measure_index < w.end_measure
        if not slot.onset and not interior and (
                slot.voice_id not in supporting or len(sounding[key]) < 3):
            continue
        if w.role == 'response' and not (duet and slot.measure_index > w.start_measure):
            continue
        if w.role == 'bass_motion' and slot.voice_id not in supporting and not (duet and slot.onset):
            continue
        offsets = tuple(d for d in ORDINARY if minimum <= d <= slot.duration - minimum
                        and slot.duration - d in ORDINARY
                        and (d / minimum).denominator == 1
                        and ((slot.duration - d) / minimum).denominator == 1)
        if offsets:
            eligible.setdefault(key, {})[index] = offsets
    delayed = {}
    for (bar, onset), choices in eligible.items():
        component = plan.component_seed, mode, 'ensemble_entry', bar, str(onset)
        density = len(sounding[bar, onset])
        if supporting and density >= 3:
            limit = min(len(choices), density // 3, 3)
            count = _law_draw(*component, 'count', values=tuple(range(limit + 1)),
                              costs=[(limit-i)*density for i in range(limit+1)])
            owners = []
            for i in range(count):
                owner = _law_draw(*component, 'owner', i,
                    values=tuple(j for j in choices if j not in owners))
                owners.append(owner)
        else:
            index = _law_draw(*component, 'owner', values=(None, *choices),
                              costs=[density, *([0] * len(choices))])
            owners = [] if index is None else [index]
        for index in owners:
            slot = slots[index]
            delayed[index] = _law_draw(*component, slot.voice_id, values=choices[index],
                costs=[int(16 * abs(slot.duration - 2*d))
                       + len(sounding.get((bar, onset+d), ())) for d in choices[index]])
            sounding.setdefault((bar, onset+delayed[index]), set()).add(slot.voice_id)
    result = []
    for index, slot in enumerate(slots):
        if index in delayed:
            d = delayed[index]
            result.append(replace(slot, duration=d, rest=True))
            slot = replace(slot, onset=slot.onset+d, duration=slot.duration-d)
        result.append(slot)
    return result


def _filler_rests(slots, metric, harmonies):
    """Realize each uninterrupted filler silence on the ordinary notation grid.

    The caller excludes all reserved material, releases and placement rests.
    No note boundary, harmony change or metric group may be crossed.
    """
    cuts = {i: {start for start, _ in bar.group_intervals} for i, bar in enumerate(metric, 1)}
    for h in harmonies or ():
        cuts[h.measure_index].add(h.onset)
    result = []
    for slot in slots:
        result.append(slot)
        while len(result) >= 2 and result[-1].rest:
            a, b = result[-2:]
            if (not a.rest or a.voice_id != b.voice_id or a.measure_index != b.measure_index
                    or a.onset + a.duration != b.onset or b.onset in cuts[b.measure_index]
                    or a.duration + b.duration not in ORDINARY):
                break
            result[-2:] = [replace(a, duration=a.duration + b.duration)]
    return result


def _window_activity(seed, mode, window, section, target, complexity, previous):
    """Choose pacing for the unreserved time around the actual exchange."""
    if not mode or window.activity in ('sustain', 'rearticulate'):
        return window.activity
    palette = tuple(dict.fromkeys(complexity.activity_domain))
    role = 'rhythm' if isinstance(window, StrategyRhythmWindow) else window.role
    featured = role in ('lead','response')
    active = target.interaction_mode in ('held_answer','delayed','handoff','overlap')
    preferred = ('spare' if not featured and section.function == 'introduction'
                 else 'flow' if featured and section.function == 'transition'
                 else 'flow' if role == 'response' and section.function != 'return'
                 else 'spare' if active and not featured
                 else 'punctuated' if role in ('counterline','rhythm') else target.activity)
    return _law_draw(seed, mode, 'window_activity', section.section_id,
        window.voice_id, window.start_measure, role, preferred, values=palette,
        costs=[3 * (a != preferred) + 2 * (a == previous)
               + max(complexity.activity_domain.count(v) for v in palette)
               - complexity.activity_domain.count(a) for a in palette])


def _activity_curve(seed, mode, window, exchange, complexity):
    """One contour per voice phrase, in musical bars, before filler allocation.

    Motifs and the player's reserved silence remain untouched. The location of
    a response, not just its section, can prompt an early peak or a later lift.
    Multiple peak locations yielding the same sequence have only one vote.
    """
    n = window.end_measure - window.start_measure + 1
    steady = (window.activity,) * n
    if n < 2 or window.activity in ('sustain', 'rearticulate'):
        return steady
    palette = tuple(x for x in ('spare', 'punctuated', 'flow') if x in complexity.activity_domain)
    base = palette.index(window.activity)
    preferred = (exchange.response_measure if window.voice_id == exchange.response_voice_id
                 else exchange.call_measure if window.voice_id == exchange.leader_voice_id
                 else None)
    contours = {steady: 3}
    for peak in range(n):
        for direction in (-1, 1):
            level = base + direction
            if not 0 <= level < len(palette):
                continue
            # Peak or dip is sustained across the interior of long windows.
            contour = tuple(palette[level] if abs(i-peak) <= (n-1)//3 else window.activity
                            for i in range(n))
            distance = abs(window.start_measure+peak-preferred) if preferred else 0
            cost = distance + 4*int((direction > 0) != bool(preferred))
            contours[contour] = min(contours.get(contour, cost), cost)
    return _law_draw(seed, mode, 'phrase_activity', exchange.section_id, window.voice_id,
        window.start_measure, values=tuple(contours), costs=tuple(contours.values()))


def _solo_entry(seed, mode, section, bar, harmonies, span, minimum):
    """An opening silence can share the first pulse with the printed chord.

    Choose an onset, not the number of ways to engrave its rest. The call
    must fit as a whole in the available bar and still sound inside the
    first harmony. Never move the start of the chord or a boundary slot.
    """
    group_end = bar.group_intervals[0][1]
    stop = min((h.duration for h in harmonies if h.measure_index == 1 and not h.onset),
               default=bar.duration)
    starts = [Fraction()]
    for length in (Fraction(1,16), Fraction(1,8), Fraction(3,16),
                   Fraction(1,4), Fraction(3,8)):
        if (minimum <= length <= group_end and length < stop
                and length + span <= bar.duration
                and (length / minimum).denominator == 1):
            starts.append(length)
    return _law_draw(seed, mode, 'solo_entrance', section.section_id, values=starts,
                     costs=[0 if not at else 4 + int(at * 8) for at in starts])


def _material_extent(seed, mode, section, bar, complexity, activity, minimum_span, parent,
                     *, extended=False, subject=False):
    """A line may state a whole idea before its reply instead of one beat.

    Keep a whole half bar available for an immediate answer. Material counts
    are checked on the actual metric grid before a longer duration can win.
    """
    choices = [] if subject else [minimum_span]
    spans = {bar.duration / 2}
    if subject:
        spans.add(minimum_span)
    if extended:
        spans.update(end for _, end in bar.group_intervals)
    for longer in sorted(spans):
        if (longer < minimum_span or longer == minimum_span and not subject
                or (longer * complexity.rhythm_unit).denominator != 1):
            continue
        _, _, feasible = _completion_problem(longer, complexity.rhythm_unit, activity)
        if any(feasible(longer, n) for n in range(3 if subject else 2, complexity.max_material_atoms + 1)):
            choices.append(longer)
    if not choices:
        raise ValueError('STRATEGY_SUBJECT_RHYTHM_DOMAIN')
    if parent is not None:
        return max(choices)
    return _law_draw(seed, mode, 'motif_extent', section.section_id, values=choices,
        costs=[4*int(span == minimum_span and section.function == 'statement') for span in choices])


def _automatic_window_roles(plan, fields, start, end, *, sustain_activity):
    """Condition only an unlocked solo role draw on its timed field duty."""
    roles = ('counterline', 'bass_motion', 'sustain', 'pedal')
    if (plan.selection.selection_mode is not None and len(plan.lines) == 1
            and sustain_activity == 'sustain' and not plan.chord_voices
            and not any(start <= h.measure_index <= end for h in plan.harmonic_intervals or ())
            and any(start <= field.start_measure
                and field.end_measure <= end and len(field.pitch_classes) > 1
                for field in fields)):
        # A sole monophonic hold cannot establish several PCs inside this
        # window. Keep the field and choose an existing moving role before
        # rhythm or events are made. Fixed windows never use this draw.
        return roles[:2]
    return roles


def _entry_times(contact, lines):
    return contact.entry_onsets or (contact.onset,) * len(lines)


def _arrival_entries(seed, mode, contact, lines, length, slots, unit):
    """Choose a joint or overlapping arrival after binding the real motives.

    A reference player owns the final contact, possibly tied from before.
    Earlier entries sustain through it.
    Each choice is a single notatable duration and leaves all prior atoms
    and their releases intact, even across a delayed imitation.
    """
    bar = contact.measure_index
    span = length - contact.onset
    releases = {}
    for slot in slots:
        if slot.measure_index == bar:
            releases[slot.voice_id] = max(releases.get(slot.voice_id, Fraction()),
                                          slot.onset + slot.duration)
    profile = _law_draw(seed, mode, 'arrival_shape', bar,
                        values=('joint', 'advance', 'layered'), costs=(7, 1, 0))
    if profile == 'joint':
        return contact
    times = []
    for line in lines:
        release = releases.get(line.voice_id, Fraction())
        choices = [contact.onset]
        if line.voice_id != contact.reference_voice:
            choices.extend(length-d for d in ORDINARY if span < d <= length/2
                           and length-d >= release and ((contact.onset-length+d)/unit).denominator == 1)
        times.append(_law_draw(seed, mode, 'arrival_entry', bar, line.voice_id,
            values=choices, costs=[int(abs((contact.onset-t)/unit -
                         (1 if profile == 'advance' else 2))*3) for t in choices]))
    return replace(contact, entry_onsets=tuple(times)) if min(times)<contact.onset else contact


def _arrival_map(plan):
    return {(line.voice_id, c.measure_index, at): pitch for c in plan.contacts
            for line, at, pitch in zip(plan.lines, _entry_times(c, plan.lines),
                                       c.sounding_pitches, strict=True)}


def _episode_slots(plan):
    """Only free moving attacks participate; locked and held owners stay intact."""
    contacts = _arrival_map(plan)
    line_ids = {line.voice_id for line in plan.lines}
    for slot in plan.rhythm_slots:
        if (slot.voice_id not in line_ids or slot.rest or slot.placement_id is not None
                or slot.required_pitch_class is not None or slot.required_sounding_pitch is not None
                or slot.source_voice_id is not None or (slot.voice_id, slot.measure_index, slot.onset) in contacts):
            continue
        window = next(w for w in plan.windows if w.voice_id == slot.voice_id
            and w.start_measure <= slot.measure_index <= w.end_measure)
        if window.activity not in ('sustain', 'rearticulate'):
            yield slot


def _release_links(slots):
    """Join only adjacent notated slots. A rest or an omitted owner breaks history."""
    previous, links = {}, {}
    for slot in sorted(slots, key=lambda s:(s.voice_id,s.measure_index,s.onset)):
        prior = previous.get(slot.voice_id)
        if not slot.rest and prior is not None and not prior.rest and (
                (prior.measure_index == slot.measure_index and
                 prior.onset+prior.duration == slot.onset)
                or (prior.measure_index+1 == slot.measure_index and not slot.onset)):
            links[slot.voice_id,slot.measure_index,slot.onset] = (
                prior.voice_id,prior.measure_index,prior.onset)
        previous[slot.voice_id] = slot
    return links


def _cell_echo_cost(row, recent):
    """Price a complete contour once, regardless of the number of legal anchors."""
    if len(row) < 2:
        return 0
    stationary = sum(a == b for a,b in zip(row,row[1:]))
    return (18 * stationary // (len(row)-1)
            + 9 * sum(row == prior.rank_offsets for prior in recent[-2:]))


def _episode_motion_cost(history, pitch):
    """Prefer a real step and recovery after a leap, in sounding semitones."""
    if not history:
        return 0
    step = pitch-history[-1]
    if not step:
        return 14 + 12 * int(len(history) > 1 and history[-1] == history[-2])
    previous = history[-1]-history[-2] if len(history) > 1 else 0
    recovery = abs(previous) >= 7 and (step*previous >= 0 or abs(step) > 3)
    alternating = len(history) >= 3 and history[-2] == pitch and history[-3] == history[-1]
    return 3*max(0, abs(step)-2) + 10*int(recovery) + 8*int(alternating)


def _chord_partners(line, pitch, field, setup, harmonies=()):
    """A chord's top and lower note have to fit different actual courses."""
    legal = tuple(n for n in _lower_members(line, pitch, field)
                  if all(n % 12 in h.pitch_classes for h in harmonies))
    if setup is None:
        return legal
    def positions(midi):
        return {i for i, opened in enumerate(setup['open_midi'])
                if 0 <= midi - opened - setup['capo_fret'] <= setup['max_fret']}
    upper = positions(pitch)
    return tuple(n for n in legal if any(a != b for a in upper for b in positions(n)))


def _placed_tone(plan, placement, material, index):
    atom = performed_atoms(material, placement)[index]
    domain = placement_domain(plan, placement)
    return domain[placement.anchor_rank + atom.rank_offset], atom.emphasis


def _reserved_lines(plan):
    """Already fixed incoming/outgoing notes, before filling free episodes."""
    fixed = _arrival_map(plan)
    placements = {p.placement_id: p for p in plan.placements}
    materials = {m.material_id: m for m in plan.materials}
    for slot in plan.rhythm_slots:
        if slot.rest or slot.placement_id is None:
            continue
        p = placements[slot.placement_id]
        pitch, _ = _placed_tone(plan, p, materials[p.material_id], slot.atom_index)
        fixed[slot.voice_id, slot.measure_index, slot.onset] = pitch
    return {k: (pitch,) for k, pitch in fixed.items()}


def _independent_ranks(slots, domains, ranks, links, following, releases, partner,
                       law, address, *, independent):
    from .phrase_tones import line_path
    from .selection_law import draw
    keys = [(s.voice_id, s.measure_index, s.onset) for s in slots]
    values = []
    first = 0
    while first < len(keys):
        stop = first+1
        while stop < len(keys):
            a, b = slots[stop-1:stop+1]
            contiguous = (links.get(keys[stop]) == keys[stop-1] if independent else
                          a.measure_index == b.measure_index and a.onset+a.duration == b.onset)
            if not contiguous:
                break
            stop += 1

        history = list(releases.get(links.get(keys[first]), ())) if not first or following else []
        selected = None
        if following:
            upper = releases.get(following.get(keys[stop-1]))
            directions = []
            for k in keys[first:stop]:
                other = (partner, *k[1:])
                prior = links.get(other)
                # Only price actual synchronous motion. Never copy a missing
                # part, follow a rest or compare unrelated time intervals.
                direction = 0
                if (prior in releases and other in releases and prior[1:] == links.get(k, ())[1:]):
                    direction = releases[other][-1] - releases[prior][-1]
                directions.append(direction)
            layers = tuple(tuple(domains[j][i] for i in ranks[j]) for j in range(first, stop))
            selected = line_path(layers, left=history[-1] if history else None,
                right=upper[-1] if upper else None, partner=directions, law=law,
                address=[*address, 'run', first])
        if selected is not None:
            values.extend(domains[j].index(midi) for j, midi in enumerate(selected, first))
        else:
            for j in range(first, stop):
                costs = [_episode_motion_cost(history, domains[j][i]) for i in ranks[j]]
                rank = draw(law, address+(['rank', j] if j else ['anchor']), ranks[j],
                            costs=costs if j or history else None)
                values.append(rank)
                history.append(domains[j][rank])
        first = stop
    return values[0], tuple(i-values[0] for i in values)


def pitch_episodes(plan, *, shared_courses=False, string_setups=()):
    """Finite material projections and independent contours before events.

    The existing material DAG owns exact call/response rhythms. These episodes
    project only pitch ranks onto separately owned free rhythm slots. They may
    cross phrase windows; a finite slice is consumed once, never modulo-tiled.
    """
    from .selection_law import draw, laws_for
    groups = {}
    for slot in _episode_slots(plan):
        section = next(s for s in plan.sections if s.start_measure <= slot.measure_index <= s.end_measure)
        field = next((i for i, f in enumerate(plan.fields)
            if f.start_measure <= slot.measure_index <= f.end_measure), None)
        harmony = next((i for i, h in enumerate(plan.harmonic_intervals or ())
            if h.measure_index == slot.measure_index and h.onset <= slot.onset < h.onset+h.duration), None)
        # A rank has a different pitch meaning after a register change.
        # Two voices sharing courses need an independent entry there to
        # avoid forcing the old contour onto the last available string.
        register = next(w.start_measure for w in plan.windows if w.voice_id == slot.voice_id
                        and w.start_measure <= slot.measure_index <= w.end_measure) if shared_courses else None
        groups.setdefault((slot.voice_id, section.section_id, field, harmony, register), []).append(slot)
    episodes = []
    earlier_by_voice = {}
    # Process complete earlier sections first so a line can remember another
    # player's actual developed contour, including across intervening sections.
    index_by_section = {s.section_id: i for i, s in enumerate(plan.sections)}
    featured = {row.section_id: row.leader_voice_id for row in plan.interactions or ()}
    earlier_leads = {}
    mode = plan.selection.selection_mode or 'context_weighted'
    independent = plan.selection.development_scope == 'independent'
    links = _release_links(plan.rhythm_slots) if independent else {}
    joining = (independent and plan.selection.strategy == 'line_first'
               and plan.selection.form == 'auto' and plan.contacts
               and all(c.reference_voice is not None for c in plan.contacts)
               and not any(l.allowed_pitches is not None for l in plan.lines))
    following = {v: k for k, v in links.items()} if joining else {}
    releases = _reserved_lines(plan) if joining else {}
    def previous_line(s):
        return releases.get(links.get((s.voice_id,s.measure_index,s.onset)), ())
    setups = {v.voice_id: setup for setup in string_setups for v in plan.topology.voices
              if v.part_id == setup['part_id']}
    for (voice, section_id, _, _, _), slots in sorted(groups.items(),
            key=lambda row: index_by_section[row[0][1]]):
        section = plan.sections[index_by_section[section_id]]
        donor = (plan.sections[section.reference].section_id if section.reference is not None else None)
        remembered = earlier_leads.get(donor, ())
        slots.sort(key=lambda s: (s.measure_index, s.onset))
        material = next(m for m in plan.materials if m.section_id == section_id)
        pitched = tuple(i for i, atom in enumerate(material.atoms) if atom.rank_offset is not None)
        cursor = 0
        while cursor < len(slots):
            first = slots[cursor]
            approach = previous_line(first)
            identity = f'episode_{voice}_{first.measure_index}_{first.onset.numerator}_{first.onset.denominator}'
            law = laws_for(mode, plan.component_seed, 'pitch_episode', (identity,))[0]
            address = [MATERIAL_SEED_DOMAIN, plan.component_seed, 'pitch_episode', identity]
            pending = tuple(s for s in slots[cursor:cursor+8]
                if s.measure_index < slots[cursor].measure_index+4)
            domains = tuple(placement_domain(plan, StrategyPlacement('', '', voice,
                s.measure_index, s.onset, 0)) for s in pending)
            if any(not domain for domain in domains):
                raise ValueError('STRATEGY_EPISODE_EMPTY_DOMAIN')
            # Project hard constraints onto original rank indices. Removing
            # pitches from the underlying scale would change every quotation.
            ranks = [tuple(range(len(d))) for d in domains]
            if (shared_courses and voice in setups and voice in plan.chord_voices
                    and any(t.section_id == section_id and t.vertical_mode == 'chord'
                            for t in plan.section_targets)):
                line = next(x for x in plan.lines if x.voice_id == voice)
                for j, slot in enumerate(pending):
                    field = next((f for f in plan.fields if f.start_measure <= slot.measure_index <= f.end_measure), None)
                    harmonies = tuple(h for h in plan.harmonic_intervals or () if h.measure_index == slot.measure_index
                                      and h.onset <= slot.onset < h.onset + h.duration)
                    ranks[j] = tuple(i for i in ranks[j] if _chord_partners(
                        line, domains[j][i], field, setups[voice], harmonies))
                    if not ranks[j]:
                        raise ValueError('STRATEGY_CHORD_STRING_RESOURCE_DOMAIN_EMPTY')
            def legal_anchors(offsets):
                return tuple(i for i in ranks[0]
                             if all(i+d in valid for d, valid in zip(offsets, ranks)))
            # Keep one representation per exact finite contour. Provenance
            # duplicates must not multiply a musical candidate's probability.
            patterns = {}
            for length in range(1, min(len(pending), len(pitched))+1):
                for begin in range(len(pitched)-length+1):
                    indices = pitched[begin:begin+length]
                    raw = tuple(material.atoms[i].rank_offset for i in indices)
                    for operation in ('identity', 'inversion', 'retrograde'):
                        ordered = tuple(reversed(raw)) if operation == 'retrograde' else raw
                        offsets = tuple(((-1 if operation == 'inversion' else 1)*(n-ordered[0])) for n in ordered)
                        anchors = legal_anchors(offsets)
                        if anchors:
                            patterns.setdefault(offsets, ('material', material.material_id, None, indices, operation, anchors))
            quotes = {}
            for prior in remembered:
                if len(prior.rank_offsets) > len(pending):
                    continue
                for op in ('identity', 'inversion', 'retrograde'):
                    row = prior.rank_offsets[::-1] if op == 'retrograde' else prior.rank_offsets
                    offsets = tuple((n-row[0]) * (-1 if op == 'inversion' else 1) for n in row)
                    if offsets in patterns:
                        continue
                    anchors = legal_anchors(offsets)
                    if anchors:
                        quotes[offsets] = prior.episode_id
                        patterns[offsets] = ('return', None, prior.episode_id, (), op, anchors)
            for prior in earlier_by_voice.get(voice, ())[-16:]:
                offsets = prior.rank_offsets
                if len(offsets) > len(pending):
                    continue
                anchors = legal_anchors(offsets)
                if anchors:
                    patterns.setdefault(offsets, ('return', None, prior.episode_id, (), 'identity', anchors))
            relation = draw(law, address+['relation'], ('derived', 'independent'))
            if relation == 'derived' and patterns:
                offsets = draw(law, address+['contour'], tuple(patterns),
                    costs=[int(len(row) == 1)*4 + 6*int(bool(quotes) and row not in quotes)
                           + (_cell_echo_cost(row, earlier_by_voice.get(voice,())) if independent else 0)
                           for row in patterns])
                relation, material_id, source_id, indices, operation, anchors = patterns[offsets]
                length = len(offsets)
                centers = tuple(next(w.center for w in plan.windows if w.voice_id == voice
                    and w.start_measure <= slot.measure_index <= w.end_measure) for slot in pending[:length])
                anchor = draw(law, address+['anchor'], anchors, costs=[
                    _episode_motion_cost(approach,domains[0][a]) + sum(
                    abs(domain[a+offset]-center) for domain, offset, center in zip(domains, offsets, centers)) for a in anchors])
            else:
                relation, material_id, source_id, indices, operation = 'independent', None, None, (), 'identity'
                length = draw(law, address+['length'], tuple(range(1, len(pending)+1)))
                lead = featured.get(section_id)
                anchor, offsets = _independent_ranks(pending[:length], domains, ranks, links,
                    following, releases, lead if lead != voice else None, law, address,
                    independent=independent)
            if independent:
                for actual, domain, delta in zip(pending[:length],domains[:length],offsets,strict=True):
                    releases[voice,actual.measure_index,actual.onset] = (
                        *previous_line(actual)[-2:], domain[anchor+delta])
            episodes.append(StrategyPitchEpisode(identity, voice, section_id, relation,
                material_id, source_id, indices, operation, offsets, anchor,
                tuple(StrategyEpisodeMember(s.measure_index, s.onset) for s in pending[:length]), law))
            earlier_by_voice.setdefault(voice, []).append(episodes[-1])
            if featured.get(section_id) == voice and len(offsets) >= 3 and any(offsets):
                bank = earlier_leads.setdefault(section_id, [])
                if len(bank) < 4:
                    bank.append(episodes[-1])
            cursor += length
    from .phrase_tones import decorate_episodes
    return decorate_episodes(plan, tuple(episodes), placement_domain)


def plan(selection, seed, count, voices, parts, *, meter, pitch_domains=None, concert_fifths=0, ensemble_context=None, string_setups=()):
    from .composition_strategy import normalize
    from .meter_timeline import normalize_groups
    from .strategy_meter import metrics, resolve_timeline, typed_timeline
    selection = normalize(selection)
    from .instrument_registry import MAX_ENSEMBLE_PARTS
    from .instrument_resources import selected as shared_selected, plan_resources, role_domains, ALGORITHM as RESOURCE_ALGORITHM
    shared = shared_selected(selection)
    from .instrumental_strategy import frame_limit
    if type(count) is not int or not 8 <= count <= frame_limit(selection) or not 1 <= len(voices) <= (MAX_ENSEMBLE_PARTS if shared else 6):
        raise ValueError('PROCEDURAL_STRATEGY_FRAME')
    groups = normalize_groups(meter, selection['beat_groups'])
    percussion = tuple(v for v in voices if next(p for p in parts if p.part_id == v.part_id).sound_kind != 'pitched')
    if any(next(p for p in parts if p.part_id == v.part_id).instrument_id != 'snare' for v in percussion):
        raise ValueError('PROCEDURAL_STRATEGY_PITCHED_CAPABILITY')
    pitched = tuple(v for v in voices if v not in percussion)
    if not pitched or pitch_domains is not None and set(pitch_domains) - {v.voice_id for v in pitched}:
        raise ValueError('PROCEDURAL_STRATEGY_PITCH_DOMAIN_OWNER')
    from .music_complexity import for_difficulty
    complexity = for_difficulty(selection['difficulty'])
    independent = selection.get('development_scope') == 'independent'
    structure = _structure_seed(seed, selection, parts, voices)
    arc = None
    long_line = (independent and count >= 16 and selection['form']=='auto'
            and selection['strategy']=='line_first' and selection.get('selection_mode')
            and complexity.category!='simple' and not selection.get('phrase_interaction')
            and not selection.get('meter_timeline') and not selection.get('meter_timeline_auto')
            and not string_setups and ensemble_context is None
            and Fraction(*meter) * complexity.rhythm_unit >= 6
            and (Fraction(*meter) * complexity.rhythm_unit) % 2 == 0)
    if long_line:
        # Choose continuity separately from note density. A freely unfolding
        # piece, including a single section, is still a possible outcome.
        arc = _law_draw(structure, selection['selection_mode'], 'structure','continuity',
                        values=(None,'recall','develop','relay'),costs=(4,1,0,2))
    sections = _sections(structure,
        count, selection['form'], complexity, independent=independent,
        mode=selection.get('selection_mode'), arc=arc,
        minimum_sections=2 if selection['strategy'] == 'section_sequence'
            or selection.get('meter_timeline_auto') else 1)
    lines = []
    from .instrumental_strategy import POLICY as instrumental_policy, ALGORITHM as instrumental_algorithm
    instrumental = selection['policy_id'] == instrumental_policy
    from . import ensemble_strategy as ensemble_owner
    pitch_domains = ensemble_owner.register_domains(ensemble_context, voices, parts, pitch_domains)
    resources = plan_resources(voices, parts, ensemble_context) if shared else None
    resource_by_part = {r.part_id:r for r in resources or ()}
    if instrumental and selection.get('instrumental_polyphony'):
        pitch_domains = role_domains(voices, parts, pitch_domains)
    if instrumental:
        from .instrumental_strategy import section_authorities
        sections = tuple(replace(s, pitch_authority=authority) for s, authority in
            zip(sections, section_authorities(selection, len(sections)), strict=True))
    for i, voice in enumerate(pitched):
        part = next(p for p in parts if p.part_id == voice.part_id)
        low, high = part.declared_range.sounding_min, part.declared_range.sounding_max
        admitted = tuple(n for n in (pitch_domains or {}).get(voice.voice_id, range(low, high + 1)) if low <= n <= high)
        if len(admitted) < 8 or len({n % 12 for n in admitted}) < 3:
            raise ValueError('PROCEDURAL_STRATEGY_PITCH_DOMAIN_TOO_NARROW')
        preferred = 72 if i == 0 else 48 if voice.role == 'bass' else 63 if i == 1 else 58
        if shared:
            # The same role is realized in the actual instrument tessitura.
            # This is chosen before events, never an octave correction.
            fraction = Fraction(1,3) if voice.role == 'bass' else Fraction(2,3) if voice.role == 'melody' else Fraction(1,2)
            preferred = int(low+(high-low)*fraction)
        center = _law_draw(seed, selection.get('selection_mode'), 'register', voice.voice_id,
            values=admitted, costs=[abs(n - preferred) for n in admitted])
        lines.append(StrategyLine(voice.voice_id, low, high, center, Fraction(0), (0, 1),
            allowed_pitches=admitted if voice.voice_id in (pitch_domains or {}) else None))
    lines = tuple(lines)
    timeline = resolve_timeline(selection, seed, sections, lines, count, meter)
    integrated = True
    from .authority_boundaries import typed_tonal_context
    picked = ProceduralStrategySelection(selection['policy_id'], selection['strategy'], groups, selection['difficulty'], selection['form'],
        meter_timeline=typed_timeline(selection.get('meter_timeline')), meter_timeline_auto=selection.get('meter_timeline_auto'),
        tuplet=selection.get('tuplet'), instrumental_polyphony=selection.get('instrumental_polyphony'),
        section_strategy_pattern=tuple(selection['section_strategy_pattern']) if 'section_strategy_pattern' in selection else None,
        shared_resources=selection.get('shared_resources'), technique_state_plan=selection.get('technique_state_plan'),
        tonal_context=typed_tonal_context(selection.get('tonal_context')),
        selection_mode=selection.get('selection_mode'), phrase_interaction=selection.get('phrase_interaction'),
        surface_policy=selection.get('surface_policy'), development_scope=selection.get('development_scope'))
    chord_voices = tuple(v.voice_id for v in pitched if v.role != 'bass'
        and next(p for p in parts if p.part_id == v.part_id).instrument_id in (('piano','guitar','marimba') if instrumental and selection.get('instrumental_polyphony') else ('piano',)))
    base = ProceduralStrategyPlan(picked, RESOURCE_ALGORITHM if shared else instrumental_algorithm, seed, lines, (), (),
        'joint_open_arrival' if selection['strategy'] == 'line_first' else 'open_field_release',
        meter[0], meter[1], sections, (), chord_voices, meter_timeline=timeline,
        interactions=(), rhythm_windows=(), materials=(), placements=(), section_targets=(), rhythm_slots=(),
        instrument_resources=resources, concert_fifths=concert_fifths)
    metric = metrics(base, count)
    base = replace(base, ensemble_rules=ensemble_owner.compile_rules(ensemble_context, voices, metric))
    from . import authority_boundaries as boundary_owner
    if boundary_owner.selected(sections):
        base = replace(base,concert_fifths=concert_fifths,
            harmonic_intervals=boundary_owner.harmonic_intervals(sections,metric,seed,concert_fifths,selection))
    # Addressed field draws depend on the authority runs, not phrase roles.
    # Resolve them once here so automatic solo holds cannot consume all of a
    # field's attack capacity before that obligation is known.
    field_intent, fields = (field_clock(base, selection, voice_count=len(lines))
        if selection.get('selection_mode') is not None else (None, []))
    prefix = _prefix(metric)
    degree = int(selection['difficulty'][1])
    unit = complexity.rhythm_unit
    windows, targets, leadership = [], [], []
    layered = independent and picked.selection_mode is not None and picked.form == 'auto'
    moving = ()
    previous_roles = {}
    if layered:
        from .development_arc import moving_players, pacing
        from .selection_law import draw, laws_for
    from .instrument_techniques import planned_shared_states, planned_state_at
    state_rows = planned_shared_states(selection, seed,
        [dict(start_measure=s.start_measure) for s in sections],
        [dict(part_id=p.part_id, instrument_id=p.instrument_id) for p in parts])
    contacts = []
    previous_contact = tuple(line.center for line in lines)
    independent_contact = (independent and len(lines) >= 3 and len(parts) > 1
                           and not base.ensemble_rules and not string_setups and not state_rows)
    linked_lines = (layered and independent_contact and picked.strategy == 'line_first'
                    and not any(l.allowed_pitches is not None for l in lines))
    for si, section in enumerate(sections):
        lead_domain = tuple(i for i,line in enumerate(lines) if ensemble_owner.available(base,line.voice_id,section.start_measure,Fraction(0),metric[section.start_measure-1].duration))
        if not lead_domain: raise ValueError("ENSEMBLE_STRATEGY_NO_MATERIAL_LEADER")
        eligible_leads = lead_domain
        if picked.selection_mode and leadership:
            prior = [i for i, _ in leadership]
            donor = prior[section.reference] if section.reference is not None else None
            # Prefer an unfeatured line in a development but invite the first
            # player back on a literal return. A free draw keeps all owners.
            leader = _law_draw(seed, picked.selection_mode, 'section_leader', section.section_id,
                values=lead_domain, costs=[
                    prior.count(i) + complexity.rotate_leader_domain.count(True)*int(i == prior[-1])
                    + 5*int(section.function == 'return' and i != donor)
                    + 3*int(section.function == 'development' and i == donor) for i in lead_domain])
        else:
            if leadership and len(lead_domain) > 1 and _draw(seed, 'section_leader_change',
                    section.section_id, values=complexity.rotate_leader_domain):
                lead_domain = tuple(i for i in lead_domain if i != leadership[-1][0])
            leader = _draw(seed, 'section_leader', section.section_id, values=lead_domain)
        opening = selection.get('phrase_interaction') if si == 0 else None
        if layered:
            law, = laws_for(picked.selection_mode, seed, 'section_intent', (section.section_id,))
            decision = [MATERIAL_SEED_DOMAIN, seed, 'section_intent', section.section_id]
            activity = pacing(law, [*decision, 'activity'], section.function,
                              complexity.activity_domain, targets[-1].activity if targets else None)
            moving = moving_players(law, decision, leader, eligible_leads,
                                    activity=activity, previous=moving)
            responding = len(eligible_leads) > 1 and (opening is not None or draw(
                law, [*decision, 'response'], (False, True),
                weights=[complexity.response_domain.count(flag) for flag in (False, True)],
                costs=(4 if section.function in ('transition', 'development') else 0,
                       4 if section.function == 'introduction' else 0)))
        else:
            responding = len(eligible_leads) > 1 and (opening is not None or _draw(
                seed, 'section_response_selected', section.section_id, values=complexity.response_domain))
            activity = _draw(seed, 'section_target', section.section_id, 'activity', values=complexity.activity_domain)
        leadership.append((leader, responding))
        vertical = (_draw(seed, 'section_target', section.section_id, 'vertical', values=('line', 'chord'))
            if chord_voices and degree >= 3 else 'line')
        targets.append(StrategySectionTarget(section.section_id, activity, vertical, 'solo', 2,
            complexity.ordinary_minimum if responding else Fraction(0)))
        # Resolve the joint pitch vector once. The last register window of
        # each line must be able to reach its own arrival, not a pitch near
        # an unrelated, global register preference.
        contact = None
        if ((section.pitch_authority == 'line_first' if instrumental
             else picked.strategy == 'line_first') and not (base.harmonic_intervals and any(
                 a.section_id == section.section_id for a, _ in boundary_owner.transitions(sections)))):
            reference = leader if independent_contact else 0
            if len(lines) == 2 and len(parts) == 1 and string_setups:
                vector = _fretted_contact(seed, section, lines, previous_contact, picked.selection_mode,
                    string_setups[0], chord_voices if vertical == 'chord' else ())
            else:
                vector = _contact_vector(seed, section, lines, parts, voices, previous_contact,
                                         picked.selection_mode, reference=reference)
            last = metric[section.end_measure-1]
            span = _arrival_span(seed, picked.selection_mode, section, last,
                                 complexity.ordinary_minimum)
            contact = StrategyContact(section.end_measure, last.duration - span, vector,
                reference_voice=lines[reference].voice_id if independent_contact else None)
            contacts.append(contact)
            previous_contact = vector
        for i, line in enumerate(lines):
            start, wi = section.start_measure, 0
            while start <= section.end_measure:
                remaining = section.end_measure - start + 1
                if independent and picked.form == 'auto':
                    # Distinct actual windows, including an extended answer.
                    # Avoid duplicating truncated endings in the draw.
                    from .material_pulses import window_lengths
                    options = window_lengths(remaining)
                    length = _law_draw(seed, picked.selection_mode, 'window_extent',
                        section.section_id, line.voice_id, wi, values=options,
                        costs=[abs(n - (5 if i == leader else 3)) for n in options])
                else:
                    length = _draw(seed, 'phrase_length', section.section_id, line.voice_id, wi, values=(2, 3, 4))
                end = min(section.end_measure, start + length - 1)
                sustain_activity = 'sustain'
                if shared:
                    resource = resource_by_part[next(v.part_id for v in voices if v.voice_id==line.voice_id)]
                    if (resource.family == 'struck_pitched' or resource.family == 'bowed'
                            and planned_state_at(state_rows, resource.part_id, 'bowing_mode', start) == 'pizzicato'):
                        sustain_activity = 'rearticulate'
                allowed = _automatic_window_roles(base, fields, start, end,
                                                  sustain_activity=sustain_activity)
                if wi == 0 and i == leader:
                    role = 'lead'
                elif layered:
                    # Entry texture is joint. Later windows may independently
                    # exchange motion and held support, even before a boundary.
                    if wi == 0:
                        subset = tuple(r for r in allowed if
                                       (r in ('counterline', 'bass_motion')) == (i in moving))
                        allowed = subset or allowed
                    previous = previous_roles.get(i)
                    is_bass = pitched[i].role == 'bass'
                    role = _law_draw(seed, picked.selection_mode, 'phrase_role',
                        section.section_id, line.voice_id, wi, values=allowed,
                        costs=[5*int(r == previous) +
                               7*int(r in ('bass_motion', 'pedal') and not is_bass) +
                               3*int(r == 'counterline' and is_bass)
                               for r in allowed])
                else:
                    role = _draw(seed, 'phrase_role', section.section_id, line.voice_id, wi,
                                 values=allowed)
                previous_roles[i] = role
                activity_name = sustain_activity if role in ('sustain', 'pedal') else activity
                arrival = _window_goal(picked, line, contact, end, i)
                center_domain = _phrase_centers(line, arrival)
                center = _law_draw(seed, picked.selection_mode, 'phrase_register', section.section_id,
                    line.voice_id, wi, values=center_domain, costs=[
                        abs(n-line.center) + (abs(n-arrival) if arrival is not None else 0)
                        for n in center_domain])
                windows.append(StrategyWindow(line.voice_id, start, end, role, center, (0, 1),
                    activity_name, unit, None, lines[leader].voice_id if role == 'response' else line.voice_id))
                start, wi = end + 1, wi + 1
    if selection.get('selection_mode') is None and (selection['strategy'] == 'sonority_process_first'
            or instrumental and any(s.pitch_authority == 'sonority_process_first' for s in sections)):
        cardinality = _draw(seed, 'field', 'cardinality', values=(2,3,4)) if instrumental else min(3, max(2, len(lines)))
        pcs = ()
        for index in range(cardinality):
            pcs += (_draw(seed, 'field', 'member', index, values=tuple(n for n in range(12) if n not in pcs)),)
        field_sections = tuple(s for s in sections if s.pitch_authority == 'sonority_process_first') if instrumental else sections
        for si, section in enumerate(field_sections):
            op = 'establish' if si == 0 else 'replace' if si == 1 else _draw(seed, 'field', section.section_id,
                values=('replace', 'transpose', 'hold'))
            if op == 'replace':
                index = _draw(seed, 'field', section.section_id, 'replace', values=tuple(range(len(pcs))))
                value = _draw(seed, 'field', section.section_id, 'new', values=tuple(n for n in range(12) if n not in pcs))
                pcs = tuple(value if i == index else n for i, n in enumerate(pcs))
            elif op == 'transpose':
                shift = _draw(seed, 'field', section.section_id, 'shift', values=(1, 2, 5, 7, 10, 11))
                pcs = tuple((n + shift) % 12 for n in pcs)
            if base.harmonic_intervals:
                required=boundary_owner.field_requirements(sections,concert_fifths,selection).get(section.section_id,set())
                size=max(cardinality,len(required))
                chosen=tuple(sorted(required))
                for member in range(len(chosen),size):
                    chosen+=(_draw(seed,'boundary_field',section.section_id,member,
                        values=tuple(n for n in range(12) if n not in chosen)),)
                pcs=chosen
                op='establish' if not fields else 'hold' if set(pcs)==set(fields[-1].pitch_classes) else 'replace'
            fields.append(StrategyField(section.start_measure, section.end_measure, pcs, op, None))
    base = replace(base, fields=tuple(fields), field_intent=field_intent,
        contacts=tuple(contacts), windows=tuple(windows), section_targets=tuple(targets))
    boundaries,boundary_slots=boundary_owner.reserve(base,metric,voices,parts)
    if base.harmonic_intervals:base=replace(base,boundaries=boundaries)
    materials, placements, interactions, forced_rests = [], [], [], []
    material_entries = []
    # Any fresh subject quoted across an intervening section needs to
    # fit the shortest answering section. A half-bar fits even when the
    # target has only two measures. Preserve its rests as well as attacks.
    subjects, whole_targets = set(), set()
    if arc is not None:
        subjects = {s.reference for j,s in enumerate(sections)
                    if s.reference is not None and s.reference+1<j
                    and sections[s.reference].reference is None}
        whole_targets = {j for j,s in enumerate(sections) if s.reference in subjects
                         and s.transformation in ('identity','inversion')}
    elif long_line:
        # The ordinary form did not reserve an arc. It can still draw an
        # earlier source. Keep that first long reference audible too.
        from .development_arc import first_distant_calls
        natural = first_distant_calls(sections)
        subjects.update(natural)
        whole_targets.update(natural.values())
    for si, section in enumerate(sections):
        leader, responding = leadership[si]
        target = targets[si]
        first_metric = metric[section.start_measure - 1]
        maximum = first_metric.duration / 2 if complexity.category == 'simple' else min(
            first_metric.duration / 2, first_metric.group_intervals[0][1])
        if (independent and picked.form == 'auto' and section.pitch_authority == 'line_first'
                and not timeline and (si or not picked.phrase_interaction) and not base.ensemble_rules):
            extended = (not string_setups and not base.harmonic_intervals
                        and section.end_measure-section.start_measure >= 2
                        and complexity.category != 'simple')
            maximum = _material_extent(seed, picked.selection_mode, section, first_metric,
                complexity, target.activity, maximum,
                materials[section.reference] if section.reference is not None else None,
                extended=extended and si not in subjects, subject=si in subjects)
        # Very short declared meters can require a finer exact motif grid;
        # otherwise two ordinary attacks fit without gratuitous subdivisions.
        material_unit = unit
        while Fraction(2, material_unit) > maximum and material_unit < 32:
            material_unit *= 2
        entry = boundary_owner.entry_offset(base, section, metric)
        if (si == 0 and not entry and len(lines) == 1 and base.harmonic_intervals
                and picked.form == 'auto' and picked.selection_mode
                and not picked.phrase_interaction and not picked.technique_state_plan
                and not string_setups and not percussion and not base.ensemble_rules
                and not timeline and not any(slot.measure_index == 1 for slot in boundary_slots)):
            entry = _solo_entry(seed, picked.selection_mode, section, first_metric,
                                base.harmonic_intervals, maximum, complexity.ordinary_minimum)
            if entry:
                forced_rests.append((lines[leader].voice_id, Fraction(), entry))
        opening = selection.get('phrase_interaction') if si == 0 else None
        responders = tuple(l.voice_id for i, l in enumerate(lines) if i != leader
            and ensemble_owner.independent(base, l.voice_id, section.start_measure)) if responding or opening else ()
        if section.reference is None:
            capacity = _material_capacity(base, lines[leader].voice_id, section, entry)
            if responders and opening != 'ostinato':
                capacity = min(capacity, max(_material_capacity(base, v, section, entry)
                                             for v in responders))
            if capacity < 2:
                raise ValueError('STRATEGY_MATERIAL_REGISTER_DOMAIN')
            final_lengths = None
            if si == 0 and selection.get('phrase_interaction') == 'held_answer':
                final_lengths = _held_final_lengths(maximum, first_metric.duration - entry)
            if si in subjects:
                for j,other in enumerate(sections):
                    if other.reference==si:
                        dest = lines[leadership[j][0]].voice_id
                        capacity = min(capacity, _material_capacity(base,dest,other,
                            boundary_owner.entry_offset(base,other,metric)))
                if capacity < 2:
                    raise ValueError('STRATEGY_SUBJECT_REGISTER_DOMAIN')
            material = _fresh_material(seed, section, maximum, material_unit, target.activity,
                min(4, capacity - 1), max_atoms=complexity.max_material_atoms, final_lengths=final_lengths,
                mode=picked.selection_mode, independent=independent, subject=si in subjects,
                moving_call=(linked_lines and responding and not opening))
        else:
            try:
                parent = materials[section.reference]
                # A feasible literal return retains the complete rhythm and
                # contour. Other developments can quote and recombine.
                literal = (picked.selection_mode and section.function == 'return'
                    and section.transformation == 'identity' and sum(a.duration for a in parent.atoms) <= maximum)
                whole = si in whole_targets
                material = _derived_material(seed, section, parent, maximum,
                    partial=not (literal or whole) and (selection['form'] == 'auto' or section.transformation != 'identity'),
                    vary_time=whole and section.transformation=='inversion', earlier=tuple(materials),
                    minimum=Fraction(1, material_unit),
                    source_metric=metric[sections[section.reference].start_measure - 1], target_metric=first_metric,
                    source_onset=material_entries[section.reference])
            except ValueError as error:
                if str(error) == 'STRATEGY_MATERIAL_REFERENCE_TIME_DOMAIN':
                    from json import dumps
                    from score_data_generator.contracts.composition_strategy import plan_mapping
                    error.add_note('material_target_metric=' + dumps(plan_mapping(first_metric),
                        sort_keys=True, separators=(',', ':')))
                raise
        materials.append(material)
        material_entries.append(entry)
        base = replace(base, materials=tuple(materials))
        courses = {v.voice_id: setup for setup in string_setups for v in pitched
                   if v.part_id == setup['part_id'] and v.voice_id in chord_voices
                   and target.vertical_mode == 'chord'}
        base = _fit_material_windows(seed, base, material, lines[leader].voice_id, responders,
                                     section, entry, courses=courses, metric=metric)
        windows = list(base.windows)
        call = _place(seed, base, material, lines[leader].voice_id, section.start_measure,
            entry, 'call_' + section.section_id, metric, courses=courses)
        placements.append(call)
        response = None
        returned = None
        kind = 'solo'
        arrival_function = None
        if opening:
            part_by_voice = {v.voice_id: v.part_id for v in voices}
            call, response, kind, silences, arrival_function = _opening_dialogue(seed, base,
                section, material, call, responders, opening, metric, prefix, boundary_slots, part_by_voice, courses=courses)
            placements[-1] = call
            placements.append(response)
            forced_rests.extend(silences)
            if kind != 'ostinato':
                returned = _phrase_return(seed, base, section, material, call, response, metric, prefix, boundary_slots, courses=courses)
                if returned is not None:
                    placements.append(returned)
        elif responding:
            call, response, kind, silences, arrival_function = _material_exchange(seed, base,
                section, material, call, responders, metric, prefix, complexity, boundary_slots,
                courses=courses, previous=interactions[-1] if interactions else None,
                next_lead=lines[leadership[si+1][0]].voice_id if si+1 < len(sections) else None)
            placements.append(response)
            forced_rests.extend(silences)
        if (picked.selection_mode and not opening and section.end_measure > section.start_measure
                and section.pitch_authority == 'line_first' and picked.tuplet != 'triplet'
                and _law_draw(seed, picked.selection_mode, 'late_reentry', section.section_id,
                    values=(False, True), costs=(4*int(section.function == 'return'), int(not responding)))):
            returned = _phrase_return(seed, base, section, material, call, response, metric, prefix,
                                      boundary_slots, later=True, courses=courses)
            if returned is not None:
                placements.append(returned)
        if response is not None and response.voice_id != call.voice_id:
            windows = [replace(w, role='response', activity=target.activity, material_voice_id=call.voice_id)
                if w.voice_id == response.voice_id and w.start_measure <= response.measure_index <= w.end_measure
                else w for w in windows]
            base = replace(base, windows=tuple(windows))
        targets[si] = replace(target, interaction_mode=kind)
        interactions.append(StrategyInteraction(section.section_id, call.voice_id,
            response.voice_id if response else None, call.measure_index,
            response.measure_index if response else None, section.end_measure,
            call_placement_id=call.placement_id,
            response_placement_id=response.placement_id if response else None, timing_kind=kind,
            return_placement_id=returned.placement_id if returned else None, arrival_function=arrival_function))
    # Window material is a checked projection of the section's actual material,
    # retained for the shared phrase/tie owners rather than a second RNG stream.
    previous_activity = {}
    for index, window in enumerate(windows):
        material = next(m for m in materials if next(s for s in sections if s.section_id == m.section_id).start_measure <= window.start_measure
            <= next(s for s in sections if s.section_id == m.section_id).end_measure)
        section_index = next(i for i, s in enumerate(sections) if s.section_id == material.section_id)
        activity = _window_activity(seed, picked.selection_mode, window, sections[section_index],
            targets[section_index], complexity, previous_activity.get(window.voice_id))
        previous_activity[window.voice_id] = activity
        windows[index] = replace(window, activity=activity,
            material=tuple(a.rank_offset for a in material.atoms if a.rank_offset is not None),
            material_voice_id=lines[leadership[section_index][0]].voice_id)
    initial_material = tuple(a.rank_offset for a in materials[0].atoms if a.rank_offset is not None)
    lines = tuple(replace(line, material=initial_material) for line in lines)
    base = replace(base, lines=lines, windows=tuple(windows), placements=tuple(placements), interactions=tuple(interactions), section_targets=tuple(targets))
    slots = list(boundary_slots)
    for placement in placements:
        for bar, onset, duration, offset, index in placement_atoms(base, placement, metric):
            slots.append(StrategyRhythmSlot(placement.voice_id, bar, onset, duration, offset is None,
                placement_id=placement.placement_id, atom_index=index))
    for voice_id, begin, end in forced_rests:
        cursor = begin
        while cursor < end:
            bar, onset = _position(prefix, cursor)
            length = min(end, prefix[bar]) - cursor
            durations = _partition(seed, ('interaction_rest', voice_id, bar, str(onset)), length, unit, 'spare', law='rest')
            for duration in durations:
                slots.append(StrategyRhythmSlot(voice_id, bar, onset, duration, True))
                onset += duration
                cursor += duration
    for ci, contact in enumerate(contacts):
        length = metric[contact.measure_index - 1].duration
        if contact.reference_voice and contact.measure_index < count:
            contacts[ci] = contact = _arrival_entries(seed, picked.selection_mode, contact,
                lines, length, slots, complexity.ordinary_minimum)
        for line, at in zip(lines, _entry_times(contact, lines), strict=True):
            slots.append(StrategyRhythmSlot(line.voice_id, contact.measure_index, at,
                length - at, False))
    base = replace(base, contacts=tuple(contacts))
    slots = ensemble_owner.reserve_rests(base, metric, slots)
    _reserve_breaths(base, slots, metric, prefix, complexity.ordinary_minimum)
    windows = _field_entry_windows(base, metric, slots)
    if windows != base.windows:
        base = replace(base, windows=windows)
    response_bars = set()
    if independent and picked.form == 'auto':
        response_bars = {m for exchange in interactions if exchange.timing_kind == 'delayed'
                         for m in range(exchange.call_measure+1, exchange.response_measure+1)}
    pauses = _ensemble_releases(base, slots, response_bars=response_bars)
    if pauses:
        windows = [replace(w, silent_measure=next((m for m in range(w.start_measure, w.end_measure)
                   if (w.voice_id, m) in pauses), None)) for w in windows]
        base = replace(base, windows=tuple(windows))
    for voice_id, bar in sorted(pauses):
        slots.append(StrategyRhythmSlot(voice_id, bar, Fraction(), metric[bar-1].duration, True))
    filler_intents = []
    from .selection_law import laws_for
    filler_laws = dict(zip((s.section_id for s in sections),
        laws_for(picked.selection_mode or 'context_weighted', seed, 'filler_rhythm',
                 tuple(s.section_id for s in sections)), strict=True))
    # Give unpitched players their own phrase clocks before partitioning time.
    # They have no register, pitch material, harmonic claim or response owner.
    # A locked section still supplies its actual activity to the rhythm row.
    rhythm_windows = []
    for player in percussion:
        previous = None
        for section, target in zip(sections, targets, strict=True):
            row = StrategyRhythmWindow(player.voice_id, section.start_measure,
                section.end_measure, target.activity, unit, None)
            if independent and picked.selection_mode:
                previous = _window_activity(seed, picked.selection_mode, row,
                    section, target, complexity, previous)
                row = replace(row, activity=previous)
            rhythm_windows.append(row)
    timed_windows = (*windows, *rhythm_windows)
    pacing = {}
    if independent:
        for window in timed_windows:
            exchange = next(i for i in interactions
                if i.call_measure <= window.start_measure <= i.contact_measure)
            curve = _activity_curve(seed, picked.selection_mode, window, exchange, complexity)
            for bar, name in enumerate(curve, window.start_measure):
                pacing[window.voice_id, bar] = name
    from .material_pulses import connected_groups, pulses, rhythm_entries, slots_for
    pulse_clock = pulses(seed,picked.selection_mode,timed_windows,pacing,metric,unit) if (
        independent and picked.selection_mode) else {}
    for voice in voices:
        for bar in range(1, count + 1):
            if not ensemble_owner.independent(base, voice.voice_id, bar):
                continue
            reserved = sorted((s for s in slots if s.voice_id == voice.voice_id and s.measure_index == bar), key=lambda s: s.onset)
            if any(a.onset + a.duration > b.onset for a, b in zip(reserved, reserved[1:])):
                raise ValueError('STRATEGY_RHYTHM_RESERVATION_OVERLAP')
            section = next(s for s in sections if s.start_measure <= bar <= s.end_measure)
            target = next(t for t in targets if t.section_id == section.section_id)
            window = next((w for w in timed_windows if w.voice_id == voice.voice_id and w.start_measure <= bar <= w.end_measure), None)
            boundaries = [(Fraction(0), reserved[0].onset if reserved else metric[bar - 1].duration)]
            boundaries += [(s.onset + s.duration, reserved[i + 1].onset if i + 1 < len(reserved) else metric[bar - 1].duration)
                for i, s in enumerate(reserved)]
            for begin, end in boundaries:
                if begin >= end:
                    continue
                activity = target.activity
                if window is not None:
                    if window.activity == 'sustain':
                        activity = 'spare'
                    elif window.activity != 'rearticulate':
                        activity = pacing.get((voice.voice_id, bar), window.activity)
                # A sonority owes every member at least one actual attack.
                # Do not spend a field witness, a reserved rearticulation,
                # a string stop or the last promised triplet opportunity.
                mobile = (bool(pulse_clock) and window is not None and not string_setups
                    and not base.ensemble_rules and not picked.technique_state_plan
                    and section.pitch_authority != 'sonority_process_first'
                    and picked.tuplet != 'triplet' and window.activity not in ('sustain','rearticulate')
                    and not isinstance(window, StrategyRhythmWindow)
                    and (activity == 'spare' or window.role not in ('lead','response')))
                groups = metric[bar-1].group_intervals
                law = filler_laws[section.section_id]
                changes = (t for h in base.harmonic_intervals or () if h.measure_index == bar
                           for t in (h.onset, h.onset+h.duration))
                for cursor, stop, bridge in connected_groups(pulse_clock, seed, law, voice.voice_id,
                        bar, groups, begin, end, unit, activity, changes, allow_joins=mobile):
                    if bridge:
                        values = (stop-cursor,)
                    else:
                        amount = slots_for(pulse_clock, voice.voice_id, bar,
                            groups, cursor, stop, unit, activity)
                        values = _partition(seed, ('filler', voice.voice_id, bar, str(cursor)),
                            stop-cursor, unit, activity, atoms=amount, law=law)
                    for duration in values:
                        phrase_entry = (cursor == 0 and (bar == (
                            window.start_measure if window is not None else section.start_measure)
                            or (voice.voice_id, bar-1) in pauses))
                        rest = not bridge and not phrase_entry and (window is None or window.activity != 'sustain') and activity != 'flow' and _draw(seed,
                            'filler_rest', voice.voice_id, bar, str(cursor), values=complexity.rest_domain)
                        filler_intents.append((StrategyRhythmSlot(voice.voice_id, bar, cursor, duration, False), rest))
                        cursor += duration
    if independent and not base.ensemble_rules:
        filler_intents = rhythm_entries(seed, picked.selection_mode, rhythm_windows,
                                       pacing, metric, slots, filler_intents)
    slots = _reserve_field_attacks(base, metric, slots, filler_intents)
    if picked.selection_mode:
        _reserve_role_entries(base, timed_windows, slots, filler_intents)
        first = len(slots) - len(filler_intents)
        supporting = ()
        if (len(lines) >= 3 and picked.form == 'auto' and picked.strategy == 'line_first'
                and not base.ensemble_rules and not picked.technique_state_plan):
            supporting = tuple(v.voice_id for v in pitched if v.role == 'support')
        fillers = slots[first:]
        if picked.tuplet != 'triplet':
            fillers = _filler_entry_phases(base, metric, slots[:first], fillers,
                                           complexity.ordinary_minimum, supporting=supporting)
        else:
            available = {(s.voice_id, s.measure_index, s.onset) for s in fillers if not s.rest}
        slots[first:] = _filler_rests(fillers, metric, base.harmonic_intervals)
    order = {v.voice_id: i for i, v in enumerate(voices)}
    slots.sort(key=lambda s: (order[s.voice_id], s.measure_index, s.onset))
    if len(slots) > 8192:
        raise ValueError('STRATEGY_RHYTHM_SLOT_BOUND')
    result = replace(base, rhythm_windows=tuple(rhythm_windows), rhythm_slots=tuple(slots))
    if integrated:
        from score_data_generator.contracts.composition_strategy import (
            StrategyTopology, StrategyPartContext, StrategyVoiceContext, StrategyRange)
        topology = StrategyTopology(tuple(StrategyPartContext(p.part_id, p.instrument_id,
            p.sound_kind, p.transposition_semitones, p.transposition_diatonic,
            StrategyRange(p.declared_range.written_min, p.declared_range.written_max,
                p.declared_range.sounding_min, p.declared_range.sounding_max)
            if p.declared_range is not None else None) for p in parts),
            tuple(StrategyVoiceContext(v.voice_id, v.part_id, v.semantic_staff_id, v.role) for v in voices))
        result = replace(result, topology=topology)
        if picked.tuplet == 'triplet':
            # Only an actual unreserved filler can supply a dotted subspan.
            free = {(s.voice_id, s.measure_index, s.onset) for s, _ in filler_intents}
            result = _triplet_slots(result, metric, free=free, minimum=complexity.ordinary_minimum)
            if picked.selection_mode and picked.development_scope == 'independent':
                anchors = _arrival_map(result)
                reserved, ordinary = [], []
                for slot in result.rhythm_slots:
                    key = slot.voice_id, slot.measure_index, slot.onset
                    unlocked = key in available and key not in anchors and not slot.tuplet_group
                    (ordinary if unlocked else reserved).append(slot)
                moved = _filler_entry_phases(result, metric, reserved, ordinary,
                                            complexity.ordinary_minimum, supporting=supporting)
                if moved != ordinary:
                    joined = sorted((*reserved, *moved),
                                    key=lambda s: (order[s.voice_id], s.measure_index, s.onset))
                    if len(joined) > 8192:
                        raise ValueError('STRATEGY_RHYTHM_SLOT_BOUND')
                    result = replace(result, rhythm_slots=tuple(joined))
    if ensemble_context is not None:
        result = ensemble_owner.bind_unison_slots(result)
    if picked.selection_mode is not None:
        result = replace(result, episodes=pitch_episodes(result,
            shared_courses=bool(string_setups) and len(result.lines)>1, string_setups=string_setups))
        if string_setups and len(result.lines) > 1:
            result = _fretted_episode_plan(result, string_setups)
    return result


def _fretted_hold_registers(plan, setups, blocked, ranks, changes):
    """Alternative automatic registers for an unbound hold or one constant field.

    A moving line can need two low strings together even when neither pitch
    requires one particular string. Keep all ranks, pitches under an explicit
    authority and all ties fixed. Only the unassigned hold gets a new window.
    """
    voices = {v.voice_id for v in plan.topology.voices
              if any(v.part_id == s['part_id'] for s in setups)}
    for i, w in enumerate(plan.windows):
        if w.voice_id not in voices or w.activity != 'sustain' or i in dict(changes):
            continue
        def inside(slot):
            return slot.voice_id == w.voice_id and w.start_measure <= slot.measure_index <= w.end_measure
        if not any(inside(plan.rhythm_slots[k]) for k in blocked):
            continue
        # A line-first hold may have no sonority field at all. Silence of
        # that authority leaves the register free. A partial field or a
        # change of field inside the hold still prevents a single redraw.
        fields = [f for f in plan.fields if f.start_measure <= w.end_measure
                  and w.start_measure <= f.end_measure]
        if fields and not (len(fields) == 1 and fields[0].start_measure <= w.start_measure
                           and w.end_measure <= fields[0].end_measure):
            continue
        if (any(inside(s) and (s.placement_id is not None or s.required_pitch_class is not None
                    or s.required_sounding_pitch is not None or s.source_voice_id is not None)
                for s in plan.rhythm_slots)
                or any(inside(b) for b in plan.boundaries or ())
                or any(w.start_measure <= h.measure_index <= w.end_measure for h in plan.harmonic_intervals or ())):
            continue
        # The final arrival may share a window with the pedal without
        # owning its earlier attack. Keep the exact arrival and forbid
        # shifting any hold already anchored at or before the obstruction.
        required = [(bar, at, pitch) for (voice, bar, at), pitch in _arrival_map(plan).items()
                    if voice == w.voice_id and w.start_measure <= bar <= w.end_measure]
        if required:
            last = max((s.measure_index, s.onset) for j in blocked
                       if inside(s := plan.rhythm_slots[j]))
            if fields or any((bar, at) <= last for bar, at, _ in required):
                continue
        line = next(l for l in plan.lines if l.voice_id == w.voice_id)
        probe = StrategyPlacement('', '', w.voice_id, w.start_measure, Fraction(0), 0)
        choices = [c for c in _register_candidates(line) if c != w.center
                   and placement_domain(plan, probe, center=c)
                   and all(pitch in placement_domain(plan, StrategyPlacement('', '', w.voice_id,
                            bar, at, 0), center=c) for bar, at, pitch in required)]
        while choices:
            center = _law_draw(plan.component_seed, plan.selection.selection_mode, 'shared_course_hold',
                (w.voice_id, w.start_measure), len(choices), values=choices,
                costs=[abs(c - w.center) for c in choices])
            choices.remove(center)
            yield ranks, tuple(sorted((*changes, (i, center))))


def _fretted_episode_plan(plan, setups, *, max_trials=256):
    """Condition complete automatic episode anchors on the actual simultaneous guitar voices.

    Rhythm, episode membership, relative rank contour, harmonic fields, contacts,
    explicit pitches, material placements and sounding bounds remain fixed. The
    originals always win when playable. Search the conflicting owners only.
    """
    from collections import deque
    from .selection_law import draw
    from .string_positions import CourseCapacityError
    owner = {(e.voice_id, m.measure_index, m.onset): i for i,e in enumerate(plan.episodes)
             for m in e.members if m.surface_pitch is None}
    by_part = {p.part_id:p for p in plan.topology.parts}
    written = {v.voice_id:(plan.concert_fifths-(7*p.transposition_semitones-12*p.transposition_diatonic),
                           p.transposition_semitones)
               for v in plan.topology.voices if v.voice_id in {l.voice_id for l in plan.lines}
               for p in (by_part[v.part_id],)}
    count = plan.sections[-1].end_measure
    first = tuple(e.anchor_rank for e in plan.episodes)
    queue = deque([(first, ())])
    seen = {(first, ())}
    pending = deque()
    first_conflict = None
    tried = 0
    while queue or pending:
        # Existing anchor-only solutions always win. On failure, revisit
        # only automatic holds in actual obstruction certificates. Both
        # branches share the original bounded number of full path tests.
        if not queue:
            state = next(pending[0], None)
            if state is None:
                pending.popleft()
            elif state not in seen:
                if len(seen) >= 4096:
                    raise ValueError('TAB_EPISODE_FEASIBILITY_SEARCH_LIMIT')
                seen.add(state)
                queue.append(state)
            continue
        tried += 1
        if tried > max_trials:
            raise ValueError('TAB_EPISODE_FEASIBILITY_SEARCH_LIMIT')
        ranks, changes = queue.popleft()
        candidate = plan if ranks == first else replace(plan, episodes=tuple(
            e if rank==e.anchor_rank else replace(e,anchor_rank=rank)
            for e,rank in zip(plan.episodes,ranks,strict=True)))
        if changes:
            windows = list(candidate.windows)
            for i, center in changes:
                windows[i] = replace(windows[i], center=center)
            candidate = replace(candidate, windows=tuple(windows))
        try:
            cells(candidate,count,written_context=written,string_setups=setups)
        except CourseCapacityError as error:
            if first_conflict is None:
                first_conflict = error
            pending.appendleft(_fretted_hold_registers(plan, setups, error.slot_indices, ranks, changes))
            # A local proof states that at least one owning carrier must differ.
            # Locked boundaries, references and contacts never become variables.
            involved = sorted({index for i in error.slot_indices
                if (index:=owner.get((plan.rhythm_slots[i].voice_id,plan.rhythm_slots[i].measure_index,
                                      plan.rhythm_slots[i].onset))) is not None})
        else:
            return candidate
        # Explore the next conflict of the preferred repair before sibling
        # choices. Breadth-first search multiplied unrelated episode domains.
        children = []
        for i in involved:
            if ranks[i] != first[i]:
                continue
            episode = plan.episodes[i]
            if any(m.surface_pitch is not None for m in episode.members):
                continue
            domains = [placement_domain(plan, StrategyPlacement('', '', episode.voice_id,
                       m.measure_index, m.onset, 0)) for m in episode.members]
            alternatives = [a for a in range(len(domains[0])) if a!=first[i] and
                            all(0<=a+d<len(domain) for domain,d in zip(domains,episode.rank_offsets))]
            while alternatives:
                a = draw(episode.selection_law,[MATERIAL_SEED_DOMAIN,plan.component_seed,
                         'shared_course_anchor',episode.episode_id,len(alternatives)],alternatives,
                         costs=[abs(a-first[i]) for a in alternatives])
                alternatives.remove(a)
                trial = (*ranks[:i],a,*ranks[i+1:]), changes
                if trial in seen:
                    continue
                if len(seen)>=4096:
                    raise ValueError('TAB_EPISODE_FEASIBILITY_SEARCH_LIMIT')
                children.append(trial)
                seen.add(trial)
        queue.extendleft(reversed(children))
    raise first_conflict


def _tuplet_position(address, candidates):
    """Uniform over legal fillers, including a final incomplete block."""
    from .rule_sampling import choose
    if len(candidates) <= 512:
        return choose(address, candidates)
    if len(candidates) > 8192:
        raise ValueError('STRATEGY_RHYTHM_SLOT_BOUND')
    offsets = tuple(range(0, len(candidates), 512))
    start = choose([*address, 'block'], offsets,
                   weights=[min(512, len(candidates) - offset) for offset in offsets])
    return choose([*address, 'within', start], candidates[start:start + 512])


def _triplet_slots(plan, metric, *, free, minimum):
    """Reserve one legal triplet group per section before pitch allocation.

    Motif atoms, required field witnesses, rests, contacts and sustained lanes
    retain their original slots. The bounded optional texture uses only a
    complete ordinary filler interval inside one metric group. When all
    available fillers are dotted, the undotted part can carry the triplet
    followed by its exact ordinary remainder. A held line cannot supply it.
    """
    slots = list(plan.rhythm_slots)
    arrivals = _arrival_map(plan)
    lengths = (Fraction(1, 2), Fraction(1, 4), Fraction(1, 8), Fraction(1, 16))
    dotted = []
    selected = False

    def allocate(section_id, index, span):
        slot = slots[index]
        group = f'triplet_{section_id}_{slot.voice_id}_{slot.measure_index}_{index}'
        replacement = [replace(slot, onset=slot.onset + span*j/3,
            duration=span/3, tuplet_ratio=(3, 2), tuplet_group=group,
            notated_base=int(2/span)) for j in range(3)]
        if span < slot.duration:
            replacement.append(replace(slot, onset=slot.onset+span, duration=slot.duration-span))
        slots[index:index+1] = replacement
        if len(slots) > 8192:
            raise ValueError('STRATEGY_RHYTHM_SLOT_BOUND')

    for section in plan.sections:
        candidates = []
        for index, slot in enumerate(slots):
            if not section.start_measure <= slot.measure_index <= section.end_measure:
                continue
            window = next((w for w in plan.windows if w.voice_id == slot.voice_id
                and w.start_measure <= slot.measure_index <= w.end_measure), None)
            if (window is None or window.activity == 'sustain' or slot.rest
                    or slot.placement_id is not None or slot.required_pitch_class is not None or slot.required_sounding_pitch is not None
                    or (slot.voice_id, slot.measure_index, slot.onset) in arrivals):
                continue
            if not any(a <= slot.onset and slot.onset + slot.duration <= b
                       for a, b in metric[slot.measure_index-1].group_intervals):
                continue
            if slot.duration in lengths:
                candidates.append(index)
            elif not selected and (slot.voice_id, slot.measure_index, slot.onset) in free:
                unit = slot.duration / 3
                if unit >= minimum and unit in ORDINARY and 2 * unit in lengths:
                    dotted.append((section.section_id, index))
        if candidates:
            index = _tuplet_position([plan.selection.policy_id, plan.component_seed, 'tuplet', section.section_id], candidates)
            allocate(section.section_id, index, slots[index].duration)
            selected = True
    if not selected:
        if not dotted:
            raise ValueError('STRATEGY_TUPLET_NO_LEGAL_FILLER')
        section_id, index = _tuplet_position([plan.selection.policy_id, plan.component_seed,
                                               'tuplet', 'dotted_interval'], dotted)
        allocate(section_id, index, slots[index].duration * 2 / 3)
    return replace(plan, rhythm_slots=tuple(slots))


def rank_motion_costs(domain, previous, center, material, ordinal, role, repeat_run, *, history=()):
    """Rank contour costs over an already legal sounding domain.

    Material offsets are ranks, including in a sparse pitch-class field. The
    index is an attack ordinal, never a wall-clock tick which aliases an even
    rhythm onto one motif atom. Distances to a tonal/register preference remain
    explicitly separate from contour rank distances. These are soft costs: a
    singleton domain and intentional repeated material remain legal.
    """
    if not domain or not material or ordinal < 0 or repeat_run < 0:
        raise ValueError('STRATEGY_RANK_MOTION_CONTEXT')
    offsets = tuple(-x if role == 'counterline' else x for x in material)
    anchors = tuple(i for i in range(len(domain)) if all(0 <= i+x < len(domain) for x in offsets))
    if not anchors:
        # The actual role may have a narrower field than the original motif.
        # No pitch is clamped: the target is soft and every realized candidate
        # is still drawn from the complete current legal domain.
        anchors = tuple(range(len(domain)))
    anchor = min(anchors, key=lambda i: (abs(domain[i]-center), i))
    wanted_rank = anchor + offsets[ordinal % len(offsets)]
    moving = role in ('lead', 'response', 'counterline', 'bass_motion')
    repetition = 4 + 6 * repeat_run * repeat_run if moving else 0
    def history_cost(pitch):
        if not moving or not history:return 0
        # Actual fresh carrier history, bounded independently of piece length.
        # A fourth or smaller move has no leap cost. Larger moves remain legal.
        # Repeating two complete periods starts a soft short-cycle cost; one
        # return, the source motif itself, and declared holds remain available.
        trace=tuple(history[-16:])+(pitch,)
        cost=4*max(0,abs(pitch-history[-1])-5)
        for period in (2,3,4):
            if len(trace)<2*period or len(set(trace[-period:]))<2:continue
            matched=0
            for index in range(len(trace)-1,period-1,-1):
                if trace[index]!=trace[index-period]:break
                matched+=1
            if matched>=period:cost+=6*matched*matched
        return cost
    return tuple(16 * abs(index-wanted_rank) + abs(pitch-center)
        + (repetition if pitch == previous else 0) + history_cost(pitch)
        for index, pitch in enumerate(domain))


def _hold_peers(slots, setups, prefix, windows, fixed, carries):
    """Project reserved pitches onto each free run, including a delayed entry.

    Do not reserve a course for a note that ends before this hold begins,
    for an attack after a rest or across a pinned note. All spans are
    half-open. This lookahead never certifies final string assignment.
    """
    reserved = {}
    runs = {}
    last = {}
    for slot in slots:
        v, m, t = key = (slot.voice_id, slot.measure_index, slot.onset)
        if v not in setups:
            continue
        at = prefix[m-1] + t
        end = at + slot.duration
        w = windows[v,m]
        pinned = fixed.get(key)
        if slot.required_sounding_pitch is not None:
            pinned = (slot.required_sounding_pitch,)
        if pinned and not slot.rest:
            reserved.setdefault(setups[v]['part_id'], []).append((at,end,v,pinned))
        if (slot.rest or pinned or slot.required_pitch_class is not None
                or slot.source_voice_id is not None or key in carries
                or w.activity not in ('sustain','rearticulate')):
            last.pop(v,None)
            continue
        start = last.get(v)
        if start is None or runs[start][1] != at or windows[v,start[1]] != w:
            last[v] = start = key
        runs[start] = (runs[start][0] if start != key else at, end)
    result = {}
    for key, (at,end) in runs.items():
        peers = reserved.get(setups[key[0]]['part_id'], ())
        result[key] = {n for a,b,v,pitches in peers
                       if v != key[0] and a < end and at < b for n in pitches}
    return result


def cells(plan, count, *, written_context, string_setups=()):
    from .composition_strategy import chord_leaf_domain, select_chord_leaf
    if count != plan.sections[-1].end_measure or plan.rhythm_slots is None:
        raise ValueError('STRATEGY_MATERIAL_SOURCE_LENGTH')
    lines = {l.voice_id: l for l in plan.lines}
    placements = {p.placement_id: p for p in plan.placements}
    materials = {m.material_id: m for m in plan.materials}
    previous = {l.voice_id: l.center for l in plan.lines}
    repeat_runs = {l.voice_id: 0 for l in plan.lines}
    filler_ordinals = {}
    episode_pitches = {}
    episode_laws = {}
    for episode in plan.episodes or ():
        for member, offset in zip(episode.members, episode.rank_offsets, strict=True):
            key = (episode.voice_id, member.measure_index, member.onset)
            domain = placement_domain(plan, StrategyPlacement('', '', *key, 0))
            if key in episode_pitches or not 0 <= episode.anchor_rank+offset < len(domain):
                raise ValueError('STRATEGY_EPISODE_CARRIER_DOMAIN')
            episode_pitches[key] = (domain[episode.anchor_rank+offset] if member.surface_pitch is None
                else member.surface_pitch)
            episode_laws[key] = episode.selection_law
    carrier_histories={l.voice_id:() for l in plan.lines}
    last_carriers={}
    boundary_carries={(b.voice_id,b.measure_index,Fraction(0)) for b in plan.boundaries or ()
        if b.kind=='prepared_seventh_resolution'}
    from .ensemble_context import continuation_owner
    continuation_rules={(r.voice_id,r.measure_index):(r.mode,r.source_voice_id) for r in plan.ensemble_rules or ()}
    from .strategy_meter import metrics
    prefix=_prefix(metrics(plan,count))
    def observe_carrier(row):
        voice,bar,onset,duration,rest,pitches=row
        if voice not in carrier_histories:return
        prior=last_carriers.get(voice)
        if rest:
            carrier_histories[voice]=()
        else:
            pitch=max(pitches)
            owner=continuation_owner(continuation_rules,voice,prior[1],bar) if prior is not None else None
            previous_window=next((w for w in plan.windows if w.voice_id==owner
                and prior is not None and w.start_measure<=prior[1]<=w.end_measure),None)
            held=((voice,bar,onset) in boundary_carries or prior is not None and not prior[4] and pitch in prior[5]
                and previous_window is not None and previous_window.activity=='sustain' and bar<=previous_window.end_measure
                and prefix[prior[1]-1]+prior[2]+prior[3]==prefix[bar-1]+onset)
            if not held:carrier_histories[voice]=(*carrier_histories[voice][-15:],pitch)
        last_carriers[voice]=row
    setups = {v.voice_id: setup for setup in string_setups for v in plan.topology.voices
        if v.part_id == setup['part_id']}
    results = []
    chord_domains = {}
    realized = {}
    arrivals = _arrival_map(plan)
    windows_by_bar = {(w.voice_id, m): w for w in plan.windows
                      for m in range(w.start_measure, w.end_measure+1)}
    sections_by_bar = {m: s for s in plan.sections for m in range(s.start_measure, s.end_measure+1)}
    targets_by_id = {t.section_id:t for t in plan.section_targets}
    fields_by_bar = {m: f for f in plan.fields for m in range(f.start_measure, f.end_measure+1)}
    hold_peers = {}
    if len(setups) > 1:
        fixed = {key: (n,) for key,n in episode_pitches.items()}
        fixed.update(_reserved_lines(plan))
        hold_peers = _hold_peers(plan.rhythm_slots, setups, prefix, windows_by_bar, fixed, boundary_carries)
    for slot in plan.rhythm_slots:
        if slot.source_voice_id is not None:
            original = realized.get((slot.source_voice_id,slot.measure_index,slot.onset))
            if original is None or original[3]!=slot.duration: raise ValueError("ENSEMBLE_STRATEGY_UNISON_PREDECESSOR")
            copied=(slot.voice_id,*original[1:])
            results.append(copied);realized[(slot.voice_id,slot.measure_index,slot.onset)]=copied
            observe_carrier(copied)
            if not copied[4]: previous[slot.voice_id]=max(copied[5])
            continue
        if slot.rest:
            row=(slot.voice_id, slot.measure_index, slot.onset, slot.duration, True, None)
            results.append(row);realized[(slot.voice_id,slot.measure_index,slot.onset)]=row
            observe_carrier(row)
            if slot.voice_id in repeat_runs:
                repeat_runs[slot.voice_id] = 0
            continue
        if slot.voice_id not in lines:
            results.append((slot.voice_id, slot.measure_index, slot.onset, slot.duration, False, StrategyPercussionAttack('snare')))
            continue
        line = lines[slot.voice_id]
        window = windows_by_bar[line.voice_id, slot.measure_index]
        section = sections_by_bar[slot.measure_index]
        target = targets_by_id[section.section_id]
        field = fields_by_bar.get(slot.measure_index)
        contact = arrivals.get((slot.voice_id, slot.measure_index, slot.onset))
        emphasis = False
        if slot.required_sounding_pitch is not None:
            pitch=slot.required_sounding_pitch
        elif slot.placement_id is not None:
            placement = placements[slot.placement_id]
            pitch, emphasis = _placed_tone(plan, placement, materials[placement.material_id],
                                           slot.atom_index)
        elif contact is not None:
            pitch = contact
        elif (slot.voice_id, slot.measure_index, slot.onset) in episode_pitches:
            pitch = episode_pitches[slot.voice_id, slot.measure_index, slot.onset]
        else:
            probe = StrategyPlacement('', '', slot.voice_id, slot.measure_index, slot.onset, 0)
            domain = placement_domain(plan, probe)
            if slot.required_pitch_class is not None:
                domain = tuple(n for n in domain if n % 12 == slot.required_pitch_class)
            peers = hold_peers.get((slot.voice_id, slot.measure_index, slot.onset))
            if peers:
                from .string_positions import shared_entry_domain
                domain = shared_entry_domain(domain, peers, setups[slot.voice_id])
            if window.activity in ('sustain', 'rearticulate') and previous[slot.voice_id] in domain:
                pitch = previous[slot.voice_id]
            elif plan.selection.selection_mode is not None:
                # Remaining automatic pitches own a field witness or held
                # resource. They do not restart or modulo-tile a motive.
                pitch = _law_draw(plan.component_seed, plan.selection.selection_mode,
                    'reserved_pitch', (slot.voice_id, slot.measure_index, str(slot.onset)),
                    values=domain, costs=[abs(n-window.center) for n in domain])
            else:
                key = (slot.voice_id, window.start_measure, window.end_measure)
                ordinal = filler_ordinals.get(key, 0)
                pitch = _draw(plan.component_seed, 'filler_pitch', slot.voice_id, slot.measure_index, str(slot.onset),
                    values=domain, costs=rank_motion_costs(domain, previous[slot.voice_id],
                        window.center, window.material, ordinal, window.role, repeat_runs[slot.voice_id],
                        history=carrier_histories[slot.voice_id] if slot.required_pitch_class is None
                            and window.activity not in ('sustain','rearticulate') else ()))
                filler_ordinals[key] = ordinal + 1
        pitches = (pitch,)
        if slot.required_sounding_pitch is None and slot.voice_id in plan.chord_voices and target.vertical_mode == 'chord' and (slot.placement_id is None or emphasis):
            active_harmonies = tuple(h for h in plan.harmonic_intervals or () if h.measure_index==slot.measure_index
                                     and h.onset <= slot.onset < h.onset+h.duration)
            legal = _chord_partners(line, pitch, field, setups.get(slot.voice_id), active_harmonies)
            if slot.voice_id in setups:
                if not legal:
                    if len(setups)>1:
                        from .string_positions import CourseCapacityError
                        raise CourseCapacityError((len(results),))
                    raise ValueError('STRATEGY_CHORD_STRING_RESOURCE_DOMAIN_EMPTY')
            if legal:
                key, transposition = written_context[slot.voice_id]
                if plan.selection.tonal_context is not None:
                    from .authority_boundaries import tonal_at
                    local,_,_=tonal_at(plan.selection,plan.concert_fifths,slot.measure_index)
                    voice=next(v for v in plan.topology.voices if v.voice_id==slot.voice_id)
                    part=next(p for p in plan.topology.parts if p.part_id==voice.part_id)
                    key=local-(7*part.transposition_semitones-12*part.transposition_diatonic)
                law = None
                if plan.selection.selection_mode is not None:
                    from .selection_law import laws_for
                    law = episode_laws.get((slot.voice_id,slot.measure_index,slot.onset))
                    if law is None:
                        section=next(s for s in plan.sections if s.start_measure<=slot.measure_index<=s.end_measure)
                        law=laws_for(plan.selection.selection_mode,plan.component_seed,
                            ['chord_leaves',slot.voice_id],(section.section_id,))[0]
                other = select_chord_leaf(plan.component_seed, ('material_chord', slot.voice_id, slot.measure_index, str(slot.onset)),
                    pitch, legal, key, transposition, policy=MATERIAL_SEED_DOMAIN,selection_law=law)
                pitches = (other, pitch)
                if slot.voice_id in setups:
                    # Preserve the addressed proposal; the other hard-legal shapes
                    # stay available until overlapping voices release their strings.
                    chord_domains[len(results)] = tuple((n, pitch) for n in
                        chord_leaf_domain(pitch, legal, key, transposition)
                        if n != other)
        repeat_runs[slot.voice_id] = repeat_runs[slot.voice_id] + 1 if pitch == previous[slot.voice_id] else 1
        previous[slot.voice_id] = pitch
        row=(slot.voice_id, slot.measure_index, slot.onset, slot.duration, False, pitches)
        observe_carrier(row)
        results.append(row);realized[(slot.voice_id,slot.measure_index,slot.onset)]=row
    if chord_domains or (setups and len(setups)>1):
        from .instrument_resources import choose_fretted_shapes
        results = choose_fretted_shapes(results, chord_domains, plan, string_setups)
    for target in plan.section_targets:
        if target.vertical_mode == 'chord':
            section = next(s for s in plan.sections if s.section_id == target.section_id)
            if not any(voice in plan.chord_voices and section.start_measure <= bar <= section.end_measure
                    and not rest and len(sounding) > 1 for voice, bar, _, _, rest, sounding in results):
                raise ValueError('STRATEGY_SECTION_CHORD_REALIZATION')
    return tuple(results)
