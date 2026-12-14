"""Typed optional four-note realization attached to the common musical Score."""
from dataclasses import dataclass
from fractions import Fraction
from .music_types import WrittenPitch


@dataclass(frozen=True, slots=True)
class VoicingPolicy:
    policy_id: str
    placement: str
    degree_sets: tuple[tuple[int, ...] | None, ...]
    register_profile: str


@dataclass(frozen=True, slots=True)
class VoicingDegreePitch:
    degree: int
    written_pitch: WrittenPitch
    sounding_midi: int


@dataclass(frozen=True, slots=True)
class VoicingRealization:
    harmony_id: str
    recipe_index: int
    voice_id: str
    measure_index: int
    onset: Fraction
    end: Fraction
    event_id: str
    note_ids: tuple[str, ...]
    close_precursor: tuple[VoicingDegreePitch, ...]
    final_leaves: tuple[VoicingDegreePitch, ...]
    moved_degree: int | None
    candidate_count: int
    compatible_count: int
    retained_count: int


@dataclass(frozen=True, slots=True)
class VoicingPlan:
    policy: VoicingPolicy
    realizations: tuple[VoicingRealization, ...]


def typed_policy(value, harmony=None):
    from score_data_generator.notation.voicing import normalize_policy
    row = normalize_policy(value, harmony)
    return VoicingPolicy(row["policy_id"], row["placement"],
        tuple(None if d is None else tuple(d) for d in row["degree_sets"]), row["register_profile"])
