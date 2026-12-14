"""Stable public contract and canonical JSON API."""

from .json_codec import (
    ContractEncodingError,
    canonical_json_bytes,
    canonical_sha256,
    parse_json_strict,
)
from .model import (
    ComparisonMode,
    ContractKind,
    ContractRecord,
    ContractStatus,
    ContractTransitionError,
    ContractValidationError,
    EvidenceScope,
    ExpectedOutputIdentity,
    LockReferences,
    OutputIdentityType,
    ProvenanceIdentity,
    SourceArtifactIdentity,
    TolerancePolicy,
    derive_contract_id,
    transition_status,
    validate_status_transition,
)
from .registry import (
    REGISTRY_SCHEMA_VERSION,
    ContractRegistry,
    ContractRegistryError,
)

__all__ = [
    "ComparisonMode",
    "ContractEncodingError",
    "ContractKind",
    "ContractRecord",
    "ContractRegistry",
    "ContractRegistryError",
    "ContractStatus",
    "ContractTransitionError",
    "ContractValidationError",
    "EvidenceScope",
    "ExpectedOutputIdentity",
    "LockReferences",
    "OutputIdentityType",
    "ProvenanceIdentity",
    "REGISTRY_SCHEMA_VERSION",
    "SourceArtifactIdentity",
    "TolerancePolicy",
    "canonical_json_bytes",
    "canonical_sha256",
    "derive_contract_id",
    "parse_json_strict",
    "transition_status",
    "validate_status_transition",
]
