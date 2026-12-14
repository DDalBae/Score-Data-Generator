"""Small, safe JSON/report I/O shared by caches and transactional stores."""
from __future__ import annotations
import uuid
from pathlib import Path
from typing import Any
from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.contracts.json_codec import parse_json_strict
from score_data_generator.filesystem.safety import directory, read_regular


def read_json(path: Path) -> Any:
    return parse_json_strict(read_regular(path, "JSON record")[0])


def write_json(path: Path, value: Any) -> None:
    payload = canonical_json_bytes(value)
    directory(path.parent, "record parent")
    with path.open("xb") as stream:
        stream.write(payload)


def safe_mkdir_chain(path: Path) -> None:
    missing = []
    current = path
    while not current.exists() and not current.is_symlink():
        missing.append(current)
        current = current.parent
    directory(current, "existing output ancestor")
    for item in reversed(missing):
        item.mkdir()
        directory(item, "new output directory")


def publish_report(path: Path, payload: bytes) -> None:
    """Atomic task-report replacement; never follows a hostile leaf link."""
    parent, parent_identity = directory(path.parent, "report parent")
    if path.exists() or path.is_symlink():
        read_regular(path, "previous task report")
    temporary = parent / (".report-" + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(payload)
        if directory(parent, "report parent")[1] != parent_identity:
            raise ValueError("report directory ownership changed")
        if path.exists() or path.is_symlink():
            read_regular(path, "previous task report")
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
