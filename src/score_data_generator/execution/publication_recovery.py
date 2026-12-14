"""Recover a sealed producer result without dispatch, rendering or resealing.

The retained operation record makes the rename entry single-use. An ambiguous
entered/staged state fails closed; a verified destination can finish its journal
and result without another rename. Scanner acknowledgements establish only the
cooperating task's quiescence, never absence of external OS handles.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import time

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.operation_lock import operation_lock, checked_regular
from score_data_generator.filesystem.records import read_json, publish_report, write_json
from score_data_generator.filesystem.safety import IntegrityError, directory, files, read_regular
from .factory_runner import before_publish, execution_binding, finalize_factory, verify_success
from .factory_verification import verify_prepublication_quality
from .run_journal import RunJournal, validate_journal
from .store import SampleStore

SCHEMA = "omr_publication_recovery_v1"
MARKER = "PUBLICATION_RECOVERY.json"


def _need(ok, reason):
    if not ok:
        raise IntegrityError("PUBLICATION_RECOVERY_" + reason)


def implementation_identity():
    """Bind current production owners, including the fresh quality replay code."""
    root = Path(__file__).parents[1]
    owners = sorted(path for path in root.rglob("*.py")
        if path.relative_to(root).parts[0] != "reference")
    return {path.relative_to(root).as_posix(): hashlib.sha256(read_regular(path, "recovery implementation")[0]).hexdigest()
            for path in owners}


def _raw_sha(path):
    checked_regular(path)
    return hashlib.sha256(read_regular(path, "recovery authority")[0]).hexdigest()


def _marker(store):
    path = store.root / MARKER
    if checked_regular(path, allow_missing=True) is None:
        return None
    value = read_json(path)
    identity = {k: v for k, v in value.items() if k != "receipt_sha256"}
    _need(value.get("schema_version") == SCHEMA and value.get("receipt_sha256") == canonical_sha256(identity), "RECEIPT_INTEGRITY")
    _need(value.get("state") in {"RENAME_ENTERED", "RENAME_FAILED", "RENAMED", "COMPLETE"}, "RECEIPT_STATE")
    _need(value.get("rename_entries") == 1 and type(value["rename_entries"]) is int, "RENAME_ENTRY_COUNT")
    return value


def _receipt_write(store, value, *, first=False):
    value = dict(value)
    value.pop("receipt_sha256", None)
    value["receipt_sha256"] = canonical_sha256(value)
    path = store.root / MARKER
    if first:
        # Exclusive creation plus fsync happens before the one authorized call.
        write_json(path, value)
        with path.open("r+b") as stream:
            os.fsync(stream.fileno())
    else:
        checked_regular(path)
        publish_report(path, canonical_json_bytes(value))
        with path.open("r+b") as stream:
            os.fsync(stream.fileno())
    return value


def review_publication(plan, output_root: Path, producer_setup: dict, sample_id: str) -> dict:
    """Strict read-only dry-run. Existing SVG quality is replayed in memory."""
    from .candidate_quality import validate_candidate
    from score_data_generator.resources.verified_read import VerifiedResourceReader
    from score_data_generator.rendering.text_outline import TextOutliner

    plan.validate()
    _need(plan.content["schema_version"] == "sdg_factory_plan", "PLAN_VERSION")
    _need(len(plan.parents) == plan.content["requested_parents"] == 1, "SINGLE_PARENT_ONLY")
    runtime = producer_setup["runtime_identity"]
    _need(producer_setup["resource_binding"] == plan.content["resource_binding"], "RESOURCE_BINDING")
    binding = execution_binding(plan, runtime)
    store = SampleStore.open_existing(output_root, plan.as_mapping() | {"execution_binding": binding})
    parents = {p["score_id"]: p for p in plan.parents}
    _need(sample_id in parents, "UNPLANNED_SAMPLE")
    stage, target = store.sample_path(sample_id, staged=True), store.sample_path(sample_id)
    source_exists, target_exists = stage.exists(), target.exists()
    _need(source_exists != target_exists, "EXACTLY_ONE_SAMPLE_LOCATION_REQUIRED")
    sample = stage if source_exists else target
    sample_path, sample_inode = directory(sample, "sealed recovery sample")
    _need(directory(stage.parent, "staging parent")[1][0] == directory(target.parent, "samples parent")[1][0], "CROSS_DEVICE")
    # This narrow recovery never admits links, including owner/journal/payload.
    for path in files(store.root):
        checked_regular(path)
    record = store.verify_staged(sample_id) if source_exists else store.verify(sample_id)
    _need(record is not None, "MISSING_SEAL")
    journal = validate_journal(read_json(store.root / "OUTCOMES.json"), plan, binding)
    attempts = journal["attempts"].get(sample_id)
    _need(bool(attempts) and attempts[-1]["status"] == "PASSED" and attempts[-1]["reason_code"] is None, "PRODUCER_NOT_PASSED")
    _need(all(r["status"] != "IN_PROGRESS" for rows in journal["attempts"].values() for r in rows), "LIVE_ATTEMPT")
    outcome = journal["outcomes"].get(sample_id)
    _need(outcome is None or outcome["status"] == "PASSED" and outcome["record_sha256"] == record["record_sha256"]
        and outcome["metadata"] == record["metadata"], "TERMINAL_CONFLICT")
    _need(not source_exists or outcome is None, "STAGED_WITH_TERMINAL_OUTCOME")
    fingerprints = set()
    for parent in plan.parents:
        identity = parent["score_id"]
        if identity == sample_id:
            saved = record
        else:
            saved = store.verify(identity)
            prior = journal["outcomes"].get(identity)
            _need(saved is not None and prior is not None and prior["status"] == "PASSED"
                and prior["record_sha256"] == saved["record_sha256"] and prior["metadata"] == saved["metadata"], "OTHER_PARENT_NOT_FINAL")
        verify_success(saved, store, parent, plan.request(parent), plan, runtime,
            staged=source_exists and identity == sample_id)
        fingerprint = saved["metadata"]["semantic_fingerprint"]
        _need(fingerprint not in fingerprints, "DUPLICATE_MUSIC")
        fingerprints.add(fingerprint)
    parent = parents[sample_id]
    before_publish(store, sample_id, record["metadata"], parent, plan.request(parent), plan, runtime, staged=source_exists)
    resource_root = Path(producer_setup["resource_root"])
    resource_reader = VerifiedResourceReader(resource_root, producer_setup["resource_inventory"],
        producer_setup["resource_binding"]["resource_membership_sha256"])
    outliner = TextOutliner(resource_root, reader=resource_reader)
    quality = validate_candidate(sample_path, record["metadata"], parent, plan.request(parent),
        plan, runtime, verify_existing=True, resource_root=resource_root,
        resource_reader=resource_reader, text_outliner=outliner)
    verify_prepublication_quality(record["metadata"]["quality"], quality)
    _need((store.verify_staged(sample_id) if source_exists else store.verify(sample_id)) == record,
        "CONTENT_CHANGED_DURING_REVIEW")
    body = {"schema_version": SCHEMA, "run_root": str(store.root), "run_inode": list(store._identity),
        "sample_id": sample_id, "sample_inode": list(sample_inode), "plan_id": plan.plan_id,
        "owner_sha256": _raw_sha(store.root / "RUN.json"), "success_sha256": _raw_sha(sample / "SUCCESS.json"),
        "record_sha256": record["record_sha256"], "content_sha256": record["content_sha256"],
        "attempts": attempts, "execution_binding": binding, "request_sha256": canonical_sha256(plan.request(parent)),
        "implementation": implementation_identity(), "quality": {k: v for k, v in quality.items() if k != "shared_index_reused"}}
    reviewed_sha = canonical_sha256(body)
    marker = _marker(store)
    if marker is not None:
        _need(marker.get("review") == body and marker.get("review_sha256") == reviewed_sha, "RECEIPT_REVIEW_CHANGED")
        _need(marker["state"] != "RENAME_FAILED", "RENAME_FAILED_TERMINAL")
        _need(not source_exists, "AMBIGUOUS_RENAME_ENTRY")
        if marker["state"] == "COMPLETE":
            _need(outcome is not None and (store.root / "run_result.json").exists()
                and marker.get("result_sha256") == _raw_sha(store.root / "run_result.json"), "FINALIZED_AUTHORITY_CHANGED")
    elif target_exists:
        raise IntegrityError("PUBLICATION_RECOVERY_PUBLISHED_WITHOUT_RECOVERY_RECEIPT")
    return {"status": "DRY_RUN_VERIFIED", "review": body, "review_sha256": reviewed_sha,
        "location": "staged" if source_exists else "published", "rename_allowed": source_exists and marker is None,
        "original_journal_sha256": _raw_sha(store.root / "OUTCOMES.json"),
        "payload_files": len(record["files"]), "payload_bytes": sum(r["size_bytes"] for r in record["files"]),
        "new_music": 0, "native_calls": 0, "new_render": 0, "new_capture": 0}


def _check_quiescence(ack, review):
    from .publication_quiescence import check_quiescence
    check_quiescence(ack, review, error_prefix='PUBLICATION_RECOVERY')


@contextmanager
def file_quiescence(path, review):
    """CLI binding to an explicit, current task-owner acknowledgement."""
    checked_regular(path)
    ack = read_json(path)
    _check_quiescence(ack, review)
    yield ack


def recover_publication(plan, output_root: Path, producer_setup: dict, sample_id: str,
                        *, apply=False, review_sha256=None, quiescence=None) -> dict:
    """Default dry-run; apply requires reviewed bytes and bounded scan lease."""
    _need(type(apply) is bool, "EXPLICIT_APPLY_BOOLEAN")
    if not apply:
        return review_publication(plan, output_root, producer_setup, sample_id)
    _need(type(review_sha256) is str and len(review_sha256) == 64, "EXPLICIT_REVIEW_REQUIRED")
    with operation_lock(output_root, "run"):
        reviewed = review_publication(plan, output_root, producer_setup, sample_id)
        _need(reviewed["review_sha256"] == review_sha256, "REVIEW_CHANGED")
        binding = execution_binding(plan, producer_setup["runtime_identity"])
        store = SampleStore.open_existing(output_root, plan.as_mapping() | {"execution_binding": binding})
        marker = _marker(store)
        renamed = 0
        if reviewed["location"] == "staged":
            _need(marker is None and reviewed["rename_allowed"], "RENAME_ALREADY_ENTERED")
            _need(quiescence is not None, "SCANNER_ACK_REQUIRED")
            with quiescence(reviewed["review"]) as ack:
                _check_quiescence(ack, reviewed["review"])
                store._check_owner()
                stage, target = store.sample_path(sample_id, staged=True), store.sample_path(sample_id)
                _need(not target.exists() and list(directory(stage, "rename source")[1]) == reviewed["review"]["sample_inode"], "RENAME_PATH_CHANGED")
                sealed = store.verify_staged(sample_id)
                _need(sealed["record_sha256"] == reviewed["review"]["record_sha256"]
                    and sealed["content_sha256"] == reviewed["review"]["content_sha256"]
                    and _raw_sha(stage / "SUCCESS.json") == reviewed["review"]["success_sha256"]
                    and _raw_sha(store.root / "OUTCOMES.json") == reviewed["original_journal_sha256"]
                    and _raw_sha(store.root / "RUN.json") == reviewed["review"]["owner_sha256"]
                    and implementation_identity() == reviewed["review"]["implementation"]
                    and execution_binding(plan, producer_setup["runtime_identity"]) == reviewed["review"]["execution_binding"]
                    and canonical_sha256(plan.request(plan.parents[0])) == reviewed["review"]["request_sha256"], "PRE_RENAME_AUTHORITY_CHANGED")
                from score_data_generator.resources.verified_read import VerifiedResourceReader
                VerifiedResourceReader(Path(producer_setup["resource_root"]), producer_setup["resource_inventory"],
                    producer_setup["resource_binding"]["resource_membership_sha256"])
                _check_quiescence(ack, reviewed["review"])  # Readers above have all closed.
                marker = _receipt_write(store, {"schema_version": SCHEMA, "state": "RENAME_ENTERED", "rename_entries": 1,
                    "review": reviewed["review"], "review_sha256": review_sha256, "quiescence": ack,
                    "worker_pid": os.getpid(), "entered_at": time.time()}, first=True)
                try:
                    stage.rename(target)  # Exactly the existing API/account/paths; no fallback.
                except OSError as exc:
                    failure = marker | {"state": "RENAME_FAILED", "error": {
                        "type": type(exc).__name__, "str": str(exc), "repr": repr(exc),
                        "errno": exc.errno, "winerror": getattr(exc, "winerror", None),
                        "filename": exc.filename, "filename2": exc.filename2, "time": time.time(),
                        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "stage_exists": stage.exists(), "destination_exists": target.exists()}}
                    try:
                        marker = _receipt_write(store, failure)
                    except Exception as recording_error:
                        exc.add_note("Recovery failure receipt could not be saved: " + repr(recording_error))
                        exc.recovery_recording_error = repr(recording_error)
                    # Never replace the original OS error with a recording error.
                    raise
                renamed = 1
                marker = _receipt_write(store, marker | {"state": "RENAMED", "renamed_at": time.time()})
                return _finalize_recovery(plan, store, producer_setup, sample_id, binding, reviewed, marker, renamed)
        if marker["state"] != "COMPLETE" and quiescence is not None:
            with quiescence(reviewed["review"]) as ack:
                _check_quiescence(ack, reviewed["review"])
                return _finalize_recovery(plan, store, producer_setup, sample_id, binding, reviewed, marker, renamed)
        return _finalize_recovery(plan, store, producer_setup, sample_id, binding, reviewed, marker, renamed)


def _finalize_recovery(plan, store, producer_setup, sample_id, binding, reviewed, marker, renamed):
    review_sha256 = reviewed["review_sha256"]
    record = store.verify(sample_id)
    _need(record is not None and record["record_sha256"] == reviewed["review"]["record_sha256"], "POST_RENAME_CONTENT")
    journal = RunJournal(store, plan, binding)
    initial_attempts = sum(map(len, journal.attempts.values()))
    added_outcome = int(sample_id not in journal.outcomes)
    if sample_id not in journal.outcomes:
        journal.record(sample_id, "PASSED", record=record)
    result_path = store.root / "run_result.json"
    result_written = int(not result_path.exists())
    if not result_path.exists():
        result = finalize_factory(plan, store, journal, binding, initial_attempt_count=initial_attempts,
            reused=len(journal.outcomes), workers=1)
    else:
        # Existing result must be independently verified, never overwritten.
        from .factory_verification import verify_existing_factory
        verify_existing_factory(plan, store.root, producer_setup["resource_binding"], producer_setup["runtime_identity"],
            resource_root=Path(producer_setup["resource_root"]), resource_inventory=producer_setup["resource_inventory"])
        result = read_json(result_path)
    _need(result["counts"]["new_attempts"] == result["counts"]["new_successes"] == 0
        and result["counts"]["reused_successes"] == len(plan.parents), "RECOVERY_COUNTS")
    if marker["state"] != "COMPLETE":
        with (store.root / "OUTCOMES.json").open("r+b") as stream:
            os.fsync(stream.fileno())
        with result_path.open("r+b") as stream:
            os.fsync(stream.fileno())
        marker = _receipt_write(store, marker | {"state": "COMPLETE", "completed_at": time.time(),
            "result_sha256": _raw_sha(result_path), "recovered_publications": 1})
    _need(marker["result_sha256"] == _raw_sha(result_path), "RESULT_RECEIPT")
    return {"schema_version": SCHEMA, "status": "RECOVERED" if renamed else "FINALIZED_RECOVERY" if added_outcome or result_written else "VERIFIED_NOOP",
        "review_sha256": review_sha256, "recovered_publications": 1,
        "journal_rows_added": added_outcome, "result_written": result_written,
        "reused_preexisting_producer_result": True, "rename_calls_this_invocation": renamed,
        "rename_entries_total": 1, "new_attempts": 0, "new_successes": 0, "reused_successes": len(plan.parents),
        "native_calls": 0, "new_render": 0, "new_capture": 0, "new_music": 0, "run_result": result,
        "recovery_receipt": marker}
