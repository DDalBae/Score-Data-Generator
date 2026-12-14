"""Part-local persistent technique state and its exact printed source carrier."""
from dataclasses import dataclass, field
from fractions import Fraction
from .time_controls import TimeAnchor
from .music_types import WrittenPitch
from score_data_generator.notation.instrument_techniques import POLICY_V2, state_text, eligible_technique_axis
from score_data_generator.notation.instrument_techniques import POLICY, STATE_TEXT, BOW_DIRECTION_INSTRUMENTS, eligible


@dataclass(frozen=True, slots=True)
class TechniqueChange:
    control_id: str
    anchor: TimeAnchor
    axis: str
    value: str


@dataclass(frozen=True, slots=True)
class InstrumentTechniques:
    policy_id: str
    states: tuple[TechniqueChange, ...]
    bowing_control_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class HarmonicTouch:
    control_id: str
    part_id: str
    event_id: str
    note_id: str
    kind: str
    base_pitch: WrittenPitch
    touch_pitch: WrittenPitch
    base_sounding_midi: int
    sounding_midi: int
    performance_policy: str = "CONVENTIONAL_INTEGER_PITCH_NOT_PHYSICAL_PARTIAL_SIMULATION"
    target_policy: str | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True, slots=True)
class DoubleStop:
    control_id: str
    part_id: str
    event_id: str
    note_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ExtendedInstrumentTechniques(InstrumentTechniques):
    harmonics: tuple[HarmonicTouch, ...] = ()
    double_stops: tuple[DoubleStop, ...] | None = field(default=None, metadata={"omit_none":True})


def normalize_techniques(value, instrumentation, *, measure_count, meter):
    modern = type(value) is dict and value.get("policy_id") == POLICY_V2
    policy = POLICY_V2 if modern else POLICY
    vocabulary = state_text(policy)
    eligible_state = eligible_technique_axis if modern else eligible
    if (type(value) is not dict or set(value) - ({"policy_id", "states", "bowings", "harmonics", "double_stops"} if modern else {"policy_id", "states", "bowings"})
            or value.get("policy_id") != policy or instrumentation is None):
        raise ValueError("TECHNIQUE_REQUEST_REQUIRES_POLICY_AND_DECLARED_INSTRUMENTS")
    parts = {p["part_id"]: p["instrument_id"] for p in instrumentation["parts"]}
    states, bows = value.get("states", []), value.get("bowings", [])
    if (type(states) is not list or type(bows) is not list or len(states) > 12 or len(bows) > 24
            or not states and not bows and not (modern and (value.get("harmonics") or value.get("double_stops")))):
        raise ValueError("TECHNIQUE_REQUEST_FINITE_BUDGET")
    normalized, seen = [], set()
    for original in states:
        if type(original) is not dict or set(original) - {"part_id", "measure_index", "onset", "axis", "value"}:
            raise ValueError("TECHNIQUE_STATE_REQUEST_FIELDS")
        row = {"onset": [0, 1], **original}
        if (set(row) != {"part_id", "measure_index", "onset", "axis", "value"}
                or row["part_id"] not in parts or not eligible_state(parts[row["part_id"]], row["axis"])
                or (row["axis"], row["value"]) not in vocabulary
                or type(row["measure_index"]) is not int or not 1 <= row["measure_index"] <= measure_count
                or type(row["onset"]) is not list or len(row["onset"]) != 2
                or any(type(n) is not int for n in row["onset"]) or row["onset"][1] <= 0):
            raise ValueError("TECHNIQUE_STATE_INSTRUMENT_OR_ANCHOR")
        onset = Fraction(*row["onset"])
        if not 0 <= onset < Fraction(*meter):
            raise ValueError("TECHNIQUE_STATE_OUTSIDE_MEASURE")
        denominator = (onset * meter[1]).denominator
        for prime in (2, 5):
            while denominator % prime == 0:
                denominator //= prime
        if denominator != 1:
            raise ValueError("TECHNIQUE_STATE_NATIVE_TIMESTAMP")
        key = row["part_id"], row["axis"], row["measure_index"], onset
        if key in seen:
            raise ValueError("TECHNIQUE_CONFLICTING_STATE_AT_TIME")
        seen.add(key)
        normalized.append({**row, "onset": [onset.numerator, onset.denominator]})
    normalized.sort(key=lambda r: (r["part_id"], r["axis"], r["measure_index"], Fraction(*r["onset"])))
    bowings, seen = [], set()
    for original in bows:
        if type(original) is not dict or set(original) - {"part_id", "measure_index", "event_index", "direction"}:
            raise ValueError("BOWING_REQUEST_FIELDS")
        row = {"event_index": 0, **original}
        if (set(row) != {"part_id", "measure_index", "event_index", "direction"}
                or parts.get(row["part_id"]) not in BOW_DIRECTION_INSTRUMENTS or row["direction"] not in {"up", "down"}
                or type(row["measure_index"]) is not int or not 1 <= row["measure_index"] <= measure_count
                or type(row["event_index"]) is not int or not 0 <= row["event_index"] <= 63):
            raise ValueError("BOWING_INSTRUMENT_OR_ANCHOR")
        key = row["part_id"], row["measure_index"], row["event_index"]
        if key in seen:
            raise ValueError("BOWING_CONFLICTING_DIRECTION")
        seen.add(key)
        bowings.append(row)
    bowings.sort(key=lambda r: (r["part_id"], r["measure_index"], r["event_index"]))
    result = {"policy_id": policy, "states": normalized, "bowings": bowings}
    if modern:
        from score_data_generator.notation.instrument_techniques import validate_combined_states
        validate_combined_states(normalized)
        from score_data_generator.notation.harmonics import normalize_harmonics
        result["harmonics"] = normalize_harmonics(value.get("harmonics", []), parts, measure_count)
        if "double_stops" in value:
            from score_data_generator.notation.double_stops import normalize
            result["double_stops"] = normalize(value["double_stops"],parts,measure_count,meter)
    return result
