"""Typed structured chord components attached to the common musical Score."""
from dataclasses import dataclass, field
from fractions import Fraction
from .musical import Harmony


@dataclass(frozen=True, slots=True)
class DegreeOperation:
    operation: str
    degree: int
    alteration: int


@dataclass(frozen=True, slots=True)
class HarmonyRecipe:
    kind: str
    quality: str
    degrees: tuple[DegreeOperation, ...]


@dataclass(frozen=True, slots=True)
class StructuralBassAnchor:
    degree: int
    octave: int | None = field(default=None, metadata={'omit_none': True})
    octave_policy: str | None = field(default=None, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class HarmonyTimelineEvent:
    event_id: str
    measure_index: int
    onset: tuple[int, int]
    duration: tuple[int, int]
    root_degree: int
    root_alter: int
    recipe_ref: int
    bass: StructuralBassAnchor | None


@dataclass(frozen=True, slots=True)
class StructuredHarmonyPolicy:
    policy_id: str
    symbols: tuple[HarmonyRecipe, ...]
    slash_bass: bool
    display: bool
    suffix_convention: str
    events: tuple[HarmonyTimelineEvent, ...] | None = field(default=None, kw_only=True, metadata={'omit_none': True})


@dataclass(frozen=True, slots=True)
class StructuredHarmony(Harmony):
    root_step: str | None
    semantic_policy: str = "structured-harmony-v1"
    harmony_kind: str = "chord"
    degrees: tuple[DegreeOperation, ...] = ()
    suffix_convention: str = "letters"


@dataclass(frozen=True, slots=True)
class StructuredHarmonyPlan:
    policy: StructuredHarmonyPolicy
    harmony_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlannedHarmonyPlan(StructuredHarmonyPlan):
    schedule_policy: str


def typed_plan(value, harmonies, *, planned=False, composable=False):
    from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY, normalize_policy
    row = normalize_policy(value)
    if row["policy_id"] == EXTENSIONS_POLICY and (planned and not composable or any(
            type(harmony) is not StructuredHarmony or harmony.semantic_policy != EXTENSIONS_POLICY
            for harmony in harmonies)):
        raise ValueError("HARMONY_EXTENSIONS_TYPED_PLAN_SCOPE")
    symbols = tuple(HarmonyRecipe(s["kind"], s["quality"], tuple(DegreeOperation(**d)
                    for d in s["degrees"])) for s in row["symbols"])
    policy = StructuredHarmonyPolicy(row["policy_id"], symbols, row["slash_bass"], row["display"], row["suffix_convention"])
    if 'events' in row:
        from dataclasses import replace
        from .wire import _wire_value
        policy = replace(policy, events=tuple(_wire_value(HarmonyTimelineEvent,e,'harmony.timeline') for e in row['events']))
    identities = tuple(h.harmony_id for h in harmonies)
    if planned:
        from score_data_generator.notation.planned_harmony import POLICY
        return PlannedHarmonyPlan(policy, identities, row['policy_id'] if 'events' in row else POLICY)
    return StructuredHarmonyPlan(policy, identities)


def decode_harmonies(value):
    from .wire import _wire_value
    if type(value) is not list or any(type(r) is not dict for r in value):
        raise ValueError("SCORE_HARMONIES_ARRAY_REQUIRED")
    return tuple(_wire_value(StructuredHarmony if "semantic_policy" in row else Harmony,
        row, "score.harmonies") for row in value)
