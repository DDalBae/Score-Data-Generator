"""Typed optional fixed hand/role assignment in the common musical Score."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PianoLayoutPolicy:
    policy_id: str


@dataclass(frozen=True, slots=True)
class RegisterWindowPolicy:
    policy_id: str
    max_center_shift_semitones: int


@dataclass(frozen=True, slots=True)
class RegisterPianoLayoutPolicy(PianoLayoutPolicy):
    register_window: RegisterWindowPolicy


@dataclass(frozen=True, slots=True)
class PianoHandRole:
    role: str
    hand: str
    voice_id: str
    semantic_staff_id: str
    display_staff_id: str


@dataclass(frozen=True, slots=True)
class PianoLayoutPlan:
    policy: PianoLayoutPolicy
    part_id: str
    roles: tuple[PianoHandRole, ...]


def bind_layout(policy, parts, voices):
    typed = (RegisterPianoLayoutPolicy(policy['policy_id'], RegisterWindowPolicy(**policy['register_window']))
        if 'register_window' in policy else PianoLayoutPolicy(**policy))
    return PianoLayoutPlan(typed, parts[0].part_id,
        tuple(PianoHandRole("accompaniment" if v.role == "broken_chord" else v.role,
            "right" if v.role == "melody" else "left", v.voice_id,
            v.semantic_staff_id, v.semantic_staff_id) for v in voices))


def decode_layout(value):
    from dataclasses import replace
    from .wire import _wire_value
    from score_data_generator.notation.piano_layout import normalize_policy
    if type(value) is not dict or type(value.get('policy')) is not dict:
        raise ValueError('PIANO_LAYOUT_PLAN_FIELDS')
    policy = normalize_policy(value['policy'])
    if 'register_window' not in policy:
        return _wire_value(PianoLayoutPlan, value, 'score.piano_layout')
    base = _wire_value(PianoLayoutPlan, {**value, 'policy': {'policy_id': policy['policy_id']}}, 'score.piano_layout')
    return replace(base, policy=_wire_value(RegisterPianoLayoutPolicy, policy, 'score.piano_layout.policy'))
