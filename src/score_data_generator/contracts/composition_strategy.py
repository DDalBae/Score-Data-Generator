"""Runtime-neutral typed line/contact and sonority decision contract."""
from dataclasses import dataclass, field, fields, is_dataclass
from .meter_timeline import GroupedMeterTimelinePolicy
from .instrument_resources import InstrumentResource
from fractions import Fraction




@dataclass(frozen=True, slots=True)
class StrategyLine:
    voice_id: str
    sounding_min: int
    sounding_max: int
    center: int
    entry_delay: Fraction
    material: tuple[int, ...]
    allowed_pitches: tuple[int, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyContact:
    measure_index: int
    onset: Fraction
    sounding_pitches: tuple[int, ...]
    # The joint sonority is complete at onset. Players may already be holding
    # their note. Both tuples are always in original, not leadership, order.
    entry_onsets: tuple[Fraction, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    reference_voice: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyField:
    start_measure: int
    end_measure: int
    pitch_classes: tuple[int, ...]
    operation: str
    resting_line: int | None




def plan_mapping(value):
    """Exact JSON values, available to a consumer without importing Score."""
    if is_dataclass(value):
        return {f.name:plan_mapping(getattr(value,f.name)) for f in fields(value)
            if not (f.metadata.get("omit_none") and getattr(value,f.name) is None)}
    if isinstance(value,Fraction):return dict(numerator=value.numerator,denominator=value.denominator)
    if isinstance(value,tuple):return [plan_mapping(v) for v in value]
    return value


@dataclass(frozen=True, slots=True)
class StrategyKeyChange:
    measure_index: int
    concert_fifths: int
    mode: str
    minor_policy: str


@dataclass(frozen=True, slots=True)
class StrategyTonalContext:
    mode: str
    minor_policy: str
    key_changes: tuple[StrategyKeyChange, ...]


@dataclass(frozen=True, slots=True)
class ProceduralStrategySelection:
    policy_id: str
    strategy: str
    beat_groups: tuple[int, ...]
    difficulty: str
    form: str
    meter_timeline: GroupedMeterTimelinePolicy | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    meter_timeline_auto: bool | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    tuplet: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    instrumental_polyphony: bool | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    section_strategy_pattern: tuple[str, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    shared_resources: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    technique_state_plan: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    tonal_context: StrategyTonalContext | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    selection_mode: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    phrase_interaction: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    surface_policy: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    development_scope: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategySection:
    section_id: str
    start_measure: int
    end_measure: int
    function: str
    reference: int | None
    transformation: str
    pitch_authority: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyWindow:
    voice_id: str
    start_measure: int
    end_measure: int
    role: str
    center: int
    material: tuple[int, ...]
    activity: str
    rhythm_unit: int
    silent_measure: int | None
    material_voice_id: str


@dataclass(frozen=True, slots=True)
class StrategyInteraction:
    section_id: str
    leader_voice_id: str
    response_voice_id: str | None
    call_measure: int
    response_measure: int | None
    contact_measure: int
    call_placement_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    response_placement_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    return_placement_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    timing_kind: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    arrival_function: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyMotifAtom:
    duration: Fraction
    rank_offset: int | None
    emphasis: bool


@dataclass(frozen=True, slots=True)
class StrategyMaterialOrigin:
    material_id: str
    start_atom: int
    stop_atom: int


@dataclass(frozen=True, slots=True)
class StrategyMaterialOperation:
    kind: str
    argument: int = 0


@dataclass(frozen=True, slots=True)
class StrategyMaterial:
    material_id: str
    section_id: str
    origins: tuple[StrategyMaterialOrigin, ...]
    operations: tuple[StrategyMaterialOperation, ...]
    atoms: tuple[StrategyMotifAtom, ...]


@dataclass(frozen=True, slots=True)
class StrategyAnswerEnding:
    penultimate_duration: Fraction
    terminal_duration: Fraction
    terminal_rank_shift: int


@dataclass(frozen=True, slots=True)
class StrategyPlacement:
    placement_id: str
    material_id: str
    voice_id: str
    measure_index: int
    onset: Fraction
    anchor_rank: int
    carrier: str = 'highest_sounding_leaf'
    contour_transform: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    final_duration: Fraction | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    answer_ending: StrategyAnswerEnding | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyEpisodeMember:
    measure_index: int
    onset: Fraction
    surface_pitch: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    surface_kind: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyPitchEpisode:
    """Finite exact pitch contour; the existing rhythm slots own its time."""
    episode_id: str
    voice_id: str
    section_id: str
    relation: str
    material_id: str | None
    source_episode_id: str | None
    atom_indices: tuple[int, ...]
    operation: str
    rank_offsets: tuple[int, ...]
    anchor_rank: int
    members: tuple[StrategyEpisodeMember, ...]
    selection_law: str


@dataclass(frozen=True, slots=True)
class StrategySectionTarget:
    section_id: str
    activity: str
    vertical_mode: str
    interaction_mode: str
    min_fresh_attacks: int
    min_rest_duration: Fraction


@dataclass(frozen=True, slots=True)
class StrategyRhythmSlot:
    voice_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    rest: bool
    placement_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    atom_index: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    required_pitch_class: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    tuplet_ratio: tuple[int, int] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    tuplet_group: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    notated_base: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    required_sounding_pitch: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    source_voice_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyEnsembleRule:
    voice_id: str
    measure_index: int
    mode: str
    source_voice_id: str | None
    rest_intervals: tuple[tuple[Fraction, Fraction], ...]


@dataclass(frozen=True, slots=True)
class StrategyHarmony:
    section_id: str
    measure_index: int
    duration: Fraction
    degree: int
    function: str
    pitch_classes: tuple[int, ...]
    root_step: str
    root_alter: int
    quality: str
    onset: Fraction = field(default=Fraction(0), kw_only=True)
    concert_fifths: int = field(default=0, kw_only=True)
    mode: str = field(default='major', kw_only=True)
    minor_policy: str = field(default='natural', kw_only=True)


@dataclass(frozen=True, slots=True)
class StrategyBoundary:
    boundary_id: str
    left_section: str
    right_section: str
    left_authority: str
    right_authority: str
    voice_id: str
    part_id: str
    instrument_id: str
    preparation_measure: int
    preparation_onset: Fraction
    measure_index: int
    unit: Fraction
    kind: str
    preparation_pitch: int
    arrival_pitch: int
    resolution_pitch: int
    expected_arrival_pitch_class: int
    meter_count: int
    meter_unit: int
    beat_groups: tuple[int, ...]
    material_reference: str
    preparation_pitch_class: int = field(default=0, kw_only=True)
    resolution_step: int = field(default=0, kw_only=True)
    concert_fifths: int = field(default=0, kw_only=True)
    mode: str = field(default='major', kw_only=True)
    minor_policy: str = field(default='natural', kw_only=True)
    source_voice_id: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class StrategyRange:
    written_min: int
    written_max: int
    sounding_min: int
    sounding_max: int


@dataclass(frozen=True, slots=True)
class StrategyPartContext:
    part_id: str
    instrument_id: str
    sound_kind: str
    transposition_semitones: int
    transposition_diatonic: int
    declared_range: StrategyRange | None


@dataclass(frozen=True, slots=True)
class StrategyVoiceContext:
    voice_id: str
    part_id: str
    semantic_staff_id: str
    role: str


@dataclass(frozen=True, slots=True)
class StrategyTopology:
    parts: tuple[StrategyPartContext, ...]
    voices: tuple[StrategyVoiceContext, ...]


@dataclass(frozen=True, slots=True)
class StrategyRhythmWindow:
    voice_id: str
    start_measure: int
    end_measure: int
    activity: str
    rhythm_unit: int
    silent_measure: int | None


@dataclass(frozen=True, slots=True)
class StrategyPercussionAttack:
    instrument_id: str


@dataclass(frozen=True, slots=True)
class ProceduralStrategyPlan:
    selection: ProceduralStrategySelection
    algorithm: str
    component_seed: int
    lines: tuple[StrategyLine, ...]
    contacts: tuple[StrategyContact, ...]
    fields: tuple[StrategyField, ...]
    closure: str
    meter_count: int
    meter_unit: int
    sections: tuple[StrategySection, ...]
    windows: tuple[StrategyWindow, ...]
    chord_voices: tuple[str, ...]
    interactions: tuple[StrategyInteraction, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    rhythm_windows: tuple[StrategyRhythmWindow, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    meter_timeline: GroupedMeterTimelinePolicy | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    materials: tuple[StrategyMaterial, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    placements: tuple[StrategyPlacement, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    section_targets: tuple[StrategySectionTarget, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    rhythm_slots: tuple[StrategyRhythmSlot, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    topology: StrategyTopology | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    instrument_resources: tuple[InstrumentResource, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    concert_fifths: int | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    harmonic_intervals: tuple[StrategyHarmony, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    boundaries: tuple[StrategyBoundary, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    ensemble_rules: tuple[StrategyEnsembleRule, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    field_intent: str | None = field(default=None, kw_only=True, metadata={"omit_none": True})
    episodes: tuple[StrategyPitchEpisode, ...] | None = field(default=None, kw_only=True, metadata={"omit_none": True})
