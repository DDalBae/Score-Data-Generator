"""Closed quartet phrase intent and versioned rhythm vocabulary.

This module is pure request/notation meaning. It allocates no Score events,
loads no renderer and supplies no persisted claim of validation authority.
"""
from dataclasses import dataclass
from fractions import Fraction
import re

POLICY = "quartet-phrase-interaction-v1"
ALGORITHM = "chronological-quartet-interaction-v1"
PARTS = ("part_1", "part_2", "part_3", "part_4")
ROLES = ("lead", "counterline", "inner", "bass")
MAX_CANDIDATES = 8
BEAM_WIDTH = 64
MAX_STEP_EXPANSIONS = 4096

# (duration in whole notes, pitched). Couplings replace reserved intervals
# before events exist; a declared reentry has a pitched onset-zero cell.
ROLE_CELLS = {
    "lead": ((Fraction(1, 4), True), (Fraction(1, 8), True),
             (Fraction(1, 8), True), (Fraction(1, 4), True),
             (Fraction(1, 8), True), (Fraction(1, 8), True)),
    "counterline": ((Fraction(1, 8), False), (Fraction(1, 8), True),
                    (Fraction(1, 8), False), (Fraction(1, 8), True),
                    (Fraction(1, 4), True), (Fraction(1, 4), True)),
    "inner": ((Fraction(1, 2), True), (Fraction(1, 2), True)),
    "bass": ((Fraction(1), True),),
}


@dataclass(frozen=True, slots=True)
class PhraseRole:
    part_id: str
    role: str


@dataclass(frozen=True, slots=True)
class InteractionPhrase:
    phrase_id: str
    start_measure: int
    end_measure: int
    roles: tuple[PhraseRole, ...]


@dataclass(frozen=True, slots=True)
class FullBarRest:
    part_id: str
    measures: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CouplingIntent:
    coupling_id: str
    kind: str
    measure_index: int
    onset: Fraction
    duration: Fraction
    leader_part_id: str
    follower_part_id: str


@dataclass(frozen=True, slots=True)
class CrossingWindow:
    window_id: str
    start_measure: int
    end_measure: int
    upper_part_id: str
    lower_part_id: str
    minimum_witness_duration: Fraction


@dataclass(frozen=True, slots=True)
class InteractionPolicy:
    policy_id: str
    phrases: tuple[InteractionPhrase, ...]
    full_bar_rests: tuple[FullBarRest, ...]
    couplings: tuple[CouplingIntent, ...]
    crossing_windows: tuple[CrossingWindow, ...]


def _object(value, fields, reason):
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError(reason)


def _integer(value, low, high, reason):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(reason)
    return value


def _identity(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,39}", value):
        raise ValueError("ENSEMBLE_INTERACTION_ID")
    return value


def _part(value):
    if type(value) is not str or value not in PARTS:
        raise ValueError("ENSEMBLE_INTERACTION_PART")
    return value


def _ratio(value, *, positive=False):
    if (type(value) is not list or len(value) != 2
            or any(type(n) is not int for n in value)
            or not 0 <= value[0] <= 64 or not 1 <= value[1] <= 64):
        raise ValueError("ENSEMBLE_INTERACTION_RATIONAL")
    result = Fraction(*value)
    if [result.numerator, result.denominator] != value or (result <= 0 if positive else result < 0):
        raise ValueError("ENSEMBLE_INTERACTION_RATIONAL")
    if (result * 8).denominator != 1:
        raise ValueError("ENSEMBLE_INTERACTION_RHYTHM_GRID")
    return result


def _rows(value, maximum, reason, *, minimum=0):
    if type(value) is not list or not minimum <= len(value) <= maximum:
        raise ValueError(reason)
    return value


