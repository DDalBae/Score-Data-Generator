"""Closed, portable intent and bounded realization of rigid corner folds.

The ranges are a synthetic design prior. They do not model paper mechanics or
consume any musical, font, material or global random-number state.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import math
import re

from score_data_generator.contracts.json_codec import canonical_json_bytes

POLICY = "corner-crease-folds-v1"
SMALL_POLICY = "small-corner-crumple-folds-v1"
REALIZATION_POLICY = "corner-fold-realization-v1"
REALIZATION_ALGORITHM = "sha256-domain-separated-stratified-corner-folds-v1"
CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")
MAX_FOLDS = 3
MAX_CANDIDATES = 32
SIZE_BINS = {"small": (12., 24.), "medium": (24., 40.), "large": (40., 60.)}
ANGLE_BINS = {"lifted": (30., 70.), "folded": (100., 135.), "nearly_closed": (140., 165.)}
_FIELDS = {"fold_id", "corner", "edge_intercepts_mm", "angle_degrees", "parent_fold_id"}
_SELECTOR_FIELDS = {"policy_id", "master_seed", "variant", "fold_count", "corner_mode", "size_bin", "angle_bin"}


def _number(value, low, high, name):
    if type(value) not in (int, float):
        raise ValueError("FOLD_PARAMETER:" + name)
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValueError("FOLD_PARAMETER:" + name) from None
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError("FOLD_PARAMETER:" + name)
    return 0. if result == 0. else result


def _integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("FOLD_PARAMETER:" + name)
    return value


def _identity(value, name):
    if type(value) is not str or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value) is None:
        raise ValueError("FOLD_IDENTITY:" + name)
    return value


@dataclass(frozen=True, slots=True)
class FoldOperation:
    fold_id: str
    corner: str
    edge_intercepts_mm: tuple[float, float]
    angle_degrees: float
    parent_fold_id: str | None

    def as_mapping(self):
        return {"fold_id": self.fold_id, "corner": self.corner,
            "edge_intercepts_mm": list(self.edge_intercepts_mm),
            "angle_degrees": self.angle_degrees, "parent_fold_id": self.parent_fold_id}


def normalize_folds(value, *, policy_id=POLICY):
    if type(policy_id) is not str or policy_id not in (POLICY, SMALL_POLICY):
        raise ValueError("FOLD_GEOMETRY_POLICY")
    small = policy_id == SMALL_POLICY
    if type(value) is not list or len(value) > MAX_FOLDS:
        raise ValueError("FOLD_OPERATION_BOUND")
    result, seen, last_by_corner, accumulated = [], {}, {}, {}
    for row in value:
        if type(row) is not dict or set(row) != _FIELDS:
            raise ValueError("FOLD_OPERATION_FIELDS")
        identity = _identity(row["fold_id"], "fold_id")
        if identity in seen:
            raise ValueError("FOLD_DUPLICATE_ID")
        corner = row["corner"]
        if type(corner) is not str or corner not in CORNERS:
            raise ValueError("FOLD_CORNER")
        if small and result and corner != result[0]["corner"]:
            raise ValueError("SMALL_FOLD_SINGLE_CORNER")
        parent_id = row["parent_fold_id"]
        if parent_id is not None:
            _identity(parent_id, "parent_fold_id")
        intercepts = row["edge_intercepts_mm"]
        if type(intercepts) is not list or len(intercepts) != 2:
            raise ValueError("FOLD_INTERCEPT_FIELDS")
        if parent_id is None:
            if corner in last_by_corner:
                raise ValueError("FOLD_DUPLICATE_CORNER_ROOT")
            a, b = (_number(x, 6. if small else 12., 15. if small else 60., "primary_intercept_mm") for x in intercepts)
            angle = _number(row["angle_degrees"], 0., 20. if small else 165., "primary_angle_degrees")
        else:
            if parent_id not in seen or seen[parent_id]["corner"] != corner or last_by_corner.get(corner) != parent_id:
                raise ValueError("FOLD_PARENT_ORDER_OR_SUPPORT")
            parent = seen[parent_id]
            a, b = (_number(x, 3., 15. if small else 60., "nested_intercept_mm") for x in intercepts)
            ratios = (Fraction(str(a)) / Fraction(str(parent["edge_intercepts_mm"][0])),
                Fraction(str(b)) / Fraction(str(parent["edge_intercepts_mm"][1])))
            if not all(Fraction(".45") <= x <= Fraction(".70") for x in ratios) or abs(ratios[0] - ratios[1]) > Fraction("1e-12"):
                raise ValueError("FOLD_NESTED_PARALLEL_RATIO")
            angle = _number(row["angle_degrees"], -20. if small else -80., 20. if small else 80., "nested_angle_degrees")
        if small:
            current = (accumulated[corner] if parent_id is not None else Fraction(0)) + Fraction(str(angle))
            if abs(current) > 30:
                raise ValueError("SMALL_FOLD_ACCUMULATED_ANGLE")
            accumulated[corner] = current
        normalized = {"fold_id": identity, "corner": corner,
            "edge_intercepts_mm": [a, b], "angle_degrees": angle, "parent_fold_id": parent_id}
        result.append(normalized)
        seen[identity], last_by_corner[corner] = normalized, identity
    return result


def normalize_selector(value):
    if type(value) is not dict or set(value) != _SELECTOR_FIELDS or value["policy_id"] != REALIZATION_POLICY:
        raise ValueError("FOLD_REALIZATION_FIELDS")
    if type(value["corner_mode"]) is not str or value["corner_mode"] not in ("nested", "distinct"):
        raise ValueError("FOLD_REALIZATION_CORNER_MODE")
    if type(value["size_bin"]) is not str or value["size_bin"] not in SIZE_BINS:
        raise ValueError("FOLD_REALIZATION_SIZE_BIN")
    if type(value["angle_bin"]) is not str or value["angle_bin"] not in ANGLE_BINS:
        raise ValueError("FOLD_REALIZATION_ANGLE_BIN")
    return {"policy_id": REALIZATION_POLICY,
        "master_seed": _integer(value["master_seed"], 0, (1 << 63) - 1, "master_seed"),
        "variant": _integer(value["variant"], 0, 65535, "variant"),
        "fold_count": _integer(value["fold_count"], 0, MAX_FOLDS, "fold_count"),
        "corner_mode": value["corner_mode"], "size_bin": value["size_bin"], "angle_bin": value["angle_bin"]}


def normalize_geometry(value):
    if type(value) is dict and value.get("policy_id") == SMALL_POLICY:
        if set(value) != {"policy_id", "folds"}:
            raise ValueError("SMALL_FOLD_EXPLICIT_GEOMETRY_REQUIRED")
        return {"policy_id": SMALL_POLICY, "folds": normalize_folds(value["folds"], policy_id=SMALL_POLICY)}
    if type(value) is not dict or value.get("policy_id") != POLICY:
        raise ValueError("FOLD_GEOMETRY_POLICY")
    if set(value) == {"policy_id", "folds"}:
        return {"policy_id": POLICY, "folds": normalize_folds(value["folds"])}
    if set(value) == {"policy_id", "realization"}:
        return {"policy_id": POLICY, "realization": normalize_selector(value["realization"])}
    raise ValueError("FOLD_GEOMETRY_FIELDS")


def operations(geometry):
    value = normalize_geometry(geometry)
    if "folds" not in value:
        raise ValueError("FOLD_CONCRETE_GEOMETRY_REQUIRED")
    return tuple(FoldOperation(row["fold_id"], row["corner"], tuple(row["edge_intercepts_mm"]),
        row["angle_degrees"], row["parent_fold_id"]) for row in value["folds"])


def parameter_digest(value):
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _stream(selector, instance_id, fold_id, candidate_index, field_tag):
    payload = {"algorithm": REALIZATION_ALGORITHM, "master_seed": selector["master_seed"],
        "instance_id": instance_id, "fold_id": fold_id, "variant": selector["variant"],
        "candidate_index": candidate_index, "field_tag": field_tag}
    return int.from_bytes(hashlib.sha256(canonical_json_bytes(payload)).digest()[:8], "big")


def realization_candidate(selector, *, instance_id, candidate_index=0):
    """One candidate; field streams are independent and never advance an RNG."""
    selector = normalize_selector(selector)
    _identity(instance_id, "instance_id")
    _integer(candidate_index, 0, MAX_CANDIDATES - 1, "candidate_index")
    def draw(fold_id, tag, low, high):
        # The half-open draw is stable across Python versions and random modules.
        fraction = (_stream(selector, instance_id, fold_id, candidate_index, tag) >> 11) / (1 << 53)
        return low + (high - low) * fraction
    # The declared variant selects one of four balanced primary-corner strata.
    # Remaining corner order and every numeric field retain independent hash
    # streams. A rejected candidate does not change the selected corner stratum.
    primary_corner = CORNERS[selector["variant"] % len(CORNERS)]
    ordered_corners = [primary_corner, *sorted((c for c in CORNERS if c != primary_corner),
        key=lambda c: (_stream(selector, instance_id, c, candidate_index, "corner-rank"), c))]
    rows = []
    for index in range(selector["fold_count"]):
        identity = "k" + str(index + 1)
        if index and selector["corner_mode"] == "nested":
            parent = rows[-1]
            ratio = draw(identity, "nested-ratio", .45, .70)
            intercepts = [x * ratio for x in parent["edge_intercepts_mm"]]
            angle, corner, parent_id = draw(identity, "relative-angle", -80., 80.), parent["corner"], parent["fold_id"]
        else:
            low, high = SIZE_BINS[selector["size_bin"]]
            intercepts = [draw(identity, "edge-a-mm", low, high), draw(identity, "edge-b-mm", low, high)]
            angle = draw(identity, "primary-angle", *ANGLE_BINS[selector["angle_bin"]])
            corner, parent_id = ordered_corners[index if selector["corner_mode"] == "distinct" else 0], None
        rows.append({"fold_id": identity, "corner": corner, "edge_intercepts_mm": intercepts,
            "angle_degrees": angle, "parent_fold_id": parent_id})
    # A too-small nested intercept is a recorded candidate rejection, not a
    # clamped or resampled value. Callers must retain the raw candidate too.
    return {"policy_id": POLICY, "folds": rows}


class FoldRealizationError(ValueError):
    def __init__(self, attempts):
        super().__init__("FOLD_REALIZATION_EXHAUSTED")
        self.attempts = deepcopy(attempts)


def realize_geometry(geometry, *, instance_id, source_width=840, source_height=1188):
    """Freeze concrete geometry after at most32 complete admission attempts.

    This invokes the pure surface admission, not a raster, camera fit or product.
    No reduced-count/angle or flat fallback is available.
    """
    value = normalize_geometry(geometry)
    _identity(instance_id, "instance_id")
    from .fold_surface import build_surface
    if "folds" in value:
        build_surface(value, source_width, source_height)
        return {"schema_version": "corner_fold_realization_receipt_v1", "algorithm_id": REALIZATION_ALGORITHM,
            "input": value, "input_sha256": parameter_digest(value), "instance_id": instance_id,
            "candidate_attempts": [], "concrete_geometry": value, "concrete_sha256": parameter_digest(value)}
    attempts = []
    for index in range(MAX_CANDIDATES):
        raw = realization_candidate(value["realization"], instance_id=instance_id, candidate_index=index)
        attempt = {"candidate_index": index, "geometry": raw, "geometry_sha256": parameter_digest(raw)}
        try:
            concrete = normalize_geometry(raw)
            build_surface(concrete, source_width, source_height)
        except ValueError as exc:
            attempt.update(status="REJECTED", reason=str(exc))
            attempts.append(attempt)
            continue
        attempt.update(status="ACCEPTED", reason=None)
        attempts.append(attempt)
        return {"schema_version": "corner_fold_realization_receipt_v1", "algorithm_id": REALIZATION_ALGORITHM,
            "input": value, "input_sha256": parameter_digest(value), "instance_id": instance_id,
            "candidate_attempts": attempts, "concrete_geometry": concrete,
            "concrete_sha256": parameter_digest(concrete)}
    raise FoldRealizationError(attempts)


def validate_realization_receipt(receipt, *, source_width=840, source_height=1188):
    fields = {"schema_version", "algorithm_id", "input", "input_sha256", "instance_id",
        "candidate_attempts", "concrete_geometry", "concrete_sha256"}
    if type(receipt) is not dict or set(receipt) != fields or receipt.get("schema_version") != "corner_fold_realization_receipt_v1":
        raise ValueError("FOLD_REALIZATION_RECEIPT_FIELDS")
    if receipt["algorithm_id"] != REALIZATION_ALGORITHM:
        raise ValueError("FOLD_REALIZATION_ALGORITHM")
    expected = realize_geometry(receipt["input"], instance_id=receipt["instance_id"],
        source_width=source_width, source_height=source_height)
    if canonical_json_bytes(receipt) != canonical_json_bytes(expected):
        raise ValueError("FOLD_REALIZATION_RECEIPT_BINDING")
    return deepcopy(expected)
