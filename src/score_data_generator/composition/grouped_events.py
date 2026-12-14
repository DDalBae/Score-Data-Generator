"""Seeded common voice grammar for declared grouped-score leaves.

The family profiles select topology and conservative ranges, not note arrays.
Every pitched and unpitched voice receives its own deterministic stream.
"""
from dataclasses import replace
from fractions import Fraction
import hashlib, random
from score_data_generator.core.notation import signature_alter
from score_data_generator.core.event_types import UnpitchedEvent, UnpitchedHit, MeasureRest, PitchedEvent
from score_data_generator.core.music_types import Note, NotatedDuration, Relation, WrittenPitch
from score_data_generator.core.time_controls import TimeAnchor, TimeControl


def _rng(seed, *scope):
    return random.Random(int.from_bytes(hashlib.sha256(":".join(map(str, (seed, *scope))).encode()).digest()[:8], "big"))


def _rhythm(seed, intent, voice_index, measure):
    count, unit = intent["meter_count"], intent["meter_unit"]
    stream = 0 if intent["texture"] == "homophonic" else voice_index
    rng = _rng(seed, "grouped-rhythm-v1", stream, measure)
    if unit == 8:
        return (NotatedDuration(4, 1), NotatedDuration(8), NotatedDuration(4)) if rng.randrange(2) else (NotatedDuration(8),) * count
    values = [NotatedDuration(4) for _ in range(count)]
    if rng.randrange(2):
        index = rng.randrange(count)
        values[index:index + 1] = (NotatedDuration(8), NotatedDuration(8))
    return tuple(values)


