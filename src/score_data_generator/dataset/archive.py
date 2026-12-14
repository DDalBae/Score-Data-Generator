"""Deterministic bounded tar writing and regular-member reading; never extract."""
from __future__ import annotations

import io
import os
from hashlib import sha256
import tarfile

from .contract import CODEC, digest, read_file, read_range, require


def tar_size(data_blocks: int) -> int:
    return ((data_blocks + 1024 + 10239) // 10240) * 10240


def partition(files, max_bytes):
    require(type(max_bytes) is int and max_bytes >= 10240, "SHARD_BUDGET_TOO_SMALL")
    shards, group, used = [], [], 0
    for item in files:
        size = 512 + ((item["size_bytes"] + 511) // 512) * 512
        require(tar_size(size) <= max_bytes, "PAYLOAD_EXCEEDS_SHARD_BUDGET")
        if group and tar_size(used + size) > max_bytes:
            shards.append(group)
            group, used = [], 0
        group.append(item)
        used += size
    if group:
        shards.append(group)
    return shards


class _HashingWriter:
    """Hash the exact append-only USTAR byte stream, including final padding."""
    def __init__(self, stream):
        self.stream, self.hasher, self.size = stream, sha256(), 0

    def write(self, value):
        count = self.stream.write(value)
        require(count == len(value), "TRUNCATED_SHARD_WRITE")
        self.hasher.update(value)
        self.size += count
        return count

    def tell(self):
        return self.size


def write_shard(path, members, read_payload, *, durable=False):
    # USTAR avoids variable PAX headers and any host uid, names or timestamps.
    with path.open("xb") as stream:
        writer = _HashingWriter(stream)
        with tarfile.open(fileobj=writer, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for item in members:
                payload = read_payload(item)
                require(len(payload) == item["size_bytes"] and digest(payload) == item["sha256"], "SOURCE_CHANGED_DURING_EXPORT")
                info = tarfile.TarInfo(item["path"])
                info.size, info.mode, info.uid, info.gid, info.mtime = len(payload), 0o644, 0, 0, 0
                info.uname = info.gname = ""
                archive.addfile(info, io.BytesIO(payload))
        if durable:
            stream.flush()
            os.fsync(stream.fileno())
    return {"size_bytes": writer.size, "sha256": writer.hasher.hexdigest()}


def index_shard(root, descriptor, expected, *, single_link=False):
    """Bound metadata and reject extra/duplicate/link members before random reads."""
    require(descriptor["codec"] == CODEC, "SHARD_CODEC")
    payload = read_file(root, descriptor["path"], max_bytes=descriptor["size_bytes"], expected_size=descriptor["size_bytes"],
        single_link=single_link)
    return index_shard_payload(payload, descriptor, expected)


def index_shard_payload(payload, descriptor, expected):
    """Validate one bounded byte buffer; no extraction and no descriptor trust.

    Sharing this exact parser lets a resumed writer compare current input bytes
    against members without allocating or reading a second complete shard.
    """
    require(descriptor["codec"] == CODEC, "SHARD_CODEC")
    require(len(payload) == descriptor["size_bytes"] and digest(payload) == descriptor["sha256"], "SHARD_CONTENT")
    positions, names = {}, []
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        for member in archive:
            require(member.name in expected and member.name not in positions, "EXTRA_OR_DUPLICATE_MEMBER")
            require(member.isfile() and member.type == tarfile.REGTYPE and not member.pax_headers,
                    "NONREGULAR_ARCHIVE_MEMBER")
            require((member.mode, member.uid, member.gid, member.mtime, member.uname, member.gname)
                    == (0o644, 0, 0, 0, "", ""), "NONDETERMINISTIC_TAR_HEADER")
            item = expected[member.name]
            require(member.size == item["size_bytes"], "ARCHIVE_MEMBER_SIZE")
            positions[member.name] = (member.offset_data, member.size)
            names.append(member.name)
    require(names == sorted(expected), "MISSING_OR_UNSORTED_MEMBER")
    blocks = sum(512 + ((item["size_bytes"] + 511) // 512) * 512 for item in expected.values())
    require(len(payload) == tar_size(blocks), "NONCANONICAL_TAR_LENGTH")
    # No hidden trailing member/data beyond the fixed zero-filled end records.
    require(not any(payload[blocks:]), "NONZERO_TAR_TRAILER")
    return positions


def member_bytes(root, storage, position, shard_size, *, single_link=False):
    payload = read_range(root, storage["path"], position[0], position[1], shard_size, single_link=single_link)
    require(len(payload) == position[1], "TRUNCATED_MEMBER")
    return payload
