"""Strict parsing and canonical encoding for runtime-neutral contracts."""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any


class ContractEncodingError(ValueError):
    """Raised when a value cannot be represented by the locked JSON codec."""


def _require_nfc(value: str, *, role: str) -> str:
    if unicodedata.normalize("NFC", value) != value:
        raise ContractEncodingError(f"{role} must already be NFC-normalized")
    return value


def _normalize(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, str):
        return _require_nfc(value, role="JSON string")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ContractEncodingError("non-finite JSON numbers are forbidden")
        return value
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, child in value.items():
            if not isinstance(key, str) or key in result:
                raise ContractEncodingError("JSON object keys must be unique strings")
            result[_require_nfc(key, role="JSON object key")] = _normalize(child)
        return result
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        return [_normalize(child) for child in value]
    raise ContractEncodingError(f"unsupported value: {type(value).__name__}")


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ContractEncodingError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_constant(token: str) -> None:
    raise ContractEncodingError(f"non-finite JSON number is forbidden: {token}")


def parse_json_strict(payload: str | bytes | bytearray) -> Any:
    """Parse one JSON value while rejecting duplicate keys, NaN, and non-NFC text."""

    try:
        if isinstance(payload, (bytes, bytearray)):
            payload = bytes(payload).decode("utf-8", errors="strict")
        if not isinstance(payload, str):
            raise TypeError("JSON payload must be str or UTF-8 bytes")
        value = json.loads(
            payload,
            object_pairs_hook=_reject_duplicate_pairs,
            parse_constant=_reject_constant,
        )
    except ContractEncodingError:
        raise
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractEncodingError(f"invalid strict JSON: {exc}") from exc
    return _normalize(value)


def canonical_json_bytes(value: Any) -> bytes:
    """Encode validated JSON with UTF-8, sorted keys, and compact separators."""

    text = json.dumps(
        _normalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def canonical_sha256(value: Any) -> str:
    """Return the SHA-256 of the canonical JSON bytes."""

    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
