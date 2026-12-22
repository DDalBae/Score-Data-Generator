"""Independent synthetic multi-family composition through one common grammar.

Family selection defines instruments, voice roles and display possibilities;
timing, rhythmic cells, harmony, relations, notation state and MEI are shared.
No files, references, historical output or song material are inputs.
"""

from __future__ import annotations
from score_data_generator.core.score import Score
from score_data_generator.core.score_features import ScoreProfile
from dataclasses import replace
from fractions import Fraction
import hashlib, random
from typing import Any
from score_data_generator.composition.general_grammar import chord_pitches, rhythm_cells, rhythm_total, tonal_pitch
from score_data_generator.core.notation import active_state, notation_context
from score_data_generator.core.music_types import (BeamBreak,
    Event,
    Measure,
    Note,
    NotationState,
    Part,
    Relation,
    Staff,
    Voice,
    WrittenPitch)
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.layout import SystemLayout


def _family(family: str):
    if family == "vocal_solo":
        parts = (Part("part_1", "voice_soprano", "Voice", "V.", "vocal"),)
        staves = (Staff("staff_1", "part_1", 1),)
        voices = (Voice("voice_1_1", "staff_1", 1, "vocal_melody"),)
    elif family == "single_staff_melodic":
        parts = (Part("part_1", "oboe", "Oboe", "Ob.", "woodwind"),)
        staves = (Staff("staff_1", "part_1", 1),)
        voices = (Voice("voice_1_1", "staff_1", 1, "melody"),)
    elif family == "piano_grand_staff":
        parts = (Part("part_1", "piano", "Piano", "Pno.", "keyboard"),)
        staves = (Staff("staff_1", "part_1", 1), Staff("staff_2", "part_1", 2))
        voices = (Voice("voice_1_1", "staff_1", 1, "melody", "up"),
            Voice("voice_1_2", "staff_1", 2, "held", "down"),
            Voice("voice_2_1", "staff_2", 1, "bass"))
    elif family == "chamber_score":
        parts = (Part("part_1", "flute", "Flute", "Fl.", "woodwind"),
            Part("part_2", "clarinet_bb", "Clarinet in B-flat", "Cl.", "woodwind", -2, -1),
            Part("part_3", "cello", "Violoncello", "Vc.", "strings"))
        staves = tuple(Staff(f"staff_{i}", f"part_{i}", i) for i in range(1, 4))
        voices = tuple(Voice(f"voice_{i}_1", f"staff_{i}", 1, role)
            for i, role in enumerate(("melody", "counterline", "bass"), 1))
    else:
        raise ValueError("UNSUPPORTED_SCORE_FAMILY:" + family)
    return parts, staves, voices


def _state(score_id, staves, parts, key, scenario):
    result = []
    for staff in staves:
        part = next(item for item in parts if item.part_id == staff.part_id)
        bass = part.instrument_id == "cello" or (part.instrument_id == "piano" and staff.number == 2)
        shape, line = ("F", 4) if bass else ("G", 2)
        fifths = key + (2 if part.instrument_id == "clarinet_bb" else 0)
        initial = NotationState(f"state_{score_id}_s{staff.number}_m001", 1, Fraction(0),
            staff.staff_id, shape, line, fifths, 4, 4,
            part.transposition_semitones, part.transposition_diatonic)
        result.append(initial)
        if scenario == "notation_state":
            changed_clef = ("C", 4) if bass else (("F", 4) if len(staves) < 3 else (shape, line))
            result.append(replace(initial, state_id=f"state_{score_id}_s{staff.number}_m003",
                measure_index=3, clef_shape=changed_clef[0], clef_line=changed_clef[1],
                key_fifths=fifths + 1, meter_count=3))
    return tuple(result)


def _center(state, role):
    reference = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7}[state.clef_shape]
    if role == "held":
        return reference - 4
    if role == "bass":
        return reference - 5
    if role == "counterline":
        return reference + 2
    return reference + 4


