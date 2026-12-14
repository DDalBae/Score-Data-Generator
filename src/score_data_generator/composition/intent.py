"""Small explicit generation constraints; no resource or expected-output reads."""
from __future__ import annotations
from fractions import Fraction
from score_data_generator.core.wire import rational

METERS = ((2, 4), (3, 4), (4, 4), (2, 2), (3, 8), (6, 8), (9, 8), (12, 8), (5, 8), (7, 8))
NONCONTROL_TARGETS = frozenset({"rhythm:tuplet_3_2", "rhythm:tuplet_5_4", "rhythm:tuplet_6_4",
    "rhythm:dots_2", "rhythm:syncopation", "grace:before", "accidental:double_sharp",
    "accidental:double_flat", "accidental:cautionary", "state:key_change", "state:midbar_clef",
    "cross_staff:beam", "ottava:up", "ottava:down", "relation:tie", "relation:slur",
    "relation:hairpin", "register:reach_c7"})


def default_registers(family: str, profile: str = "normal") -> list[dict]:
    if profile not in {"normal", "high", "low"}:
        raise ValueError("UNSUPPORTED_REGISTER_PROFILE")
    bounds = {
        "vocal_solo": [("voice_1_1", 60, 81, 0)],
        "single_staff_melodic": [("voice_1_1", 60, 86, 0)],
        "piano_grand_staff": [("voice_1_1", 65, 83, 0), ("voice_1_2", 60, 76, 0), ("voice_2_1", 40, 59, 0)],
        "chamber_score": [("voice_1_1", 72, 91, 0), ("voice_2_1", 60, 83, -2), ("voice_3_1", 43, 65, 0)],
    }
    if family not in bounds:
        raise ValueError("UNSUPPORTED_SCORE_FAMILY")
    result = []
    for index, (voice, low, high, transpose) in enumerate(bounds[family]):
        target = profile == "high" and index == 0 or profile == "low" and index == len(bounds[family]) - 1
        if family == "vocal_solo" and target:
            low, high = (77, 81) if profile == "high" else (60, 64)
        elif target and profile == "high":
            low, high = 84, 91 if family == "single_staff_melodic" else 96
        if target and profile == "low" and family != "vocal_solo":
            if family == "single_staff_melodic":
                low, high = 58, 62
            else:
                low, high = (21, 43) if family == "piano_grand_staff" else (36, 43)
        result.append({"voice_id": voice, "written_min": low, "written_max": high,
            "sounding_min": low + transpose, "sounding_max": high + transpose,
            "ledger_direction": "upper" if target and profile == "high" else "lower" if target else "none",
            "target_min_notes": 6 if target else 0})
    return result


def build_intent(family: str, *, concert_fifths=0, mode="major", minor_policy="natural",
                 meter=(4, 4), beat_groups=None, meter_display="numeric", register_profile="normal",
                 targets=(), texture="mixed", lane="naturalistic", measure_count=8, page_count=1,
                 measures_per_system=2, pickup_duration=None, navigation="none", midbar_clef=False,
                 chord_sizes=None, key_changes=(), page_layout=None) -> dict:
    count, unit = meter
    if beat_groups is None:
        beat_groups = (3,) * (count // 3) if unit == 8 and count in {3, 6, 9, 12} else {
            (5, 8): (2, 3), (7, 8): (2, 2, 3)}.get(meter, (1,) * count)
    value = {"key": {"concert_fifths": concert_fifths, "mode": mode,
            "minor_policy": minor_policy, "changes": list(key_changes)},
        "meter": {"count": count, "unit": unit, "beat_groups": list(beat_groups), "display": meter_display},
        "registers": default_registers(family, register_profile), "targets": list(targets),
        "texture": texture, "lane": lane, "measure_count": measure_count,
        "pickup_duration": rational(pickup_duration) if isinstance(pickup_duration, Fraction) else pickup_duration,
        "layout": {"measures_per_system": measures_per_system, "page_count": page_count},
        "navigation": navigation, "midbar_clef": midbar_clef,
        "chord_sizes": list(chord_sizes if chord_sizes is not None else (2, 3, 4, 5) if family == "piano_grand_staff" else ())}
    if "cross_staff:beam" in targets:
        if family != "piano_grand_staff":
            raise ValueError("CROSS_STAFF_REQUIRES_PIANO")
        value["registers"][0].update(written_min=52, sounding_min=52)
    if "state:key_change" in targets and not value["key"]["changes"]:
        changed = concert_fifths - 1 if concert_fifths >= (5 if family == "chamber_score" else 7) else concert_fifths + 1
        value["key"]["changes"] = [{"measure_index": 4, "concert_fifths": changed,
            "mode": mode, "minor_policy": minor_policy}]
    if "state:midbar_clef" in targets:
        value["midbar_clef"] = True
    for target, index, offset in (("ottava:up", 0, 12), ("ottava:down", -1, -12)):
        if target in targets:
            staff_prefix = value["registers"][index]["voice_id"].rsplit("_", 1)[0]
            for row in value["registers"]:
                if row["voice_id"].rsplit("_", 1)[0] == staff_prefix:
                    row["sounding_min"] = min(row["sounding_min"], row["sounding_min"] + offset)
                    row["sounding_max"] = max(row["sounding_max"], row["sounding_max"] + offset)
    if page_layout is not None:
        from score_data_generator.planning.page_request import page_policy
        value["page_layout"] = page_policy(page_layout)
    validate_intent(value, family)
    return value


