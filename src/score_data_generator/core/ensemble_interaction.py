"""Typed pre-event quartet plan, realized bindings and source projection."""
from dataclasses import dataclass, replace
from fractions import Fraction

from .music_types import WrittenPitch
from score_data_generator.notation.ensemble_interaction import InteractionPolicy, ALGORITHM


@dataclass(frozen=True, slots=True)
class InteractionCell:
    part_id: str
    staff_id: str
    voice_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    role: str
    kind: str
    event_id: str
    note_id: str | None
    written_pitch: WrittenPitch | None
    sounding_midi: int | None


@dataclass(frozen=True, slots=True)
class CouplingBinding:
    coupling_id: str
    leader_event_id: str
    leader_note_id: str
    follower_event_id: str
    follower_note_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction


@dataclass(frozen=True, slots=True)
class CrossingWitness:
    window_id: str
    upper_event_id: str
    lower_event_id: str
    start_measure: int
    start_onset: Fraction
    duration: Fraction
    upper_midi: int
    lower_midi: int


@dataclass(frozen=True, slots=True)
class InteractionProjection:
    source_score_id: str
    source_semantic_sha256: str
    source_plan_sha256: str
    selected_part_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EnsembleInteractionPlan:
    policy: InteractionPolicy
    source_seed: int
    algorithm_id: str
    cells: tuple[InteractionCell, ...]
    coupling_bindings: tuple[CouplingBinding, ...]
    crossing_witnesses: tuple[CrossingWitness, ...]
    projection: InteractionProjection | None
    max_candidates_observed: int
    max_beam_observed: int
    max_step_expansions: int


def project_feature(feature, source_score_id, source_semantic_sha256, selected_part_ids):
    """Retain owned cells; source ensemble relations have explicit full-source authority."""
    from score_data_generator.contracts import canonical_sha256
    from .wire import json_value
    if type(feature) is not EnsembleInteractionPlan or feature.projection is not None:
        raise ValueError("ENSEMBLE_INTERACTION_PROJECTION_SOURCE")
    selected = tuple(selected_part_ids)
    if len(selected) != 1 or selected[0] not in {cell.part_id for cell in feature.cells}:
        raise ValueError("ENSEMBLE_INTERACTION_PROJECTION_PART")
    return replace(feature, cells=tuple(cell for cell in feature.cells if cell.part_id in selected),
        coupling_bindings=(), crossing_witnesses=(), projection=InteractionProjection(
            source_score_id, source_semantic_sha256, canonical_sha256(json_value(feature)), selected))


def validate_interaction(score):
    """Typed construction gate followed by independent portable semantic checks."""
    feature = score.musical.ensemble_interaction
    if type(feature) is not EnsembleInteractionPlan or feature.algorithm_id != ALGORITHM:
        raise ValueError("ENSEMBLE_INTERACTION_TYPED_PLAN")
    from score_data_generator.notation.ensemble_interaction import typed_policy, raw_policy
    if type(feature.policy) is not InteractionPolicy or feature.policy != typed_policy(raw_policy(feature.policy)):
        raise ValueError("ENSEMBLE_INTERACTION_TYPED_POLICY")
    from score_data_generator.dataset.ensemble_interaction import validate_interaction_source
    return validate_interaction_source(score.as_mapping())
