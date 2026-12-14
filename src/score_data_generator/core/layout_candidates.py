"""Closed native-only relayout candidates; score content and breaks stay fixed.

The pinned native options are finite, ordered visual alternatives, not mutable
worker policy or a new music seed. Historical engraving omits this extension.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.local_layout import (LOCAL_LAYOUT_POLICY,
    local_layout_candidates,
    validate_local_layout_candidates)

LAYOUT_POLICY = "bounded-native-layout-v1"
FINAL_LAYOUT_POLICY = "bounded-final-slur-layout-v3"
_FINAL_CANDIDATES = ("baseline", "source_side", "opposite_side", "nearest_space")
_OPTIONS = (
    ("baseline", {}),
    ("spaced", {"spacingStaff": 16, "spacingBraceGroup": 16, "spacingBracketGroup": 16,
        "spacingSystem": 6, "slurCurveFactor": 4.0, "slurMargin": 3.0}),
    ("open", {"spacingStaff": 20, "spacingBraceGroup": 20, "spacingBracketGroup": 20,
        "spacingSystem": 8, "spacingLinear": 0.35, "spacingNonLinear": 0.65,
        "slurCurveFactor": 4.5, "slurMargin": 3.5}),
    ("outer", {"spacingStaff": 24, "spacingBraceGroup": 24, "spacingBracketGroup": 24,
        "spacingSystem": 10, "spacingLinear": 0.45, "spacingNonLinear": 0.7,
        "slurCurveFactor": 5.0, "slurMargin": 4.0}),
)


def default_layout_candidates(max_attempts=4):
    if type(max_attempts) is not int or not 1 <= max_attempts <= 4:
        raise ValueError("INVALID_LAYOUT_ATTEMPT_BUDGET")
    return [{"policy_id": LAYOUT_POLICY, "candidate_id": name,
        "native_options": deepcopy(options)} for name, options in _OPTIONS[:max_attempts]]


def final_slur_layout_candidates(max_attempts=4):
    """Four distinct contour strategies fit the requested one-to-eight ceiling."""
    if type(max_attempts) is not int or not 1 <= max_attempts <= 8:
        raise ValueError("INVALID_FINAL_SLUR_ATTEMPT_BUDGET")
    return [{"policy_id": FINAL_LAYOUT_POLICY, "candidate_id": name,
        "native_options": {}} for name in _FINAL_CANDIDATES[:max_attempts]]


def validate_layout_candidates(candidates, max_attempts=4):
    if (type(candidates) is list and candidates and type(candidates[0]) is dict
            and candidates[0].get("policy_id") == FINAL_LAYOUT_POLICY):
        final_slur_layout_candidates(max_attempts)
        if not 1 <= len(candidates) <= max_attempts or canonical_sha256(candidates) != canonical_sha256(
                final_slur_layout_candidates(len(candidates))):
            raise ValueError("INVALID_ORDERED_FINAL_SLUR_CANDIDATES")
        return
    if (type(candidates) is list and candidates and type(candidates[0]) is dict
            and candidates[0].get("policy_id") == LOCAL_LAYOUT_POLICY):
        validate_local_layout_candidates(candidates, max_attempts)
        return
    if (type(candidates) is not list or not candidates or len(candidates) > max_attempts
            or candidates != default_layout_candidates(len(candidates))):
        raise ValueError("INVALID_ORDERED_LAYOUT_CANDIDATES")
    # Dict equality deliberately is not the numeric-type authority.
    if canonical_sha256(candidates) != canonical_sha256(default_layout_candidates(len(candidates))):
        raise ValueError("NONCANONICAL_LAYOUT_CANDIDATE_VALUES")
    default_layout_candidates(max_attempts)


@dataclass(frozen=True, slots=True)
class NativeLayoutV1:
    candidate_id: str

    def as_mapping(self):
        row = next((value for value in default_layout_candidates() if value["candidate_id"] == self.candidate_id), None)
        if row is None:
            raise ValueError("UNKNOWN_NATIVE_LAYOUT_CANDIDATE")
        return row

    def validate(self):
        self.as_mapping()

    @classmethod
    def from_mapping(cls, value):
        if cls is NativeLayoutV1 and type(value) is dict and value.get("policy_id") == FINAL_LAYOUT_POLICY:
            return NativeLayoutV3.from_mapping(value)
        if cls is NativeLayoutV1 and type(value) is dict and value.get("policy_id") == LOCAL_LAYOUT_POLICY:
            return NativeLayoutV2.from_mapping(value)
        if type(value) is not dict or set(value) != {"policy_id", "candidate_id", "native_options"}:
            raise ValueError("INVALID_NATIVE_LAYOUT_KEYS")
        result = cls(value["candidate_id"])
        if canonical_sha256(value) != canonical_sha256(result.as_mapping()):
            raise ValueError("UNBOUND_NATIVE_LAYOUT_OPTIONS")
        return result


@dataclass(frozen=True, slots=True)
class NativeLayoutV2(NativeLayoutV1):
    """Additive R7 wire policy, keeping old V1 candidate bytes and budget intact."""

    def as_mapping(self):
        row = next((r for r in local_layout_candidates(8) if r["candidate_id"] == self.candidate_id), None)
        if row is None:
            raise ValueError("UNKNOWN_LOCAL_LAYOUT_CANDIDATE")
        return row


@dataclass(frozen=True, slots=True)
class NativeLayoutV3(NativeLayoutV1):
    """New final-engraving candidates leave all native music/options unchanged."""

    def as_mapping(self):
        row = next((r for r in final_slur_layout_candidates() if r["candidate_id"] == self.candidate_id), None)
        if row is None:
            raise ValueError("UNKNOWN_FINAL_SLUR_LAYOUT_CANDIDATE")
        return row

    def final_policy(self):
        self.validate()
        if self.candidate_id == "baseline":
            return None
        from score_data_generator.notation.final_slur import final_slur_policy
        return final_slur_policy(self.candidate_id)


def apply_layout_candidate(engraving, candidate, *, score=None, baseline_conflicts=None):
    native = NativeLayoutV1.from_mapping(candidate)
    if isinstance(native, NativeLayoutV2):
        from score_data_generator.core.local_layout import derive_local_visual
        if score is None or baseline_conflicts is None:
            raise ValueError("LOCAL_LAYOUT_REQUIRES_SOURCE_AND_BASELINE_CONFLICTS")
        return replace(engraving, layout=replace(engraving.layout, native_layout=native, local_visual=derive_local_visual(score, candidate, baseline_conflicts)))
    return replace(engraving, layout=replace(engraving.layout, native_layout=native))


def musical_projection(score):
    """Full score graph except one explicit plan-link field, never recursive."""
    value = deepcopy(score.as_mapping() if hasattr(score, "as_mapping") else score)
    value.pop("input_plan_id", None)
    return value


def verify_layout_selection(evidence, parent, score, engraving):
    """Check selected options and recorded finite attempt prefix without rerender."""
    candidates = parent["layout_candidates"]
    local = candidates[0].get("policy_id") == LOCAL_LAYOUT_POLICY
    validate_layout_candidates(candidates, 8 if local or candidates[0].get("policy_id") == FINAL_LAYOUT_POLICY else 4)
    keys = {"policy_id", "musical_projection_sha256", "selected_candidate_id", "attempts"}
    if local:
        keys |= {"baseline_conflicts", "mei_music_tokens_sha256"}
    if type(evidence) is not dict or set(evidence) != keys or evidence["policy_id"] != candidates[0]["policy_id"]:
        raise ValueError("INVALID_LAYOUT_SELECTION_EVIDENCE")
    attempts = evidence["attempts"]
    if type(attempts) is not list or not 1 <= len(attempts) <= len(candidates):
        raise ValueError("INVALID_ACTUAL_LAYOUT_ATTEMPTS")
    for index, attempt in enumerate(attempts):
        if type(attempt) is not dict or set(attempt) != {"candidate_id", "candidate_sha256", "status", "reason_code"}:
            raise ValueError("INVALID_LAYOUT_ATTEMPT_RECORD")
        selected = index == len(attempts) - 1
        if (attempt["candidate_id"] != candidates[index]["candidate_id"]
                or attempt["candidate_sha256"] != canonical_sha256(candidates[index])
                or attempt["status"] != ("SELECTED" if selected else "REJECTED")
                or (attempt["reason_code"] != "PASSED" if selected else attempt["reason_code"] not in {
                    "HARD_ENGRAVING_COLLISION", "HARD_TEXT_ENGRAVING_COLLISION"})):
            raise ValueError("LAYOUT_ATTEMPT_PREFIX_BINDING_MISMATCH")
    candidate = candidates[len(attempts) - 1]
    if (evidence["selected_candidate_id"] != candidate["candidate_id"]
            or evidence["musical_projection_sha256"] != canonical_sha256(musical_projection(score))
            or engraving.native_layout.as_mapping() != candidate):
        raise ValueError("SELECTED_LAYOUT_MUSIC_BINDING_MISMATCH")
    if local:
        from score_data_generator.core.local_layout import derive_local_visual, verify_visual_only_mei
        from score_data_generator.mei.general import write_general_mei
        conflicts = evidence["baseline_conflicts"]
        if type(conflicts) is not list or (candidate["candidate_id"] == "baseline" and conflicts):
            raise ValueError("INVALID_BASELINE_LOCAL_CONFLICTS")
        expected = derive_local_visual(score, candidate, conflicts)
        if engraving.local_visual != expected:
            raise ValueError("LOCAL_LAYOUT_SOURCE_OWNER_DERIVATION_MISMATCH")
        original = replace(engraving, layout=replace(engraving.layout, native_layout=None, local_visual=None))
        token_hash = verify_visual_only_mei(write_general_mei(score, original),
            write_general_mei(score, engraving), engraving.local_visual)
        if token_hash != evidence["mei_music_tokens_sha256"]:
            raise ValueError("LOCAL_LAYOUT_SERIALIZED_MUSIC_BINDING_MISMATCH")
    return candidate
