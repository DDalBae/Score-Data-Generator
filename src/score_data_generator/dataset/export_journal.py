"""Explicit shared-export recovery; only complete, independently checked shards reuse.

This workspace is outside the portable package. Its records describe work to
recheck, never authority to trust input bytes or silently overwrite a product.
The caller holds the output's process-lifetime export lock throughout.
"""
from pathlib import Path

from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.filesystem.operation_lock import checked_regular, file_identity, sync_directory
from score_data_generator.filesystem.safety import directory, safe_parts
from .archive import index_shard_payload, write_shard
from .contract import CODEC, canonical_digest, digest, read_file, require
from .shared_writer import write_durable

POLICY = "shared-export-resume-v1"
_RECORD_LIMIT = 32 * 1024 * 1024


def _record_bytes(value):
    return canonical_json_bytes({**value, "record_sha256": canonical_digest(value)})


def _read_record(root, name):
    value = parse_json_strict(read_file(root, name, max_bytes=_RECORD_LIMIT, single_link=True))
    require(type(value) is dict and value.get("record_sha256") == canonical_digest(
        {k: v for k, v in value.items() if k != "record_sha256"}), "EXPORT_JOURNAL_DIGEST")
    return {k: v for k, v in value.items() if k != "record_sha256"}


def export_binding(source, items, *, roots, parent_ids, max_shard_bytes,
                   max_payload_bytes, max_physical_bytes):
    """Bind current source metadata and exact destination-independent request.

    Every source alias is still reopened by the payload callback during reuse.
    Host paths stay in this private journal, never in the portable manifest.
    """
    return {"policy": POLICY, "source_roots": [str(Path(p).resolve()) for p in roots],
        "parent_ids": parent_ids, "source": source.identity(),
        "files_sha256": canonical_digest(items), "parents_sha256": canonical_digest(source.parents),
        "rows_sha256": canonical_digest(source.rows), "max_shard_bytes": max_shard_bytes,
        "max_payload_bytes": max_payload_bytes, "max_physical_bytes": max_physical_bytes}


