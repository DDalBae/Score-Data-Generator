"""Source-owned bounded section selection, absent from historical wire forms."""
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class FormSection:
    section_id: str
    start_measure: int
    measure_count: int
    function: str
    reference: str | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class SectionalFormPolicy:
    policy_id: str
    variation_seed: int
    sections: tuple[FormSection, ...]


@dataclass(frozen=True, slots=True)
class MotiveReference:
    kind: str
    ref: str


@dataclass(frozen=True, slots=True)
class MotiveOperation:
    kind: str
    steps: int | None = field(default=None, metadata={"omit_none": True})
    axis: int | None = field(default=None, metadata={"omit_none": True})
    index: int | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class FormVoiceV2:
    voice_id: str
    motive_ref: MotiveReference | None
    operations: tuple[MotiveOperation, ...]
    repeat_policy: str | None
    silent_measures: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class FormCadence:
    kind: str
    harmony_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FormSectionV2:
    section_id: str
    start_measure: int
    measure_count: int
    function: str
    voices: tuple[FormVoiceV2, ...]
    cadence: FormCadence


@dataclass(frozen=True, slots=True)
class SectionalFormPolicyV2:
    policy_id: str
    variation_seed: int
    motives: dict[str, tuple[int, ...]]
    sections: tuple[FormSectionV2, ...]


def decode_v2(value) -> SectionalFormPolicyV2:
    """Decode the explicit arm without widening historical dataclass wire rules."""
    from score_data_generator.notation.sectional_form import normalize, V2_POLICY

    value = normalize(value)
    if value['policy_id'] != V2_POLICY:
        raise ValueError('SECTION_FORM_V2_REQUIRED')
    sections = tuple(FormSectionV2(
        section_id=section['section_id'],
        start_measure=section['start_measure'],
        measure_count=section['measure_count'],
        function=section['function'],
        voices=tuple(FormVoiceV2(
            voice_id=voice['voice_id'],
            motive_ref=MotiveReference(**voice['motive_ref']) if voice['motive_ref'] is not None else None,
            operations=tuple(MotiveOperation(**operation) for operation in voice['operations']),
            repeat_policy=voice['repeat_policy'],
            silent_measures=tuple(voice['silent_measures']),
        ) for voice in section['voices']),
        cadence=FormCadence(section['cadence']['kind'], tuple(section['cadence']['harmony_refs'])),
    ) for section in value['sections'])
    return SectionalFormPolicyV2(value['policy_id'], value['variation_seed'],
        {name: tuple(degrees) for name, degrees in value['motives'].items()}, sections)
