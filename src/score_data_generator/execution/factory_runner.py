"""Everyday execution without migration or automatic verification corpora."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import time

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.execution.outcomes import AttemptBudgetExhausted, CandidateRejected
from score_data_generator.execution.processes import BoundedProcessPool
from score_data_generator.execution.run_journal import RunJournal
from score_data_generator.execution.readability_quality import verify_readability_binding
from score_data_generator.execution.capture_quality import verify_capture_binding
from score_data_generator.execution.store import SampleStore, content_inventory
from score_data_generator.filesystem.records import publish_report, read_json
from score_data_generator.filesystem.safety import IntegrityError
from score_data_generator.planning.observed import coverage_from_outcomes, musical_fingerprint, observe_music


def execution_binding(plan, runtime_identity):
    from score_data_generator.contracts.host_profile import validate_host_runtime
    validate_host_runtime(plan.content["resource_binding"], runtime_identity)
    return {"algorithms": plan.content["algorithms"], "resource_binding": plan.content["resource_binding"],
        "runtime_identity": runtime_identity}


def _breadth_binding(metadata, parent):
    # Historical callers retain their public error and exact metadata binding.
    from score_data_generator.planning.breadth import validate_breadth_binding
    return validate_breadth_binding(metadata, parent)


def verify_success(record, store, parent, request, plan, runtime, *, staged=False):
    metadata = record["metadata"]
    if 'max_payload_bytes' in plan.content['budgets'] or 'payload_admission' in metadata:
        _payload_limit(store, plan, metadata)
    _breadth_binding(metadata, parent)
    try:
        verify_readability_binding(metadata, parent)
        verify_capture_binding(metadata, parent)
        if plan.content["schema_version"] == "sdg_factory_plan":
            from .score_view_products import validate_score_view_bindings
            validate_score_view_bindings(metadata, parent)
    except CandidateRejected as exc:
        raise IntegrityError("published readability evidence differs: " + exc.reason_code) from exc
    if metadata.get("request_sha256") != canonical_sha256(request) or metadata.get("parent_sha256") != canonical_sha256(parent):
        raise IntegrityError("successful request binding differs")
    if metadata.get("resource_binding") != plan.content["resource_binding"] or metadata.get("runtime_identity") != runtime:
        raise IntegrityError("successful resource/toolchain binding differs")
    path = store.sample_path(parent["score_id"], staged=True) if staged else store.sample_path(parent["score_id"])
    semantic = read_json(path / "semantic.json")
    if metadata.get("semantic_fingerprint") != musical_fingerprint(semantic) or metadata.get("music") != observe_music(semantic):
        raise IntegrityError("successful observed music differs")
    if metadata.get("split_family") != parent["score_id"] or metadata.get("split") != parent["split"]:
        raise IntegrityError("successful lineage differs")
    _verify_current_tab_controls(path, metadata, semantic)



def _verify_current_tab_controls(root, metadata, semantic):
    """Recheck selected stored TAB carriers before reuse or publication.

    The caller has verified this product's immutable file inventory. Source
    and current portable joins remain the authority; a prior PASSED receipt
    alone cannot authorize the corrected event-to-native-carrier mapping.
    Unselected views do not read engraving or page payloads.
    """
    from score_data_generator.notation.tab_controls import event_binding
    from score_data_generator.filesystem.safety import safe_parts

    documents = [(root, metadata, semantic)]
    for entry in metadata.get("score_views", ()):
        directory = "views/" + entry["view_id"]
        if entry["directory"] != directory or entry["semantic"] != directory + "/semantic.json":
            raise IntegrityError("TAB_RESUME_VIEW_STORAGE_BINDING")
        folder = root.joinpath(*safe_parts(directory, "TAB view directory"))
        documents.append((folder, entry["metadata"], read_json(folder / "semantic.json")))
    for folder, item, source in documents:
        required = {control["control_id"] for control in source.get("notation_controls", ())
            if event_binding(source, control) is not None}
        if not required:
            continue
        if item.get("semantic_sha256") != canonical_sha256(source):
            raise IntegrityError("TAB_RESUME_SEMANTIC_BINDING")
        from score_data_generator.dataset.notation_graph import validate_notation_links
        renders = item.get("renders", ())
        if not renders:
            raise IntegrityError("TAB_RESUME_REQUIRED_RENDER")
        for render in renders:
            font_parts = safe_parts(render["font_id"], "TAB font")
            if len(font_parts) != 1:
                raise IntegrityError("TAB_RESUME_FONT_PATH")
            output = folder / "fonts" / font_parts[0]
            pages = render.get("pages", ())
            if (type(render.get("page_count")) is not int or render["page_count"] < 1
                    or [page["page_no"] for page in pages] != list(range(1, render["page_count"] + 1))):
                raise IntegrityError("TAB_RESUME_PAGE_MEMBERSHIP")
            engraving = read_json(output / "engraving.json")
            seen = set()
            for page in pages:
                prefix = "page_" + format(page["page_no"], "03d")
                visual = read_json(output / (prefix + ".visual.json"))
                alignment = read_json(output / (prefix + ".alignment.json"))
                if visual.get("page_id") != page["page_id"] or alignment.get("page_id") != page["page_id"]:
                    raise IntegrityError("TAB_RESUME_PAGE_BINDING")
                try:
                    validate_notation_links(source, visual, alignment, engraving=engraving)
                except ValueError as exc:
                    raise IntegrityError("TAB_RESUME_CURRENT_PORTABLE_EVIDENCE: " + str(exc)) from exc
                # Some historical policies have no common-expression plan.
                # Require complete document coverage even if every old row
                # (or its fragments) was absent, rather than checking only
                # markers that happen to remain in a stored page.
                for graph in (visual, alignment):
                    actual = {row["relation_id"] for row in graph["relations"]
                        if row["relation_id"] in required and row.get("fragments")}
                    if graph is visual:
                        page_seen = actual
                    elif actual != page_seen:
                        raise IntegrityError("TAB_RESUME_PAIRED_CONTROL_COVERAGE")
                seen.update(page_seen)
            if seen != required:
                raise IntegrityError("TAB_RESUME_REQUIRED_CONTROL_COVERAGE")


def _payload_limit(store, plan, metadata):
    from score_data_generator.contracts.execution_budget import payload_limit
    from score_data_generator.filesystem.operation_lock import checked_regular
    path = store.root / 'PAYLOAD_ADMISSION.json'
    exists = checked_regular(path, allow_missing=True) is not None
    admission = read_json(path) if exists else None
    if metadata.get('payload_admission') != admission:
        raise IntegrityError('EXECUTION_PAYLOAD_ADMISSION_CHANGED')
    return payload_limit(plan, admission)


def before_publish(store, sample_id, metadata, parent, request, plan, runtime, *, staged=True):
    _breadth_binding(metadata, parent)
    verify_readability_binding(metadata, parent)
    verify_capture_binding(metadata, parent)
    if plan.content["schema_version"] == "sdg_factory_plan":
        from .score_view_products import validate_score_view_bindings
        validate_score_view_bindings(metadata, parent)
    if metadata.get("request_sha256") != canonical_sha256(request) or metadata.get("parent_sha256") != canonical_sha256(parent):
        raise IntegrityError("candidate request binding differs")
    if metadata.get("resource_binding") != plan.content["resource_binding"] or metadata.get("runtime_identity") != runtime:
        raise IntegrityError("candidate resource/toolchain binding differs")
    quality = metadata.get("quality", {})
    if quality.get("status") != "PASSED" or not quality.get("checked_pages"):
        raise CandidateRejected("MISSING_PREPUBLICATION_QUALITY_GATE")
    staged_inventory = content_inventory(store.sample_path(sample_id, staged=staged))
    if "capture_specs" in parent:
        # Plan-order publication is serialized. Existing successes are immutable;
        # reserve the global byte cap before admitting this next payload.
        used_bytes = 0
        for other in plan.parents:
            if other["score_id"] == sample_id:
                continue
            saved = store.sample_path(other["score_id"]) / "SUCCESS.json"
            if saved.is_file():
                used_bytes += sum(row["size_bytes"] for row in read_json(saved)["files"])
        require_bytes = used_bytes + sum(row["size_bytes"] for row in staged_inventory)
        if require_bytes > _payload_limit(store, plan, metadata):
            raise CandidateRejected("R5_GLOBAL_PAYLOAD_BYTE_BUDGET")
    actual = canonical_sha256(staged_inventory)
    if quality.get("validated_payload_sha256") != actual:
        raise CandidateRejected("PAYLOAD_CHANGED_AFTER_QUALITY_GATE")
    semantic = read_json(store.sample_path(sample_id, staged=staged) / "semantic.json")
    if metadata.get("semantic_fingerprint") != musical_fingerprint(semantic) or metadata.get("music") != observe_music(semantic):
        raise CandidateRejected("OBSERVED_MUSIC_CHANGED_BEFORE_PUBLICATION")
    if metadata.get("split_family") != parent["score_id"] or metadata.get("split") != parent["split"]:
        raise CandidateRejected("LINEAGE_CHANGED_BEFORE_PUBLICATION")
    _verify_current_tab_controls(store.sample_path(sample_id, staged=staged), metadata, semantic)


def execute_factory(plan, output_root: Path, producer_setup: dict, *, workers=2,
                    stop_after=None, timeout_seconds=120,
                    factory_module="score_data_generator.execution.factory_worker", factory_name="FactoryProducer",
                    publication_quiescence=None, timeout_limit_seconds=600,
                    payload_budget_bytes=None) -> dict:
    """All cooperating public writers serialize on the exact RUN."""
    from score_data_generator.filesystem.operation_lock import operation_lock
    from score_data_generator.filesystem.records import safe_mkdir_chain
    plan.validate()
    if type(workers) is not int or not 1 <= workers <= plan.content["budgets"]["max_workers"]:
        raise ValueError("worker budget exceeded")
    if publication_quiescence is not None and workers != 1:
        raise ValueError('PUBLICATION_QUIESCENCE_REQUIRES_SINGLE_WORKER')
    if stop_after is not None and (type(stop_after) is not int or stop_after < 1):
        raise ValueError("stop_after must be a positive new-candidate bound")
    if not output_root.is_absolute():
        raise ValueError("run root must be absolute")
    if producer_setup["resource_binding"] != plan.content["resource_binding"]:
        raise IntegrityError("plan/setup active resource binding differs")
    safe_mkdir_chain(output_root.parent)
    with operation_lock(output_root, "run"):
        return _execute_factory(plan, output_root, producer_setup, workers=workers,
            stop_after=stop_after, timeout_seconds=timeout_seconds,
            factory_module=factory_module, factory_name=factory_name, publication_quiescence=publication_quiescence,
            timeout_limit_seconds=timeout_limit_seconds, payload_budget_bytes=payload_budget_bytes)


def _execute_factory(plan, output_root: Path, producer_setup: dict, *, workers=2,
                    stop_after=None, timeout_seconds=120,
                    factory_module="score_data_generator.execution.factory_worker", factory_name="FactoryProducer",
                    publication_quiescence=None, timeout_limit_seconds=600,
                    payload_budget_bytes=None) -> dict:
    started = time.perf_counter()
    plan.validate()
    if type(workers) is not int or not 1 <= workers <= plan.content["budgets"]["max_workers"]:
        raise ValueError("worker budget exceeded")
    if publication_quiescence is not None and workers != 1:
        raise ValueError('PUBLICATION_QUIESCENCE_REQUIRES_SINGLE_WORKER')
    if stop_after is not None and (type(stop_after) is not int or stop_after < 1):
        raise ValueError("stop_after must be a positive new-candidate bound")
    runtime = producer_setup["runtime_identity"]
    if producer_setup["resource_binding"] != plan.content["resource_binding"]:
        raise IntegrityError("plan/setup active resource binding differs")
    binding = execution_binding(plan, runtime)
    store = SampleStore(output_root, plan.as_mapping() | {"execution_binding": binding})
    from score_data_generator.contracts.execution_budget import payload_admission
    from score_data_generator.filesystem.operation_lock import checked_regular
    from score_data_generator.filesystem.records import write_json
    admission = None if payload_budget_bytes is None else payload_admission(plan, payload_budget_bytes)
    admission_path = store.root / 'PAYLOAD_ADMISSION.json'
    if checked_regular(admission_path, allow_missing=True) is not None:
        if read_json(admission_path) != admission:
            raise IntegrityError('EXECUTION_PAYLOAD_ADMISSION_RESUME_CHANGED')
    elif admission is not None:
        # An existing run cannot silently acquire a new execution allowance.
        if (store.root/'OUTCOMES.json').exists():
            raise IntegrityError('EXECUTION_PAYLOAD_ADMISSION_REQUIRES_NEW_RUN')
        write_json(admission_path, admission)
    for parent in plan.parents:
        store.require_unsealed(parent["score_id"])
    journal = RunJournal(store, plan, binding)
    diagnostic_callbacks = {}
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        from score_data_generator.execution.rejection_diagnostics import (
            verify_rejection_diagnostics, write_rejection_diagnostic,
        )
        verify_rejection_diagnostics(store, plan, binding, journal)
        diagnostic_callbacks["failure_received"] = lambda sample_id, attempt, value: write_rejection_diagnostic(
            store, plan, binding, sample_id, attempt, value)
    by_id = {parent["score_id"]: parent for parent in plan.parents}
    fingerprints = {}
    reused = 0
    jobs = []
    timings = {}
    initial_attempt_count = sum(map(len, journal.attempts.values()))
    for parent in plan.parents:
        sample_id = parent["score_id"]
        record = store.verify(sample_id)
        prior = journal.outcomes.get(sample_id)
        if record is not None:
            if prior is not None and (prior["status"] != "PASSED" or prior["record_sha256"] != record["record_sha256"]):
                raise IntegrityError("journal disagrees with published success")
            verify_success(record, store, parent, plan.request(parent), plan, runtime)
            fingerprint = record["metadata"]["semantic_fingerprint"]
            if fingerprint in fingerprints:
                raise IntegrityError("published semantic duplicate violates deterministic winner")
            fingerprints[fingerprint] = sample_id
            if prior is None:
                journal.record(sample_id, "PASSED", record=record)  # Recover publish->journal interruption.
            reused += 1
        elif prior is not None:
            if prior["status"] == "PASSED":
                raise IntegrityError("recorded success is missing")
        elif journal.attempts.get(sample_id) and journal.attempts[sample_id][-1]["status"] in {"FATAL", "REJECTED"}:
            # The native terminal result was saved before its plan-order
            # callback. Do not rerun an authority failure or domain rejection.
            last = journal.attempts[sample_id][-1]
            journal.record(sample_id, last["status"], reason=last["reason_code"])
        elif len(journal.attempts.get(sample_id, [])) > plan.content["budgets"]["max_retries"]:
            last = journal.attempts[sample_id][-1]
            reason = last["reason_code"] if last["status"] == "RETRYABLE_FAILURE" else "RETRY_BUDGET_EXHAUSTED_AFTER_INTERRUPTION"
            journal.record(sample_id, "RETRYABLE_FAILURE", reason=reason)
        elif sum(map(len, journal.attempts.values())) >= plan.content["budgets"]["max_attempts"]:
            journal.record(sample_id, "RETRYABLE_FAILURE", reason="GLOBAL_ATTEMPT_BUDGET_EXHAUSTED")
        else:
            jobs.append((sample_id, {"parent": parent, "request": plan.request(parent),
                "variants": plan.content["variants"], "plan": plan.as_mapping(),
                "_attempt_offset": len(journal.attempts.get(sample_id, []))}))
    selected = jobs if stop_after is None else jobs[:stop_after]
    if any(row["status"] == "FATAL" for row in journal.outcomes.values()):
        selected = []  # An authority/safety failure is never retried by ordinary resume.

    def before_attempt(sample_id, payload, attempt):
        used = sum(map(len, journal.attempts.values()))
        # Reserve each unattempted parent one initial attempt. Later-position
        # retries wait at the dispatch cursor, so budget winners never depend
        # on completion speed or process count.
        reserved = sum(not journal.attempts.get(parent["score_id"])
            and parent["score_id"] not in journal.outcomes for parent in plan.parents)
        maximum = plan.content["budgets"]["max_attempts"]
        if used >= maximum or (attempt > 1 and used + reserved >= maximum):
            raise AttemptBudgetExhausted("GLOBAL_ATTEMPT_BUDGET_EXHAUSTED")
        journal.start(sample_id, attempt)
        stage = store.begin(sample_id)
        return payload | {"output_root": str(stage), "_attempt_number": attempt}

    def completed(sample_id, result):
        if result["status"] != "PASSED":
            journal.record(sample_id, result["status"], reason=result["reason_code"])
            store.discard_staging(sample_id)
            return
        metadata = result["value"]["metadata"]
        if admission is not None:
            metadata['payload_admission'] = admission
        try:
            before_publish(store, sample_id, metadata, by_id[sample_id], plan.request(by_id[sample_id]), plan, runtime)
            fingerprint = metadata["semantic_fingerprint"]
            if fingerprint in fingerprints:
                winner = fingerprints[fingerprint]
                code = "CROSS_SPLIT_SEMANTIC_DUPLICATE" if by_id[winner]["split"] != by_id[sample_id]["split"] else "SEMANTIC_DUPLICATE"
                raise CandidateRejected(code)
            record = store.publish(sample_id, metadata, **({'publication_quiescence': publication_quiescence}
                if publication_quiescence is not None else {}))
            verify_success(record, store, by_id[sample_id], plan.request(by_id[sample_id]), plan, runtime)
            fingerprints[fingerprint] = sample_id
            journal.record(sample_id, "PASSED", record=record)
            timings[sample_id] = result["value"].get("timing", {})
        except CandidateRejected as exc:
            journal.record(sample_id, "REJECTED", reason=exc.reason_code)
            store.discard_staging(sample_id)
        except IntegrityError:
            journal.record(sample_id, "FATAL", reason="PUBLICATION_AUTHORITY_CONFLICT")
            raise

    try:
        if selected:
            pool = BoundedProcessPool(workers, factory_module, factory_name, producer_setup, timeout_seconds,
                **({'timeout_limit_seconds':timeout_limit_seconds} if timeout_limit_seconds != 600 else {}))
            pool.run_outcomes(selected, completed, retry_budget=plan.content["budgets"]["max_retries"],
                before_attempt=before_attempt, after_attempt=journal.finish_attempt, **diagnostic_callbacks)
    except IntegrityError:
        if not any(row["status"] == "FATAL" for row in journal.outcomes.values()):
            raise
    finally:
        for sample_id, _ in selected:
            store.discard_staging(sample_id)
    return finalize_factory(plan, store, journal, binding, initial_attempt_count=initial_attempt_count,
        reused=reused, workers=workers, timings=timings, started=started)


def finalize_factory(plan, store, journal, binding, *, initial_attempt_count, reused,
                     workers=1, timings=None, started=None):
    """Publish observed coverage/result after terminal outcomes; dispatch nothing."""
    timings = {} if timings is None else timings
    started = time.perf_counter() if started is None else started
    outcomes = {parent["score_id"]: journal.outcomes[parent["score_id"]] for parent in plan.parents if parent["score_id"] in journal.outcomes}
    counts = Counter(row["status"] for row in outcomes.values())
    attempts = sum(map(len, journal.attempts.values()))
    coverage = coverage_from_outcomes(outcomes, plan.content.get("target_quotas"), plan_parents=plan.parents)
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        from score_data_generator.planning.capture_observed import capture_coverage
        coverage["capture"] = capture_coverage(plan, outcomes, store.root, export_index=True)
        coverage["schema_version"] = plan.content["schema_version"].replace("factory_plan", "observed_coverage")
        coverage["auxiliary_masks"] = coverage["capture"]["mandatory_staff_masks"]
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        from score_data_generator.planning.broad_observed import broad_score_coverage
        coverage["broad_score"] = broad_score_coverage(plan, outcomes)
    if coverage["total_images"] > plan.content["budgets"]["max_images"]:
        raise IntegrityError("published image budget exceeded")
    status = "FATAL" if counts["FATAL"] else "INTERRUPTED" if len(outcomes) < len(plan.parents) else "COMPLETE_WITH_FAILURES" if counts["RETRYABLE_FAILURE"] else "COMPLETE"
    if status == "COMPLETE" and "target_quotas" in plan.content and coverage["notation"]["coverage_debt"]:
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    if status == "COMPLETE" and coverage.get("capture", {}).get("coverage_debt"):
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    if status == "COMPLETE" and coverage.get("broad_score", {}).get("strength_target_debt"):
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    result = {"schema_version": plan.content["schema_version"].replace("_plan_", "_run_"), "status": status, "plan_id": plan.plan_id,
        "execution_binding": binding, "counts": {"requested_parents": plan.content["requested_parents"],
            "planned_candidates": len(plan.parents), "planned_attempts": len(plan.parents), "actual_attempts": attempts,
            "new_attempts": attempts - initial_attempt_count, "passed": counts["PASSED"],
            "attempt_status_counts": dict(sorted(Counter(row["status"] for rows in journal.attempts.values() for row in rows).items())),
            "rejected": counts["REJECTED"], "retryable_failures": counts["RETRYABLE_FAILURE"],
            "fatal": counts["FATAL"], "reused_successes": reused, "new_successes": counts["PASSED"] - reused},
        "outcomes": outcomes, "coverage": coverage, "workers": workers,
        "timings": timings, "wall_ms": (time.perf_counter() - started) * 1000,
        "timings_excluded_from_content_identity": True}
    publish_report(store.root / "run_result.json", canonical_json_bytes(result))
    return result
