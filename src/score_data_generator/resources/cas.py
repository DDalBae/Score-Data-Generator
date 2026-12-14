"""Verified reads from the external SHA-256 asset store."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Mapping


class AssetIntegrityError(RuntimeError):
    """Raised when a content-addressed blob fails its declared identity."""


class AssetStore:
    def __init__(self, root: Path, lock_path: Path):
        self.root = root
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        self.lock: Mapping[str, Any] = lock
        self.entries = {row["asset_id"]: row for row in lock["entries"]}

    def entry(self, asset_id: str) -> Mapping[str, Any]:
        try:
            return self.entries[asset_id]
        except KeyError as exc:
            raise KeyError(f"asset is not locked: {asset_id}") from exc

    def blob_path(self, asset_id: str) -> Path:
        row = self.entry(asset_id)
        return self.root / row["cas_relpath"]

    def read_bytes(self, asset_id: str) -> bytes:
        row = self.entry(asset_id)
        payload = self.blob_path(asset_id).read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if len(payload) != row["size_bytes"] or digest != row["sha256"]:
            raise AssetIntegrityError(f"asset identity mismatch: {asset_id}")
        return payload

    def materialize_file(self, asset_id: str, destination: Path) -> Path:
        payload = self.read_bytes(asset_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(payload)
        return destination

    def materialize_group(self, prefix: str, destination: Path) -> int:
        rows = [row for key, row in self.entries.items() if key.startswith(prefix)]
        for row in sorted(rows, key=lambda item: item["logical_path"].casefold()):
            source = self.blob_path(row["asset_id"])
            payload = self.read_bytes(row["asset_id"])
            target = destination / Path(row["logical_path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != row["sha256"]:
                raise AssetIntegrityError(f"materialized asset mismatch: {row['asset_id']}")
            if len(payload) != target.stat().st_size:
                raise AssetIntegrityError(f"materialized size mismatch: {row['asset_id']}")
        return len(rows)

