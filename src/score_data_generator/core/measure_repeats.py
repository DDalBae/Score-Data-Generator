"""Typed source relations; sounding events remain ordinary Score events."""
from dataclasses import dataclass, asdict
from fractions import Fraction
from score_data_generator.notation.measure_repeats import POLICY, PRINT, V2_POLICY, V3_POLICY, PRINT_TWO


@dataclass(frozen=True, slots=True)
class MeasureRepeatPolicy:
    policy_id: str
    measures: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class EventCorrespondence:
    antecedent_event_id: str
    target_event_id: str


@dataclass(frozen=True, slots=True)
class MeasureRepeat:
    repeat_id: str
    antecedent_measure_id: str
    target_measure_id: str
    antecedent_measure_number: int
    target_measure_number: int
    staff_id: str
    voice_id: str
    antecedent_event_ids: tuple[str, ...]
    target_event_ids: tuple[str, ...]
    event_correspondence: tuple[EventCorrespondence, ...]
    effective_duration: Fraction
    print_representation: str = PRINT


@dataclass(frozen=True, slots=True)
class MeasureRepeats:
    policy: MeasureRepeatPolicy
    repeats: tuple[MeasureRepeat, ...]


@dataclass(frozen=True, slots=True)
class MeasureRepeatBlock:
    id: str
    part_id: str
    voice_id: str
    source_start_measure: int
    unit_measures: int
    repeat_count: int


