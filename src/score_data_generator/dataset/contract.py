"""Versioned package role, path and content bindings shared by writer and reader."""
from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path

from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.filesystem.safety import check_chain, directory, identity, is_reparse, safe_parts

SCHEMA = "sdg_portable_dataset"
CODEC = "ustar-regular-0644-uid0-gid0-mtime0-sorted-v1"
MASK_ROLES = ("amodal_staff_coverage", "overlap_ignore", "sampling_valid_mask")
ROW_ROLES = {"image", "visual", "alignment", "staff_truth", "staff_metadata", "transform", *MASK_ROLES}
DEFINITIONS = {
    "amodal_staff_coverage": "uint8 0..255 antialiased latent staff stroke coverage, not visible ink",
    "overlap_ignore": "binary staff and nonstaff overlap; ignore loss, not occlusion truth",
    "sampling_valid_mask": "binary valid source sampling domain, not visibility",
    "staff_truth": "source-derived latent line instances and note/hit-to-staff alignment",
    "visual": "actual final-ink geometry; child geometry transported by declared transform",
    "alignment": "clean source-to-visual identity links; CLEAN_PX geometry is not child geometry",
    "staff_metadata": "staff target definitions, dimensions and exact frame transform",
    "transform": "clean-to-capture mapping and appearance provenance, not semantic changes",
    "image": "actual RGB score pixels",
    "semantic": "independent composition graph, including typed sound and rational time",
    "mei": "actual renderer input for this font/layout document",
    "document": "printed page/system fragment ordering and semantic continuation endpoints",
}


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_digest(value) -> str:
    return digest(canonical_json_bytes(value))


def require(condition, code):
    if not condition:
        raise ValueError("DATASET_" + code)


def relative(root: Path, value: str) -> Path:
    return root.joinpath(*safe_parts(value, "dataset relative location"))


def _bounded_regular(path, *, maximum, expected_size=None, offset=0, length=None, single_link=False):
    """Check actual opened size before bounded reads, including a size-race guard."""
    require(type(maximum) is int and maximum > 0, "INVALID_READ_BOUND")
    check_chain(path.parent, "dataset file parent")
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not is_reparse(before), "NONREGULAR_FILE")
    require(not single_link or before.st_nlink == 1, "SHARED_PHYSICAL_HARDLINK")
    # This first check avoids opening obviously oversized/unexpected payloads.
    require(before.st_size <= maximum, "ACTUAL_FILE_EXCEEDS_READ_BOUND")
    require(expected_size is None or before.st_size == expected_size, "ACTUAL_FILE_SIZE_MISMATCH")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb", closefd=True) as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and not is_reparse(opened) and identity(opened) == identity(before), "FILE_CHANGED_WHILE_OPENING")
        require(not single_link or opened.st_nlink == 1, "SHARED_PHYSICAL_HARDLINK")
        require(opened.st_size == before.st_size and opened.st_size <= maximum, "ACTUAL_FILE_EXCEEDS_READ_BOUND")
        size = opened.st_size if length is None else length
        require(type(offset) is int and type(size) is int and 0 <= offset <= opened.st_size and 0 <= size <= opened.st_size - offset, "FILE_RANGE_BOUND")
        stream.seek(offset)
        # Whole-file reads include one sentinel byte, never an unbounded read().
        payload = stream.read(size + 1 if length is None else size)
        final = os.fstat(stream.fileno())
        require(not single_link or final.st_nlink == 1, "SHARED_PHYSICAL_HARDLINK")
        require(len(payload) == size and final.st_size == opened.st_size and identity(final) == identity(opened), "FILE_CHANGED_WHILE_READING")
    return payload


def read_file(root: Path, value: str, *, max_bytes=128 * 1024 * 1024, expected_size=None, single_link=False) -> bytes:
    return _bounded_regular(relative(root, value), maximum=max_bytes, expected_size=expected_size, single_link=single_link)


def read_range(root, value, offset, size, total_size, *, single_link=False):
    return _bounded_regular(relative(root, value), maximum=total_size, expected_size=total_size,
                            offset=offset, length=size, single_link=single_link)


def read_json(root: Path, value: str, *, max_bytes=32 * 1024 * 1024):
    return parse_json_strict(read_file(root, value, max_bytes=max_bytes))


def portable_text(value):
    """Product metadata may name logical resources, never host paths/secrets."""
    if isinstance(value, dict):
        for key, item in value.items():
            require(not any(word in key.lower() for word in ("access_token", "password", "credential")), "SECRET_FIELD")
            portable_text(item)
    elif isinstance(value, list):
        for item in value:
            portable_text(item)
    elif isinstance(value, str):
        require(not re.search(r"(?:(?<![A-Za-z0-9])[A-Za-z]:[\\/]|file://|\\\\)", value), "HOST_PATH")
        require(not value.startswith("/"), "HOST_PATH")


def validate_descriptor(item, *, allow_binary=False, allow_svg=False):
    require(type(allow_binary) is bool, "BINARY_MEDIA_POLICY")
    require(type(item) is dict and set(item) == {"path", "size_bytes", "sha256", "media_type", "storage"}, "FILE_SCHEMA")
    safe_parts(item["path"], "dataset payload path")
    require(type(item["size_bytes"]) is int and item["size_bytes"] >= 0, "FILE_SIZE")
    require(isinstance(item["sha256"], str) and re.fullmatch("[a-f0-9]{64}", item["sha256"]), "FILE_DIGEST")
    media = {"application/json", "image/png", "application/mei+xml"}
    if allow_svg:
        media.add("image/svg+xml")
    if allow_binary:
        from score_data_generator.contracts.binary_array import MEDIA_TYPE
        media.add(MEDIA_TYPE)
    require(item["media_type"] in media, "MEDIA_TYPE")
    storage = item["storage"]
    require(type(storage) is dict and set(storage) in ({"path"}, {"path", "member"}), "STORAGE_SCHEMA")
    safe_parts(storage["path"], "dataset storage path")
    if "member" in storage:
        safe_parts(storage["member"], "dataset archive member")
        require(storage["member"] == item["path"], "MEMBER_IDENTITY")


def root_directory(value) -> Path:
    return directory(Path(value), "dataset root")[0]