def normalize_policy(value):
    """Validate raw JSON; null, coercions and unknown fields are never omission."""
    _object(value, {"policy_id", "phrases", "full_bar_rests", "couplings", "crossing_windows"},
            "ENSEMBLE_INTERACTION_FIELDS")
    if value["policy_id"] != POLICY:
        raise ValueError("ENSEMBLE_INTERACTION_POLICY")
    phrases = []
    for row in _rows(value["phrases"], 4, "ENSEMBLE_INTERACTION_PHRASES", minimum=4):
        _object(row, {"phrase_id", "start_measure", "end_measure", "roles"}, "ENSEMBLE_INTERACTION_PHRASE_FIELDS")
        _identity(row["phrase_id"])
        start = _integer(row["start_measure"], 1, 8, "ENSEMBLE_INTERACTION_PHRASE_INTERVAL")
        end = _integer(row["end_measure"], start, 8, "ENSEMBLE_INTERACTION_PHRASE_INTERVAL")
        _object(row["roles"], PARTS, "ENSEMBLE_INTERACTION_ROLE_PARTS")
        if (any(type(role) is not str or role not in ROLES for role in row["roles"].values())
                or set(row["roles"].values()) != set(ROLES)):
            raise ValueError("ENSEMBLE_INTERACTION_ROLE_ASSIGNMENT")
        phrases.append({"phrase_id": row["phrase_id"], "start_measure": start,
                        "end_measure": end, "roles": {p: row["roles"][p] for p in PARTS}})
    phrases.sort(key=lambda row: row["start_measure"])
    if ([(p["start_measure"], p["end_measure"]) for p in phrases] != [(1, 2), (3, 4), (5, 6), (7, 8)]
            or len({p["phrase_id"] for p in phrases}) != 4
            or any(sum(p["roles"][part] == "lead" for p in phrases) != 1 for part in PARTS)):
        raise ValueError("ENSEMBLE_INTERACTION_PHRASE_COVERAGE")
    rests, rest_pairs = [], set()
    for row in _rows(value["full_bar_rests"], 4, "ENSEMBLE_INTERACTION_RESTS"):
        _object(row, {"part_id", "measures"}, "ENSEMBLE_INTERACTION_REST_FIELDS")
        part = _part(row["part_id"])
        numbers = _rows(row["measures"], 7, "ENSEMBLE_INTERACTION_REST_MEASURES", minimum=1)
        for number in numbers:
            _integer(number, 1, 7, "ENSEMBLE_INTERACTION_REST_MEASURES")
            phrase = next(p for p in phrases if p["start_measure"] <= number <= p["end_measure"])
            if (part, number) in rest_pairs or phrase["roles"][part] == "lead":
                raise ValueError("ENSEMBLE_INTERACTION_REST_CONFLICT")
            rest_pairs.add((part, number))
        if len(set(numbers)) != len(numbers) or any(r["part_id"] == part for r in rests):
            raise ValueError("ENSEMBLE_INTERACTION_REST_DUPLICATE")
        rests.append({"part_id": part, "measures": sorted(numbers)})
    rests.sort(key=lambda row: PARTS.index(row["part_id"]))
    couplings = []
    for row in _rows(value["couplings"], 8, "ENSEMBLE_INTERACTION_COUPLINGS"):
        _object(row, {"coupling_id", "kind", "measure_index", "onset", "duration",
                      "leader_part_id", "follower_part_id"}, "ENSEMBLE_INTERACTION_COUPLING_FIELDS")
        _identity(row["coupling_id"])
        if type(row["kind"]) is not str or row["kind"] not in {"unison", "octave_below"}:
            raise ValueError("ENSEMBLE_INTERACTION_COUPLING_KIND")
        number = _integer(row["measure_index"], 1, 8, "ENSEMBLE_INTERACTION_COUPLING_TIME")
        onset, duration = _ratio(row["onset"]), _ratio(row["duration"], positive=True)
        leader, follower = _part(row["leader_part_id"]), _part(row["follower_part_id"])
        if (leader == follower or onset + duration > 1
                or duration not in {Fraction(1, 8), Fraction(1, 4), Fraction(1, 2), Fraction(1)}
                or any((p, number) in rest_pairs for p in (leader, follower))):
            raise ValueError("ENSEMBLE_INTERACTION_COUPLING_CONFLICT")
        for prior in couplings:
            if (prior["measure_index"] == number
                    and {leader, follower} & {prior["leader_part_id"], prior["follower_part_id"]}
                    and max(onset, Fraction(*prior["onset"])) < min(onset + duration,
                        Fraction(*prior["onset"]) + Fraction(*prior["duration"]))):
                raise ValueError("ENSEMBLE_INTERACTION_COUPLING_CONFLICT")
        couplings.append({**row, "onset": list(row["onset"]), "duration": list(row["duration"])})
    couplings.sort(key=lambda row: (row["measure_index"], Fraction(*row["onset"]), row["coupling_id"]))
    windows = []
    for row in _rows(value["crossing_windows"], 4, "ENSEMBLE_INTERACTION_CROSSINGS"):
        _object(row, {"window_id", "start_measure", "end_measure", "upper_part_id", "lower_part_id",
                      "minimum_witness_duration"}, "ENSEMBLE_INTERACTION_CROSSING_FIELDS")
        _identity(row["window_id"])
        start = _integer(row["start_measure"], 1, 8, "ENSEMBLE_INTERACTION_CROSSING_TIME")
        end = _integer(row["end_measure"], start, 8, "ENSEMBLE_INTERACTION_CROSSING_TIME")
        upper, lower = _part(row["upper_part_id"]), _part(row["lower_part_id"])
        minimum = _ratio(row["minimum_witness_duration"], positive=True)
        if upper == lower or minimum > 1:
            raise ValueError("ENSEMBLE_INTERACTION_CROSSING_CONFLICT")
        windows.append({**row, "minimum_witness_duration": list(row["minimum_witness_duration"])})
    windows.sort(key=lambda row: (row["start_measure"], row["end_measure"], row["window_id"]))
    identities = [p["phrase_id"] for p in phrases] + [c["coupling_id"] for c in couplings] + [w["window_id"] for w in windows]
    if len(set(identities)) != len(identities):
        raise ValueError("ENSEMBLE_INTERACTION_ID_DUPLICATE")
    return {"policy_id": POLICY, "phrases": phrases, "full_bar_rests": rests,
            "couplings": couplings, "crossing_windows": windows}


