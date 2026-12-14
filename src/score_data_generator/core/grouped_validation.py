"""Additional bounded topology/time/voice-lyric checks, after common music gates."""
import re
from score_data_generator.core.score_features import GROUPED_CAPABILITIES
from score_data_generator.core.event_types import PitchedEvent, MeasureRest, UnpitchedEvent, RhythmOnlyEvent
from score_data_generator.notation.instrument_registry import MAX_ENSEMBLE_PARTS


def validate_grouped_additions(score):
    musical = score.profile.is_musical
    instrumentation = score.musical.instrumentation if musical else None
    limit = MAX_ENSEMBLE_PARTS if instrumentation and instrumentation.range_profile else 8
    if (score.score_kind != "grouped_score" or score.notation_capabilities != GROUPED_CAPABILITIES
            or not (1 if musical else 2) <= len(score.parts) <= limit or not (1 if musical else 3) <= len(score.staves) <= limit):
        raise ValueError("UNSUPPORTED_GROUPED_SCORE_CAPABILITY")
    if musical and score.view_projection is None:
        expected = {"lead_sheet": (1, 1), "piano_vocal": (2, 3), "choir_satb_open": (4, 4)}.get(score.family)
        if expected is not None and (len(score.parts), len(score.staves)) != expected:
            raise ValueError("MUSICAL_FAMILY_TOPOLOGY_MISMATCH")
        if score.family == "ensemble_score_bounded" and score.musical.instrumentation is None and (len(score.parts) not in {6, 7, 8} or len(score.staves) != len(score.parts)):
            raise ValueError("MUSICAL_FAMILY_TOPOLOGY_MISMATCH")
    parts = {p.part_id: p for p in score.parts}
    staves = {s.staff_id: s for s in score.staves}
    for event in score.events:
        expected = RhythmOnlyEvent if event.kind == 'rhythm' and score.rhythm_slash is not None else MeasureRest if event.kind == "mrest" else UnpitchedEvent if event.sound_kind == "unpitched" else PitchedEvent
        if type(event) is not expected:
            raise ValueError("GROUPED_EVENT_TYPED_DISPOSITION")
        if event.kind == "mrest" and event.silence_scope != "one_complete_voice_measure":
            raise ValueError("INVALID_CONTEXTUAL_SILENCE_SCOPE")
        if event.sound_kind == "unpitched" and any(r.kind in {"tie", "slur", "ottava"}
                and event.event_id in r.event_ids for r in score.relations):
            raise ValueError("UNSUPPORTED_UNPITCHED_PITCH_RELATION")
    ids = {e.event_id for e in score.events} | {r.relation_id for r in score.relations}
    ids |= {c.control_id for c in score.notation_controls} | {s.state_id for s in score.state_timeline}
    ids |= {n.note_id for e in score.events for n in e.notes} | {m.measure_id for m in score.measures}
    ids |= {g.group_id for g in score.grace_groups} | {n.note_id for g in score.grace_groups for n in g.notes}
    ids |= {m.mark_id for m in score.navigation.marks} | {r.repeat_id for r in score.navigation.repeats} | {e.ending_id for e in score.navigation.endings}
    extra = [g.group_id for g in score.staff_groups] + [c.control_id for c in score.time_controls]
    if len(extra) != len(set(extra)) or ids & set(extra):
        raise ValueError("GROUPED_SOURCE_ID_COLLISION")
    for control in score.time_controls:
        from .musical import AnchoredTempoControl, MetricTempoControl
        from score_data_generator.notation.tempo_timeline import CURVE_POLICY
        anchored = (score.musical is not None and score.musical.tempo_timeline is not None
            and score.musical.tempo_timeline.policy_id in {CURVE_POLICY,'anchored-tempo-curve-v2'} and type(control) in {AnchoredTempoControl,MetricTempoControl})
        anchor = control.anchor
        measure = next((m for m in score.measures if m.number == anchor.measure_index), None)
        if (anchor.kind != "musical_time" or type(anchor.measure_index) is not int or measure is None or not 0 <= anchor.onset < measure.duration
                or anchor.staff_id not in staves or anchor.part_id not in parts
                or staves[anchor.staff_id].part_id != anchor.part_id):
            raise ValueError("TIME_CONTROL_ANCHOR_OWNER")
        from score_data_generator.notation.pedal_policy import is_axis_label
        pedal_label = is_axis_label(control, getattr(score.musical, "pedal_timeline", None))
        if (control.kind not in {"tempo", "expression", "rehearsal"} or control.placement not in {"above", "below"}
                or not pedal_label and not re.fullmatch(r"[A-Za-z0-9 .-]{0,40}" if anchored else r"[A-Za-z0-9 .-]{1,40}", control.text)
                or control.performance_policy != "NOT_COMPUTED_EXPRESSIVE_TIMING"):
            raise ValueError("UNSUPPORTED_MUSICAL_TIME_CONTROL")
        if control.metronome_quarter_bpm is not None and (control.kind != "tempo"
                or type(control.metronome_quarter_bpm) is not int or not 40 <= control.metronome_quarter_bpm <= 200):
            raise ValueError("INVALID_METRONOME_CONTROL")
