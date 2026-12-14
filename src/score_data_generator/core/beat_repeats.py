"""Typed source relation for a printed previous-beat abbreviation."""
from dataclasses import dataclass
from fractions import Fraction

from score_data_generator.notation.beat_repeats import POLICY, PRINT


@dataclass(frozen=True, slots=True)
class BeatRepeatTarget:
    measure_index: int
    beat_index: int
    source_cell: str


@dataclass(frozen=True, slots=True)
class BeatRepeatPolicy:
    policy_id: str
    targets: tuple[BeatRepeatTarget, ...]


@dataclass(frozen=True, slots=True)
class EventCorrespondence:
    antecedent_event_id: str
    target_event_id: str


@dataclass(frozen=True, slots=True)
class BeatRepeat:
    repeat_id: str
    part_id: str
    semantic_staff_id: str
    display_staff_id: str
    voice_id: str
    antecedent_measure_id: str
    target_measure_id: str
    antecedent_measure_number: int
    target_measure_number: int
    antecedent_onset: Fraction
    target_onset: Fraction
    effective_duration: Fraction
    antecedent_event_ids: tuple[str, ...]
    target_event_ids: tuple[str, ...]
    event_correspondence: tuple[EventCorrespondence, ...]
    source_cell: str
    print_representation: str = PRINT


@dataclass(frozen=True, slots=True)
class BeatRepeats:
    policy: BeatRepeatPolicy
    repeats: tuple[BeatRepeat, ...]


@dataclass(frozen=True, slots=True)
class BeatPrototypeEvent:
    kind: str
    base: int
    dots: int


@dataclass(frozen=True, slots=True)
class MetricBeatTarget:
    measure_index: int
    beat_index: int
    prototype: tuple[BeatPrototypeEvent, ...]


@dataclass(frozen=True, slots=True)
class MetricBeatPolicy:
    policy_id: str
    part_id: str
    voice_id: str
    targets: tuple[MetricBeatTarget, ...]


@dataclass(frozen=True, slots=True)
class MetricBeatRepeat(BeatRepeat):
    prototype_onset: Fraction = Fraction(0)
    prototype_event_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MetricBeatRepeats:
    policy: MetricBeatPolicy
    repeats: tuple[MetricBeatRepeat, ...]


def _bind_metric(identity, policy, measures, events, staves, states):
    from score_data_generator.notation.beat_repeats import metric_intervals, group_plan
    staff = next((s for s in staves if s.part_id == policy['part_id']), None)
    if staff is None:
        raise ValueError('BEAT_REPEAT_V2_OWNER')
    owned = [e for e in events if e.voice_id == policy['voice_id']
        and e.semantic_staff_id == staff.staff_id and e.display_staff_id == staff.staff_id]
    result = []
    for row in policy['targets']:
        number, beat = row['measure_index'], row['beat_index']
        state = max((s for s in states if s.staff_id == staff.staff_id
            and (s.measure_index, s.onset) <= (number, Fraction(0))),
            key=lambda s: (s.measure_index, s.onset))
        intervals = metric_intervals((state.meter_count, state.meter_unit), len(measures), number,
            getattr(state, 'beat_groups', None))
        plan = group_plan(policy, intervals, number)
        a, b = intervals[beat-2][0], intervals[beat-1][0]
        length = intervals[beat-1][1]-b
        root = intervals[plan[beat]['root']-1][0]
        def cell(start):
            return sorted((e for e in owned if e.measure_index == number
                and start <= e.onset < start+length), key=lambda e:e.onset)
        left, right, original = cell(a), cell(b), cell(root)
        if not left or len(left) != len(right):
            raise ValueError('BEAT_REPEAT_V2_PARTITION')
        measure = measures[number-1]
        result.append(MetricBeatRepeat(f'brpt_{identity}_m{number:03d}_b{beat}',
            staff.part_id, staff.staff_id, staff.staff_id, policy['voice_id'],
            measure.measure_id, measure.measure_id, number, number, a, b, length,
            tuple(e.event_id for e in left), tuple(e.event_id for e in right),
            tuple(EventCorrespondence(x.event_id, y.event_id) for x,y in zip(left,right)),
            'metric_group', PRINT, root, tuple(e.event_id for e in original)))
    typed = MetricBeatPolicy(policy['policy_id'], policy['part_id'], policy['voice_id'],
        tuple(MetricBeatTarget(r['measure_index'],r['beat_index'],tuple(BeatPrototypeEvent(**e)
            for e in r['prototype'])) for r in policy['targets']))
    return MetricBeatRepeats(typed, tuple(result))


def bind_repeats(identity, policy, measures, events, staves, states=()):
    """Bind preallocated equal beat cells after fresh source IDs materialize."""
    from score_data_generator.notation.beat_repeats import selected_v2
    if selected_v2(policy):
        return _bind_metric(identity, policy, measures, events, staves, states)
    result = []
    part_by_staff = {staff.staff_id: staff.part_id for staff in staves}
    for row in policy["targets"]:
        measure_number, beat = row["measure_index"], row["beat_index"]
        source_onset, target_onset = Fraction(beat - 2, 4), Fraction(beat - 1, 4)
        source = sorted((event for event in events if event.measure_index == measure_number
            and source_onset <= event.onset < target_onset), key=lambda event: event.onset)
        target = sorted((event for event in events if event.measure_index == measure_number
            and target_onset <= event.onset < target_onset + Fraction(1, 4)), key=lambda event: event.onset)
        if not source or len(source) != len(target):
            raise ValueError("BEAT_REPEAT_EVENT_PARTITION")
        owner = source[0]
        if any((event.semantic_staff_id, event.display_staff_id, event.voice_id) !=
                (owner.semantic_staff_id, owner.display_staff_id, owner.voice_id)
                for event in (*source, *target)):
            raise ValueError("BEAT_REPEAT_EVENT_OWNER")
        measure = measures[measure_number - 1]
        result.append(BeatRepeat(f"brpt_{identity}_m{measure_number:03d}_b{beat}",
            part_by_staff[owner.semantic_staff_id], owner.semantic_staff_id,
            owner.display_staff_id, owner.voice_id, measure.measure_id, measure.measure_id,
            measure_number, measure_number, source_onset, target_onset, Fraction(1, 4),
            tuple(event.event_id for event in source), tuple(event.event_id for event in target),
            tuple(EventCorrespondence(a.event_id, b.event_id) for a, b in zip(source, target)),
            row["source_cell"]))
    return BeatRepeats(BeatRepeatPolicy(POLICY, tuple(BeatRepeatTarget(**row)
        for row in policy["targets"])), tuple(result))
