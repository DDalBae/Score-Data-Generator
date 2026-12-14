"""Fail-closed verification of the live interpreter and native render stack."""

from __future__ import annotations

import hashlib
import json
import platform
from pathlib import Path
from typing import Any, Mapping

import resvg_py
import verovio


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_rows(base: Path, rows: list[Mapping[str, Any]]) -> None:
    for row in rows:
        path = base / Path(row["relative_path"])
        if not path.is_file():
            raise RuntimeError(f"locked toolchain file is missing: {path}")
        if path.stat().st_size != row["size_bytes"] or _sha(path) != row["sha256"]:
            raise RuntimeError(f"locked toolchain file differs: {path}")


def verify_live_toolchain(lock_path: Path, *, host_profile: str | None = None) -> Mapping[str, Any]:
    from score_data_generator.filesystem.safety import read_regular
    lock_bytes = read_regular(lock_path, "native toolchain lock")[0]
    lock = json.loads(lock_bytes)
    if platform.python_version() != lock["python"]["version"]:
        raise RuntimeError("Python version differs from TOOLCHAIN_LOCK")
    toolkit_version = str(verovio.toolkit().getVersion())
    if not toolkit_version.startswith(lock["verovio"]["version"]):
        raise RuntimeError("Verovio version differs from TOOLCHAIN_LOCK")
    verovio_root = Path(verovio.__file__).resolve().parent
    resvg_root = Path(resvg_py.__file__).resolve().parent
    _verify_rows(verovio_root, lock["verovio"]["runtime_files"])
    _verify_rows(resvg_root, lock["resvg_py"]["runtime_files"])
    from .ambient import verify_ambient
    return {
        "python": platform.python_version(),
        "verovio": toolkit_version,
        "resvg_py": lock["resvg_py"]["version"],
        **verify_ambient(lock, lock_bytes, host_profile),
    }

