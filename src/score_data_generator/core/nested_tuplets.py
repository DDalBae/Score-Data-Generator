"""Depth-two tuplet declarations; leaf ratios encode total duration scaling.

Printed ratios belong to the explicit parent/child relations, not to a fake
flat 9:4 label. The historical NotatedDuration wire remains unchanged.
"""
from dataclasses import dataclass
from .music_types import NotatedDuration, Relation

POLICY = "nested-tuplet-cells-depth2-v1"
RATIOS = ((3, 2), (5, 4))


def has_nested_tuplets(score):
    """Historical declaration, or actual depth-two groups in a selected view."""
    if type(score) is dict:
        return bool((score.get("grammar_plan") or {}).get("policy", {}).get("nested_tuplet")
            or any(r.get("parent_tuplet_id") is not None or 'logical_leaves' in r for r in score.get("relations", ())))
    return bool(getattr(getattr(getattr(score.musical, "grammar_plan", None), "policy", None), "nested_tuplet", None)
        or any(getattr(r, "parent_tuplet_id", None) is not None or hasattr(r,'logical_leaves') for r in score.relations))


@dataclass(frozen=True, slots=True)
class NestedTupletPolicy:
    policy_id: str
    outer_ratio: tuple[int, int]
    inner_ratio: tuple[int, int]
    inner_slot: int
    pattern: str


@dataclass(frozen=True, slots=True)
class NestedTupletRelation(Relation):
    parent_tuplet_id: str | None = None


@dataclass(frozen=True, slots=True)
class TupletLogicalLeaf:
    logical_leaf_id: str
    notated_duration: NotatedDuration
    rest: bool
    fragment_event_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GlobalTupletRelation(NestedTupletRelation):
    logical_leaves: tuple[TupletLogicalLeaf, ...] = ()


@dataclass(frozen=True, slots=True)
class GlobalBeamRelation(Relation):
    fragment_policy: str = 'source-owned-beam-fragments-v1'


def normalize_nested(value):
    defaults = {"policy_id": POLICY, "outer_ratio": [3, 2], "inner_ratio": [3, 2],
                "inner_slot": 1, "pattern": "notes"}
    if type(value) is not dict or set(value) - set(defaults):
        raise ValueError("NESTED_TUPLET_FIELDS")
    row = {**defaults, **value}
    for key in ("outer_ratio", "inner_ratio"):
        ratio = row[key]
        if (type(ratio) is not list or len(ratio) != 2
                or any(type(n) is not int for n in ratio) or tuple(ratio) not in RATIOS):
            raise ValueError("NESTED_TUPLET_RATIO")
        row[key] = list(ratio)
    if (row["policy_id"] != POLICY or type(row["inner_slot"]) is not int
            or not 0 <= row["inner_slot"] < row["outer_ratio"][0]
            or row["pattern"] not in {"notes", "inner_last_rest"}):
        raise ValueError("NESTED_TUPLET_POLICY")
    return row


def combined_ratio(policy):
    return (policy.outer_ratio[0] * policy.inner_ratio[0],
            policy.outer_ratio[1] * policy.inner_ratio[1])


def nested_durations(policy):
    """Replace one outer unit before event allocation; never edit existing notes."""
    outer_base = 4 * policy.outer_ratio[1]
    inner_base = outer_base * policy.inner_ratio[1]
    result = []
    for slot in range(policy.outer_ratio[0]):
        if slot == policy.inner_slot:
            result.extend(NotatedDuration(inner_base, tuplet_ratio=combined_ratio(policy))
                          for _ in range(policy.inner_ratio[0]))
        else:
            result.append(NotatedDuration(outer_base, tuplet_ratio=policy.outer_ratio))
    return tuple(result)
