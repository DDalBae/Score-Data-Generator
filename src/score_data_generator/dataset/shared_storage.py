"""Direct exact-byte aliases inside one immutable portable USTAR package.

Logical paths retain all consumer ownership and role checks. Only this explicit
wire may share a physical read; historical mutable paths never enter this index.
"""
from .contract import CODEC, canonical_digest, require, validate_descriptor

SHARED_SCHEMA = "omr_portable_shared_dataset_v1"
SHARED_MODE = "shared-tar"
SHARED_ORDERING = "lexical physical blob identity; unchanged logical payload and sample order"
_CONTENT_FIELDS = ("sha256", "size_bytes", "media_type")


def blob_path(item):
    """Type is part of identity; digest alone cannot alias different media."""
    return "blobs/" + canonical_digest({key: item[key] for key in _CONTENT_FIELDS})


def validate_alias(item):
    # Reuse the existing path/digest/size/media checks without widening its wire.
    require(type(item) is dict and set(item) == {"path", "size_bytes", "sha256", "media_type", "storage"}, "FILE_SCHEMA")
    validate_descriptor({**item, "storage": {"path": item.get("path")}})
    storage = item.get("storage")
    require(type(storage) is dict and set(storage) == {"blob_id"}, "SHARED_ALIAS_SCHEMA")
    require(storage["blob_id"] == blob_path(item), "SHARED_ALIAS_CONTENT_ID")


def plan_blobs(items):
    """Plan from descriptors only; the writer still reads every source path."""
    groups = {}
    for item in items:
        path = blob_path(item)
        groups.setdefault(path, []).append(item)
        item["storage"] = {"blob_id": path}
    blobs = [{"path": path, **{key: group[0][key] for key in _CONTENT_FIELDS}}
        for path, group in sorted(groups.items())]
    return blobs, groups


def storage_counts(files, blobs, shards):
    return {"logical_files": len(files),
        "logical_payload_bytes": sum(item["size_bytes"] for item in files),
        "physical_blobs": len(blobs),
        "physical_payload_bytes": sum(item["size_bytes"] for item in blobs),
        "physical_shard_bytes": sum(item["size_bytes"] for item in shards)}


def _identity(item):
    storage = item["storage"]
    return (item["path"], *(item[key] for key in _CONTENT_FIELDS),
        storage.get("blob_id"), storage.get("path"), storage.get("member"))


class SharedStorage:
    """Small immutable identity index, checked against mutable descriptors on use."""
    def __init__(self, manifest, *, max_member_bytes):
        policy = manifest["storage_policy"]
        require(type(policy) is dict and set(policy) == {"mode", "codec", "ordering", "max_shard_bytes",
            "max_payload_bytes", "max_physical_bytes"}, "SHARED_STORAGE_POLICY")
        require(policy["mode"] == SHARED_MODE and policy["codec"] == CODEC
            and policy["ordering"] == SHARED_ORDERING, "SHARED_STORAGE_POLICY")
        require(type(policy["max_shard_bytes"]) is int and 10240 <= policy["max_shard_bytes"] <= 256 * 1024 * 1024
            and all(type(policy[key]) is int and policy[key] > 0 for key in ("max_payload_bytes", "max_physical_bytes")),
            "SHARED_STORAGE_BOUND")
        self.files, self.blobs = {}, {}
        require(type(manifest["files"]) is list and type(manifest["blobs"]) is list, "SHARED_INVENTORY_SCHEMA")
        for item in manifest["files"]:
            validate_alias(item)
            require(item["path"] not in self.files, "DUPLICATE_FILE")
            require(item["size_bytes"] <= max_member_bytes, "CONSUMER_MEMBER_MEMORY_BOUND")
            self.files[item["path"]] = item
        for item in manifest["blobs"]:
            validate_descriptor(item)
            require(item["path"] == blob_path(item), "SHARED_BLOB_CONTENT_ID")
            require(item["path"] not in self.blobs, "DUPLICATE_BLOB")
            require(set(item["storage"]) == {"path", "member"}, "SHARED_BLOB_STORAGE")
            require(item["size_bytes"] <= max_member_bytes, "CONSUMER_MEMBER_MEMORY_BOUND")
            self.blobs[item["path"]] = item
        require(list(self.files) == sorted(self.files), "FILE_ORDER")
        require(list(self.blobs) == sorted(self.blobs), "BLOB_ORDER")
        referenced = set()
        for item in self.files.values():
            path = item["storage"]["blob_id"]
            require(path in self.blobs, "DANGLING_BLOB_ALIAS")
            require(all(item[key] == self.blobs[path][key] for key in _CONTENT_FIELDS), "SHARED_ALIAS_CONTENT")
            referenced.add(path)
        require(referenced == set(self.blobs), "UNREFERENCED_BLOB")
        self.counts = storage_counts(manifest["files"], manifest["blobs"], manifest["shards"])
        require(type(manifest["physical_storage"]) is dict
            and all(type(value) is int for value in manifest["physical_storage"].values())
            and manifest["physical_storage"] == self.counts,
            "PHYSICAL_STORAGE_COUNTS")
        require(self.counts["logical_payload_bytes"] <= policy["max_payload_bytes"], "PAYLOAD_BUDGET_EXCEEDED")
        # Snapshot only flat identity tuples; never retain a second corpus graph.
        self._files = {path: _identity(item) for path, item in self.files.items()}
        self._blobs = {path: _identity(item) for path, item in self.blobs.items()}
        self._locations = {}

    def bind_locations(self, positions, shard_sizes, *, metadata_bytes, policy):
        for path, item in self.blobs.items():
            storage = item["storage"]
            require(storage["path"] in shard_sizes and path in positions, "SHARED_BLOB_POSITION")
            offset, size = positions[path]
            total = shard_sizes[storage["path"]]
            require(type(offset) is int and offset >= 512 and offset % 512 == 0
                and size == item["size_bytes"] and size <= total - offset, "SHARED_BLOB_RANGE")
            self._locations[path] = (storage["path"], storage["member"], offset, size, total)
        self.package_bytes = self.counts["physical_shard_bytes"] + metadata_bytes
        require(self.package_bytes <= policy["max_physical_bytes"], "PHYSICAL_PACKAGE_BUDGET_EXCEEDED")

    def resolve(self, path, item, positions, shard_sizes):
        # A caller mutation cannot make a cached alias resolve to new authority.
        validate_alias(item)
        require(path in self._files and _identity(item) == self._files[path], "SHARED_LOGICAL_DESCRIPTOR_CHANGED")
        blob_id = item["storage"]["blob_id"]
        blob = self.blobs.get(blob_id)
        require(blob is not None, "DANGLING_BLOB_ALIAS")
        validate_descriptor(blob)
        require(_identity(blob) == self._blobs[blob_id], "SHARED_PHYSICAL_DESCRIPTOR_CHANGED")
        location = self._locations[blob_id]
        actual_position = positions.get(blob_id)
        require(type(actual_position) is tuple and all(type(value) is int for value in actual_position)
            and actual_position == location[2:4] and type(shard_sizes.get(location[0])) is int
            and shard_sizes[location[0]] == location[4],
            "SHARED_PHYSICAL_POSITION_CHANGED")
        # Includes content, media and actual validated archive address.
        return blob, ("shared-blob", *self._blobs[blob_id], *location)
