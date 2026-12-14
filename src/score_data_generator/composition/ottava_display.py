"""Apply selected bounded display octaves without changing performed pitches."""
from dataclasses import replace
from score_data_generator.core.music_types import Relation


def add_bounded_ottavas(score):
    notation = score.musical_notation
    staves = sorted(score.staves, key=lambda s: s.number)
    relations = list(score.relations)
    offsets = {}
    for request in notation.spans:
        if request.target not in {"ottava:up", "ottava:down"}:
            continue
        up = request.target == "ottava:up"
        staff, offset = (staves[0], 1) if up else (staves[-1], -1)
        local = sorted((e for e in score.events if e.notes and e.display_staff_id == staff.staff_id
            and request.start_measure <= e.measure_index < request.start_measure + request.measure_span),
            key=lambda e: (e.measure_index, e.onset, e.voice_id, e.event_id))
        if not local or local[0].measure_index != request.start_measure or local[-1].measure_index != request.start_measure + request.measure_span - 1:
            raise ValueError("BOUNDED_OTTAVA_PITCHED_ENDPOINTS_REQUIRED")
        if any(e.event_id in offsets for e in local):
            raise ValueError("BOUNDED_OTTAVA_OVERLAP")
        offsets.update({e.event_id: offset for e in local})
        relations.append(Relation(f"ottava_{score.score_id}_{'up' if up else 'down'}", "ottava",
            tuple(e.event_id for e in local), staff_id=staff.staff_id, value=str(offset)))
    for tie in score.relations:
        if tie.kind == "tie" and len({offsets.get(i, 0) for i in tie.event_ids}) != 1:
            raise ValueError("NOT_IMPLEMENTED_TIE_ACROSS_OTTAVA_BOUNDARY")
    events = tuple(replace(e, notes=tuple(replace(n, written_pitch=replace(n.written_pitch,
        octave=n.written_pitch.octave - offsets[e.event_id])) for n in e.notes))
        if e.event_id in offsets else e for e in score.events)
    return replace(score, events=events, relations=tuple(relations))
