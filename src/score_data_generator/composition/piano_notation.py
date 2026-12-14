"""Legal piano notation cells over the shared harmony and declared silence."""
from dataclasses import replace
from fractions import Fraction

from score_data_generator.core.music_types import Note, NotatedDuration, Relation
from score_data_generator.core.notation import active_state, notation_context
from score_data_generator.core.notation_features import NotationControl
from score_data_generator.core.topology import PartVoice
from .musical_grammar import _harmonic_pitches, _durations


def notation_voices(parts, staves, voices, notation):
    if notation is None or "cross_staff:beam" not in notation.targets:
        return voices
    piano = next(p for p in parts if p.instrument_id == "piano")
    upper = min((s for s in staves if s.part_id == piano.part_id), key=lambda s: s.number)
    reusable = next((v for v in voices if v.semantic_staff_id == upper.staff_id and v.role == "support"), None)
    if reusable:
        return tuple(replace(v, role="cross_staff_motion", stem_direction="up") if v == reusable else v for v in voices)
    number = max(v.number for v in voices if v.semantic_staff_id == upper.staff_id) + 1
    return (*voices, PartVoice(f"voice_{upper.number}_{number}", upper.staff_id, number,
        "cross_staff_motion", "up", piano.part_id))


def ottava_displacement(intent, staff, part, staves):
    if "combination_policy" in (intent.get("notation") or {}):
        return 0
    targets = set((intent.get("notation") or {}).get("targets", ()))
    if part.instrument_id != "piano":
        return 0
    ordered = sorted((s for s in staves if s.part_id == part.part_id), key=lambda s: s.number)
    return 1 if "ottava:up" in targets and staff.staff_id == ordered[0].staff_id else (
        -1 if "ottava:down" in targets and staff.staff_id == ordered[-1].staff_id else 0)


def _piano(score):
    part = next(p for p in score.parts if p.instrument_id == "piano")
    staves = sorted((s for s in score.staves if s.part_id == part.part_id), key=lambda s: s.number)
    return part, staves[0], staves[-1]


def _notes(score, event, identity, display, center, ordinal, count=1):
    part, upper, lower = _piano(score)
    state = active_state(score, display, event.measure_index, event.onset)
    harmony = next(h for h in score.harmonies if h.anchor.measure_index == event.measure_index
        and h.anchor.onset <= event.onset < h.anchor.onset + h.duration)
    candidates = _harmonic_pitches(part, state, harmony)
    targets = set(score.musical.notation.targets)
    displacement = 12 if display == upper.staff_id and "ottava:up" in targets else (
        -12 if display == lower.staff_id and "ottava:down" in targets else 0)
    candidates = [p for p in candidates if part.declared_range.sounding_min
        <= p.midi + displacement + part.transposition_semitones <= part.declared_range.sounding_max]
    ordered = sorted(candidates, key=lambda p: (abs(p.midi - center), p.midi))
    if len(ordered) < count:
        raise ValueError("PIANO_NOTATION_HARMONIC_REGISTER_CONFLICT")
    if count > 1:
        selected = sorted(ordered[:count], key=lambda p: p.midi)
    else:
        pool = sorted(ordered[:min(4, len(ordered))], key=lambda p: p.midi)
        selected = [pool[(ordinal + score.phrase_plan.motive_degrees[ordinal % 4]) % len(pool)]]
    return tuple(Note(identity if count == 1 else f"{identity}_n{n + 1}", pitch,
        pitch.midi + part.transposition_semitones) for n, pitch in enumerate(selected))


def _cell(score, template, onset, duration, ordinal, role, display, center, *, count=1, beam=None):
    identity = f"{template.source_event_id}_{role}_{ordinal:02d}"
    current = replace(template, onset=onset)
    return replace(template, event_id=identity, source_event_id=identity, onset=onset,
        duration=duration.effective, notated_duration=duration, kind="chord" if count > 1 else "note",
        notes=_notes(score, current, identity, display, center, ordinal, count), display_staff_id=display,
        beam_group_id=beam, tuplet_group_id=None)


def _window(score):
    part, upper, lower = _piano(score)
    voices = {v.voice_id for v in score.voices if v.part_id == part.part_id}
    measure = next((m for m in score.measures if m.duration >= Fraction(1, 2)
        and all(any(e.voice_id == voice and e.measure_index == m.number and e.notes for e in score.events) for voice in voices)), None)
    if measure is None:
        raise ValueError("MUSICAL_NOTATION_REQUIRES_ACTIVE_PIANO_WINDOW")
    return part, upper, lower, measure


def _replace_bar(score, voice, number, replacements):
    result = []
    emitted = False
    for event in score.events:
        if event.voice_id == voice and event.measure_index == number:
            if not emitted:
                result.extend(replacements)
                emitted = True
        else:
            result.append(event)
    return replace(score, events=tuple(result))


