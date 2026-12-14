"""Optional phrase and rhythm decisions for the planned tonal grammar."""
from dataclasses import dataclass, field
from fractions import Fraction
from .music_types import NotatedDuration, WrittenPitch
from .mixed_tuplets import MixedTupletPolicy
from .nested_tuplets import NestedTupletPolicy
from .continuity import ContinuityPolicy, ContinuityPhrase
from .part_rhythm import PartRhythmPlan
from score_data_generator.contracts.meter_timeline import GroupedMeterChange, GroupedMeterTimelinePolicy

GRAMMAR_POLICY = "planned-tonal-rhythm-v1"


@dataclass(frozen=True, slots=True)
class GrammarKeyChange:
    measure_index: int
    concert_fifths: int
    mode: str
    minor_policy: str


@dataclass(frozen=True, slots=True)
class ModulationRelation:
    relation_id: str
    kind: str
    key_change_measure: int
    before_harmony: str
    after_harmony: str
    old_degree: int
    new_degree: int
    old_function: str
    new_function: str
    cadence: tuple[str, str]


@dataclass(frozen=True, slots=True)
class TonalContext:
    policy_id: str
    modulations: tuple[ModulationRelation, ...] | None = field(default=None, kw_only=True, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class GrammarPolicy:
    policy_id: str
    style: str
    mode: str
    minor_policy: str
    beat_groups: tuple[int, ...]
    meter_display: str
    rhythm_targets: tuple[str, ...]
    pickup_duration: Fraction | None
    key_changes: tuple[GrammarKeyChange, ...]
    midbar_clef: bool
    tonal_context: TonalContext | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class PartRhythmGrammarPolicy(GrammarPolicy):
    part_rhythm_plan: PartRhythmPlan


@dataclass(frozen=True, slots=True)
class ContinuityGrammarPolicy(GrammarPolicy):
    continuity: ContinuityPolicy


@dataclass(frozen=True, slots=True)
class MeterChange:
    measure_index: int
    meter: tuple[int, int]


@dataclass(frozen=True, slots=True)
class MeterTimelinePolicy:
    policy_id: str
    changes: tuple[MeterChange, ...]


@dataclass(frozen=True, slots=True)
class MeterTimelineGrammarPolicy(GrammarPolicy):
    meter_timeline: MeterTimelinePolicy


@dataclass(frozen=True, slots=True)
class MeterContinuityGrammarPolicy(MeterTimelineGrammarPolicy):
    continuity: ContinuityPolicy


@dataclass(frozen=True, slots=True)
class GroupedMeterTimelineGrammarPolicy(GrammarPolicy):
    meter_timeline: GroupedMeterTimelinePolicy


@dataclass(frozen=True, slots=True)
class GroupedMeterContinuityGrammarPolicy(GroupedMeterTimelineGrammarPolicy):
    continuity: ContinuityPolicy


@dataclass(frozen=True, slots=True)
class TupletPresentation:
    number_format: str
    bracket: str
    beam_subdivision: int


@dataclass(frozen=True, slots=True)
class PresentedGrammarPolicy(GrammarPolicy):
    tuplet_presentation: TupletPresentation


@dataclass(frozen=True, slots=True)
class PhraseVariationSelection:
    policy_id: str
    form: str
    variation_seed: int


@dataclass(frozen=True, slots=True)
class PhraseGrammarPolicy(GrammarPolicy):
    phrase_variation: PhraseVariationSelection


@dataclass(frozen=True, slots=True)
class PhrasePresentedGrammarPolicy(PresentedGrammarPolicy):
    phrase_variation: PhraseVariationSelection


@dataclass(frozen=True, slots=True)
class PhrasePartRhythmGrammarPolicy(PartRhythmGrammarPolicy):
    phrase_variation: PhraseVariationSelection


@dataclass(frozen=True, slots=True)
class ClefChange:
    staff_id: str
    measure_index: int
    onset: tuple[int, int]
    shape: str
    line: int


@dataclass(frozen=True, slots=True)
class AdjacentBarTie:
    voice_id: str
    from_measure: int
    leaf_index: int | None = field(default=None, metadata={'omit_none': True})
    leaf_selection: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class StateContext:
    policy_id: str
    clef_changes: tuple[ClefChange, ...]
    ties: tuple[AdjacentBarTie, ...]


from .metric_rhythm import MetricRhythmPolicy
from .sectional_form import SectionalFormPolicy


@dataclass(frozen=True, slots=True)
class MetricRhythmGrammarPolicy(GroupedMeterTimelineGrammarPolicy):
    metric_rhythm: MetricRhythmPolicy
    tuplet_presentation: TupletPresentation
    state_context: StateContext
    section_form: SectionalFormPolicy | None = field(default=None, kw_only=True, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class MetricContinuityGrammarPolicy(MetricRhythmGrammarPolicy):
    continuity: ContinuityPolicy


@dataclass(frozen=True, slots=True)
class StatePhraseGrammarPolicy(PhraseGrammarPolicy):
    state_context: StateContext


@dataclass(frozen=True, slots=True)
class StatePhrasePresentedGrammarPolicy(PhrasePresentedGrammarPolicy):
    state_context: StateContext


@dataclass(frozen=True, slots=True)
class StatePhrasePartRhythmGrammarPolicy(PhrasePartRhythmGrammarPolicy):
    state_context: StateContext


@dataclass(frozen=True, slots=True)
class StatePartRhythmGrammarPolicy(PartRhythmGrammarPolicy):
    state_context: StateContext


def with_state_context(policy, value):
    """Opt-in subtype keeps every omitted historical wire field unchanged."""
    from .wire import _wire_value
    classes = {PhraseGrammarPolicy: StatePhraseGrammarPolicy,
        PhrasePresentedGrammarPolicy: StatePhrasePresentedGrammarPolicy,
        PhrasePartRhythmGrammarPolicy: StatePhrasePartRhythmGrammarPolicy,
        PartRhythmGrammarPolicy: StatePartRhythmGrammarPolicy}
    if type(policy) not in classes:
        raise ValueError("STATE_CONTEXT_GRAMMAR_TYPE")
    return classes[type(policy)](**{k: getattr(policy, k) for k in type(policy).__dataclass_fields__},
        state_context=_wire_value(StateContext, value, "grammar.state_context"))


@dataclass(frozen=True, slots=True)
class MixedGrammarPolicy(PresentedGrammarPolicy):
    mixed_tuplet: MixedTupletPolicy


@dataclass(frozen=True, slots=True)
class NestedGrammarPolicy(PresentedGrammarPolicy):
    nested_tuplet: NestedTupletPolicy


@dataclass(frozen=True, slots=True)
class GrammarPhrase:
    voice_id: str
    start_measure: int
    end_measure: int
    transform: str
    cadence: str
    motive_degrees: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class GrammarCell:
    voice_id: str
    measure_index: int
    onset: Fraction
    durations: tuple[NotatedDuration, ...]
    event_ids: tuple[str, ...]
    accent: str


@dataclass(frozen=True, slots=True)
class GrammarHarmony:
    harmony_id: str
    degree: int
    function: str


@dataclass(frozen=True, slots=True)
class GrammarPlan:
    policy: GrammarPolicy
    phrase_seed: int
    rhythm_seed: int
    harmony_seed: int
    phrases: tuple[GrammarPhrase, ...]
    cells: tuple[GrammarCell, ...]
    harmonies: tuple[GrammarHarmony, ...]


@dataclass(frozen=True, slots=True)
class ContinuityGrammarPlan(GrammarPlan):
    continuity_phrases: tuple[ContinuityPhrase, ...]


@dataclass(frozen=True, slots=True)
class PlannedExtensionReservation:
    harmony_id: str
    voice_id: str
    measure_index: int
    cell_onset: Fraction
    cell_index: int
    event_onset: Fraction
    degree: int
    event_id: str
    note_id: str
    written_pitch: WrittenPitch
    sounding_midi: int


@dataclass(frozen=True, slots=True)
class PlannedCandidateCount:
    voice_id: str
    measure_index: int
    onset: Fraction
    pool_count: int
    enumerated_count: int
    legal_count: int
    scored_count: int


@dataclass(frozen=True, slots=True)
class PlannedExtensionGrammarPlan(ContinuityGrammarPlan):
    extension_algorithm: str
    extension_reservations: tuple[PlannedExtensionReservation, ...]
    candidate_counts: tuple[PlannedCandidateCount, ...]


@dataclass(frozen=True, slots=True)
class HandCandidateRow:
    voice_id: str
    measure_index: int
    onset: Fraction
    end: Fraction
    role: str
    required_degrees: tuple[int, ...]
    pool_count: int
    enumerated_count: int
    degree_legal_count: int
    local_capacity_count: int
    hand_compatible_count: int
    retained_count: int


@dataclass(frozen=True, slots=True)
class HandAllocation:
    algorithm_id: str
    candidate_rows: tuple[HandCandidateRow, ...]


@dataclass(frozen=True, slots=True)
class RegisterPhraseWindow:
    voice_id: str
    start_measure: int
    end_measure: int
    role: str
    preferred_center: int
    chosen_delta: int
    realized_center: int
    lower: int
    upper: int
    all_rest: bool


@dataclass(frozen=True, slots=True)
class RegisterSearchStatistics:
    pitch_candidate_visits: int
    center_trials: int
    complete_center_vectors: int
    domain_builds: int
    compatibility_checks: int
    conditional_evaluations: int
    domain_cache_hits: int
    failed_state_cache_hits: int
    search_bound: int


@dataclass(frozen=True, slots=True)
class RegisterWindowReceipt:
    policy_id: str
    max_center_shift_semitones: int
    target_policy: str
    phrases: tuple[RegisterPhraseWindow, ...]
    search_statistics: RegisterSearchStatistics


@dataclass(frozen=True, slots=True)
class RegisterHandAllocation(HandAllocation):
    register_window: RegisterWindowReceipt


@dataclass(frozen=True, slots=True)
class HandContinuityGrammarPlan(ContinuityGrammarPlan):
    hand_allocation: HandAllocation


@dataclass(frozen=True, slots=True)
class HandPlannedExtensionGrammarPlan(PlannedExtensionGrammarPlan):
    hand_allocation: HandAllocation


def validate_grammar(score):
    # The portable validator independently reads the same public wire contract;
    # no producer-only assumptions are required to validate moved packages.
    from score_data_generator.dataset.grammar_plan import validate_grammar_source
    expected = ContinuityGrammarPlan if hasattr(score.musical.grammar_plan.policy, "continuity") else GrammarPlan
    if score.musical.composition is not None and isinstance(score.musical.grammar_plan, PlannedExtensionGrammarPlan):
        expected = PlannedExtensionGrammarPlan
    if score.musical.composition is not None and score.musical.piano_layout is not None:
        expected = (HandPlannedExtensionGrammarPlan if isinstance(score.musical.grammar_plan,
            PlannedExtensionGrammarPlan) else HandContinuityGrammarPlan)
    if type(score.musical.grammar_plan) is not expected:
        raise ValueError("GRAMMAR_PLAN_COMPONENT_TYPE")
    validate_grammar_source(score.as_mapping())


def decode_metric_policy(value):
    from dataclasses import replace
    from .wire import _wire_value
    from score_data_generator.notation.sectional_form import selected_v2
    cls = MetricContinuityGrammarPolicy if 'continuity' in value else MetricRhythmGrammarPolicy
    if selected_v2(value):
        from .sectional_form import decode_v2
        result = _wire_value(cls, {k:v for k,v in value.items() if k != 'section_form'}, 'grammar.metric_context')
        return replace(result, section_form=decode_v2(value['section_form']))
    return _wire_value(cls, value, 'grammar.metric_context')


def decode_grammar_plan(value):
    from dataclasses import replace
    from .wire import _wire_value
    if type(value) is not dict or type(value.get("policy")) is not dict:
        raise ValueError("GRAMMAR_PLAN_POLICY_REQUIRED")
    policy = value["policy"]
    if "metric_rhythm" in policy:
        # Parse through the established plan owner after removing only the
        # new context fields, then bind its strict typed grammar subtype.
        extra = {"metric_rhythm", "tuplet_presentation", "state_context", "section_form"}
        base = decode_grammar_plan({**value, "policy": {k: v for k, v in policy.items() if k not in extra}})
        cls = MetricContinuityGrammarPolicy if "continuity" in policy else MetricRhythmGrammarPolicy
        return replace(base, policy=decode_metric_policy(policy))
    if "tonal_context" in policy:
        base = decode_grammar_plan({**value, "policy": {k: v for k, v in policy.items() if k != "tonal_context"}})
        return replace(base, policy=replace(base.policy, tonal_context=_wire_value(TonalContext, policy["tonal_context"], "grammar.tonal_context")))
    if "state_context" in policy:
        base = decode_grammar_plan({**value, "policy": {k: v for k, v in policy.items() if k != "state_context"}})
        return replace(base, policy=with_state_context(base.policy, policy["state_context"]))
    if "phrase_variation" in policy:
        from .part_rhythm import AutomaticPartRhythmPlan, SilentAutomaticPartRhythmPlan
        extra = {"phrase_variation", "part_rhythm_plan", "tuplet_presentation"}
        old = {**value, "policy": {k: v for k, v in policy.items() if k not in extra}}
        base = _wire_value(GrammarPlan, old, "score.grammar_plan")
        plain = {k: getattr(base.policy, k) for k in GrammarPolicy.__dataclass_fields__}
        selection = _wire_value(PhraseVariationSelection, policy["phrase_variation"], "score.grammar_plan.phrase_variation")
        if "part_rhythm_plan" in policy:
            parsed = PhrasePartRhythmGrammarPolicy(**plain, phrase_variation=selection,
                part_rhythm_plan=_wire_value(SilentAutomaticPartRhythmPlan if 'silence_windows' in policy['part_rhythm_plan'] else AutomaticPartRhythmPlan, policy["part_rhythm_plan"], "score.grammar_plan.part_rhythm_plan"))
        elif "tuplet_presentation" in policy:
            parsed = PhrasePresentedGrammarPolicy(**plain, phrase_variation=selection,
                tuplet_presentation=_wire_value(TupletPresentation, policy["tuplet_presentation"], "score.grammar_plan.tuplet_presentation"))
        else:
            parsed = PhraseGrammarPolicy(**plain, phrase_variation=selection)
        if set(policy) != {k for k, f in type(parsed).__dataclass_fields__.items()
                if not (f.metadata.get("omit_none") and getattr(parsed, k) is None)}:
            raise ValueError("PHRASE_GRAMMAR_POLICY_FIELDS")
        return replace(base, policy=parsed)
    if "part_rhythm_plan" in policy:
        old = {**value, "policy": {k: v for k, v in policy.items() if k != "part_rhythm_plan"}}
        plan = _wire_value(GrammarPlan, old, "score.grammar_plan")
        return replace(plan, policy=_wire_value(PartRhythmGrammarPolicy, policy, "score.grammar_plan.policy"))
    if "hand_allocation" in value:
        base = decode_grammar_plan({k: v for k, v in value.items() if k != "hand_allocation"})
        if type(base) not in {ContinuityGrammarPlan, PlannedExtensionGrammarPlan}:
            raise ValueError("HAND_ALLOCATION_GRAMMAR_SCOPE")
        cls = HandPlannedExtensionGrammarPlan if type(base) is PlannedExtensionGrammarPlan else HandContinuityGrammarPlan
        return cls(**{k: getattr(base, k) for k in type(base).__dataclass_fields__},
            hand_allocation=_wire_value(RegisterHandAllocation if type(value['hand_allocation']) is dict
                and 'register_window' in value['hand_allocation'] else HandAllocation,
                value["hand_allocation"], "score.grammar_plan.hand_allocation"))
    if "extension_algorithm" in value:
        extra = {"extension_algorithm", "extension_reservations", "candidate_counts"}
        base = decode_grammar_plan({k: v for k, v in value.items() if k not in extra})
        if type(base) is not ContinuityGrammarPlan or not extra <= set(value):
            raise ValueError("PLANNED_EXTENSION_GRAMMAR_SCOPE")
        return PlannedExtensionGrammarPlan(**{k: getattr(base, k) for k in ContinuityGrammarPlan.__dataclass_fields__},
            extension_algorithm=_wire_value(str, value["extension_algorithm"], "score.grammar_plan.extension_algorithm"),
            extension_reservations=_wire_value(tuple[PlannedExtensionReservation, ...], value["extension_reservations"], "score.grammar_plan.extension_reservations"),
            candidate_counts=_wire_value(tuple[PlannedCandidateCount, ...], value["candidate_counts"], "score.grammar_plan.candidate_counts"))
    if "meter_timeline" in policy and "continuity" not in policy:
        from score_data_generator.notation.meter_timeline import selected
        old = {**value, "policy": {k: v for k, v in policy.items() if k != "meter_timeline"}}
        plan = _wire_value(GrammarPlan, old, "score.grammar_plan")
        cls = GroupedMeterTimelineGrammarPolicy if selected(policy) else MeterTimelineGrammarPolicy
        return replace(plan, policy=_wire_value(cls, policy, "score.grammar_plan.policy"))
    if "continuity" in policy:
        from score_data_generator.notation.meter_timeline import selected
        ordinary = {k: v for k, v in value.items() if k != "continuity_phrases"}
        ordinary["policy"] = {k: v for k, v in policy.items() if k not in {"continuity", "meter_timeline"}}
        plan = _wire_value(GrammarPlan, ordinary, "score.grammar_plan")
        return ContinuityGrammarPlan(**{k: getattr(plan, k) for k in GrammarPlan.__dataclass_fields__ if k != "policy"},
            policy=_wire_value(GroupedMeterContinuityGrammarPolicy if selected(policy) else
                MeterContinuityGrammarPolicy if "meter_timeline" in policy else ContinuityGrammarPolicy,
                policy, "score.grammar_plan.policy"),
            continuity_phrases=_wire_value(tuple[ContinuityPhrase, ...], value.get("continuity_phrases"), "score.grammar_plan.continuity_phrases"))
    if "nested_tuplet" in policy:
        old = {**value, "policy": {k: v for k, v in policy.items() if k not in {"nested_tuplet", "tuplet_presentation"}}}
        plan = _wire_value(GrammarPlan, old, "score.grammar_plan")
        return replace(plan, policy=_wire_value(NestedGrammarPolicy, policy, "score.grammar_plan.policy"))
    if "mixed_tuplet" in policy:
        old = {**value, "policy": {k: v for k, v in policy.items() if k not in {"mixed_tuplet", "tuplet_presentation"}}}
        plan = _wire_value(GrammarPlan, old, "score.grammar_plan")
        return replace(plan, policy=_wire_value(MixedGrammarPolicy, policy, "score.grammar_plan.policy"))
    if "tuplet_presentation" not in policy:
        return _wire_value(GrammarPlan, value, "score.grammar_plan")
    old = {**value, "policy": {k: v for k, v in policy.items() if k != "tuplet_presentation"}}
    plan = _wire_value(GrammarPlan, old, "score.grammar_plan")
    return replace(plan, policy=_wire_value(PresentedGrammarPolicy, policy, "score.grammar_plan.policy"))
