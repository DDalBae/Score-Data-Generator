"""Materialize selected complete group packets before creating any events."""
from dataclasses import dataclass
from fractions import Fraction

from score_data_generator.core.music_types import NotatedDuration
from score_data_generator.notation.part_rhythm import packet, require
from .general_grammar import Cell


@dataclass(frozen=True, slots=True)
class MetricCell(Cell):
    # A trailing rest still belongs to the ratio, never to the beam.
    local_beam_size: int | None = None
    outer_ratio: tuple[int, int] | None = None
    inner_range: tuple[int, int] | None = None
    inner_ratio: tuple[int, int] | None = None
    rational_groups: tuple = ()
    rational_owners: tuple = ()
    global_window: int | None = None
    global_fragments: tuple = ()
    global_beam: bool = False


def metric_cells(policy, voice, measure, start, duration, state, *, section_form=None,
                 source_seed=None, piano=False, force_attacks=False, controlled=None, metric_phase=Fraction(0), metrics=None):
    """Compile selected windows into the existing Cell/NestedCell vocabulary."""
    from score_data_generator.core.wire import json_value
    from score_data_generator.notation.metric_rhythm import leaves
    from score_data_generator.core.music_types import binary_durations as durations_for
    slur_group = None
    for slur in getattr(policy,'slurs',()) or ():
        if slur.measure_index == measure and slur.voice_id == voice.voice_id:
            if getattr(slur,'group',None) is None:
                force_attacks = True
            else:
                slur_group = slur.group

    if (type(metric_phase) is not Fraction or metric_phase < 0
            or metric_phase and (getattr(policy, 'policy_id', None) not in {'composable-metric-rhythm-v2','bounded-rational-rhythm-v1'}
                or measure != 1 or metric_phase + start + duration > Fraction(state.meter_count, state.meter_unit))):
        raise ValueError('METRIC_RHYTHM_PICKUP_PHASE')

    from score_data_generator.notation.functional_dialogue import binding, voice_durations
    owned = binding(controlled, voice.voice_id, measure)
    if owned is not None:
        if (start != 0 or duration != Fraction(state.meter_count, state.meter_unit)
                or metric_phase or force_attacks or any(w.voice_id == voice.voice_id
                    and w.measure_index == measure for w in policy.windows)):
            raise ValueError('FUNCTIONAL_DIALOGUE_METRIC_AUTHORITY')
        return tuple(Cell((NotatedDuration(*d),), rest_indices=(0,) if rest else ())
            for d, rest in voice_durations(owned, voice.voice_id, duration))

    rational = policy.policy_id == 'bounded-rational-rhythm-v1'
    from score_data_generator.notation.music_development import selected as development_selected
    segmented_development=development_selected(controlled)
    rows = [(i,w) for i,w in enumerate(policy.windows) if w.voice_id == voice.voice_id
        and ((getattr(w,'boundary',None)=='across_measures' and metrics is not None
            and metrics[w.measure_index-1].absolute_start+Fraction(*w.onset) < metrics[measure-1].absolute_start+start+duration
            and metrics[w.measure_index-1].absolute_start+Fraction(*w.onset)+Fraction(*w.span) > metrics[measure-1].absolute_start+start)
        or w.measure_index == measure and getattr(w,'boundary',None) is None
            and (not (rational or segmented_development) or start <= Fraction(*w.onset) < start+duration))]
    cursor, result = start, []
    description = None

    def gap(end):
        nonlocal cursor, description
        # Ordinary packets use the current metric groups. No implicit tuplets.
        boundaries, q = [], state.onset if rational and state.measure_index==measure else Fraction(0)
        for count in state.beat_groups:
            q += Fraction(count, state.meter_unit)
            if cursor < q - metric_phase < end:
                boundaries.append(q - metric_phase)
        from score_data_generator.notation.advanced_tonality import held_measure
        if held_measure((controlled or {}).get('theory'),voice.voice_id,measure):boundaries=[]
        if segmented_development:
            from score_data_generator.notation.phrase_flow import sustained
            if sustained(controlled, voice.voice_id, measure):
                require(not rows and not force_attacks and not cursor and not metric_phase,
                        'PHRASE_SUPPORT_HOLD_WINDOW')
                boundaries = []
            from score_data_generator.notation.pulse_plan import span_tail
            tail = span_tail(controlled, voice.voice_id, measure)
            if tail is not None:
                joint = Fraction(sum(state.beat_groups[:tail]), state.meter_unit)
                if cursor < joint < end:
                    require(not force_attacks and not metric_phase and not rows and joint in boundaries,
                            'PULSE_CONNECTED_WINDOW')
                    boundaries.remove(joint)
        for boundary in [*boundaries, end]:
            remaining = boundary - cursor
            if not remaining:
                continue
            if section_form is not None:
                from score_data_generator.notation.sectional_form import descriptor, ordinary_packet
                q, group_index = Fraction(0), 0
                for count in state.beat_groups:
                    q += Fraction(count, state.meter_unit)
                    if q > cursor + metric_phase:
                        break
                    group_index += 1
                from score_data_generator.notation.score_variation import rhythm_descriptor
                if description is None:
                    description = rhythm_descriptor(descriptor(source_seed, json_value(section_form),
                        voice.voice_id, measure), controlled, voice.voice_id, measure)
                    if slur_group is not None:
                        description['slur_group'] = slur_group
                packet = ordinary_packet(description,
                    voice.role, remaining, group_index, piano=piano, force_attacks=force_attacks)
                values, rests, beam = packet
                result.append(Cell(tuple(NotatedDuration(*d) for d in values), beam=beam, rest_indices=rests))
                cursor = boundary
                continue
            durations = []
            while remaining >= Fraction(1, 8):
                base = 4 if remaining >= Fraction(1, 4) and (measure + len(result)) % 3 == 0 else 8
                durations.append(NotatedDuration(base))
                remaining -= Fraction(1, base)
            durations.extend(durations_for(remaining) if remaining else ())
            result.append(Cell(tuple(durations), beam=len(durations) > 1 and all(d.base >= 8 for d in durations)))
            cursor = boundary

    for window_index,window in rows:
        if getattr(window,'boundary',None)=='across_measures':
            from score_data_generator.notation.rational_tuplets import fragments
            require(metrics is not None,'RATIONAL_BOUNDARY_METRICS')
            pieces,groups=fragments(json_value(window),metrics)
            local=tuple(p for p in pieces if p['measure_index']==measure and start<=p['onset']<start+duration)
            require(bool(local) and all(p['onset']+p['duration']<=start+duration for p in local),'RATIONAL_BOUNDARY_STATE_CUT')
            gap(local[0]['onset'])
            result.append(MetricCell(tuple(NotatedDuration(p['base'],p['dots'],p['ratio']) for p in local),
                rest_indices=tuple(i for i,p in enumerate(local) if p['rest']),
                outer_ratio=tuple(window.ratio),rational_groups=groups,
                rational_owners=tuple(p['owner'] for p in local),global_window=window_index,global_fragments=local,
                global_beam=getattr(window,'beam',None)=='continuous'))
            cursor=local[-1]['onset']+local[-1]['duration']
            continue
        q, span = Fraction(*window.onset), Fraction(*window.span)
        if q < start or q + span > start + duration:
            raise ValueError("METRIC_RHYTHM_WINDOW_SPAN_AUTHORITY")
        gap(q)
        data = json_value(window)
        if window.children is not None:
            from score_data_generator.notation.rational_tuplets import tree
            packet, groups = tree(data)
            result.append(MetricCell(tuple(NotatedDuration(base, dots, ratio) for base, dots, ratio, _, _ in packet),
                rest_indices=tuple(i for i, (_, _, _, rest, _) in enumerate(packet) if rest),
                outer_ratio=tuple(window.ratio), rational_groups=groups,
                rational_owners=tuple(row[4] for row in packet)))
            cursor += span
            continue
        packet, inner, inner_ratio = leaves(data)
        from score_data_generator.notation.pulse_plan import selected as phrase_pulses
        beam_size = None
        if inner is None and phrase_pulses(controlled):
            n = len(packet) - int(packet[-1][2])
            if n >= 2 and all(base >= 8 and not rest for base, _, rest in packet[:n]):
                beam_size = n
        result.append(MetricCell(tuple(NotatedDuration(base, 0, ratio) for base, ratio, _ in packet),
            beam=beam_size is not None, local_beam_size=beam_size,
            rest_indices=tuple(i for i, (_, _, rest) in enumerate(packet) if rest),
            outer_ratio=tuple(window.ratio), inner_range=inner, inner_ratio=inner_ratio))
        cursor += span
    gap(start + duration)
    return tuple(result)