def _joint_cells(score):
    targets = set(score.musical.notation.targets)
    if not targets & {"cross_staff:beam", "tremolo_pair:measured"}:
        return score
    part, upper, lower, measure = _window(score)
    upper_voice = next(v for v in score.voices if v.semantic_staff_id == upper.staff_id and v.role in {"block_chord", "broken_chord"})
    bass_voice = next(v for v in score.voices if v.semantic_staff_id == lower.staff_id and v.role == "bass")
    relations, controls = list(score.relations), list(score.notation_controls)
    if "tremolo_pair:measured" in targets:
        template = next(e for e in score.events if e.voice_id == upper_voice.voice_id and e.measure_index == measure.number)
        count = 3 if upper_voice.role == "block_chord" else 1
        display = lower.staff_id if score.musical.notation.joints else upper.staff_id
        center = 43 if display == lower.staff_id else 67
        pair = [_cell(score, template, Fraction(i, 4), NotatedDuration(4), i, "tremolo", display, center, count=count) for i in range(2)]
        suffix, cursor = [], Fraction(1, 2)
        for n, duration in enumerate(_durations(measure.duration - cursor, measure.duration), 2):
            suffix.append(_cell(score, template, cursor, duration, n, "tremolo", upper.staff_id, 67, count=count))
            cursor += duration.effective
        score = _replace_bar(score, upper_voice.voice_id, measure.number, (*pair, *suffix))
        controls.append(NotationControl(f"tremolo_{score.score_id}_piano", "tremolo_pair", "measured",
            tuple(e.event_id for e in pair), (), display, upper_voice.voice_id, "below" if display == lower.staff_id else "above",
            strokes=2, performance_policy="NOT_COMPUTED_PERFORMANCE",
            display_policy="paired_tremolo_each_note_shows_combined_duration"))
    if "cross_staff:beam" in targets:
        voice = next(v for v in score.voices if v.role == "cross_staff_motion")
        template = next(e for e in score.events if e.voice_id == voice.voice_id and e.measure_index == measure.number)
        identity = f"beam_{score.score_id}_piano_joint"
        group = [_cell(score, template, Fraction(n, 8), NotatedDuration(8), n, "cross", lower.staff_id if n < 2 else upper.staff_id,
            59 if n < 2 else 67, beam=identity) for n in range(4)]
        suffix, cursor = [], Fraction(1, 2)
        for n, duration in enumerate(_durations(measure.duration - cursor, Fraction(1, 8)), 4):
            suffix.append(_cell(score, template, cursor, duration, n, "cross", upper.staff_id, 67))
            cursor += duration.effective
        score = _replace_bar(score, voice.voice_id, measure.number, (*group, *suffix))
        relations.append(Relation(identity, "beam", tuple(e.event_id for e in group), staff_id=upper.staff_id,
            voice_id=voice.voice_id, value="mixed", beam_levels=(1,) * len(group)))
    if score.musical.notation.joints:
        template = next(e for e in score.events if e.voice_id == bass_voice.voice_id and e.measure_index == measure.number)
        local, cursor = [], Fraction(0)
        for n, duration in enumerate(_durations(measure.duration, Fraction(1, 4))):
            local.append(_cell(score, template, cursor, duration, n, "slur", lower.staff_id, 36))
            cursor += duration.effective
        score = _replace_bar(score, bass_voice.voice_id, measure.number, local)
        first, last = local[0], local[-1]
        relations.append(Relation(f"slur_{score.score_id}_piano_joint", "slur", (first.event_id, last.event_id),
            (first.notes[0].note_id, last.notes[0].note_id), lower.staff_id, bass_voice.voice_id, "below"))
    return replace(score, relations=tuple(relations), notation=replace(score.notation, controls=tuple(controls)))


def _ordinary_tie(score, staff_id=None):
    protected = {i for r in (*score.relations, *score.notation_controls) for i in r.event_ids}
    if staff_id is None:
        _, upper, _ = _piano(score)
        staff_id = upper.staff_id
    event = next((e for e in score.events if e.semantic_staff_id == staff_id and e.notes
        and e.event_id not in protected and not e.beam_group_id and not e.tuplet_group_id
        and e.notated_duration.base <= 32), None)
    if event is None:
        raise ValueError("MUSICAL_TIE_PITCHED_DURATION_REQUIRED")
    duration = replace(event.notated_duration, base=event.notated_duration.base * 2)
    first = replace(event, duration=duration.effective, notated_duration=duration)
    identity = event.event_id + "_continuation"
    second_notes = tuple(replace(note, note_id=identity if event.kind == "note" else f"{identity}_n{n + 1}") for n, note in enumerate(event.notes))
    second = replace(first, event_id=identity, source_event_id=identity, onset=first.onset + first.duration, notes=second_notes)
    events = tuple(item for original in score.events for item in ((first, second) if original == event else (original,)))
    ties = tuple(Relation(f"tie_{identity}_{n + 1}", "tie", (first.event_id, second.event_id),
        (a.note_id, b.note_id), first.semantic_staff_id, first.voice_id) for n, (a, b) in enumerate(zip(first.notes, second.notes)))
    return replace(score, events=events, relations=(*score.relations, *ties))


