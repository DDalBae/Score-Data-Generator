"""Bounded shared-blob writing; source paths are never deduplicated as authority."""
import os

from .archive import partition, tar_size, write_shard
from .contract import CODEC, require
from .shared_storage import plan_blobs


def write_shared_shards(stage, items, payload, *, max_shard_bytes, max_physical_bytes, journal=None):
    blobs, aliases = plan_blobs(items)
    groups = partition(blobs, max_shard_bytes)
    minimum_bytes = sum(tar_size(sum(512 + ((item["size_bytes"] + 511) // 512) * 512
        for item in group)) for group in groups)
    require(minimum_bytes <= max_physical_bytes, "PHYSICAL_PACKAGE_BUDGET_EXCEEDED")
    if journal is None:
        (stage / "shards").mkdir()
    else:
        from score_data_generator.filesystem.safety import directory
        require(not journal.published or (stage / "shards").is_dir(), "EXPORT_PUBLISHED_SHARDS_MISSING")
        (stage / "shards").mkdir(exist_ok=True)
        directory(stage / "shards", "resumable shared shards")

    def read_blob(blob):
        first = None
        # Every distinct mutable source path is actually read and hashed by the
        # writer callback, including aliases. At most two member byte strings
        # coexist; no whole-corpus payload cache or external alias is produced.
        for item in aliases[blob["path"]]:
            value = payload(item)
            if first is None:
                first = value
            else:
                require(value == first, "SHARED_SOURCE_BYTES_DIFFER")
        return first

    shards = []
    for number, group in enumerate(groups):
        path = f"shards/part-{number:05d}.tar"
        if journal is None:
            written = write_shard(stage / path, group, read_blob, durable=True)
            require(written["size_bytes"] <= max_shard_bytes, "ACTUAL_SHARD_BUDGET")
            descriptor = {"path": path, **written, "codec": CODEC, "member_count": len(group)}
        else:
            descriptor = journal.shard(number, group, read_blob)
        shards.append(descriptor)
        for blob in group:
            blob["storage"] = {"path": path, "member": blob["path"]}
    return blobs, shards


def write_durable(path, payload):
    """New shared mode flushes each complete staged file before publication."""
    with path.open("xb") as stream:
        require(stream.write(payload) == len(payload), "TRUNCATED_PACKAGE_WRITE")
        stream.flush()
        os.fsync(stream.fileno())