def _events(score_id, seed, family, complexity, scenario, measures, voices, states):
    events, relations = [], []
    for voice in voices:
        digest = hashlib.sha256(f"{seed}:music:{voice.voice_id}".encode()).digest()
        rng = random.Random(int.from_bytes(digest[:8], "big"))
        contour = rng.choice((-1, 1))
        for measure in measures:
            state = max((s for s in states if s.staff_id == voice.semantic_staff_id
                and s.measure_index <= measure.number), key=lambda s: s.measure_index)
            cross = scenario == "cross_staff_quintuplet" and family == "piano_grand_staff" and measure.number % 2 == 1
            accidentals = scenario == "notation_state" and measure.number == 1 and voice.role == "melody"
            cells = rhythm_cells(rng, state.meter_count, complexity, voice.role,
                cross_staff=cross, accidental_cycle=accidentals)
            if rhythm_total(cells) != measure.duration:
                raise ValueError("GRAMMAR_CELL_TIMING_MISMATCH")
            onset, ordinal = Fraction(0), 0
            repeated = tonal_pitch(rng, fifths=state.key_fifths, center=_center(state, voice.role),
                ordinal=0, measure=measure.number, strong=True, contour=contour)
            for cell_index, cell in enumerate(cells):
                members = []
                beam_id = f"beam_{score_id}_{voice.voice_id}_m{measure.number:03d}_c{cell_index:02d}" if cell.beam else None
                ratio = cell.durations[0].tuplet_ratio
                tuplet_id = f"tuplet_{score_id}_{voice.voice_id}_m{measure.number:03d}_c{cell_index:02d}" if ratio else None
                for local, duration in enumerate(cell.durations):
                    ordinal += 1
                    identity = f"ev_{score_id}_{voice.voice_id}_m{measure.number:03d}_{ordinal:03d}"
                    display = "staff_2" if cell.cross_staff and local < len(cell.durations) // 2 else voice.semantic_staff_id
                    center = 4 * 7 if cell.cross_staff else _center(state, voice.role)
                    pitch = tonal_pitch(rng, fifths=state.key_fifths, center=center,
                        ordinal=ordinal, measure=measure.number, strong=duration.effective >= Fraction(1, 4), contour=contour)
                    if accidentals:
                        # A generated pitch undergoes repeat/cancellation/reassertion;
                        # this is a notation constraint, not a melody fixture.
                        alter = 1 if local == 0 and cell_index != 2 else 0
                        pitch = replace(repeated, alter=alter)
                    rest = voice.role == "bass" and not cross and cell_index % 4 == 1
                    kind = "rest" if rest else ("chord" if voice.role == "bass" and cell_index % 2 == 0 else "note")
                    pitches = () if rest else chord_pitches(pitch, state.key_fifths) if kind == "chord" else (pitch,)
                    notes = tuple(Note(identity if kind == "note" else f"{identity}_n{n + 1}", p,
                        p.midi + state.transposition_semitones) for n, p in enumerate(pitches))
                    events.append(Event(identity, identity, measure.number, onset, duration.effective,
                        duration, kind, notes, voice.semantic_staff_id, display, voice.voice_id, beam_id, tuplet_id))
                    members.append(identity)
                    onset += duration.effective
                if beam_id:
                    levels = tuple(duration.beam_level for duration in cell.durations)
                    breaks = (BeamBreak(members[len(members) // 2 - 1], 1),) if min(levels) >= 2 and len(members) >= 4 else ()
                    relations.append(Relation(beam_id, "beam", tuple(members), staff_id=voice.semantic_staff_id,
                        voice_id=voice.voice_id, value="mixed" if cell.cross_staff else None, beam_levels=levels, breaks=breaks))
                if tuplet_id:
                    relations.append(Relation(tuplet_id, "tuplet", tuple(members), staff_id=voice.semantic_staff_id,
                        voice_id=voice.voice_id, ratio=ratio))
    return tuple(events), tuple(relations)


def _spanners(score, scenario, per_page):
    primary = [event for event in score.events if event.voice_id == score.voices[0].voice_id and event.notes]
    relations = list(score.relations)
    start, end = primary[0], primary[-1]
    relations.append(Relation(f"slur_{score.score_id}_phrase", "slur", (start.event_id, end.event_id),
        (start.notes[0].note_id, end.notes[0].note_id), start.display_staff_id, start.voice_id, "above"))
    middle = [event for event in primary if event.measure_index == 2]
    if len(middle) >= 2:
        relations.append(Relation(f"hairpin_{score.score_id}", "hairpin", (middle[0].event_id, middle[-1].event_id),
            staff_id=middle[0].display_staff_id, voice_id=middle[0].voice_id, value="cres"))
    relations.append(Relation(f"dynamic_{score.score_id}", "dynamic", (start.event_id,),
        staff_id=start.display_staff_id, voice_id=start.voice_id, value="mf"))
    if scenario == "notation_state":
        spans = [(1, score.staves[0].staff_id, "1"), (2, score.staves[-1].staff_id, "-1")]
        # The same state mechanism exercises combined instrument transposition
        # and octave displacement, rather than testing them only in isolation.
        transposing = {part.part_id for part in score.parts if part.transposition_semitones}
        spans.extend((2, staff.staff_id, "1") for staff in score.staves if staff.part_id in transposing)
        for measure, staff, displacement in spans:
            local = sorted((event for event in score.events if event.display_staff_id == staff
                and event.measure_index == measure and event.notes), key=lambda event: (event.onset, event.voice_id))
            relations.append(Relation(f"ottava_{score.score_id}_{staff}_{measure}", "ottava",
                tuple(event.event_id for event in local), staff_id=staff, value=displacement))
    # The phrase boundary prolongs one generated pitch. It is constructed from
    # new semantic notes, not read from any expected score or song.
    boundary = per_page if scenario == "spanner_cross_page" else 1
    left = next(event for event in reversed(primary) if event.measure_index == boundary)
    right = next(event for event in primary if event.measure_index == boundary + 1)
    if scenario != "notation_state":
        target_note = replace(right.notes[0], written_pitch=left.notes[0].written_pitch,
                              sounding_midi=left.notes[0].sounding_midi)
        updated = replace(right, notes=(target_note,))
        score = replace(score, events=tuple(updated if event.event_id == right.event_id else event for event in score.events))
        relations.append(Relation(f"tie_{score.score_id}_phrase", "tie", (left.event_id, right.event_id),
            (left.notes[0].note_id, target_note.note_id), left.semantic_staff_id, left.voice_id))
    score = replace(score, relations=tuple(relations))
    # Resolve performed pitch only after staff-scoped ottava spans exist.
    resolved = []
    for event in score.events:
        context = notation_context(score, event)
        offset = context["transposition_semitones"] + 12 * context["ottava_octaves"]
        resolved.append(replace(event, notes=tuple(replace(note,
            sounding_midi=note.written_pitch.midi + offset) for note in event.notes)))
    return replace(score, events=tuple(resolved))


from score_data_generator.dataset.validation_session import source_validation_scope

@source_validation_scope()
def compose_general(request: dict[str, Any]) -> tuple[Score, EngravingPlan]:
    """Reconstruct repeated requests only inside the current operation."""
    from score_data_generator.contracts.composition_request import validate_request_fields
    validate_request_fields(request)
    intent = request.get('intent')
    if (type(intent) is dict and intent.get('schema_version') == 'sdg_musical_intent'
            and 'print_page_layout' in request and 'temporal_domain' not in request):
        from score_data_generator.dataset.validation_session import operation_computation_result
        # The presentation planner and the view projector may ask for the
        # identical composition. Cache the complete wire snapshot, never the
        # mutable Score, a score_id alone or a producer verification receipt.
        first = []
        def build():
            score, engraving = _compose_bound(request)
            first.append((score, engraving))
            return [score.as_mapping(), engraving.as_mapping()]
        pair, reused = operation_computation_result(
            'composition.bound_print_request', 'typed-score-and-layout', request, build)
        if not reused:
            return first[0]
        score = Score.from_mapping(pair[0])
        return score, EngravingPlan.from_mapping(pair[1], score)
    return _compose_bound(request)


def _compose_bound(request):
    score, engraving = _compose_general(request)
    from score_data_generator.core.state_display import StateDisplayPolicy
    value = request.get('state_display', {'policy_id': 'changed-axes-state-display-v1'}
        if engraving.layout is not None else None)
    policy = StateDisplayPolicy.from_mapping(value) if value is not None else None
    engraving = replace(engraving, state_display=policy)
    engraving.validate(score)
    return score, engraving


def _compose_general(request: dict[str, Any]) -> tuple[Score, EngravingPlan]:
    if "temporal_domain" in request:
        from .local_time import compose_local_time
        return compose_local_time(request)
    if request.get("intent", {}).get("schema_version") in {'sdg_musical_intent'}:
        from .musical import compose_musical
        return compose_musical(request)
    from .grouped_profiles import GROUPED_FAMILIES
    if request["family"] in GROUPED_FAMILIES:
        from .grouped import compose_grouped
        return compose_grouped(request)
    if request.get("family") in {"drumset", "percussion_single_line"}:
        from score_data_generator.composition.percussion import compose_percussion
        return compose_percussion(request)
    if "intent" in request:
        from score_data_generator.composition.expanded import compose_with_intent
        return compose_with_intent(request)
    family = request["family"]
    complexity = request.get("complexity", "medium")
    scenario = request.get("scenario", "ordinary")
    pages = request.get("page_count", 1)
    if complexity not in {"sparse", "medium", "dense"} or scenario not in {
        "ordinary", "cross_staff_quintuplet", "notation_state", "spanner_cross_page"}:
        raise ValueError("UNSUPPORTED_GENERAL_PROFILE")
    if pages not in {1, 2} or (scenario == "spanner_cross_page" and pages != 2):
        raise ValueError("GENERAL_PAGE_BUDGET")
    if scenario == "cross_staff_quintuplet" and family != "piano_grand_staff":
        raise ValueError("CROSS_STAFF_REQUIRES_PIANO")
    parts, staves, voices = _family(family)
    seed, score_id = request["seed"], request["score_id"]
    if type(seed) is not int or not score_id or not request["input_plan_id"]:
        raise ValueError("INVALID_GENERAL_REQUEST")
    key = random.Random(seed).choice((-1, 0, 1, 2))
    states = _state(score_id, staves, parts, key, scenario)
    per_page = 3 if family == "chamber_score" else 4
    measures = tuple(Measure(f"m_{score_id}_{number:03d}", number,
        Fraction(3 if scenario == "notation_state" and number >= 3 else 4, 4))
        for number in range(1, per_page * pages + 1))
    events, relations = _events(score_id, seed, family, complexity, scenario, measures, voices, states)
    score = Score(score_id, score_id, request["input_plan_id"], seed, family, request["split"],
        parts, staves, voices, measures, events, states, relations, profile=ScoreProfile.POLYPHONIC)
    score = _spanners(score, scenario, per_page)
    engraving = EngravingPlan(score_id, score.semantic_sha256, request.get("font_id", "gootville"),
        request.get("font_family", "Gootville"), tuple(SystemLayout(f"sys_{score_id}_{m.number:03d}",
            m.number, (m.number - 1) // per_page + 1, (m.number,)) for m in measures))
    score.validate()
    engraving.validate(score)
    return score, engraving
