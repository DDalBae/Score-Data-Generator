"""Typed optional authority for actual chord-member bass occurrences."""
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class HarmonyBassPolicy:
    policy_id: str
    degrees: tuple[int | None, ...]

@dataclass(frozen=True, slots=True)
class HarmonyBassSelection:
    harmony_id: str
    recipe_index: int
    degree: int | None
    selected_step: str | None
    selected_alter: int

@dataclass(frozen=True, slots=True)
class HarmonyBassPlan:
    policy: HarmonyBassPolicy
    selections: tuple[HarmonyBassSelection, ...]

def bind(policy, harmonies, harmony_policy):
    from .wire import json_value
    from score_data_generator.notation.harmony_bass import normalize_policy, selection_rows
    selected = normalize_policy(policy, harmony_policy)
    from score_data_generator.notation.harmony_bass import V2_POLICY
    if selected['policy_id'] == V2_POLICY:
        return HarmonyBassPlanV2(_typed_policy_v2(selected), tuple(
            _typed_row_v2(row) for row in selection_rows(selected,
                [json_value(h) for h in harmonies], harmony_policy)))
    return HarmonyBassPlan(HarmonyBassPolicy(selected['policy_id'], tuple(selected['degrees'])),
        tuple(HarmonyBassSelection(**row) for row in selection_rows(selected,
            [json_value(h) for h in harmonies], harmony_policy)))


@dataclass(frozen=True, slots=True)
class HarmonyBassMemberSelection:
    kind: str
    degree: int


@dataclass(frozen=True, slots=True)
class HarmonyBassNonmemberSelection:
    kind: str
    diatonic_degree: int
    semitones: int


@dataclass(frozen=True, slots=True)
class HarmonyBassPolicyV2:
    policy_id: str
    selections: tuple[HarmonyBassMemberSelection | HarmonyBassNonmemberSelection | None, ...]


@dataclass(frozen=True, slots=True)
class HarmonyBassSelectionV2:
    harmony_id: str
    recipe_index: int
    selection: HarmonyBassMemberSelection | HarmonyBassNonmemberSelection | None
    selected_step: str | None
    selected_alter: int


@dataclass(frozen=True, slots=True)
class HarmonyBassPlanV2:
    policy: HarmonyBassPolicyV2
    selections: tuple[HarmonyBassSelectionV2, ...]


def _typed_selection(value):
    from .wire import _wire_value
    from score_data_generator.notation.harmony_bass import normalize_selection
    selected = normalize_selection(value)
    if selected is None:
        return None
    kind = HarmonyBassMemberSelection if selected['kind'] == 'member_degree' else HarmonyBassNonmemberSelection
    return _wire_value(kind, selected, 'score.harmony_bass.selection')


def _typed_policy_v2(value):
    return HarmonyBassPolicyV2(value['policy_id'], tuple(_typed_selection(s) for s in value['selections']))


def _typed_row_v2(value):
    from .wire import _wire_value
    expected = {'harmony_id', 'recipe_index', 'selection', 'selected_step', 'selected_alter'}
    if type(value) is not dict or set(value) != expected:
        raise ValueError('HARMONY_BASS_V2_SELECTION_ROW_FIELDS')
    return HarmonyBassSelectionV2(
        _wire_value(str, value['harmony_id'], 'score.harmony_bass.harmony_id'),
        _wire_value(int, value['recipe_index'], 'score.harmony_bass.recipe_index'),
        _typed_selection(value['selection']),
        _wire_value(str | None, value['selected_step'], 'score.harmony_bass.selected_step'),
        _wire_value(int, value['selected_alter'], 'score.harmony_bass.selected_alter'))


def decode_plan(value):
    """Dispatch only the additive bass wire; v1 uses its exact old decoder."""
    from .wire import _wire_value
    from score_data_generator.notation.harmony_bass import V2_POLICY, normalize_policy
    if (type(value) is dict and type(value.get('policy')) is dict
            and value['policy'].get('policy_id') == V2_POLICY):
        if set(value) != {'policy', 'selections'} or type(value['selections']) is not list:
            raise ValueError('HARMONY_BASS_V2_PLAN_FIELDS')
        policy = normalize_policy(value['policy'])
        return HarmonyBassPlanV2(_typed_policy_v2(policy), tuple(_typed_row_v2(r) for r in value['selections']))
    return _wire_value(HarmonyBassPlan, value, 'score.harmony_bass')


def validate_typed_plan(plan):
    """Keep v1's exact class guard and explicitly check the v2 discriminator."""
    if type(plan) is HarmonyBassPlan:
        if (type(plan.policy) is not HarmonyBassPolicy
                or type(plan.policy.degrees) is not tuple
                or type(plan.selections) is not tuple
                or any(type(row) is not HarmonyBassSelection for row in plan.selections)):
            raise ValueError('HARMONY_BASS_TYPED_PLAN_REQUIRED')
        return
    if (type(plan) is not HarmonyBassPlanV2 or type(plan.policy) is not HarmonyBassPolicyV2
            or type(plan.policy.selections) is not tuple or type(plan.selections) is not tuple
            or any(type(row) is not HarmonyBassSelectionV2 for row in plan.selections)):
        raise ValueError('HARMONY_BASS_TYPED_PLAN_REQUIRED')
    from .wire import json_value
    from score_data_generator.notation.harmony_bass import V2_POLICY
    if (plan.policy.policy_id != V2_POLICY or any(value is not None and (
            type(value) not in (HarmonyBassMemberSelection, HarmonyBassNonmemberSelection)
            or value.kind != ('member_degree' if type(value) is HarmonyBassMemberSelection else 'nonmember_interval'))
            for value in (*plan.policy.selections, *(row.selection for row in plan.selections)))):
        raise ValueError('HARMONY_BASS_TYPED_PLAN_REQUIRED')
    # Explicit decoding supplies strict primitive and exact key checks as well.
    if decode_plan(json_value(plan)) != plan:
        raise ValueError('HARMONY_BASS_TYPED_PLAN_REQUIRED')
