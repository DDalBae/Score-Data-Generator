"""Closed declaration for existing pitched state axes and adjacent-bar ties."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
import re

POLICY = "pitched-state-context-v1"


def selected(grammar):
    return type(grammar) is dict and "state_context" in grammar


def require(condition, reason):
    if not condition:
        raise ValueError("STATE_CONTEXT_" + reason)


def normalize(value, *, measure_count=8):
    require(type(measure_count) is int and 4 <= measure_count <= 128, "SOURCE_LENGTH")
    require(type(value) is dict and set(value) == {"policy_id", "clef_changes", "ties"}, "FIELDS")
    require(value["policy_id"] == POLICY, "POLICY")
    clefs, ties = value["clef_changes"], value["ties"]
    require(type(clefs) is list and len(clefs) <= 8 and type(ties) is list and len(ties) <= 4, "COUNTS")
    positions = set()
    for row in clefs:
        require(type(row) is dict and set(row) == {"staff_id", "measure_index", "onset", "shape", "line"}, "CLEF_FIELDS")
        require(type(row["staff_id"]) is str and re.fullmatch(r"staff_[1-4]", row["staff_id"])
            and type(row["measure_index"]) is int and 2 <= row["measure_index"] <= measure_count
            and type(row["line"]) is int and (row["shape"], row["line"]) in {("G", 2), ("F", 4), ("C", 4)}, "CLEF_VALUE")
        onset = row["onset"]
        require(type(onset) is list and len(onset) == 2 and all(type(n) is int for n in onset)
            and 0 <= onset[0] and onset[1] > 0, "CLEF_ONSET")
        q = Fraction(*onset)
        require([q.numerator, q.denominator] == onset and q < 1, "CLEF_ONSET_CANONICAL")
        key = row["staff_id"], row["measure_index"], q
        require(key not in positions, "DUPLICATE_CLEF")
        positions.add(key)
    require(all(n <= 2 for n in Counter(r["staff_id"] for r in clefs).values()), "CLEF_STAFF_CAP")
    boundaries = set()
    for row in ties:
        fields = {'voice_id', 'from_measure'}
        require(type(row) is dict and set(row) in (fields | {'leaf_index'}, fields | {'leaf_selection'}), 'TIE_FIELDS')
        require(type(row['voice_id']) is str and re.fullmatch(r'voice_[1-4]_[1-4a-z_]+', row['voice_id'])
            and type(row['from_measure']) is int and 1 <= row['from_measure'] < measure_count, 'TIE_VALUE')
        if 'leaf_selection' in row:
            from .guitar_surface import LEAF_POLICY
            require(row['leaf_selection'] == LEAF_POLICY, 'TIE_SELECTION')
        else:
            require(type(row['leaf_index']) is int and 0 <= row['leaf_index'] < 5, 'TIE_VALUE')
        key = row["voice_id"], row["from_measure"]
        require(key not in boundaries, "DUPLICATE_TIE")
        boundaries.add(key)
    return {"policy_id": POLICY,
        "clef_changes": sorted(deepcopy(clefs), key=lambda r: (r["staff_id"], r["measure_index"], Fraction(*r["onset"]))),
        "ties": sorted(deepcopy(ties), key=lambda r: (r["voice_id"], r["from_measure"]))}


def grammar_scope(grammar, *, family=None, meter=None, measures=None, fifths=None, phrase_distribution=None):
    value = normalize(grammar["state_context"])
    if phrase_distribution is not None:
        from .phrase_distribution import normalize_policy
        normalize_policy(phrase_distribution)
        require(family in {None, "ensemble_score_bounded"}, "DISTRIBUTION_FAMILY")
    require(family in {None, "piano_grand_staff", "ensemble_score_bounded"}
        and (meter is None or tuple(meter) in {(3, 4), (4, 4), (6, 8)})
        and measures in {None, 8} and fifths in ({None, -2, -1, 0, 1, 2} if phrase_distribution is not None else {None, 0}), "FRAME")
    require(grammar.get("mode", "major") == "major" and grammar.get("minor_policy", "natural") == "natural"
        and grammar.get("pickup_duration") is None and not grammar.get("midbar_clef")
        and not set(grammar).intersection({"continuity", "meter_timeline", "mixed_tuplet", "nested_tuplet"})
        and "relation:tie" not in grammar.get("rhythm_targets", []), "GRAMMAR_CONFLICT")
    require("phrase_variation" in grammar or "part_rhythm_plan" in grammar, "PLANNED_CONTEXT_REQUIRED")
    for row in grammar.get("key_changes", []):
        require(type(row) is dict and type(row.get("concert_fifths")) is int
            and -2 <= row["concert_fifths"] <= 2 and row.get("mode", "major") == "major"
            and row.get("minor_policy", "natural") == "natural", "KEY_BOUNDS")
    return value
