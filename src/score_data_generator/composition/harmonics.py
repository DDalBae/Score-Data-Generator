"""Resolve declared harmonic targets on the common source's real leaves."""
from dataclasses import replace
from score_data_generator.core.music_types import WrittenPitch
from score_data_generator.core.instrument_techniques import HarmonicTouch
from score_data_generator.notation.harmonics import KINDS, TARGET_POLICY


def _touch_and_sounding(note, part, kind):
    semitones, steps, offset = KINDS[kind]
    octave, index = divmod(note.written_pitch.diatonic + steps, 7)
    natural = WrittenPitch("cdefgab"[index], octave)
    touch = replace(natural, alter=note.written_pitch.midi + semitones - natural.midi)
    if touch.alter not in {-2, -1, 0, 1, 2}:
        raise ValueError("HARMONIC_TOUCH_SPELLING_OUTSIDE_MODEL")
    sounding = note.sounding_midi + offset
    from score_data_generator.core.topology import validate_declared_pitch
    validate_declared_pitch(part, note.written_pitch.midi, sounding)
    return touch, sounding


def _tied(score, event, note):
    return any(r.kind == "tie" and (note.note_id in r.note_ids
        or not r.note_ids and event.event_id in r.event_ids) for r in score.relations)


def _select_eligible(score, events, part, row):
    if row["target_policy"] != TARGET_POLICY:
        raise ValueError("HARMONIC_SELECTOR_POLICY")
    # The public selector preserves the already-reserved part and bar. It never
    # deletes a tie, changes a pitch, or reaches into another measure.
    for event in events:
        for note in event.notes:
            if not hasattr(note, "written_pitch") or _tied(score, event, note):
                continue
            try:
                _touch_and_sounding(note, part, row["kind"])
            except ValueError as exc:
                if str(exc) not in {"HARMONIC_TOUCH_SPELLING_OUTSIDE_MODEL",
                        "GROUPED_PITCH_OUTSIDE_DECLARED_SYNTHETIC_RANGE"}:
                    raise
                continue
            return event, note
    raise ValueError("HARMONIC_SELECTOR_NO_LEGAL_UNTIED_LEAF_IN_RESERVED_BAR")


def attach_harmonics(score, request):
    staves = {s.staff_id: s.part_id for s in score.staves}
    targets, values = {}, []
    for ordinal, row in enumerate(request, 1):
        events = sorted((e for e in score.events if staves[e.semantic_staff_id] == row["part_id"]
            and e.measure_index == row["measure_index"] and e.notes), key=lambda e: (e.onset, e.voice_id))
        part = next(p for p in score.parts if p.part_id == row["part_id"])
        if "target_policy" in row:
            event, note = _select_eligible(score, events, part, row)
        else:
            if row["event_index"] >= len(events):
                raise ValueError("HARMONIC_REQUESTED_ATTACK_MISSING")
            event = events[row["event_index"]]
            if row["note_index"] >= len(event.notes):
                raise ValueError("HARMONIC_REQUESTED_LEAF_MISSING")
            note = event.notes[row["note_index"]]
        if _tied(score, event, note):
            raise ValueError("HARMONIC_PARTIAL_TIE_SELECTION_REQUIRES_WHOLE_CHAIN")
        touch, sounding = _touch_and_sounding(note, part, row["kind"])
        targets[note.note_id] = sounding
        values.append(HarmonicTouch(f"harmonic_{score.score_id}_{ordinal:03d}", row["part_id"], event.event_id,
            note.note_id, row["kind"], note.written_pitch, touch, note.sounding_midi, sounding,
            target_policy=row.get("target_policy")))
    return replace(score, events=tuple(replace(e, notes=tuple(replace(n, sounding_midi=targets[n.note_id])
        if n.note_id in targets else n for n in e.notes)) for e in score.events)), tuple(values)