def typed_policy(value):
    row = normalize_policy(value)
    return InteractionPolicy(POLICY,
        tuple(InteractionPhrase(p["phrase_id"], p["start_measure"], p["end_measure"],
            tuple(PhraseRole(part, p["roles"][part]) for part in PARTS)) for p in row["phrases"]),
        tuple(FullBarRest(r["part_id"], tuple(r["measures"])) for r in row["full_bar_rests"]),
        tuple(CouplingIntent(c["coupling_id"], c["kind"], c["measure_index"], Fraction(*c["onset"]),
            Fraction(*c["duration"]), c["leader_part_id"], c["follower_part_id"]) for c in row["couplings"]),
        tuple(CrossingWindow(w["window_id"], w["start_measure"], w["end_measure"], w["upper_part_id"],
            w["lower_part_id"], Fraction(*w["minimum_witness_duration"])) for w in row["crossing_windows"]))


def raw_policy(value):
    def ratio(number):
        return [number.numerator, number.denominator]
    return {"policy_id": value.policy_id,
        "phrases": [{"phrase_id": p.phrase_id, "start_measure": p.start_measure,
            "end_measure": p.end_measure, "roles": {r.part_id: r.role for r in p.roles}} for p in value.phrases],
        "full_bar_rests": [{"part_id": r.part_id, "measures": list(r.measures)} for r in value.full_bar_rests],
        "couplings": [{"coupling_id": c.coupling_id, "kind": c.kind, "measure_index": c.measure_index,
            "onset": ratio(c.onset), "duration": ratio(c.duration), "leader_part_id": c.leader_part_id,
            "follower_part_id": c.follower_part_id} for c in value.couplings],
        "crossing_windows": [{"window_id": w.window_id, "start_measure": w.start_measure,
            "end_measure": w.end_measure, "upper_part_id": w.upper_part_id, "lower_part_id": w.lower_part_id,
            "minimum_witness_duration": ratio(w.minimum_witness_duration)} for w in value.crossing_windows]}


