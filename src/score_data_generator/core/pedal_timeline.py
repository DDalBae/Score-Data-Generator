"""Bounded sustain down/change/up on exact musical time, without notes."""
from dataclasses import dataclass
from fractions import Fraction
from .time_controls import TimeAnchor

from score_data_generator.notation.pedal_policy import POLICY, POLICY_V2, normalize_repedal


@dataclass(frozen=True, slots=True)
class PedalAction:
    control_id: str
    action: str
    anchor: TimeAnchor


@dataclass(frozen=True, slots=True)
class PedalTimeline:
    policy_id: str
    part_id: str
    staff_id: str
    actions: tuple[PedalAction, ...]
    performance_policy: str = "NOT_COMPUTED_SUSTAIN_AUDIO_OR_MIDI"


@dataclass(frozen=True, slots=True)
class AxisPedalAction(PedalAction):
    axis: str
    state: str


@dataclass(frozen=True, slots=True)
class AxisPedalTimeline(PedalTimeline):
    actions: tuple[AxisPedalAction, ...]
    performance_policy: str = "NOT_COMPUTED_PEDAL_RESONANCE_AUDIO_OR_MIDI"


def timeline_for_score(score, request):
    request = normalize_repedal(request, measures=len(score.measures))
    part = next((p for p in score.parts if p.part_id == request["part_id"]),None)
    if part is None or part.instrument_id != "piano":
        raise ValueError("REPEDAL_REQUIRES_PIANO_PART")
    staff = max((s for s in score.staves if s.part_id == part.part_id),key=lambda s:s.number)
    if request["policy_id"] == POLICY_V2:
        return AxisPedalTimeline(POLICY_V2, part.part_id, staff.staff_id, tuple(AxisPedalAction(
            f"pedal_{score.score_id}_{i:03d}", row["action"],
            TimeAnchor(row["measure_index"], Fraction(*row["onset"]), part.part_id, staff.staff_id),
            row["axis"], row["state"]) for i, row in enumerate(request["actions"], 1)))
    return PedalTimeline(POLICY,part.part_id,staff.staff_id,tuple(PedalAction(
        f"pedal_{score.score_id}_{i:03d}",row["action"],
        TimeAnchor(row["measure_index"],Fraction(*row["onset"]),part.part_id,staff.staff_id))
        for i,row in enumerate(request["actions"],1)))


def add_axis_labels(score):
    """Explicit state labels use the existing time-control text carrier."""
    from dataclasses import replace
    from .musical import ScopedTimeControl
    from .metronome import DISPLAY_POLICY
    from score_data_generator.notation.pedal_policy import label_for
    timeline = score.musical.pedal_timeline
    if timeline is None or timeline.policy_id != POLICY_V2:
        return score
    from score_data_generator.notation.meter_timeline import selected as grouped_meter_selected
    policy = getattr(score.musical.grammar_plan, "policy", None)
    explicit = score.musical_notation is not None or grouped_meter_selected(policy) or hasattr(policy, "part_rhythm_plan")
    labels = tuple(ScopedTimeControl(a.control_id + "_label", "expression", label_for(a),
        a.anchor, placement="below", scope="part",
        display_policy=DISPLAY_POLICY if explicit else "native_metrend_quarter_glyph_v1") for a in timeline.actions)
    return replace(score, grouping=replace(score.grouping, time_controls=score.time_controls + labels))
