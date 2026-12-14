"""Independent exact bounds for unequal-duration cells on the wire."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio


def mixed_policy(policy):
    value = policy.get("mixed_tuplet")
    if value is None:
        return None
    require(type(value) is dict and set(value) == {"policy_id", "span", "pattern"}
        and value["policy_id"] == "mixed-duration-tuplet-cells-v1"
        and value["pattern"] in {"long_short", "long_short_rest"}, "MIXED_TUPLET_POLICY")
    span = _ratio(value["span"])
    require(span in {Fraction(1, 8), Fraction(1, 4), Fraction(1, 2)}, "MIXED_TUPLET_SPAN")
    display = policy.get("tuplet_presentation")
    require(type(display) is dict and display.get("bracket") == "visible"
        and display.get("beam_subdivision") == 0, "MIXED_TUPLET_PRESENTATION")
    return value


def validate_mixed_group(policy, ratio, rows):
    value = mixed_policy(policy)
    span = _ratio(value["span"])
    unit = Fraction(ratio[1], 1)/span
    require(unit.denominator == 1 and unit in {4, 8, 16, 32, 64}
        and len(rows) == ratio[0]-1, "MIXED_TUPLET_MEMBER_COUNT")
    base = int(unit)
    cursor = _ratio(rows[0]["onset"])
    for index, row in enumerate(rows):
        n = {"base": base//2 if index == 0 else base, "dots": 0, "tuplet_ratio": ratio}
        effective = Fraction(1, n["base"])*Fraction(ratio[1], ratio[0])
        rest = value["pattern"] == "long_short_rest" and index == len(rows)-1
        require(row["notated_duration"] == n and _ratio(row["onset"]) == cursor
            and _ratio(row["duration"]) == effective and row["beam_group_id"] is None
            and ((row["kind"] == "rest" and not row["notes"]) if rest else
                 (row["kind"] in {"note", "chord"} and bool(row["notes"]))), "MIXED_TUPLET_MEMBER_TIME_KIND")
        cursor += effective
    require(cursor-_ratio(rows[0]["onset"]) == span, "MIXED_TUPLET_EXACT_SPAN")