def policy_from_wire(value):
    """Separate typed wire shape from the external raw policy shape."""
    _object(value, {"policy_id", "phrases", "full_bar_rests", "couplings", "crossing_windows"},
            "ENSEMBLE_INTERACTION_TYPED_POLICY_FIELDS")
    def ratio(row):
        _object(row, {"numerator", "denominator"}, "ENSEMBLE_INTERACTION_TYPED_RATIONAL")
        return [row["numerator"], row["denominator"]]
    phrases = []
    for phrase in _rows(value["phrases"], 4, "ENSEMBLE_INTERACTION_PHRASES", minimum=4):
        _object(phrase, {"phrase_id", "start_measure", "end_measure", "roles"}, "ENSEMBLE_INTERACTION_PHRASE_FIELDS")
        roles = {}
        for role in _rows(phrase["roles"], 4, "ENSEMBLE_INTERACTION_ROLE_PARTS", minimum=4):
            _object(role, {"part_id", "role"}, "ENSEMBLE_INTERACTION_ROLE_PARTS")
            part = _part(role["part_id"])
            if part in roles:
                raise ValueError("ENSEMBLE_INTERACTION_ROLE_PARTS")
            roles[part] = role["role"]
        phrases.append({**phrase, "roles": roles})
    couplings = []
    for coupling in _rows(value["couplings"], 8, "ENSEMBLE_INTERACTION_COUPLINGS"):
        _object(coupling, {"coupling_id", "kind", "measure_index", "onset", "duration", "leader_part_id",
                           "follower_part_id"}, "ENSEMBLE_INTERACTION_COUPLING_FIELDS")
        couplings.append({**coupling, "onset": ratio(coupling["onset"]), "duration": ratio(coupling["duration"])})
    windows = []
    for window in _rows(value["crossing_windows"], 4, "ENSEMBLE_INTERACTION_CROSSINGS"):
        _object(window, {"window_id", "start_measure", "end_measure", "upper_part_id", "lower_part_id",
                        "minimum_witness_duration"}, "ENSEMBLE_INTERACTION_CROSSING_FIELDS")
        windows.append({**window, "minimum_witness_duration": ratio(window["minimum_witness_duration"])})
    return normalize_policy({**value, "phrases": phrases, "couplings": couplings, "crossing_windows": windows})


def check_context(*, family, instrumentation, meter, measure_count, page_count, texture, register_profile, rest_plan, navigation, grammar=None, extras=()):
    if family != 'ensemble_score_bounded' or type(meter) not in (tuple, list) or any((type(n) is not int for n in meter)) or (tuple(meter) != (4, 4)) or any((type(n) is not int for n in (measure_count, page_count, 0))) or (measure_count != 8) or (page_count != 1) or (texture != 'roles') or (register_profile != 'normal') or (rest_plan != 'none') or (navigation != 'none') or (grammar is not None) or any((value is not None for value in extras)) or (type(instrumentation) is not dict) or (instrumentation.get('policy_id') != 'declarative-instruments-v1') or (instrumentation.get('preset') != 'custom'):
        raise ValueError('ENSEMBLE_INTERACTION_CONTEXT')
    expected = tuple(zip(PARTS, ('violin', 'violin', 'viola', 'cello'), ('melody', 'support', 'support', 'bass')))
    parts = instrumentation.get('parts')
    from score_data_generator.notation.instrument_registry import INSTRUMENTS
    if type(parts) is not list or len(parts) != 4:
        raise ValueError('ENSEMBLE_INTERACTION_TOPOLOGY')
    for row, (part, instrument, role) in zip(parts, expected):
        if type(row) is not dict or (row.get('part_id'), row.get('instrument_id'), row.get('role')) != (part, instrument, role) or type(row.get('voice_count')) is not int or (row.get('voice_count') != 1) or (row.get('staff_type') != 'standard') or (type(row.get('line_count')) is not int) or (row.get('line_count') != 5) or (row.get('written_range') != list(INSTRUMENTS[instrument][3])) or (row.get('sounding_range') != list(INSTRUMENTS[instrument][3])) or any((type(row.get(key)) is not int or row.get(key) != 0 for key in ('chromatic_transposition', 'diatonic_transposition', 'octave_transposition'))):
            raise ValueError('ENSEMBLE_INTERACTION_TOPOLOGY')


def role_for_measure(policy, part_id, number):
    phrase = next(p for p in policy.phrases if p.start_measure <= number <= p.end_measure)
    return next(r.role for r in phrase.roles if r.part_id == part_id)