@dataclass(frozen=True, slots=True)
class VoiceRepeatPolicy:
    policy_id: str
    blocks: tuple[MeasureRepeatBlock, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class VoiceMeasureRepeat(MeasureRepeat):
    part_id: str
    block_id: str
    unit_measures: int
    antecedent_measure_ids: tuple[str, ...]
    target_measure_ids: tuple[str, ...]
    antecedent_measure_numbers: tuple[int, ...]
    target_measure_numbers: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class VoiceMeasureRepeats:
    policy: VoiceRepeatPolicy
    repeats: tuple[VoiceMeasureRepeat, ...]


@dataclass(frozen=True, slots=True)
class PartRepeatBlock:
    id: str
    part_id: str
    scope: str
    source_start_measure: int
    unit_measures: int
    repeat_count: int


@dataclass(frozen=True, slots=True)
class PartRepeatPolicy:
    policy_id: str
    blocks: tuple[PartRepeatBlock, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class PartMeasureRepeat(VoiceMeasureRepeat):
    scope: str
    voice_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PartMeasureRepeats:
    policy: PartRepeatPolicy
    repeats: tuple[PartMeasureRepeat, ...]


def event_protocol(events):
    """Allocation equality with fresh event/leaf/structural IDs normalized."""
    groups={'beam_group_id':{},'tuplet_group_id':{},'simultaneous_hit_group_id':{}}
    result=[]
    first=events[0].measure_index if events else 0
    for event in events:
        row=asdict(event)
        for key in ('event_id','source_event_id'):row.pop(key)
        row['measure_index']-=first
        for key,identities in groups.items():
            if row.get(key) is not None:
                row[key]=identities.setdefault(row[key],len(identities))
        row['notes']=[{k:v for k,v in note.items() if k!='note_id'} for note in row['notes']]
        result.append(row)
    return result


def _bind_blocks(identity,policy,measures,events, *, staves=(), voices=()):
    from score_data_generator.notation.measure_repeats import normalize_policy,repeat_occurrences,selected_v3
    policy=normalize_policy(policy,len(measures));result=[]
    part_scope=selected_v3(policy)
    by_measure={m.number:m for m in measures}
    for row in repeat_occurrences(policy):
        if part_scope:
            owned=[s for s in staves if s.part_id==row['part_id']]
            selected=tuple(v.voice_id for v in sorted(voices,key=lambda v:v.number)
                if len(owned)==1 and v.semantic_staff_id==owned[0].staff_id)
            if len(owned)!=1 or len(selected)!=2 or len(voices)!=2 or len(staves)!=1:
                raise ValueError('MEASURE_REPEAT_V3_COMPLETE_PART_TOPOLOGY')
        else: selected=(row['voice_id'],)
        source,target=row['source_measures'],row['target_measures']
        before=tuple(sorted((e for e in events if e.voice_id in selected
            and e.measure_index in source),key=lambda e:(e.measure_index,selected.index(e.voice_id),e.onset)))
        after=tuple(sorted((e for e in events if e.voice_id in selected
            and e.measure_index in target),key=lambda e:(e.measure_index,selected.index(e.voice_id),e.onset)))
        if (not before or not any(e.notes for e in before) or len(before)!=len(after)
                or event_protocol(before)!=event_protocol(after)
                or len({e.semantic_staff_id for e in (*before,*after)})!=1):
            raise ValueError('MEASURE_REPEAT_V2_ALLOCATION_EQUALITY')
        if len(source)==2 and event_protocol(tuple(e for e in before if e.measure_index==source[0]))==event_protocol(
                tuple(e for e in before if e.measure_index==source[1])):
            raise ValueError('MEASURE_REPEAT_V2_DEGENERATE_TWO_BAR')
        left=tuple(e.event_id for e in before);right=tuple(e.event_id for e in after)
        if set(left)&set(right) or {n.note_id for e in before for n in e.notes}&{n.note_id for e in after for n in e.notes}:
            raise ValueError('MEASURE_REPEAT_V2_FRESH_IDS')
        cls=PartMeasureRepeat if part_scope else VoiceMeasureRepeat
        result.append(cls(repeat_id=f"mrpt_{identity}_{row['block_id']}_m{target[0]:03d}",
            antecedent_measure_id=by_measure[source[0]].measure_id,target_measure_id=by_measure[target[0]].measure_id,
            antecedent_measure_number=source[0],target_measure_number=target[0],
            staff_id=before[0].semantic_staff_id,voice_id=selected[0],
            antecedent_event_ids=left,target_event_ids=right,
            event_correspondence=tuple(EventCorrespondence(a,b) for a,b in zip(left,right,strict=True)),
            effective_duration=sum((by_measure[n].duration for n in target),Fraction(0)),
            print_representation=PRINT if row['unit_measures']==1 else PRINT_TWO,
            part_id=row['part_id'],block_id=row['block_id'],unit_measures=row['unit_measures'],
            antecedent_measure_ids=tuple(by_measure[n].measure_id for n in source),
            target_measure_ids=tuple(by_measure[n].measure_id for n in target),
            antecedent_measure_numbers=source,target_measure_numbers=target,
            **({'scope':'part','voice_ids':selected} if part_scope else {})))
    if part_scope:
        return PartMeasureRepeats(PartRepeatPolicy(V3_POLICY,tuple(PartRepeatBlock(**r)
            for r in policy['blocks'])),tuple(result))
    return VoiceMeasureRepeats(VoiceRepeatPolicy(V2_POLICY,tuple(MeasureRepeatBlock(**r)
        for r in policy['blocks'])),tuple(result))


def bind_repeats(identity, policy, measures, events, *, staves=(), voices=()):
    """Bind the already planned equal allocations to their fresh identities."""
    from score_data_generator.notation.measure_repeats import selected_blocks
    if selected_blocks(policy):return _bind_blocks(identity,policy,measures,events,staves=staves,voices=voices)
    result = []
    for target in policy["measures"]:
        source_events = sorted((e for e in events if e.measure_index == target - 1), key=lambda e: e.onset)
        target_events = sorted((e for e in events if e.measure_index == target), key=lambda e: e.onset)
        result.append(MeasureRepeat(f"mrpt_{identity}_m{target:03d}", measures[target - 2].measure_id,
            measures[target - 1].measure_id, target - 1, target, target_events[0].semantic_staff_id,
            target_events[0].voice_id, tuple(e.event_id for e in source_events),
            tuple(e.event_id for e in target_events), tuple(EventCorrespondence(a.event_id, b.event_id)
                for a, b in zip(source_events, target_events)), measures[target - 1].duration))
    return MeasureRepeats(MeasureRepeatPolicy(POLICY, tuple(policy["measures"])), tuple(result))
