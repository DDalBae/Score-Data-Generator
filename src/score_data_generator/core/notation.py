"""Explicit notation state and accidental decisions, independent of rendering.

The v1 accidental policy is voice-local, display-staff-local, octave-specific,
and reset at barlines/key changes. A tied continuation preserves its effective
pitch without creating a new accidental state for later attacks in the bar.
"""

from __future__ import annotations
from dataclasses import asdict
from fractions import Fraction
from typing import Any
from score_data_generator.core.music_types import Event, NotationState
from score_data_generator.core.score import Score


def active_state(score: Score, staff_id: str, measure: int,
                 onset: Fraction = Fraction(0)) -> NotationState:
    candidates = [state for state in score.state_timeline if state.staff_id == staff_id
        and (state.measure_index, state.onset) <= (measure, onset)]
    if not candidates:
        raise ValueError("MISSING_NOTATION_STATE:" + staff_id)
    return max(candidates, key=lambda state: (state.measure_index, state.onset))


def notation_context(score: Score, event: Event) -> dict[str, Any]:
    if score.temporal_domain is not None:
        from .temporal import notation_context as local_context
        return local_context(score, event)
    state = active_state(score, event.display_staff_id, event.measure_index, event.onset)
    semantic_state = active_state(score, event.semantic_staff_id, event.measure_index, event.onset)
    events = {item.event_id: item for item in score.events}
    displacement = 0
    for relation in score.relations:
        if relation.kind != "ottava" or relation.staff_id != event.display_staff_id:
            continue
        first, last = events[relation.event_ids[0]], events[relation.event_ids[-1]]
        if (first.measure_index, first.onset) <= (event.measure_index, event.onset) <= (last.measure_index, last.onset):
            displacement += int(relation.value or "0")
    return {"display_staff_id": event.display_staff_id, "clef_shape": state.clef_shape,
        "clef_line": state.clef_line, "key_fifths": state.key_fifths,
        "meter_count": state.meter_count, "meter_unit": state.meter_unit,
        "ottava_octaves": displacement,
        "transposition_semitones": semantic_state.transposition_semitones,
        "transposition_diatonic": semantic_state.transposition_diatonic,
        "written_pitch_is_display_pitch": True}


def signature_alter(step: str, fifths: int) -> int:
    sequence = "fcgdaeb" if fifths > 0 else "beadgcf"
    return (1 if fifths > 0 else -1) if step in sequence[:abs(fifths)] else 0


def accidental_decisions(score: Score) -> dict[str, str | None]:
    """Visible accidental by leaf ID; effective pitch always remains explicit."""
    if score.temporal_domain is not None:
        from .temporal import accidental_decisions as local_decisions
        return local_decisions(score)
    tied_targets = {relation.note_ids[-1] for relation in score.relations if relation.kind == "tie"}
    cache: dict[tuple, int] = {}
    decisions: dict[str, str | None] = {}
    tokens = {-2: "ff", -1: "f", 0: "n", 1: "s", 2: "ss"}
    editorial = {n for c in score.notation_controls if c.kind == 'editorial'
        and c.value in {'cautionary_accidental', 'editorial_accidental'} for n in c.note_ids}
    for event in sorted(score.events, key=lambda item: (item.measure_index, item.onset, item.voice_id, item.event_id)):
        state = active_state(score, event.display_staff_id, event.measure_index, event.onset)
        for note in event.notes:
            if getattr(note, "sound_kind", None) == "unpitched":
                decisions[note.note_id] = None
                continue
            pitch = note.written_pitch
            # Clef-only mid-bar state changes do not reset accidental memory.
            key = (event.measure_index, state.key_fifths, event.voice_id,
                   event.display_staff_id, pitch.step, pitch.octave)
            current = cache.get(key, signature_alter(pitch.step, state.key_fifths))
            tied = note.note_id in tied_targets
            visible = note.note_id in editorial or note.accidental_display in {"force", "cautionary"} or (not tied and current != pitch.alter)
            decisions[note.note_id] = tokens[pitch.alter] if visible else None
            if not tied:
                cache[key] = pitch.alter
    return decisions


def note_notation_rows(score: Score) -> tuple[dict[str, Any], ...]:
    """Format-neutral alignment input with a single row per sounding leaf."""
    accidentals = accidental_decisions(score)
    rows = []
    for event in score.events:
        context = notation_context(score, event)
        for note in event.notes:
            if getattr(note, "sound_kind", None) == "unpitched":
                rows.append({"event_id": event.event_id, "note_id": note.note_id,
                    "measure_index": event.measure_index, "onset": event.onset,
                    "duration": event.duration, "semantic_staff_id": event.semantic_staff_id,
                    "display_staff_id": event.display_staff_id, "voice_id": event.voice_id,
                    **asdict(note), "visible_accidental": None})
                continue
            rows.append({"event_id": event.event_id, "note_id": note.note_id,
                "measure_index": event.measure_index, "onset": event.onset,
                "duration": event.duration, "semantic_staff_id": event.semantic_staff_id,
                "display_staff_id": event.display_staff_id, "voice_id": event.voice_id,
                "written_pitch": asdict(note.written_pitch), "sounding_midi": note.sounding_midi,
                "visible_accidental": accidentals[note.note_id], **context})
            from score_data_generator.notation.harmonics import offset as harmonic_offset
            if harmonic_offset(score, note.note_id):
                rows[-1]["harmonic_octaves"] = harmonic_offset(score, note.note_id) // 12
    return tuple(rows)