class SharedExportJournal:
    def __init__(self, output, binding):
        self.output = Path(output)
        self.root = self.output.with_name(self.output.name + ".export-work")
        binding = parse_json_strict(canonical_json_bytes(binding))
        self.binding = binding
        self.binding_sha256 = canonical_digest(binding)
        self.max_shard_bytes = binding["max_shard_bytes"]
        self.metrics = {"new_shards": 0, "reused_shards": 0, "recovered_shards": 0,
                        "restarted_partial_bytes": 0, "terminal_reused": False}
        request = {"schema_version": POLICY, "binding": binding}
        if self.root.exists() or self.root.is_symlink():
            directory(self.root, "shared export workspace")
            require(_read_record(self.root, "REQUEST.json") == request, "EXPORT_RESUME_BINDING_CHANGED")
        else:
            require(not self.output.exists(), "EXPORT_RESUME_WORKSPACE_MISSING")
            self.root.mkdir()
            write_durable(self.root / "REQUEST.json", _record_bytes(request))
            sync_directory(self.root)
        # A moved package without its original workspace is still a portable
        # package, but is not a continuation of this particular export command.
        staged = self.root / "product"
        self.published = self.output.exists()
        require(not (self.published and staged.exists()), "EXPORT_RESUME_AMBIGUOUS_PRODUCT")
        self.stage = self.output if self.published else staged
        if self.published:
            directory(self.output, "published shared export")
        else:
            require(not (self.root / "FINISHED.json").exists(), "EXPORT_FINISHED_PRODUCT_MISSING")
            self.stage.mkdir(exist_ok=True)
            directory(self.stage, "staged shared export")
        for name in ("checkpoints", "partial"):
            path = self.root / name
            path.mkdir(exist_ok=True)
            directory(path, "shared export workspace member")
        if (self.root / "FINISHED.json").exists():
            finished = _read_record(self.root, "FINISHED.json")
            require(set(finished) == {"binding_sha256", "manifest_sha256"}
                and finished["binding_sha256"] == self.binding_sha256,
                "EXPORT_FINISHED_BINDING")
            actual = read_file(self.stage, "manifest.json", max_bytes=_RECORD_LIMIT, single_link=True)
            require(digest(actual) == finished["manifest_sha256"], "EXPORT_FINISHED_CONTENT")

    def _discard_partial(self, name, *, bound):
        """Restart only this mode's explicit, unpublished, singly linked file.

        Unrecognized files, completed shards, old random staging directories and
        failed input corpora are never swept. This happens under the same lock
        as writing, after REQUEST has been checked against current inputs.
        """
        safe_parts(name, "export partial name")
        require("/" not in name, "EXPORT_PARTIAL_NAME")
        path = self.root / "partial" / name
        state = checked_regular(path, allow_missing=True)
        if state is None:
            return
        require(state.st_size <= bound, "EXPORT_PARTIAL_SIZE")
        require(file_identity(checked_regular(path)) == file_identity(state), "EXPORT_PARTIAL_CHANGED")
        path.unlink()
        self.metrics["restarted_partial_bytes"] += state.st_size
        sync_directory(path.parent)

    def _write_record(self, name, value):
        """Publish a small record once, with crash-safe matched reuse."""
        path = self.root / name
        data = _record_bytes(value)
        require(len(data) <= _RECORD_LIMIT, "EXPORT_JOURNAL_SIZE")
        if path.exists() or path.is_symlink():
            require(read_file(self.root, name, max_bytes=_RECORD_LIMIT, single_link=True) == data,
                    "EXPORT_JOURNAL_RECORD_CHANGED")
            return
        temporary = self.root / "partial" / (path.name + ".record")
        self._discard_partial(temporary.name, bound=_RECORD_LIMIT)
        write_durable(temporary, data)
        require(not path.exists(), "EXPORT_JOURNAL_RECORD_APPEARED")
        temporary.rename(path)
        sync_directory(path.parent)

    def shard(self, number, group, read_blob):
        path = f"shards/part-{number:05d}.tar"
        checkpoint = f"checkpoints/part-{number:05d}.json"
        target = self.stage / path
        expected = {item["path"]: item for item in group}
        group_sha = canonical_digest(group)
        stored = None
        if (self.root / checkpoint).exists():
            stored = _read_record(self.root, checkpoint)
            require(set(stored) == {"binding_sha256", "group_sha256", "shard"}
                and stored["binding_sha256"] == self.binding_sha256
                and stored["group_sha256"] == group_sha, "EXPORT_SHARD_CHECKPOINT_BINDING")
            require(target.exists(), "EXPORT_COMPLETED_SHARD_MISSING")
        if target.exists() or target.is_symlink():
            payload = read_file(self.stage, path, max_bytes=self.max_shard_bytes, single_link=True)
            descriptor = {"path": path, "size_bytes": len(payload), "sha256": digest(payload),
                          "codec": CODEC, "member_count": len(group)}
            require(stored is None or stored["shard"] == descriptor, "EXPORT_COMPLETED_SHARD_CHANGED")
            positions = index_shard_payload(payload, descriptor, expected)
            # Reopen EVERY current source path, including aliases. Neither a
            # saved checkpoint nor matching file size grants source-byte trust.
            for item in group:
                value = read_blob(item)
                offset, size = positions[item["path"]]
                require(memoryview(payload)[offset:offset + size] == value,
                        "EXPORT_RESUMED_SOURCE_DIFFERENT")
            self.metrics["reused_shards" if stored is not None else "recovered_shards"] += 1
        else:
            require(not self.published, "EXPORT_PUBLISHED_SHARD_MISSING")
            temporary = self.root / "partial" / f"part-{number:05d}.tar"
            self._discard_partial(temporary.name, bound=self.max_shard_bytes)
            written = write_shard(temporary, group, read_blob, durable=True)
            require(written["size_bytes"] <= self.max_shard_bytes, "ACTUAL_SHARD_BUDGET")
            descriptor = {"path": path, **written, "codec": CODEC, "member_count": len(group)}
            payload = read_file(temporary.parent, temporary.name, max_bytes=self.max_shard_bytes,
                                expected_size=written["size_bytes"], single_link=True)
            index_shard_payload(payload, descriptor, expected)
            require(not target.exists(), "EXPORT_SHARD_APPEARED")
            temporary.rename(target)
            sync_directory(target.parent)
            self.metrics["new_shards"] += 1
        self._write_record(checkpoint, {"binding_sha256": self.binding_sha256,
            "group_sha256": group_sha, "shard": descriptor})
        return descriptor

    def metadata(self, name, payload):
        require(name in {"index.jsonl", "manifest.pending.json"}, "EXPORT_METADATA_ROLE")
        require(len(payload) <= _RECORD_LIMIT, "EXPORT_METADATA_SIZE")
        if name == "manifest.pending.json" and (self.stage / "manifest.json").exists():
            actual_name = "manifest.json"
        else:
            actual_name = name
        path = self.stage / actual_name
        if path.exists() or path.is_symlink():
            require(read_file(self.stage, actual_name, max_bytes=_RECORD_LIMIT, single_link=True) == payload,
                    "EXPORT_RESUME_METADATA_CHANGED")
        else:
            require(not self.published, "EXPORT_PUBLISHED_METADATA_MISSING")
            temporary = self.root / "partial" / name
            self._discard_partial(name, bound=_RECORD_LIMIT)
            write_durable(temporary, payload)
            require(not path.exists(), "EXPORT_METADATA_APPEARED")
            temporary.rename(path)
            sync_directory(self.stage)
        return actual_name

    def validate_members(self, shards, manifest_name):
        """Do not publish unrelated files left in a reusable staging directory."""
        from score_data_generator.filesystem.safety import files as tree_files
        expected = {"index.jsonl", manifest_name, *(item["path"] for item in shards)}
        actual = {path.relative_to(self.stage).as_posix() for path in tree_files(self.stage)}
        require(actual == expected, "EXPORT_RESUME_PRODUCT_MEMBERSHIP")

    def finish(self, manifest_bytes):
        """Called only after full independent package verification succeeds."""
        if not self.published:
            pending = self.stage / "manifest.pending.json"
            final = self.stage / "manifest.json"
            if pending.exists():
                require(not final.exists(), "EXPORT_TWO_MANIFESTS")
                require(read_file(self.stage, pending.name, max_bytes=_RECORD_LIMIT,
                    single_link=True) == manifest_bytes, "EXPORT_MANIFEST_CHANGED_AFTER_VERIFY")
                pending.rename(final)
                sync_directory(self.stage)
            require(not self.output.exists(), "OUTPUT_APPEARED_DURING_EXPORT")
            self.stage.rename(self.output)
            sync_directory(self.output.parent)
            self.stage = self.output
        else:
            self.metrics["terminal_reused"] = True
        self._write_record("FINISHED.json", {"binding_sha256": self.binding_sha256,
                                            "manifest_sha256": digest(manifest_bytes)})
