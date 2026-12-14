"""Finite recipe replenishment around the existing transactional factory runner."""
from collections import Counter
from pathlib import Path
import time

from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.records import read_json, write_json
from score_data_generator.planning.factory import FactoryPlan
from score_data_generator.planning.job_request import GenerationJob, POLICY, recipe_upper_bound
from score_data_generator.planning.job_plan import compile_job_batch
from .factory_runner import execute_factory
from .job_store import JobStore, SelectionIndex, require, signed, read_signed, verified_batch, verify_batch_execution
from .job_selection import select_batch, comparison_bindings, ingest_comparisons


def _batch_reservation(job, recipe, size):
    bound = recipe_upper_bound(recipe, job.content["budgets"])
    return {"native_reserved": bound["native_calls_upper_bound"] * size,
        "clean_pages": bound["clean_pages"] * size, "score_images": bound["score_images"] * size,
        "attempts": (job.content["budgets"]["max_retries"] + 1) * size}


def _limit_reason(job, totals, reservation, elapsed):
    limits = job.content["budgets"]
    for key, budget in (("native_reserved", "max_native_calls"), ("clean_pages", "max_clean_pages"),
                        ("score_images", "max_images"), ("attempts", "max_attempts")):
        if totals[key] + reservation[key] > limits[budget]:
            return budget.upper() + "_RESERVATION_EXHAUSTED"
    if totals["payload_bytes"] >= limits["max_payload_bytes"]:
        return "MAX_PAYLOAD_BYTES_EXHAUSTED"
    if elapsed >= limits["max_wall_seconds"]:
        return "MAX_WALL_SECONDS_EXHAUSTED"
    return None


def _timing_snapshots(batch_root):
    return [read_json(path) for path in sorted(batch_root.glob("timing-*.json"))]


