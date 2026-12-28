"""Allocate the bounded piano conjunction before any event or identity exists."""
from dataclasses import dataclass, replace
from fractions import Fraction

from score_data_generator.core.music_types import NotatedDuration, Relation
from score_data_generator.core.notation_features import NotationControl
from .general_grammar import Cell


@dataclass(frozen=True, slots=True)
class PianoJointAllocation:
    measure: int
    part_id: str
    upper_staff: str
    lower_staff: str
    tremolo_voice: str
    slur_voice: str
    beam_voice: str | None
    extra_measures: tuple[int, ...] = ()

    def active(self, voice, measure):
        return measure in (self.measure, *self.extra_measures) and voice in {self.tremolo_voice, self.slur_voice, self.beam_voice}

    def cells(self, voice):
        return (Cell((NotatedDuration(8),) * 4, True),) if voice == self.beam_voice else (
            Cell((NotatedDuration(4),) * 2),)

    def display(self, voice, onset):
        if voice == self.tremolo_voice or voice == self.slur_voice or voice == self.beam_voice and onset < Fraction(1, 4):
            return self.lower_staff
        return self.upper_staff

    def center(self, voice, onset):
        return 43 if voice == self.tremolo_voice else 36 if voice == self.slur_voice else (
            59 if onset < Fraction(1, 4) else 67)


def allocate_joint(notation, parts, staves, voices, measures, polyphony):
    """Use the same typed voice and rapid-window decisions before and after emission."""
    if not notation.get("joints"):
        return None
    part = next(p for p in parts if p.instrument_id == "piano")
    upper, lower = sorted((s for s in staves if s.part_id == part.part_id), key=lambda s: s.number)
    if polyphony is not None:
        from score_data_generator.core.polyphony import PolyphonyPlan
        if not isinstance(polyphony, PolyphonyPlan) or polyphony.part_id != part.part_id:
            raise ValueError("POLYPHONY_JOINT_REQUIRES_SUSTAINED_PIANO")
        available = [m.number for m in measures if m.kind == "complete"
                     and not any(w.start_measure <= m.number <= w.end_measure
                                 for w in polyphony.windows)][:4]
        if len(available) < 2:
            raise ValueError("POLYPHONY_JOINT_REQUIRES_TWO_RELIEF_BARS")
        roles = {v.role: v.voice_id for v in polyphony.voice_roles}
        return PianoJointAllocation(available[0], part.part_id, upper.staff_id, lower.staff_id,
            roles["melody"], roles["bass"], roles["arpeggio"] if "cross_staff:beam" in notation.get("targets", ())
            or any("beam" in joint for joint in notation["joints"]) else None, tuple(available[1:]))
    tremolo = next(v for v in voices if v.semantic_staff_id == upper.staff_id and v.role in {"block_chord", "broken_chord"})
    slur = next(v for v in voices if v.semantic_staff_id == lower.staff_id and v.role == "bass")
    beam = next((v for v in voices if v.part_id == part.part_id and v.role == "cross_staff_motion"), None)
    measure = next(m for m in measures if m.kind == "complete")
    return PianoJointAllocation(measure.number, part.part_id, upper.staff_id, lower.staff_id,
        tremolo.voice_id, slur.voice_id, beam.voice_id if beam else None)


def attach_planned_joint(score):
    """Attach controls to the already allocated cells without replacing events."""
    notation = score.musical.notation
    allocation = allocate_joint({"joints": notation.joints, "targets": notation.targets},
                                score.parts, score.staves, score.voices, score.measures,
                                score.musical.polyphony)
    if allocation is None:
        return score
    for measure in (allocation.measure, *allocation.extra_measures):
        score = _attach_at_measure(score, allocation, measure)
    return score


def _attach_at_measure(score, allocation, measure):
    cells = {c.voice_id: c for c in score.musical.grammar_plan.cells
        if c.measure_index == measure and c.onset == 0}
    events = {e.event_id: e for e in score.events}
    pair = [events[i] for i in cells[allocation.tremolo_voice].event_ids]
    bass = [events[i] for i in cells[allocation.slur_voice].event_ids]
    suffix = f"_m{measure:03d}" if score.musical.polyphony is not None else ""
    control = NotationControl(f"tremolo_{score.score_id}_planned_piano{suffix}", "tremolo_pair", "measured",
        tuple(e.event_id for e in pair), (), allocation.lower_staff, allocation.tremolo_voice, "below",
        strokes=2, performance_policy="NOT_COMPUTED_PERFORMANCE",
        display_policy="paired_tremolo_each_note_shows_combined_duration")
    slur = Relation(f"slur_{score.score_id}_planned_piano{suffix}", "slur", (bass[0].event_id, bass[-1].event_id),
        (bass[0].notes[0].note_id, bass[-1].notes[0].note_id), allocation.lower_staff, allocation.slur_voice, "below")
    return replace(score, relations=(*score.relations, slur),
        notation=replace(score.notation, controls=(*score.notation_controls, control)))
