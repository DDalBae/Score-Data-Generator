"""Fail-closed, portable path checks shared by run stores and resource setup."""
from __future__ import annotations

import os
import stat
import unicodedata
from hashlib import sha256
from pathlib import Path

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_FORBIDDEN = frozenset('<>:"|?*')
_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)})


class IntegrityError(RuntimeError):
    """Immutable bytes, path ownership or an integrity binding differ."""


class PathSafetyError(IntegrityError):
    """A filesystem source, destination or inventory failed closed."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise PathSafetyError(message)


def absolute(value: Path | str, role: str) -> Path:
    require(Path(value).is_absolute(), f"{role} must be absolute")
    return Path(os.path.abspath(os.fspath(value)))


def identity(info: os.stat_result) -> tuple[int, int]:
    return int(info.st_dev), int(info.st_ino)


def is_reparse(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(int(getattr(info, "st_file_attributes", 0)) & _REPARSE)


def check_chain(path: Path, role: str) -> None:
    for item in reversed((path, *path.parents)):
        try:
            info = item.lstat()
        except FileNotFoundError as exc:
            raise PathSafetyError(f"{role} component is missing: {item}") from exc
        require(not is_reparse(info), f"{role} crosses a symlink or reparse point: {item}")


def directory(path: Path, role: str) -> tuple[Path, tuple[int, int]]:
    check_chain(path, role)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode), f"{role} must be a real directory: {path}")
    return path.resolve(strict=True), identity(info)


def safe_parts(value: str, role: str) -> tuple[str, ...]:
    if not isinstance(value, str):
        raise PathSafetyError(f"{role} must be a string")
    parts = tuple(value.split("/"))
    invalid = not value or "\x00" in value or "\\" in value or "//" in value or value.startswith("/")
    invalid |= unicodedata.normalize("NFC", value) != value
    invalid |= any(part in {"", ".", ".."} for part in parts)
    for part in parts:
        invalid |= part.endswith((" ", ".")) or part.split(".", 1)[0].upper() in _DEVICES
        invalid |= any(char in _FORBIDDEN or ord(char) < 32 for char in part)
    require(not invalid, f"{role} is not a safe portable relative path: {value!r}")
    return parts


def read_regular(path: Path, role: str) -> tuple[bytes, tuple[int, int]]:
    check_chain(path.parent, f"{role} parent")
    try:
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode) and not is_reparse(before), f"{role} is not a regular file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
    except (OSError, PathSafetyError) as exc:
        raise PathSafetyError(f"cannot open {role}: {path}") from exc
    opened = os.fstat(descriptor)
    if not stat.S_ISREG(opened.st_mode) or is_reparse(opened) or identity(before) != identity(opened):
        os.close(descriptor)
        raise PathSafetyError(f"{role} changed while opening: {path}")
    with os.fdopen(descriptor, "rb", closefd=True) as stream:
        payload = stream.read()
        final = os.fstat(stream.fileno())
    stable = identity(final) == identity(opened) and final.st_size == opened.st_size == len(payload)
    require(stable, f"{role} changed while reading: {path}")
    return payload, identity(final)


def hash_regular(path: Path, role: str) -> str:
    """Validate and hash a potentially large file with a bounded read buffer."""
    check_chain(path.parent, f"{role} parent")
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not is_reparse(before), f"{role} is not a regular file")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    opened = os.fstat(descriptor)
    if not stat.S_ISREG(opened.st_mode) or is_reparse(opened) or identity(before) != identity(opened):
        os.close(descriptor)
        raise PathSafetyError(f"{role} changed while opening: {path}")
    digest, size = sha256(), 0
    with os.fdopen(descriptor, "rb", closefd=True) as stream:
        while block := stream.read(65536):
            digest.update(block)
            size += len(block)
        final = os.fstat(stream.fileno())
    stable = (identity(final) == identity(opened) and final.st_size == opened.st_size == size
              and final.st_mtime_ns == opened.st_mtime_ns)
    require(stable, f"{role} changed while reading: {path}")
    return digest.hexdigest()


def files(root: Path) -> tuple[Path, ...]:
    found = []
    pending = [root]
    while pending:
        parent = pending.pop()
        directory(parent, "tree directory")
        with os.scandir(parent) as scan:
            entries = sorted(scan, key=lambda item: item.name)
        for entry in entries:
            info = entry.stat(follow_symlinks=False)
            path = Path(entry.path)
            require(not is_reparse(info), f"tree contains a symlink or reparse point: {path}")
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                found.append(path)
            else:
                raise PathSafetyError(f"tree contains a non-regular entry: {path}")
    return tuple(found)


def validate_external_root(root: Path, protected_roots: tuple[Path, ...]) -> Path:
    """Reject lexical aliases and ancestor/descendant overlap before any write."""
    candidate = absolute(root, "task output")
    ancestor = candidate
    while not ancestor.exists() and not ancestor.is_symlink():
        ancestor = ancestor.parent
    directory(ancestor, "task output ancestor")
    resolved = candidate.resolve()
    from .locations import RESERVED_NAMES
    require(not any(part.casefold() in RESERVED_NAMES for part in resolved.parts),
            "task output overlaps a reserved store")
    for protected in protected_roots:
        protected = protected.resolve()
        if resolved == protected or resolved.is_relative_to(protected) or protected.is_relative_to(resolved):
            raise PathSafetyError("task output overlaps a protected root")
    return resolved