def execute_job(job, output_root, producer_setup, *, workers=2, stop_after=None,
                timeout_seconds=120, progress=None):
    started = time.perf_counter()
    job = (GenerationJob.from_canonical_mapping(job.content)
        if isinstance(job, GenerationJob) else GenerationJob.from_mapping(job))
    budgets = job.content["budgets"]
    require(type(workers) is int and 1 <= workers <= budgets["max_workers"], "WORKER_BUDGET")
    require(stop_after is None or type(stop_after) is int and stop_after >= 1, "STOP_AFTER_BOUND")
    require(type(timeout_seconds) is int and 1 <= timeout_seconds <= 600, "TIMEOUT_BOUND")
    comparisons = comparison_bindings(job.content["comparison_jobs"])
    execution = {"policy_id": POLICY, "resource_binding": producer_setup["resource_binding"],
        "runtime_identity": producer_setup["runtime_identity"],
        "capture_backend": "numpy-float64", "kernel_threads_per_worker": 1}
    store = JobStore(output_root, job, execution, comparisons)
    prior_path = store.root / "job_result.json"
    prior_wall = read_signed(prior_path)["cumulative_wall_ms"] if prior_path.exists() else 0
    index = SelectionIndex(store.root / ".working-index.sqlite")
    totals, recipe_results = Counter(), []
    new_candidates, new_attempts, worker_batches, new_native, new_unknown = 0, 0, 0, 0, 0
    stopped, fatal, reason = False, False, None

    def elapsed():
        return prior_wall / 1000 + time.perf_counter() - started

    def report(status):
        value = {"schema_version": "omr_generation_job_result_v1", "job_id": job.job_id,
            "status": status, "recipes": recipe_results, "counts": dict(totals),
            "workers": workers, "new_candidates": new_candidates, "new_attempts": new_attempts,
            "worker_batches_started": worker_batches, "new_recorded_native_calls": new_native,
            "new_unknown_counter_batches": new_unknown,
            "cumulative_wall_ms": elapsed() * 1000,
            "invocation_wall_ms": (time.perf_counter() - started) * 1000,
            "budget_reason": reason, "budgets": budgets,
            "execution": execution, "comparison_bindings": comparisons,
            "selection_path": str(store.root / "source-selection.json"),
            "count_unit": "distinct_selected_musical_fingerprints",
            "surplus_policy": "FINISH_DECLARED_BATCH_AND_PRESERVE_UNSELECTED_ACCEPTED_PRODUCTS",
            "native_budget_policy": "RESERVE_WORST_CASE_PER_BATCH_INCLUDING_RETRIES",
            "time_budget_policy": "CUMULATIVE_INVOCATION_WALL; BOUNDED_REMAINING_BATCH_TIMEOUT",
            "integrity_scope": "EVERY_RESUMED_BATCH_PAYLOAD_REVALIDATED; INDEX_REBUILT_ON_DISK",
            "training_admitted": False}
        index.write_selection(store.root)
        store.report(value)
        return value

    try:
        ingest_comparisons(index, comparisons)
        for recipe_index, recipe in enumerate(job.content["recipes"]):
            counts, reasons, start, recipe_reason = Counter(), Counter(), 0, None
            row = {"recipe_id": recipe["recipe_id"], "family": recipe["family"],
                "count_mode": recipe["count_mode"], "requested": recipe["count"],
                "max_candidates": recipe["max_candidates"], "counts": {}, "deficit": recipe["count"],
                "status": "PENDING", "reason": None, "rejection_reasons": {}}
            recipe_results.append(row)
            while start < recipe["max_candidates"] and not stopped and not fatal:
                if recipe["count_mode"] == "accepted" and counts["selected"] >= recipe["count"]:
                    break
                batch_root = store.root / "batches" / recipe["recipe_id"] / f"{start:09d}"
                plan_path = batch_root / "PLAN.json"
                old = plan_path.exists()
                size = min(budgets["chunk_size"], recipe["max_candidates"] - start)
                remaining = {"max_payload_bytes": max(1, budgets["max_payload_bytes"] - totals["payload_bytes"]),
                    "max_attempts": max(1, min(size * (budgets["max_retries"] + 1), budgets["max_attempts"] - totals["attempts"]))}
                if not old:
                    # Reduce only the unmaterialized chunk size to the remaining
                    # declared cost budget. The source stream never changes.
                    while size:
                        reserve = _batch_reservation(job, recipe, size)
                        recipe_reason = _limit_reason(job, totals, reserve, elapsed())
                        if recipe_reason is None:
                            break
                        size -= 1
                    if not size:
                        reason = recipe_reason
                        break
                    remaining["max_attempts"] = min(size * (budgets["max_retries"] + 1), remaining["max_attempts"])
                else:
                    saved = FactoryPlan.load(plan_path)
                    size = saved.content["job_batch"]["size"]
                    remaining = saved.content["job_batch"]["remaining"]
                    require(remaining["max_payload_bytes"] == max(1, budgets["max_payload_bytes"] - totals["payload_bytes"]),
                            "BATCH_PAYLOAD_RESERVATION_BINDING")
                    require(remaining["max_attempts"] == max(1, min(size * (budgets["max_retries"] + 1),
                            budgets["max_attempts"] - totals["attempts"])), "BATCH_ATTEMPT_RESERVATION_BINDING")
                plan = compile_job_batch(producer_setup["resource_binding"], job, recipe_index, start, size, remaining=remaining)
                if old:
                    require(saved.as_mapping() == plan.as_mapping(), "BATCH_STREAM_BINDING")
                else:
                    batch_root = store.batch_root(recipe["recipe_id"], start)
                    write_json(plan_path, plan.as_mapping())
                reserve = _batch_reservation(job, recipe, size)
                run_root, final_path = batch_root / "run", batch_root / "RESULT.json"
                snapshots = _timing_snapshots(batch_root)
                ran = False
                native_before = 0
                if not final_path.exists():
                    if elapsed() >= budgets["max_wall_seconds"]:
                        reason = recipe_reason = "MAX_WALL_SECONDS_EXHAUSTED"
                        break
                    left = None if stop_after is None else stop_after - new_candidates
                    if left is not None and left <= 0:
                        stopped, reason = True, "REQUESTED_INTERRUPTION"
                        break
                    waves = max(1, (size + workers - 1) // workers) * (budgets["max_retries"] + 1)
                    timeout = max(1, min(timeout_seconds, int((budgets["max_wall_seconds"] - elapsed()) / waves)))
                    previous_outcomes = 0
                    if (run_root / "run_result.json").exists():
                        previous_outcomes = len(read_json(run_root / "run_result.json")["outcomes"])
                        from score_data_generator.operations.run_records import run_observations
                        from score_data_generator.operations.run_report import native_summary
                        before_result, before_options = run_observations(run_root)
                        native_before = native_summary(before_result, before_options, snapshots)["recorded_native_load_calls"]
                    result = execute_factory(plan, run_root, producer_setup, workers=workers,
                        stop_after=left, timeout_seconds=timeout)
                    ran = True
                    snapshot = {key: result[key] for key in ("plan_id", "timings", "wall_ms", "counts")}
                    write_json(batch_root / f"timing-{len(snapshots):04d}.json", snapshot)
                    snapshots.append(snapshot)
                    new_attempts += result["counts"]["new_attempts"]
                    fresh = max(0, len(result["outcomes"]) - previous_outcomes)
                    new_candidates += fresh
                    worker_batches += int(result["counts"]["new_attempts"] > 0)
                result, options, records = verified_batch(run_root, plan)
                verify_batch_execution(result, plan, store.owner["execution_binding"])
                selection = select_batch(index, job.job_id, recipe_index, recipe, run_root,
                                         plan, result, records, counts["selected"])
                from score_data_generator.operations.run_report import native_summary
                native = native_summary(result, options, snapshots)
                if ran:
                    new_native += max(0, native["recorded_native_load_calls"] - native_before)
                    new_unknown += int(native["total_native_load_calls"] is None)
                accounting = {**selection, "plan_id": plan.plan_id,
                    "attempts": result["counts"]["actual_attempts"],
                    "native_reserved": reserve["native_reserved"],
                    "native": native, "factory_wall_ms": sum(s["wall_ms"] for s in snapshots),
                    "outcome_digest": canonical_sha256(result["outcomes"])}
                if final_path.exists():
                    require(read_signed(final_path) == accounting, "BATCH_SELECTION_OR_OUTCOMES_CHANGED")
                elif len(result["outcomes"]) == size or result["status"] == "FATAL":
                    write_json(final_path, signed(accounting))
                counts.update(selection["counts"])
                reasons.update(outcome["reason_code"] for outcome in result["outcomes"].values() if outcome["status"] != "PASSED")
                reasons.update(item["disposition"] for item in selection["accepted_not_selected"])
                totals.update(selection["counts"])
                totals["attempts"] += accounting["attempts"]
                totals["native_reserved"] += reserve["native_reserved"]
                row.update(counts=dict(counts), deficit=max(0, recipe["count"] - counts["selected"]),
                           rejection_reasons=dict(sorted(reasons.items())))
                fatal = result["status"] == "FATAL"
                if len(result["outcomes"]) < size and not fatal:
                    stopped, reason = True, "REQUESTED_INTERRUPTION" if stop_after else "INCOMPLETE_BATCH"
                start += size
                if progress is not None:
                    progress(recipe["recipe_id"], dict(counts))
                report("FATAL" if fatal else "INTERRUPTED")
            row.update(counts=dict(counts), deficit=max(0, recipe["count"] - counts["selected"]))
            complete = counts["selected"] >= recipe["count"]
            processed = counts["candidates"] == recipe["max_candidates"]
            row["status"] = "COMPLETE" if complete else "PARTIAL" if counts["selected"] else "QUOTA_UNMET"
            if stopped:
                row["status"] = "INTERRUPTED"
            if fatal:
                row["status"] = "FATAL"
            row["reason"] = None if complete else (recipe_reason or reason or
                ("CANDIDATE_STREAM_EXHAUSTED" if processed else "UNATTEMPTED_AFTER_JOB_STOP"))
        status = "FATAL" if fatal else "INTERRUPTED" if stopped else "COMPLETE" if all(
            row["deficit"] == 0 for row in recipe_results) else "PARTIAL" if totals["selected"] else "QUOTA_UNMET"
        return report(status)
    finally:
        index.close()
