"""Strict deterministic loader for the runtime-neutral contract registry."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from .json_codec import canonical_json_bytes, canonical_sha256, parse_json_strict
from .model import ContractRecord, ContractValidationError

REGISTRY_SCHEMA_VERSION = "omr_contract_registry_v1"


class ContractRegistryError(ContractValidationError):
    """Raised when a registry cannot preserve unique typed contract identity."""


@dataclass(frozen=True, slots=True)
class ContractRegistry:
    """Immutable registry whose canonical contract order is ascending contract_id."""

    schema_version: str
    contracts: tuple[ContractRecord, ...]

    def __post_init__(self) -> None:
        if self.schema_version != REGISTRY_SCHEMA_VERSION:
            raise ContractRegistryError("unsupported contract registry schema_version")
        if not isinstance(self.contracts, tuple) or not all(
            isinstance(contract, ContractRecord) for contract in self.contracts
        ):
            raise ContractRegistryError("registry contracts must be a tuple of ContractRecord")
        contract_ids = tuple(contract.contract_id for contract in self.contracts)
        if contract_ids != tuple(sorted(contract_ids)):
            raise ContractRegistryError("registry contracts must be sorted by contract_id")
        if len(contract_ids) != len(set(contract_ids)):
            raise ContractRegistryError("duplicate contract_id in registry")
        subject_ids = tuple(contract.subject_id for contract in self.contracts)
        if len(subject_ids) != len(set(subject_ids)):
            raise ContractRegistryError("duplicate subject identity in registry")

    @classmethod
    def create(cls, contracts: Iterable[ContractRecord]) -> "ContractRegistry":
        """Create a registry and canonicalize input order by content-derived ID."""

        records = tuple(contracts)
        if not all(isinstance(contract, ContractRecord) for contract in records):
            raise ContractRegistryError("registry contracts must be typed ContractRecord values")
        ordered = tuple(sorted(records, key=lambda contract: contract.contract_id))
        return cls(schema_version=REGISTRY_SCHEMA_VERSION, contracts=ordered)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ContractRegistry":
        if not isinstance(value, Mapping):
            raise ContractRegistryError("contract registry must be a JSON object")
        required = {"schema_version", "contracts"}
        if set(value) != required:
            missing = sorted(required - set(value))
            extra = sorted(set(value) - required)
            raise ContractRegistryError(
                f"contract registry keys mismatch; missing={missing}, extra={extra}"
            )
        if value["schema_version"] != REGISTRY_SCHEMA_VERSION:
            raise ContractRegistryError("unsupported contract registry schema_version")
        rows = value["contracts"]
        if not isinstance(rows, list):
            raise ContractRegistryError("registry contracts must be a JSON array")
        try:
            records = tuple(ContractRecord.from_mapping(row) for row in rows)
        except ContractValidationError as exc:
            raise ContractRegistryError(f"invalid typed contract in registry: {exc}") from exc
        return cls(schema_version=REGISTRY_SCHEMA_VERSION, contracts=records)

    @classmethod
    def from_json(cls, payload: str | bytes | bytearray) -> "ContractRegistry":
        """Strictly parse and type one registry document."""

        return cls.from_mapping(parse_json_strict(payload))

    @classmethod
    def load(cls, path: Path) -> "ContractRegistry":
        """Load one registry file without accepting the standard parser's extensions."""

        return cls.from_json(path.read_bytes())

    def as_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "contracts": [contract.as_mapping() for contract in self.contracts],
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.as_mapping())

    def digest(self) -> str:
        return canonical_sha256(self.as_mapping())

    def get(self, contract_id: str) -> ContractRecord:
        for contract in self.contracts:
            if contract.contract_id == contract_id:
                return contract
        raise KeyError(contract_id)
