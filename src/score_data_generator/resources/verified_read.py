"""Worker-owned immutable resource snapshot with scene-local mutation checks.

The entire supplied membership is checked once before native initialization.
Decoders thereafter consume immutable bytes; before/after native reads the
small required/used file subset is checked against the same expected hashes.
This is point-in-time integrity checking, not an OS lock or a filesystem sandbox.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import MappingProxyType

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.safety import IntegrityError, directory, files, read_regular, safe_parts


class VerifiedResourceReader:
    def __init__(self, resource_root: Path, expected_rows: list | tuple, expected_membership_sha256: str):
        self.root, _ = directory(Path(resource_root), "worker resource root")
        if type(expected_rows) not in {list, tuple} or not expected_rows:
            raise IntegrityError("WORKER_RESOURCE_MEMBERSHIP_MISSING")
        rows = list(expected_rows)
        if canonical_sha256(rows) != expected_membership_sha256:
            raise IntegrityError("WORKER_RESOURCE_MEMBERSHIP_BINDING_MISMATCH")
        expected = {}
        required = {"asset_id", "logical_path", "sha256", "size_bytes", "cas_relpath"}
        for row in rows:
            if type(row) is not dict or set(row) != required:
                raise IntegrityError("WORKER_RESOURCE_ROW_SCHEMA_MISMATCH")
            relative = "/".join(safe_parts(row["logical_path"], "worker resource member"))
            digest, size = row["sha256"], row["size_bytes"]
            if relative in expected or type(size) is not int or size < 0:
                raise IntegrityError("WORKER_RESOURCE_ROW_IDENTITY_MISMATCH")
            if type(digest) is not str or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                raise IntegrityError("WORKER_RESOURCE_DIGEST_INVALID")
            expected[relative] = (digest, size)
        actual = {path.relative_to(self.root).as_posix() for path in files(self.root)}
        if actual != set(expected):
            raise IntegrityError("WORKER_RESOURCE_TREE_MEMBERSHIP_MISMATCH")
        self._expected = MappingProxyType(expected)
        snapshots = {relative: self._checked_bytes(relative) for relative in sorted(expected)}
        self._snapshots = MappingProxyType(snapshots)
        self.membership_sha256 = expected_membership_sha256

    def contains(self, relative: str) -> bool:
        return relative in self._expected

    def _checked_bytes(self, relative: str) -> bytes:
        relative = "/".join(safe_parts(relative, "worker resource read"))
        if relative not in self._expected:
            raise IntegrityError("UNBOUND_WORKER_RESOURCE_READ:" + relative)
        payload = read_regular(self.root / relative, "bound worker resource")[0]
        if (hashlib.sha256(payload).hexdigest(), len(payload)) != self._expected[relative]:
            raise IntegrityError("WORKER_RESOURCE_CONTENT_CHANGED:" + relative)
        return payload

    def snapshot(self, relative: str) -> bytes:
        """Immutable already-verified bytes; no mutable filesystem read."""
        if relative not in self._snapshots:
            raise IntegrityError("UNBOUND_WORKER_RESOURCE_READ:" + relative)
        return self._snapshots[relative]

    def read(self, relative: str) -> bytes:
        """Verify current file identity, then return the immutable snapshot."""
        self._checked_bytes(relative)
        return self.snapshot(relative)

    def check(self, relatives) -> None:
        """Verify each distinct native-input path once in this scene/page check."""
        for relative in sorted(set(relatives)):
            self._checked_bytes(relative)
