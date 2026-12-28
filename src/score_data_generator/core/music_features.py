"""Typed opt-in selections and actual ordered component bindings."""
from dataclasses import dataclass, field
from fractions import Fraction
from score_data_generator.notation.piano_hand_presentation import PianoHandLabels
from score_data_generator.notation.fingering_presentation import FingeringDisplay
from score_data_generator.notation.piano_engraving import PianoEngraving
from score_data_generator.notation.adaptive_staff_gap import AdaptiveStaffGap
from .piano_display import PianoDisplaySelection
from score_data_generator.notation.ossia import OssiaDisplay
from score_data_generator.notation.guitar_chart import ChartPresentation


@dataclass(frozen=True, slots=True)
class PhraseDistributionPolicy:
    policy_id: str
    level: str
    variation_seed: int


@dataclass(frozen=True, slots=True)
class PitchMotionVoice:
    part_id: str
    voice_id: str
    behavior: str


@dataclass(frozen=True, slots=True)
class PitchMotionPolicy:
    policy_id: str
    variation_seed: int
    voices: tuple[PitchMotionVoice, ...]


def typed_pitch_motion(value):
    from score_data_generator.notation.pitch_motion import normalize_policy
    row = normalize_policy(value)
    return PitchMotionPolicy(row["policy_id"], row["variation_seed"],
        tuple(PitchMotionVoice(**v) for v in row["voices"]))


@dataclass(frozen=True, slots=True)
class HarmonyResponsePolicy:
    policy_id: str


@dataclass(frozen=True, slots=True)
class TempoTimelinePolicy:
    policy_id: str


@dataclass(frozen=True, slots=True)
class TempoRamp:
    transition_id: str
    start_control_id: str
    end_control_id: str
    marking: str


@dataclass(frozen=True, slots=True)
class AnchoredTempoPolicy(TempoTimelinePolicy):
    law: str
    ramps: tuple[TempoRamp, ...]


@dataclass(frozen=True, slots=True)
class TempoRampV2(TempoRamp):
    law: str


@dataclass(frozen=True, slots=True)
class MetricTempoRelation:
    relation_id: str
    control_id: str
    old_beat_unit: int
    old_beat_dots: int
    new_beat_unit: int
    new_beat_dots: int


@dataclass(frozen=True, slots=True)
class FermataHold:
    hold_id: str
    note_ids: tuple[str, ...]
    extra_seconds: Fraction


@dataclass(frozen=True, slots=True)
class AnchoredTempoPolicyV2(TempoTimelinePolicy):
    ramps: tuple[TempoRampV2, ...]
    metric_relations: tuple[MetricTempoRelation, ...]
    fermata_holds: tuple[FermataHold, ...]


def typed_tempo_policy(value):
    from score_data_generator.notation.tempo_timeline import normalize_policy, CURVE_POLICY
    row = normalize_policy(value)
    if row['policy_id'] == 'anchored-tempo-curve-v2':
        from .wire import _wire_value
        return _wire_value(AnchoredTempoPolicyV2, row, 'tempo_timeline')
    if row['policy_id'] == CURVE_POLICY:
        return AnchoredTempoPolicy(row['policy_id'], row['law'], tuple(TempoRamp(**r) for r in row['ramps']))
    return TempoTimelinePolicy(**row)


def decode_tempo_policy(value):
    from .wire import _wire_value, json_value
    from score_data_generator.notation.tempo_timeline import curve_selected, normalize_policy
    cls = AnchoredTempoPolicyV2 if value.get('policy_id') == 'anchored-tempo-curve-v2' else AnchoredTempoPolicy if curve_selected(value) else TempoTimelinePolicy
    result = _wire_value(cls, value, 'score.tempo_timeline')
    if cls in {AnchoredTempoPolicy, AnchoredTempoPolicyV2} and json_value(result) != normalize_policy(value):
        raise ValueError('TEMPO_TIMELINE_CANONICAL_POLICY')
    return result


@dataclass(frozen=True, slots=True)
class MusicStage:
    stage_id: str
    algorithm: str
    owner: str
    requires: tuple[str, ...]
    produces: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResolvedMusicFeatures:
    stages: tuple[MusicStage, ...]
    binding_sha256: str


@dataclass(frozen=True, slots=True)
class ResolvedPresentation:
    policy_id: str
    selection: str
    harmony_display: bool
    harmony_display_selection: str
    piano_hands: PianoHandLabels | None = field(default=None, metadata={"omit_none": True})
    fingering: FingeringDisplay | None = field(default=None, metadata={"omit_none": True})
    piano_engraving: PianoEngraving | None = field(default=None, metadata={"omit_none": True})
    piano_display: PianoDisplaySelection | None = field(default=None, metadata={"omit_none": True})
    staff_clefs: str | None = field(default=None, metadata={"omit_none": True})
    adaptive_staff_gap: AdaptiveStaffGap | None = field(default=None, metadata={"omit_none": True})
    ossia: OssiaDisplay | None = field(default=None, metadata={"omit_none": True})
    guitar_chart: ChartPresentation | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class MusicCompositionPlan:
    policy_id: str
    music_content_key: str
    source_seed: int
    resolved_music: ResolvedMusicFeatures
    resolved_presentation: ResolvedPresentation
    principal_source_id: str | None = field(default=None, metadata={"omit_none":True})
    principal_music_content_key: str | None = field(default=None, metadata={"omit_none":True})
