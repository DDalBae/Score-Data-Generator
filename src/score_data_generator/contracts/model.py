"""Typed, runtime-neutral contract records and lifecycle validation."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Mapping

from .json_codec import canonical_json_bytes, canonical_sha256

SCHEMA_VERSION = "omr_contract_v1"
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class ContractValidationError(ValueError):
    """Raised when a contract record is structurally or semantically invalid."""


class ContractTransitionError(ContractValidationError):
    """Raised when a lifecycle transition is not permitted."""


class ContractKind(StrEnum):
    FULL_IO_ORACLE = "FULL_IO_ORACLE"
    SEMANTIC_INVARIANT = "SEMANTIC_INVARIANT"
    NEGATIVE_RECEIPT = "NEGATIVE_RECEIPT"
    PLAUSIBILITY_REFERENCE = "PLAUSIBILITY_REFERENCE"


class ContractStatus(StrEnum):
    PLANNED_EXTRACTION = "PLANNED_EXTRACTION"
    LEGACY_ORACLE_CAPTURED = "LEGACY_ORACLE_CAPTURED"
    DIFFERENTIAL_VERIFIED = "DIFFERENTIAL_VERIFIED"
    HUMAN_REVIEWED = "HUMAN_REVIEWED"
    PROMOTED_GOLDEN = "PROMOTED_GOLDEN"
    TRAINING_ADMITTED = "TRAINING_ADMITTED"
    BLOCKED_RESOURCE = "BLOCKED_RESOURCE"
    BLOCKED_LICENSE = "BLOCKED_LICENSE"
    BLOCKED_MISSING_PARAMETERS = "BLOCKED_MISSING_PARAMETERS"
    BLOCKED_TOOLCHAIN = "BLOCKED_TOOLCHAIN"


class EvidenceScope(StrEnum):
    FULL_IO = "FULL_IO"
    SEMANTIC_WITNESS = "SEMANTIC_WITNESS"


class OutputIdentityType(StrEnum):
    BYTES_SHA256 = "BYTES_SHA256"
    PIXELS_SHA256 = "PIXELS_SHA256"
    STRUCTURAL_SHA256 = "STRUCTURAL_SHA256"
    SEMANTIC_SHA256 = "SEMANTIC_SHA256"


class ComparisonMode(StrEnum):
    EXACT_BYTES = "EXACT_BYTES"
    EXACT_PIXELS = "EXACT_PIXELS"
    STRUCTURAL_NORMALIZED = "STRUCTURAL_NORMALIZED"
    SEMANTIC_PROJECTION = "SEMANTIC_PROJECTION"


def _strict_keys(
    value: Mapping[str, Any],
    *,
    required: frozenset[str],
    optional: frozenset[str] = frozenset(),
    label: str,
) -> None:
    if not isinstance(value, Mapping):
        raise ContractValidationError(f"{label} must be a JSON object")
    keys = set(value)
    if keys != required | (keys & optional):
        missing = sorted(required - keys)
        extra = sorted(keys - required - optional)
        raise ContractValidationError(
            f"{label} keys mismatch; missing={missing}, extra={extra}"
        )


def _text(value: Any, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ContractValidationError(f"{label} must be a non-empty string")
    if unicodedata.normalize("NFC", value) != value:
        raise ContractValidationError(f"{label} must already be NFC-normalized")
    return value


def _sha256(value: Any, *, label: str) -> str:
    value = _text(value, label=label)
    if not _SHA256_PATTERN.fullmatch(value):
        raise ContractValidationError(f"{label} must be a lowercase SHA-256 hex digest")
    return value


def _size(value: Any, *, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ContractValidationError(f"{label} must be a non-negative integer")
    return value


def _enum(enum_type: type[StrEnum], value: Any, *, label: str) -> StrEnum:
    if not isinstance(value, str):
        raise ContractValidationError(f"{label} must be a string enum value")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ContractValidationError(f"unsupported {label}: {value!r}") from exc


@dataclass(frozen=True, slots=True)
class SourceArtifactIdentity:
    role: str
    locator: str
    sha256: str
    size_bytes: int

    def __post_init__(self) -> None:
        _text(self.role, label="source artifact role")
        _text(self.locator, label="source artifact locator")
        _sha256(self.sha256, label="source artifact sha256")
        _size(self.size_bytes, label="source artifact size_bytes")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "SourceArtifactIdentity":
        fields = frozenset(("role", "locator", "sha256", "size_bytes"))
        _strict_keys(value, required=fields, label="source artifact")
        return cls(**{name: value[name] for name in fields})

    def as_mapping(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "locator": self.locator,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }


@dataclass(frozen=True, slots=True)
class ProvenanceIdentity:
    source_system: str
    source_revision: str
    artifacts: tuple[SourceArtifactIdentity, ...]
    capture_id: str | None = None

    def __post_init__(self) -> None:
        _text(self.source_system, label="provenance source_system")
        _text(self.source_revision, label="provenance source_revision")
        if not isinstance(self.artifacts, tuple) or not self.artifacts:
            raise ContractValidationError("provenance artifacts must be a non-empty tuple")
        if not all(isinstance(row, SourceArtifactIdentity) for row in self.artifacts):
            raise ContractValidationError("provenance artifacts must be typed identities")
        roles = [row.role for row in self.artifacts]
        if len(roles) != len(set(roles)):
            raise ContractValidationError("provenance artifact roles must be unique")
        if self.capture_id is not None:
            _text(self.capture_id, label="provenance capture_id")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ProvenanceIdentity":
        required = frozenset(("source_system", "source_revision", "artifacts"))
        _strict_keys(
            value, required=required, optional=frozenset(("capture_id",)), label="provenance"
        )
        artifacts = value["artifacts"]
        if not isinstance(artifacts, list):
            raise ContractValidationError("provenance artifacts must be a JSON array")
        return cls(
            source_system=value["source_system"],
            source_revision=value["source_revision"],
            artifacts=tuple(SourceArtifactIdentity.from_mapping(row) for row in artifacts),
            capture_id=value.get("capture_id"),
        )

    def as_mapping(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "source_system": self.source_system,
            "source_revision": self.source_revision,
            "artifacts": [row.as_mapping() for row in self.artifacts],
        }
        if self.capture_id is not None:
            result["capture_id"] = self.capture_id
        return result


@dataclass(frozen=True, slots=True)
class LockReferences:
    asset_lock_sha256: str
    toolchain_lock_sha256: str
    resource_lock_sha256: str | None = None

    def __post_init__(self) -> None:
        _sha256(self.asset_lock_sha256, label="asset lock sha256")
        _sha256(self.toolchain_lock_sha256, label="toolchain lock sha256")
        if self.resource_lock_sha256 is not None:
            _sha256(self.resource_lock_sha256, label="resource lock sha256")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "LockReferences":
        required = frozenset(("asset_lock_sha256", "toolchain_lock_sha256"))
        _strict_keys(
            value,
            required=required,
            optional=frozenset(("resource_lock_sha256",)),
            label="lock references",
        )
        return cls(
            asset_lock_sha256=value["asset_lock_sha256"],
            toolchain_lock_sha256=value["toolchain_lock_sha256"],
            resource_lock_sha256=value.get("resource_lock_sha256"),
        )

    def as_mapping(self) -> dict[str, Any]:
        result = {
            "asset_lock_sha256": self.asset_lock_sha256,
            "toolchain_lock_sha256": self.toolchain_lock_sha256,
        }
        if self.resource_lock_sha256 is not None:
            result["resource_lock_sha256"] = self.resource_lock_sha256
        return result


@dataclass(frozen=True, slots=True)
class ExpectedOutputIdentity:
    name: str
    identity_type: OutputIdentityType
    sha256: str
    asset_id: str | None = None
    size_bytes: int | None = None

    def __post_init__(self) -> None:
        _text(self.name, label="expected output name")
        if not isinstance(self.identity_type, OutputIdentityType):
            raise ContractValidationError("expected output identity_type must be typed")
        _sha256(self.sha256, label="expected output sha256")
        if self.asset_id is not None:
            _text(self.asset_id, label="expected output asset_id")
        if self.size_bytes is not None:
            _size(self.size_bytes, label="expected output size_bytes")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ExpectedOutputIdentity":
        required = frozenset(("name", "identity_type", "sha256"))
        optional = frozenset(("asset_id", "size_bytes"))
        _strict_keys(value, required=required, optional=optional, label="expected output")
        return cls(
            name=value["name"],
            identity_type=_enum(
                OutputIdentityType, value["identity_type"], label="output identity type"
            ),
            sha256=value["sha256"],
            asset_id=value.get("asset_id"),
            size_bytes=value.get("size_bytes"),
        )

    def as_mapping(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "name": self.name,
            "identity_type": self.identity_type.value,
            "sha256": self.sha256,
        }
        if self.asset_id is not None:
            result["asset_id"] = self.asset_id
        if self.size_bytes is not None:
            result["size_bytes"] = self.size_bytes
        return result


@dataclass(frozen=True, slots=True)
class TolerancePolicy:
    output_name: str
    comparison: ComparisonMode
    normalization_id: str | None = None
    projection_id: str | None = None
    absolute_epsilon: float | None = None
    relative_epsilon: float | None = None

    def __post_init__(self) -> None:
        _text(self.output_name, label="tolerance output_name")
        if not isinstance(self.comparison, ComparisonMode):
            raise ContractValidationError("tolerance comparison must be typed")
        self._validate_parameters()

    def _validate_parameters(self) -> None:
        if self.normalization_id is not None:
            _text(self.normalization_id, label="tolerance normalization_id")
        if self.projection_id is not None:
            _text(self.projection_id, label="tolerance projection_id")
        for label, value in (
            ("absolute_epsilon", self.absolute_epsilon),
            ("relative_epsilon", self.relative_epsilon),
        ):
            if value is not None and (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ContractValidationError(f"tolerance {label} must be finite and non-negative")
        if self.comparison is ComparisonMode.STRUCTURAL_NORMALIZED:
            if self.normalization_id is None or self.projection_id is not None:
                raise ContractValidationError("structural comparison requires only normalization_id")
        elif self.comparison is ComparisonMode.SEMANTIC_PROJECTION:
            if self.projection_id is None or self.normalization_id is not None:
                raise ContractValidationError("semantic comparison requires only projection_id")
        elif any(
            value is not None
            for value in (
                self.normalization_id,
                self.projection_id,
                self.absolute_epsilon,
                self.relative_epsilon,
            )
        ):
            raise ContractValidationError("exact comparisons cannot declare tolerance parameters")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "TolerancePolicy":
        required = frozenset(("output_name", "comparison"))
        optional = frozenset(
            ("normalization_id", "projection_id", "absolute_epsilon", "relative_epsilon")
        )
        _strict_keys(value, required=required, optional=optional, label="tolerance policy")
        return cls(
            output_name=value["output_name"],
            comparison=_enum(ComparisonMode, value["comparison"], label="comparison mode"),
            normalization_id=value.get("normalization_id"),
            projection_id=value.get("projection_id"),
            absolute_epsilon=value.get("absolute_epsilon"),
            relative_epsilon=value.get("relative_epsilon"),
        )

    def as_mapping(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "output_name": self.output_name,
            "comparison": self.comparison.value,
        }
        for name in (
            "normalization_id",
            "projection_id",
            "absolute_epsilon",
            "relative_epsilon",
        ):
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        return result


_BLOCKED_STATUSES = frozenset(
    (
        ContractStatus.BLOCKED_RESOURCE,
        ContractStatus.BLOCKED_LICENSE,
        ContractStatus.BLOCKED_MISSING_PARAMETERS,
        ContractStatus.BLOCKED_TOOLCHAIN,
    )
)


@dataclass(frozen=True, slots=True)
class ContractRecord:
    schema_version: str
    contract_id: str
    kind: ContractKind
    status: ContractStatus
    evidence_scope: EvidenceScope
    subject_id: str
    provenance: ProvenanceIdentity
    locks: LockReferences
    expected_outputs: tuple[ExpectedOutputIdentity, ...]
    tolerances: tuple[TolerancePolicy, ...]

    def __post_init__(self) -> None:
        self.validate()

    @classmethod
    def create(
        cls,
        *,
        kind: ContractKind,
        status: ContractStatus,
        evidence_scope: EvidenceScope,
        subject_id: str,
        provenance: ProvenanceIdentity,
        locks: LockReferences,
        expected_outputs: tuple[ExpectedOutputIdentity, ...],
        tolerances: tuple[TolerancePolicy, ...],
    ) -> "ContractRecord":
        identity = cls._identity_from_parts(
            kind=kind,
            evidence_scope=evidence_scope,
            subject_id=subject_id,
            provenance=provenance,
            locks=locks,
            expected_outputs=expected_outputs,
            tolerances=tolerances,
        )
        return cls(
            schema_version=SCHEMA_VERSION,
            contract_id=derive_contract_id(identity),
            kind=kind,
            status=status,
            evidence_scope=evidence_scope,
            subject_id=subject_id,
            provenance=provenance,
            locks=locks,
            expected_outputs=expected_outputs,
            tolerances=tolerances,
        )

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ContractRecord":
        fields = frozenset(
            (
                "schema_version",
                "contract_id",
                "kind",
                "status",
                "evidence_scope",
                "subject_id",
                "provenance",
                "locks",
                "expected_outputs",
                "tolerances",
            )
        )
        _strict_keys(value, required=fields, label="contract")
        outputs = value["expected_outputs"]
        tolerances = value["tolerances"]
        if not isinstance(outputs, list) or not isinstance(tolerances, list):
            raise ContractValidationError("expected_outputs and tolerances must be JSON arrays")
        return cls(
            schema_version=value["schema_version"],
            contract_id=value["contract_id"],
            kind=_enum(ContractKind, value["kind"], label="contract kind"),
            status=_enum(ContractStatus, value["status"], label="contract status"),
            evidence_scope=_enum(EvidenceScope, value["evidence_scope"], label="evidence scope"),
            subject_id=value["subject_id"],
            provenance=ProvenanceIdentity.from_mapping(value["provenance"]),
            locks=LockReferences.from_mapping(value["locks"]),
            expected_outputs=tuple(ExpectedOutputIdentity.from_mapping(row) for row in outputs),
            tolerances=tuple(TolerancePolicy.from_mapping(row) for row in tolerances),
        )

    @staticmethod
    def _identity_from_parts(
        *,
        kind: ContractKind,
        evidence_scope: EvidenceScope,
        subject_id: str,
        provenance: ProvenanceIdentity,
        locks: LockReferences,
        expected_outputs: tuple[ExpectedOutputIdentity, ...],
        tolerances: tuple[TolerancePolicy, ...],
    ) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": kind.value,
            "evidence_scope": evidence_scope.value,
            "subject_id": subject_id,
            "provenance": provenance.as_mapping(),
            "locks": locks.as_mapping(),
            "expected_outputs": [row.as_mapping() for row in expected_outputs],
            "tolerances": [row.as_mapping() for row in tolerances],
        }

    def identity_mapping(self) -> dict[str, Any]:
        """Return immutable assertion content; lifecycle status is deliberately excluded."""

        return self._identity_from_parts(
            kind=self.kind,
            evidence_scope=self.evidence_scope,
            subject_id=self.subject_id,
            provenance=self.provenance,
            locks=self.locks,
            expected_outputs=self.expected_outputs,
            tolerances=self.tolerances,
        )

    def as_mapping(self) -> dict[str, Any]:
        result = self.identity_mapping()
        result["contract_id"] = self.contract_id
        result["status"] = self.status.value
        return result

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.as_mapping())

    def validate(self) -> None:
        if self.schema_version != SCHEMA_VERSION:
            raise ContractValidationError("unsupported contract schema_version")
        if not isinstance(self.kind, ContractKind) or not isinstance(self.status, ContractStatus):
            raise ContractValidationError("contract kind and status must be typed enums")
        if not isinstance(self.evidence_scope, EvidenceScope):
            raise ContractValidationError("contract evidence_scope must be typed")
        _text(self.subject_id, label="contract subject_id")
        if not isinstance(self.provenance, ProvenanceIdentity) or not isinstance(
            self.locks, LockReferences
        ):
            raise ContractValidationError("contract provenance and locks must be typed")
        if not isinstance(self.expected_outputs, tuple) or not isinstance(self.tolerances, tuple):
            raise ContractValidationError("contract outputs and tolerances must be tuples")
        self._validate_scope_and_outputs()
        expected_id = derive_contract_id(self.identity_mapping())
        if self.contract_id != expected_id:
            raise ContractValidationError("contract_id does not match immutable contract content")

    def _validate_scope_and_outputs(self) -> None:
        if self.kind is ContractKind.FULL_IO_ORACLE:
            if self.evidence_scope is not EvidenceScope.FULL_IO:
                raise ContractValidationError("FULL_IO_ORACLE requires FULL_IO evidence_scope")
        elif self.evidence_scope is not EvidenceScope.SEMANTIC_WITNESS:
            raise ContractValidationError("non-full-I/O kinds require SEMANTIC_WITNESS scope")
        if self.status in _BLOCKED_STATUSES and self.evidence_scope is not EvidenceScope.FULL_IO:
            raise ContractValidationError("blocked statuses apply only to full-I/O contracts")
        names = [row.name for row in self.expected_outputs]
        tolerance_names = [row.output_name for row in self.tolerances]
        if len(names) != len(set(names)) or len(tolerance_names) != len(set(tolerance_names)):
            raise ContractValidationError("output and tolerance names must each be unique")
        if set(names) != set(tolerance_names):
            raise ContractValidationError("every expected output requires one separate tolerance policy")
        policy_by_name = {row.output_name: row.comparison for row in self.tolerances}
        compatible = {
            OutputIdentityType.BYTES_SHA256: ComparisonMode.EXACT_BYTES,
            OutputIdentityType.PIXELS_SHA256: ComparisonMode.EXACT_PIXELS,
            OutputIdentityType.STRUCTURAL_SHA256: ComparisonMode.STRUCTURAL_NORMALIZED,
            OutputIdentityType.SEMANTIC_SHA256: ComparisonMode.SEMANTIC_PROJECTION,
        }
        for output in self.expected_outputs:
            if policy_by_name[output.name] is not compatible[output.identity_type]:
                raise ContractValidationError(
                    f"output {output.name!r} identity and tolerance comparison are incompatible"
                )
        may_be_empty = self.status is ContractStatus.PLANNED_EXTRACTION or self.status in _BLOCKED_STATUSES
        if not names and not may_be_empty:
            raise ContractValidationError("captured or verified contracts require expected outputs")


def derive_contract_id(identity_payload: Mapping[str, Any]) -> str:
    """Derive a stable ID from immutable assertion content, excluding lifecycle state."""

    return f"contract-sha256-{canonical_sha256(identity_payload)}"


_TRANSITIONS: dict[ContractStatus, frozenset[ContractStatus]] = {
    ContractStatus.PLANNED_EXTRACTION: frozenset(
        (ContractStatus.LEGACY_ORACLE_CAPTURED, *_BLOCKED_STATUSES)
    ),
    ContractStatus.LEGACY_ORACLE_CAPTURED: frozenset((ContractStatus.DIFFERENTIAL_VERIFIED,)),
    ContractStatus.DIFFERENTIAL_VERIFIED: frozenset((ContractStatus.HUMAN_REVIEWED,)),
    ContractStatus.HUMAN_REVIEWED: frozenset((ContractStatus.PROMOTED_GOLDEN,)),
    ContractStatus.PROMOTED_GOLDEN: frozenset((ContractStatus.TRAINING_ADMITTED,)),
    ContractStatus.TRAINING_ADMITTED: frozenset(),
    **{status: frozenset((ContractStatus.PLANNED_EXTRACTION,)) for status in _BLOCKED_STATUSES},
}
_MANUAL_ONLY = frozenset(
    (
        ContractStatus.HUMAN_REVIEWED,
        ContractStatus.PROMOTED_GOLDEN,
        ContractStatus.TRAINING_ADMITTED,
    )
)


def validate_status_transition(
    current: ContractStatus,
    target: ContractStatus,
    *,
    automatic: bool,
) -> None:
    """Validate one adjacent transition and enforce the automatic verification ceiling."""

    if not isinstance(current, ContractStatus) or not isinstance(target, ContractStatus):
        raise ContractTransitionError("status transitions require typed ContractStatus values")
    if current is target:
        return
    if automatic and target in _MANUAL_ONLY:
        raise ContractTransitionError("automatic transitions cannot reach HUMAN_REVIEWED or above")
    if target not in _TRANSITIONS[current]:
        raise ContractTransitionError(f"invalid contract status transition: {current} -> {target}")


def transition_status(
    contract: ContractRecord,
    target: ContractStatus,
    *,
    automatic: bool,
) -> ContractRecord:
    """Return an immutable record with validated lifecycle state and the same content ID."""

    validate_status_transition(contract.status, target, automatic=automatic)
    return replace(contract, status=target)
