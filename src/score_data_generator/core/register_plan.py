"""Typed optional register selection and the pre-event resolved windows."""
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class RegisterRegion:
    start_measure: int
    end_measure: int
    band: str
    width: int


@dataclass(frozen=True, slots=True)
class RegisterVoice:
    part_id: str
    voice_id: str
    written_range: tuple[int, int]
    regions: tuple[RegisterRegion, ...]


@dataclass(frozen=True, slots=True)
class RegisterPolicy:
    policy_id: str
    range_profile: str
    register_seed: int
    voices: tuple[RegisterVoice, ...]


@dataclass(frozen=True, slots=True)
class RegisterWindow:
    part_id: str
    voice_id: str
    start_measure: int
    end_measure: int
    written_min: int
    written_max: int
    sounding_min: int
    sounding_max: int
    center_midi: int


@dataclass(frozen=True, slots=True)
class RegisterCandidateSelection:
    """Bounded register choice, without claiming joint pitch optimality."""
    algorithm: str
    candidate_count: int
    selected_index: int


@dataclass(frozen=True, slots=True)
class RegisterRoleOwner:
    voice_id: str
    part_id: str
    role: str


@dataclass(frozen=True, slots=True)
class RegisterTimedCell:
    voice_id: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    rest: bool


@dataclass(frozen=True, slots=True)
class RegisterJointContext:
    """Timed material, independently bound to actual source events."""
    algorithm: str
    owners: tuple[RegisterRoleOwner, ...]
    cells: tuple[RegisterTimedCell, ...]


@dataclass(frozen=True, slots=True)
class RegisterPlan:
    policy: RegisterPolicy
    windows: tuple[RegisterWindow, ...]
    candidate_selection: RegisterCandidateSelection | None = field(
        default=None, metadata={'omit_none': True})
    joint_context: RegisterJointContext | None = field(
        default=None, metadata={'omit_none': True})