def add_piano_notation(score, continuity=None):
    notation = score.musical.notation
    if not notation.targets:
        return score
    if score.musical.grammar_plan is None:
        score = _joint_cells(score)
    else:
        from .planned_piano_joint import attach_planned_joint
        score = attach_planned_joint(score)
    planned_tie = (notation.policy_id == "common-pitched-notation-v1" and score.musical.grammar_plan is not None
        and any(r.kind == "tie" for r in score.relations))
    if "relation:tie" in notation.targets and not (continuity or {}).get("tie_at_page_boundary") and not planned_tie:
        score = _ordinary_tie(score)
    part, upper, lower = _piano(score)
    targets = set(notation.targets)
    relations, controls = list(score.relations), list(score.notation_controls)
    if "relation:slur" in targets and not notation.joints:
        voice = next(v for v in score.voices if v.semantic_staff_id == upper.staff_id)
        local = sorted((e for e in score.events if e.notes and e.voice_id == voice.voice_id), key=lambda e: (e.measure_index, e.onset))
        first, last = local[0], local[1]
        relations.append(Relation(f"slur_{score.score_id}_piano_phrase", "slur", (first.event_id, last.event_id),
            (first.notes[0].note_id, last.notes[0].note_id), first.display_staff_id, voice.voice_id, "above"))
    for key, staff, offset in (("ottava:up", upper, "1"), ("ottava:down", lower, "-1")):
        if key in targets and notation.combination_policy is None:
            local = sorted((e for e in score.events if e.notes and e.display_staff_id == staff.staff_id),
                           key=lambda e: (e.measure_index, e.onset, e.voice_id))
            relations.append(Relation(f"ottava_{score.score_id}_piano", "ottava", tuple(e.event_id for e in local),
                staff_id=staff.staff_id, value=offset))
    if "pedal:span" in targets and not (notation.combination_policy is not None and score.musical.pedal_timeline is not None):
        voice = next(v for v in score.voices if v.semantic_staff_id == lower.staff_id)
        local = sorted((e for e in score.events if e.notes and e.voice_id == voice.voice_id), key=lambda e: (e.measure_index, e.onset))
        controls.append(NotationControl(f"pedal_{score.score_id}_piano", "pedal", "span",
            (local[0].event_id, local[-1].event_id), (), lower.staff_id, voice.voice_id,
            placement="below", performance_policy="NOT_COMPUTED_PERFORMANCE"))
    score = replace(score, relations=tuple(relations), notation=replace(score.notation, controls=tuple(controls)))
    if notation.combination_policy is not None:
        from .ottava_display import add_bounded_ottavas
        return add_bounded_ottavas(score)
    return resolve_sounding_pitch(score)


def piano_boundary_tie(score, page_count):
    boundary = len(score.measures) // page_count
    _, upper, _ = _piano(score)
    voice = next(v for v in score.voices if v.semantic_staff_id == upper.staff_id)
    local = sorted((e for e in score.events if e.voice_id == voice.voice_id), key=lambda e: (e.measure_index, e.onset))
    pair = next(((a, b) for a, b in zip(local, local[1:]) if a.measure_index == boundary
        and b.measure_index == boundary + 1 and a.notes and b.notes
        and a.onset + a.duration == score.measures[boundary - 1].duration and b.onset == 0), None)
    if pair is None:
        raise ValueError("MUSICAL_TIE_BOUNDARY_CONFLICTS_WITH_PLANNED_SILENCE")
    left, right = pair
    source = left.notes[0]
    target = next((n for n in right.notes if n.written_pitch == source.written_pitch), right.notes[0])
    note = replace(target, written_pitch=source.written_pitch)
    revised = replace(right, notes=tuple(note if n == target else n for n in right.notes))
    relation = Relation(f"tie_{score.score_id}_piano_page", "tie", (left.event_id, right.event_id),
        (source.note_id, note.note_id), upper.staff_id, voice.voice_id)
    return resolve_sounding_pitch(replace(score, events=tuple(revised if e == right else e for e in score.events),
        relations=(*score.relations, relation)))


def resolve_sounding_pitch(score):
    events = []
    for event in score.events:
        if event.sound_kind == "unpitched":
            events.append(event)
            continue
        context = notation_context(score, event)
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        events.append(replace(event, notes=tuple(replace(n, sounding_midi=n.written_pitch.midi + offset) for n in event.notes)))
    return replace(score, events=tuple(events))