def _pitch(rng, part, state, intent, ordinal, voice_index, measure):
    bounds = part.declared_range
    candidates = [WrittenPitch(step, octave, signature_alter(step, state.key_fifths))
        for octave in range(1, 8) for step in "cdefgab"
        if bounds.written_min <= WrittenPitch(step, octave, signature_alter(step, state.key_fifths)).midi <= bounds.written_max]
    # Range selection is a constraint over actual spelling, not an octave
    # modification after rendering. Motif phase remains voice-specific.
    third = max(2, len(candidates) // 3)
    if intent["register_profile"] == "low":
        candidates = candidates[:third]
    elif intent["register_profile"] == "high":
        candidates = candidates[-third:]
    else:
        center = 48 if state.clef_shape == "F" and part.instrument_id == "piano" else 67 if part.instrument_id == "piano" else (bounds.written_min + bounds.written_max) // 2
        candidates = [p for p in candidates if abs(p.midi - center) <= 7]
    phase = (voice_index + measure + ordinal) if intent["texture"] == "imitative" else ordinal + rng.randrange(len(candidates))
    return candidates[phase % len(candidates)]


def grouped_events(identity, seed, intent, parts, staves, voices, measures, states):
    events, relations = [], []
    for index, voice in enumerate(voices):
        staff = next(s for s in staves if s.staff_id == voice.semantic_staff_id)
        part = next(p for p in parts if p.part_id == staff.part_id)
        state = next(s for s in states if s.staff_id == staff.staff_id)
        rng = _rng(seed, "grouped-pitch-v1", voice.voice_id)
        ordinal = 0
        for measure in measures:
            prefix = f"e_{identity}_m{measure.number:03d}_{voice.voice_id}"
            # The final all-rest measure is intentional contextual silence,
            # including in 3/4 and 6/8; it is not a fake whole-note duration.
            if measure.number == len(measures):
                events.append(MeasureRest(prefix + "_001", prefix + "_001", measure.number,
                    Fraction(0), measure.duration, NotatedDuration(1), "mrest", (),
                    staff.staff_id, staff.staff_id, voice.voice_id, sound_kind=staff.sound_kind))
                continue
            cursor = Fraction(0)
            for n, duration in enumerate(_rhythm(seed, intent, index, measure.number), 1):
                event_id = prefix + f"_{n:03d}"
                delayed = intent["texture"] == "imitative" and index > 0 and measure.number == 1 and n == 1
                if delayed:
                    notes, kind = (), "rest"
                elif staff.sound_kind == "unpitched":
                    notes, kind = (UnpitchedHit(event_id, "snare", 0, "normal", "ordinary", 38),), "note"
                else:
                    pitch = _pitch(rng, part, state, intent, ordinal, index, measure.number)
                    notes, kind = (Note(event_id, pitch, pitch.midi + part.transposition_semitones),), "note"
                cls = UnpitchedEvent if staff.sound_kind == "unpitched" else PitchedEvent
                events.append(cls(event_id, event_id, measure.number, cursor, duration.effective,
                    duration, kind, notes, staff.staff_id, staff.staff_id, voice.voice_id))
                cursor += duration.effective
                ordinal += 1
    return tuple(events), tuple(relations)


def grouped_controls(score, intent, continuity=None):
    pitched = [e for e in score.events if e.notes and getattr(e, "sound_kind", "pitched") == "pitched"]
    first_voice = score.voices[0]
    local = sorted((e for e in pitched if e.voice_id == first_voice.voice_id), key=lambda e: (e.measure_index, e.onset))
    first, last = local[0], local[-1]
    relations = [Relation(f"slur_{score.score_id}_phrase", "slur", (first.event_id, last.event_id),
        (first.notes[0].note_id, last.notes[0].note_id), first.semantic_staff_id, first.voice_id),
        Relation(f"hairpin_{score.score_id}_phrase", "hairpin", (first.event_id, last.event_id), (),
            first.semantic_staff_id, first.voice_id, "cres")]
    controls = []
    if intent["time_controls"]:
        staff = score.staves[0]
        # Three distinct musical-time anchors deliberately include a silent
        # final measure; no nearest-note surrogate is part of their identity.
        values = (("tempo", "Andante", 1, Fraction(0), 76),
                  ("expression", "dolce", 2, Fraction(0), None),
                  ("tempo", "Moderato", len(score.measures), Fraction(0), 104),
                  ("expression", "cantabile", 1, score.measures[0].duration / 2, None),
                  ("expression", "espressivo", 3, Fraction(0), None),
                  ("rehearsal", "A", 1, Fraction(0), None))
        for n, (kind, text, measure, onset, bpm) in enumerate(values, 1):
            controls.append(TimeControl(f"time_{score.score_id}_{n:03d}", kind, text,
                TimeAnchor(measure, onset, staff.part_id, staff.staff_id), metronome_quarter_bpm=bpm))
    notation = []
    spans = set((continuity or {}).get("span_kinds", ()))
    if spans & {"ottava", "pedal"}:
        if score.family != "piano_vocal":
            raise ValueError("GROUPED_OTTAVA_PEDAL_REQUIRES_PIANO_PROFILE")
        piano = next(p for p in score.parts if p.instrument_id == "piano")
        bass_staff = max((s for s in score.staves if s.part_id == piano.part_id), key=lambda s: s.number)
        bass_voice = next(v for v in score.voices if v.semantic_staff_id == bass_staff.staff_id)
        bass = sorted((e for e in pitched if e.voice_id == bass_voice.voice_id), key=lambda e: (e.measure_index, e.onset))
        if "ottava" in spans:
            # The requested written register is unchanged. This explicit
            # generated displacement stays inside the same declared sounding
            # range for the existing bass grammar; no range gate is widened.
            offset = "-1" if intent["register_profile"] == "high" else "1"
            relations.append(Relation(f"ottava_{score.score_id}_piano", "ottava",
                tuple(e.event_id for e in bass), staff_id=bass_staff.staff_id, value=offset))
        if "pedal" in spans:
            from score_data_generator.core.notation_features import NotationControl
            notation.append(NotationControl(f"pedal_{score.score_id}_piano", "pedal", "span",
                (bass[0].event_id, bass[-1].event_id), (), bass_staff.staff_id, bass_voice.voice_id, placement="below"))
    return replace(score, relations=tuple(relations), notation=replace(score.notation, controls=tuple(notation)), grouping=replace(score.grouping, time_controls=tuple(controls)))
