"""Bounded unequal-duration tuplet cells, not arbitrary nested groups."""
from dataclasses import dataclass
from fractions import Fraction
from .music_types import NotatedDuration

POLICY = "mixed-duration-tuplet-cells-v1"


@dataclass(frozen=True, slots=True)
class MixedTupletPolicy:
    policy_id: str
    span: Fraction
    pattern: str


def normalize_mixed(value):
    if type(value) is not dict or set(value)-{"policy_id", "span", "pattern"}:
        raise ValueError("MIXED_TUPLET_FIELDS")
    row = {"policy_id": POLICY, "span": [1, 4], "pattern": "long_short_rest", **value}
    if row["policy_id"] != POLICY or row["pattern"] not in {"long_short", "long_short_rest"}:
        raise ValueError("MIXED_TUPLET_POLICY")
    span = row["span"]
    if (type(span) is not list or len(span) != 2 or any(type(n) is not int for n in span)
            or span[1] <= 0 or Fraction(*span) not in {Fraction(1, 8), Fraction(1, 4), Fraction(1, 2)}):
        raise ValueError("MIXED_TUPLET_SPAN")
    duration = Fraction(*span)
    return {**row, "span": [duration.numerator, duration.denominator]}


def mixed_durations(ratio, policy):
    # One double-length member replaces two equal units. Member cardinality
    # is thus p-1, but the notated sum still has p units scaled by q/p.
    base = Fraction(ratio[1], 1) / policy.span
    if base.denominator != 1 or base not in {4, 8, 16, 32, 64}:
        raise ValueError("MIXED_TUPLET_BASE")
    base = int(base)
    return (NotatedDuration(base//2, tuplet_ratio=ratio), *(
        NotatedDuration(base, tuplet_ratio=ratio) for _ in range(ratio[0]-2)))
