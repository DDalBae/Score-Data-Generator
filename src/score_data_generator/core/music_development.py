"""Typed, pre-event whole-piece purposes and ordered material development."""
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class DevelopmentOperation:
    kind: str
    value: int | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class DevelopmentSection:
    section_id: str
    purpose: str
    reference: str | None
    material_ref: str
    operations: tuple[DevelopmentOperation, ...]
    rhythm_transform: str
    lead_voice: str
    harmonic_activity: int
    tension_proxy: int
    dynamic: str


@dataclass(frozen=True, slots=True)
class DevelopmentBar:
    material_section: str
    material_voice: str
    material_measure: int
    material_activity: str
    rhythm_transform: str
    rhythm_relation: str | None = field(default=None, metadata={'omit_none': True})
    phrase_id: str | None = field(default=None, metadata={'omit_none': True})
    material_phrase_id: str | None = field(default=None, metadata={'omit_none': True})
    rhythm_material_scope: str | None = field(default=None, metadata={'omit_none': True})
    duration_factor: tuple[int, int] | None = field(default=None, metadata={'omit_none': True})
    entry_plan: tuple[str, ...] | None = field(default=None, metadata={'omit_none': True})
    pulse_contour: tuple[int, ...] | None = field(default=None, metadata={'omit_none': True})
    pulse_join: tuple[tuple[int, int], ...] | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class DevelopmentPhrase:
    phrase_id: str
    voice_id: str
    section_id: str
    start_measure: int
    end_measure: int
    minimum_attack_bars: int
    motive_transform: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class FunctionalDialogue:
    section_id: str
    measure_index: int
    mode: str
    donor: str
    responder: str
    responder_role: str
    atom_lengths: tuple[tuple[int, int], ...]
    transformation: str
    response_onset: tuple[int, int]
    release: tuple[int, int]
    arrival_function: str | None = field(default=None, metadata={'omit_none': True})
    contour_operation: str | None = field(default=None, metadata={'omit_none': True})
    answer_atoms: tuple[tuple[int, int], ...] | None = field(default=None, metadata={'omit_none': True})
    donor_onset: tuple[int, int] | None = field(default=None, metadata={'omit_none': True})
    opening_atoms: tuple[tuple[int, int], ...] | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class DevelopmentIntent:
    policy_id: str
    sections: tuple[DevelopmentSection, ...]
    phrases: tuple[DevelopmentPhrase, ...] | None = field(default=None, metadata={'omit_none': True})
    phrase_algorithm: str | None = field(default=None, metadata={'omit_none': True})
    interactions: tuple[FunctionalDialogue, ...] | None = field(default=None, metadata={'omit_none': True})