def silent_bars(policy, part_id):
    from dataclasses import asdict
    from score_data_generator.notation.part_silence import bars
    choice=getattr(policy.part_rhythm_plan,'silence_windows',None)
    return bars({'policy_id':choice.policy_id,'windows':[asdict(r) for r in choice.windows]} if choice is not None else None,part_id)


def planned_entry(policy, part_id, meter_unit):
    """First pitched attack of the declared cells, before events exist."""
    declaration = next(p for p in policy.part_rhythm_plan.parts if p.part_id == part_id)
    for bar in sorted(declaration.bars, key=lambda b: b.measure_index):
        if bar.measure_index in silent_bars(policy,part_id):continue
        cursor = Fraction(0)
        for name, group in zip(bar.cells, policy.beat_groups, strict=True):
            for durations, rests, _ in packet(name, Fraction(group, meter_unit),
                    policy_id=policy.part_rhythm_plan.policy_id):
                for index, (base, dots, ratio) in enumerate(durations):
                    if index not in rests:
                        return bar.measure_index, cursor
                    cursor += NotatedDuration(base, dots, ratio).effective
    if len(silent_bars(policy,part_id))==8:return 1,Fraction(0)
    require(False, "NO_PLANNED_PITCHED_ENTRY")


def schedule(policy, parts, measures, harmonies, meter_unit):
    result = {}
    for part in parts:
        declaration = next(p for p in policy.part_rhythm_plan.parts if p.part_id == part.part_id)
        for measure in measures:
            if measure.number in silent_bars(policy,part.part_id):continue
            bar = next(b for b in declaration.bars if b.measure_index == measure.number)
            cursor = Fraction(0); cells = []
            for name, group in zip(bar.cells, policy.beat_groups, strict=True):
                for durations, rests, beam in packet(name, Fraction(group, meter_unit),
                        policy_id=policy.part_rhythm_plan.policy_id):
                    cell = Cell(tuple(NotatedDuration(base, dots, ratio) for base, dots, ratio in durations), beam=beam, rest_indices=rests)
                    end = cursor + sum((d.effective for d in cell.durations), Fraction(0))
                    cells.append((cursor, end, cell)); cursor = end
            require(cursor == measure.duration, "SCHEDULE_CLOSURE")
            boundaries = {Fraction(0), measure.duration, *(h.anchor.onset for h in harmonies if h.anchor.measure_index == measure.number)}
            require(all(not any(start < b < end for b in boundaries) for start, end, cell in cells), "HARMONY_CUTS_PACKET")
            result[part.part_id, measure.number] = tuple(cells)
    return result


def slice_cells(schedule, part_id, measure, start, duration):
    cells = schedule[part_id, measure]
    chosen = [cell for a, b, cell in cells if start <= a and b <= start + duration]
    require(sum((d.effective for c in chosen for d in c.durations), Fraction(0)) == duration, "SPAN_PACKET_PARTITION")
    return tuple(chosen)
