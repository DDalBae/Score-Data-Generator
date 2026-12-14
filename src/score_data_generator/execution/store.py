"""Task-owned staging and content-verified successful sample publication."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain, publish_report
from score_data_generator.filesystem.safety import (
    PathSafetyError as MaterializationError, directory as _directory,
    files as _files, safe_parts as _parts, read_regular as _read_regular,
)


def content_inventory(root: Path) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(_files(root)):
        relative = path.relative_to(root).as_posix()
        if relative == "SUCCESS.json":
            continue
        payload = _read_regular(path, "sample payload")[0]
        rows.append({"path": relative, "size_bytes": len(payload),
                     "sha256": hashlib.sha256(payload).hexdigest()})
    return rows


class SampleStore:
    """Never trusts file existence as resume success or touches foreign roots."""

    def __init__(self, root: Path, plan: dict[str, Any]):
        if not root.is_absolute():
            raise ValueError("run root must be absolute")
        safe_mkdir_chain(root.parent)
        _directory(root.parent, "output parent")
        if not root.exists():
            root.mkdir()
        self.root, self._identity = _directory(root, "run root")
        self.plan_id = plan["plan_id"]
        self._owner = {"schema_version": "omr_active_run_owner_v1", "plan": plan}
        owner = self.root / "RUN.json"
        if owner.exists():
            if read_json(owner) != self._owner:
                raise ValueError("run root belongs to a different immutable plan")
        else:
            if any(self.root.iterdir()):
                raise ValueError("refusing unowned nonempty output root")
            write_json(owner, self._owner)
        for name in ("samples", ".staging"):
            (self.root / name).mkdir(exist_ok=True)
            _directory(self.root / name, name)

    def _check_owner(self) -> None:
        root, identity = _directory(self.root, "run root")
        if identity != self._identity or read_json(root / "RUN.json") != self._owner:
            raise ValueError("task output ownership changed")

    @classmethod
    def open_existing(cls, root: Path, plan: dict[str, Any]):
        """Open an existing owner without creating or repairing any file."""
        if not root.is_absolute():
            raise ValueError("run root must be absolute")
        store = cls.__new__(cls)
        store.root, store._identity = _directory(root, "existing run root")
        store.plan_id = plan["plan_id"]
        store._owner = {"schema_version": "omr_active_run_owner_v1", "plan": plan}
        store._check_owner()
        for name in ("samples", ".staging"):
            _directory(store.root / name, name)
        return store

    def sample_path(self, sample_id: str, *, staged: bool = False) -> Path:
        try:
            parts = _parts(sample_id, "sample identity")
        except MaterializationError as exc:
            raise ValueError("sample identity is unsafe") from exc
        if len(parts) != 1:
            raise ValueError("sample identity must be one safe component")
        return self.root / (".staging" if staged else "samples") / sample_id

    def discard_staging(self, sample_id: str) -> None:
        self._check_owner()
        target = self.sample_path(sample_id, staged=True)
        if target.exists():
            resolved, _ = _directory(target, "staged sample")
            if resolved.parent != self.root / ".staging":
                raise ValueError("cleanup target escaped task staging")
            if self.has_seal(sample_id):
                self.verify_staged(sample_id)
                return  # Preserve sealed producer bytes after publication failure.
            parent=next((p for p in self._owner['plan'].get('parents',[]) if p['score_id']==sample_id),None)
            policy = parent.get('print_page_layout',parent.get('intent',{}).get('page_layout',{})) if parent is not None else {}
            if 'fit_policy' in policy or 'document_context' in policy:
                # A failed required view does not erase earlier view bytes.
                # The immutable per-candidate receipt supports exact reuse.
                inventory=content_inventory(resolved)
                retained=self.root/'fit-retained'/sample_id
                safe_mkdir_chain(retained)
                ordinal=len(list(retained.iterdir()))+1
                destination=retained/f'attempt-{ordinal:03d}'
                if destination.exists() or destination.is_symlink():raise ValueError('PAGE_FIT_RETAINED_COLLISION')
                _directory(retained,'fit retained parent')
                resolved.rename(destination)
                if content_inventory(destination)!=inventory:raise ValueError('PAGE_FIT_RETAINED_BYTES_CHANGED')
                return
            _files(resolved)  # Reject symlinks/reparse points before recursive removal.
            shutil.rmtree(resolved)

    def begin(self, sample_id: str) -> Path:
        self.require_unsealed(sample_id)
        self.discard_staging(sample_id)
        path = self.sample_path(sample_id, staged=True)
        path.mkdir()
        return path

    def verify(self, sample_id: str) -> dict[str, Any] | None:
        return self._verify_at(sample_id, staged=False)

    def has_seal(self, sample_id: str) -> bool:
        self._check_owner()
        _directory(self.root / ".staging", "staging parent")
        target = self.sample_path(sample_id, staged=True)
        if target.exists() or target.is_symlink():
            _directory(target, "staged sample")
        try:
            (target / "SUCCESS.json").lstat()
        except FileNotFoundError:
            return False
        return True

    def require_unsealed(self, sample_id: str) -> None:
        if self.has_seal(sample_id):
            self.verify_staged(sample_id)
            raise ValueError("PENDING_PUBLICATION_RECOVERY_REQUIRED")

    def verify_staged(self, sample_id: str) -> dict[str, Any] | None:
        return self._verify_at(sample_id, staged=True)

    def _verify_at(self, sample_id: str, *, staged: bool) -> dict[str, Any] | None:
        self._check_owner()
        path = self.sample_path(sample_id, staged=staged)
        if not path.exists():
            return None
        _directory(path, "published sample")
        record = read_json(path / "SUCCESS.json")
        expected_keys = {"schema_version", "sample_id", "plan_id", "content_sha256", "files", "metadata", "record_sha256"}
        if set(record) != expected_keys or record["schema_version"] != "omr_active_sample_success_v1":
            raise ValueError("published record schema differs")
        identity = {key: value for key, value in record.items() if key != "record_sha256"}
        if record["record_sha256"] != canonical_sha256(identity):
            raise ValueError("published metadata/record identity differs")
        if record.get("plan_id") != self.plan_id or record.get("sample_id") != sample_id:
            raise ValueError("published sample identity differs")
        inventory = content_inventory(path)
        if record.get("files") != inventory or record.get("content_sha256") != canonical_sha256(inventory):
            raise ValueError("published sample content differs; resume refused")
        return record

    def publish(self, sample_id: str, metadata: dict[str, Any], *, publication_quiescence=None) -> dict[str, Any]:
        self._check_owner()
        if self.sample_path(sample_id).exists():
            raise ValueError("refusing to overwrite a published sample")
        source = self.sample_path(sample_id, staged=True)
        _directory(source, "completed staging")
        inventory = content_inventory(source)
        if not inventory:
            raise ValueError("cannot publish empty sample")
        record = {"schema_version": "omr_active_sample_success_v1",
            "sample_id": sample_id, "plan_id": self.plan_id,
            "content_sha256": canonical_sha256(inventory), "files": inventory,
            "metadata": metadata}
        record["record_sha256"] = canonical_sha256(record)
        write_json(source / "SUCCESS.json", record)
        target = self.sample_path(sample_id)
        if publication_quiescence is None:
            source.rename(target)
            return self.verify(sample_id)
        # The seal is durable before task quiescence. Any subsequent failure
        # preserves producer bytes for recovery; ordinary begin cannot reseal.
        from copy import deepcopy
        from .publication_quiescence import check_quiescence
        from score_data_generator.filesystem.operation_lock import held_operation_lock
        owner_bytes = _read_regular(self.root / 'RUN.json', 'run owner')[0]
        seal_bytes = _read_regular(source / 'SUCCESS.json', 'sample seal')[0]
        _, source_identity = _directory(source, 'sealed staging')
        context = {'schema_version': 'omr_sample_publication_context_v1',
            'run_root': str(self.root), 'run_inode': list(self._identity),
            'staged_path': str(source), 'staged_inode': list(source_identity), 'destination_path': str(target),
            'plan_id': self.plan_id, 'sample_id': sample_id,
            'owner_sha256': hashlib.sha256(owner_bytes).hexdigest(),
            'success_sha256': hashlib.sha256(seal_bytes).hexdigest(),
            'record_sha256': record['record_sha256'], 'content_sha256': record['content_sha256'],
            'request_sha256': metadata.get('request_sha256'),
            'execution_binding': self._owner['plan'].get('execution_binding'),
            'quality': deepcopy(metadata.get('quality')),
            'writer_lock': held_operation_lock(self.root, 'run')}
        with publication_quiescence(deepcopy(context)) as ack:
            check_quiescence(ack, context, error_prefix='SAMPLE_PUBLICATION')
            self._check_owner()
            if (target.exists() or _directory(source, 'sealed staging')[1] != source_identity
                    or self.verify_staged(sample_id) != record
                    or _read_regular(self.root / 'RUN.json', 'run owner')[0] != owner_bytes
                    or _read_regular(source / 'SUCCESS.json', 'sample seal')[0] != seal_bytes):
                raise MaterializationError('SAMPLE_PUBLICATION_PRE_RENAME_AUTHORITY_CHANGED')
            check_quiescence(ack, context, error_prefix='SAMPLE_PUBLICATION')
            if held_operation_lock(self.root, 'run') != context['writer_lock']:
                raise MaterializationError('SAMPLE_PUBLICATION_WRITER_LOCK_CHANGED')
            source.rename(target)
            return self.verify(sample_id)