def fraction_from_intent(value) -> Fraction | None:
    if value is None:
        return None
    if type(value) is not dict or set(value) != {"numerator", "denominator"}:
        raise ValueError("INVALID_INTENT_RATIONAL")
    if any(type(value[k]) is not int for k in value) or value["denominator"] <= 0:
        raise ValueError("INVALID_INTENT_RATIONAL")
    result = Fraction(value["numerator"], value["denominator"])
    if rational(result) != value:
        raise ValueError("NONCANONICAL_INTENT_RATIONAL")
    return result


def validate_intent(intent: dict, family: str) -> None:
    fields = {"key", "meter", "registers", "targets", "texture", "lane", "measure_count",
        "pickup_duration", "layout", "navigation", "midbar_clef", "chord_sizes"}
    if type(intent) is dict and "page_layout" in intent:
        from score_data_generator.planning.page_request import page_policy
        if page_policy(intent["page_layout"]) != intent["page_layout"]:
            raise ValueError("NONCANONICAL_PAGE_LAYOUT")
        fields.add("page_layout")
    if type(intent) is not dict or set(intent) != fields:
        raise ValueError("INVALID_GENERATION_INTENT_SCHEMA")
    key = intent["key"]
    if type(key) is not dict or set(key) != {"concert_fifths", "mode", "minor_policy", "changes"}:
        raise ValueError("INVALID_KEY_INTENT")
    if type(intent["measure_count"]) is not int or not 4 <= intent["measure_count"] <= (intent["page_layout"]["max_measures"] if "page_layout" in intent else 16):
        raise ValueError("UNSUPPORTED_MEASURE_BUDGET")
    if type(key["changes"]) is not list or len(key["changes"]) >= intent["measure_count"]:
        raise ValueError("INVALID_KEY_CHANGE_PLAN")
    previous_measure = 1
    for change in key["changes"]:
        if type(change) is not dict or set(change) != {"measure_index", "concert_fifths", "mode", "minor_policy"}:
            raise ValueError("INVALID_KEY_CHANGE_SCHEMA")
        index = change["measure_index"]
        if type(index) is not int or not previous_measure < index <= intent["measure_count"]:
            raise ValueError("INVALID_KEY_CHANGE_ORDER_OR_BOUND")
        previous_measure = index
    for state in (key, *key["changes"]):
        if type(state["concert_fifths"]) is not int or not -7 <= state["concert_fifths"] <= 7:
            raise ValueError("UNSUPPORTED_KEY_FIFTHS")
        if family == "chamber_score" and state["concert_fifths"] + 2 > 7:
            raise ValueError("UNSUPPORTED_TRANSPOSING_EXTREME_KEY")
        if state["mode"] not in {"major", "minor"} or state["minor_policy"] not in {"natural", "harmonic", "melodic"}:
            raise ValueError("UNSUPPORTED_TONAL_POLICY")
        if state["mode"] == "major" and state["minor_policy"] != "natural":
            raise ValueError("MINOR_POLICY_WITH_MAJOR_MODE")
    meter = intent["meter"]
    if type(meter) is not dict or set(meter) != {"count", "unit", "beat_groups", "display"} or any(type(meter[k]) is not int for k in ("count", "unit")) or (meter["count"], meter["unit"]) not in METERS:
        raise ValueError("UNSUPPORTED_METER_INTENT")
    groups = meter["beat_groups"]
    if type(groups) is not list or not groups or any(type(group) is not int or group < 1 for group in groups) or sum(groups) != meter["count"]:
        raise ValueError("INVALID_BEAT_GROUP_SUM")
    if meter["display"] not in {"numeric", "common", "cut", "additive"}:
        raise ValueError("UNSUPPORTED_METER_DISPLAY")
    if meter["display"] in {"common", "cut"} and (meter["count"], meter["unit"]) != {"common": (4, 4), "cut": (2, 2)}[meter["display"]]:
        raise ValueError("METER_SYMBOL_VALUE_MISMATCH")
    if type(intent["layout"]) is not dict or set(intent["layout"]) != {"measures_per_system", "page_count"} or any(type(v) is not int for v in intent["layout"].values()) or intent["layout"]["measures_per_system"] not in {1, 2, 3, 4} or intent["layout"]["page_count"] not in {1, 2, 3}:
        raise ValueError("UNSUPPORTED_LAYOUT_BUDGET")
    if type(intent["midbar_clef"]) is not bool or intent["lane"] not in {"naturalistic", "challenge"}:
        raise ValueError("UNSUPPORTED_GENERATION_LANE")
    if intent["texture"] not in {"mixed", "melodic", "block_chords", "arpeggiated", "alternating", "held_moving"}:
        raise ValueError("UNSUPPORTED_TEXTURE")
    pickup = fraction_from_intent(intent["pickup_duration"])
    if pickup is not None and not 0 < pickup < Fraction(meter["count"], meter["unit"]):
        raise ValueError("INVALID_PICKUP_DURATION")
    if type(intent['navigation']) is dict:
        from score_data_generator.core.navigation import navigation_for_profile
        navigation_for_profile(intent['navigation'],'validation',intent['measure_count'])
    elif intent["navigation"] not in {"none", "basic_repeat", "combined_repeat", "ending", "dc_al_fine", "ds_al_coda"}:
        raise ValueError("UNSUPPORTED_NAVIGATION_PROFILE")
    if type(intent["chord_sizes"]) is not list or any(type(size) is not int or not 2 <= size <= 5 for size in intent["chord_sizes"]):
        raise ValueError("UNSUPPORTED_CHORD_CARDINALITY")
    if len(set(intent["chord_sizes"])) != len(intent["chord_sizes"]):
        raise ValueError("DUPLICATE_CHORD_CARDINALITY")
    if family != "piano_grand_staff" and intent["chord_sizes"]:
        raise ValueError("CHORD_TEXTURE_REQUIRES_PIANO")
    if type(intent["targets"]) is not list or any(type(t) is not str or not t for t in intent["targets"]) or len(set(intent["targets"])) != len(intent["targets"]):
        raise ValueError("INVALID_NOTATION_TARGETS")
    from score_data_generator.notation.registry import control_vocabulary
    legacy_controls = {row.feature_key for row in control_vocabulary(include_percussion=True)}
    for target in intent["targets"]:
        if target not in NONCONTROL_TARGETS and target not in legacy_controls:
            raise ValueError("UNSUPPORTED_NOTATION_TARGET:" + target)
    expected_voices = {row["voice_id"] for row in default_registers(family)}
    expected_fields = {"voice_id", "written_min", "written_max", "sounding_min", "sounding_max", "ledger_direction", "target_min_notes"}
    if type(intent["registers"]) is not list or any(type(row) is not dict or set(row) != expected_fields or type(row["voice_id"]) is not str for row in intent["registers"]):
        raise ValueError("INVALID_REGISTER_INTENT")
    if {row["voice_id"] for row in intent["registers"]} != expected_voices or len(intent["registers"]) != len(expected_voices):
        raise ValueError("REGISTER_VOICE_MEMBERSHIP")
    for row in intent["registers"]:
        if set(row) != expected_fields or any(type(row[k]) is not int for k in ("written_min", "written_max", "sounding_min", "sounding_max", "target_min_notes")):
            raise ValueError("INVALID_REGISTER_INTENT")
        if not 0 <= row["written_min"] <= row["written_max"] <= 127 or not 0 <= row["sounding_min"] <= row["sounding_max"] <= 127:
            raise ValueError("INVALID_REGISTER_RANGE")
        if row["ledger_direction"] not in {"none", "upper", "lower"} or not 0 <= row["target_min_notes"] <= 128:
            raise ValueError("INVALID_LEDGER_TARGET")
