"""Explicit read-only audit of existing general output, never a second corpus."""
from pathlib import Path
from collections import Counter

from score_data_generator.contracts import canonical_sha256
from score_data_generator.execution.factory_runner import execution_binding
from score_data_generator.execution.run_journal import validate_journal
from score_data_generator.execution.store import content_inventory
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import IntegrityError, directory
from score_data_generator.planning.observed import coverage_from_outcomes


def _same(actual, expected, role):
    if canonical_sha256(actual) != canonical_sha256(expected):
        raise IntegrityError(role + " differs")


def verify_prepublication_quality(stored, recomputed):
    # Index reuse describes execution cost, not evidence. Every other field,
    # including Core-v2 breadth binding and actual checked counts, is stable.
    def evidence(value):
        if type(value) is not dict or type(value.get("shared_index_reused")) is not bool:
            raise IntegrityError("prepublication quality schema differs")
        return {key: item for key, item in value.items() if key != "shared_index_reused"}
    _same(evidence(stored), evidence(recomputed), "prepublication quality")


# Historical private callers retain exactly the same evidence comparison.
_verify_prepublication_quality = verify_prepublication_quality


def _verify_result(result, plan, binding, journal, coverage):
    expected = {"schema_version", "status", "plan_id", "execution_binding", "counts", "outcomes",
        "coverage", "workers", "timings", "wall_ms", "timings_excluded_from_content_identity"}
    if type(result) is not dict or set(result) != expected or result["schema_version"] != plan.content["schema_version"].replace("_plan_", "_run_"):
        raise IntegrityError("run result schema differs")
    _same(result["plan_id"], plan.plan_id, "run result plan")
    _same(result["execution_binding"], binding, "run result binding")
    _same(result["outcomes"], journal["outcomes"], "run result outcomes")
    _same(result["coverage"], coverage, "recorded observed coverage")
    outcomes, attempts = journal["outcomes"], journal["attempts"]
    totals = Counter(row["status"] for row in outcomes.values())
    expected_counts = {"requested_parents": len(plan.parents), "planned_candidates": len(plan.parents),
        "planned_attempts": len(plan.parents), "actual_attempts": sum(map(len, attempts.values())),
        "passed": totals["PASSED"], "rejected": totals["REJECTED"],
        "retryable_failures": totals["RETRYABLE_FAILURE"], "fatal": totals["FATAL"],
        "attempt_status_counts": dict(sorted(Counter(row["status"] for rows in attempts.values() for row in rows).items()))}
    counts = result["counts"]
    if type(counts) is not dict or set(counts) != set(expected_counts) | {"new_attempts", "new_successes", "reused_successes"}:
        raise IntegrityError("run result counts schema differs")
    for key, expected in expected_counts.items():
        _same(counts[key], expected, "run count " + key)
    for key in ("new_attempts", "new_successes", "reused_successes"):
        if type(counts[key]) is not int or counts[key] < 0:
            raise IntegrityError("run invocation count differs")
    if counts["new_attempts"] > counts["actual_attempts"] or counts["new_successes"] > counts["new_attempts"]:
        raise IntegrityError("run new-attempt/success counts differ")
    _same(counts["new_successes"] + counts["reused_successes"], counts["passed"], "run success/reuse counts")
    status = "FATAL" if totals["FATAL"] else "INTERRUPTED" if len(outcomes) < len(plan.parents) else "COMPLETE_WITH_FAILURES" if totals["RETRYABLE_FAILURE"] else "COMPLETE"
    if status == "COMPLETE" and "target_quotas" in plan.content and coverage["notation"]["coverage_debt"]:
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    if status == "COMPLETE" and coverage.get("capture", {}).get("coverage_debt"):
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    if status == "COMPLETE" and coverage.get("broad_score", {}).get("strength_target_debt"):
        status = "COMPLETE_WITH_COVERAGE_DEBT"
    _same(result["status"], status, "run result status")
    if type(result["workers"]) is not int or not 1 <= result["workers"] <= plan.content["budgets"]["max_workers"]:
        raise IntegrityError("run worker budget differs")
    if coverage["total_images"] > plan.content["budgets"]["max_images"]:
        raise IntegrityError("run image budget differs")


def verify_existing_factory(plan, output_root: Path, resource_binding: dict,
                            runtime_identity: dict, *, resource_root: Path | None = None,
                            resource_inventory: list | None = None) -> dict:
    """Re-audit/rasterize existing bytes in memory; no Verovio or corpus writes."""
    from score_data_generator.execution.candidate_quality import validate_candidate

    plan.validate()
    root, _ = directory(output_root, "existing factory output")
    _same(resource_binding, plan.content["resource_binding"], "current active resource binding")
    binding = execution_binding(plan, runtime_identity)
    owner = read_json(root / "RUN.json")
    _same(owner, {"schema_version": "omr_active_run_owner_v1",
        "plan": plan.as_mapping() | {"execution_binding": binding}}, "run ownership")
    journal = validate_journal(read_json(root / "OUTCOMES.json"), plan, binding)
    outcomes = journal["outcomes"]
    parents = {parent["score_id"]: parent for parent in plan.parents}
    if not set(outcomes) <= set(parents):
        raise IntegrityError("unplanned terminal outcome")
    samples, _ = directory(root / "samples", "published samples")
    _same(sorted(p.name for p in samples.iterdir()), sorted(key for key, value in outcomes.items()
        if value["status"] == "PASSED"), "published/outcome membership")
    checked = []
    fingerprints = set()
    reader = text_outliner = None
    for sample_id, parent in parents.items():
        outcome = outcomes.get(sample_id)
        if outcome is None:
            continue
        if outcome["status"] not in {"PASSED", "REJECTED", "RETRYABLE_FAILURE", "FATAL"}:
            raise IntegrityError("invalid terminal outcome")
        if outcome["status"] != "PASSED":
            continue
        if reader is None:
            if resource_root is None or resource_inventory is None:
                raise IntegrityError("verified resource inventory is required for sample re-audit")
            from score_data_generator.resources.verified_read import VerifiedResourceReader
            from score_data_generator.rendering.text_outline import TextOutliner
            reader = VerifiedResourceReader(resource_root, resource_inventory,
                resource_binding["resource_membership_sha256"])
            text_outliner = TextOutliner(resource_root, reader=reader)
        sample, _ = directory(samples / sample_id, "existing sample")
        record = read_json(sample / "SUCCESS.json")
        record_digest = record["record_sha256"]
        _same(record_digest, canonical_sha256({k: v for k, v in record.items() if k != "record_sha256"}), "sample record")
        _same(record["plan_id"], plan.plan_id, "sample plan")
        _same(record["sample_id"], sample_id, "sample identity")
        _same(record_digest, outcome["record_sha256"], "journal sample record")
        _same(record["metadata"], outcome["metadata"], "journal metadata")
        inventory = content_inventory(sample)
        _same(record["files"], inventory, "actual sample payload inventory")
        _same(record["content_sha256"], canonical_sha256(inventory), "sample payload digest")
        quality = validate_candidate(sample, record["metadata"], parent, plan.request(parent),
            plan, runtime_identity, verify_existing=True, resource_root=resource_root,
            text_outliner=text_outliner, resource_reader=reader)
        verify_prepublication_quality(record["metadata"]["quality"], quality)
        fingerprint = record["metadata"]["semantic_fingerprint"]
        if fingerprint in fingerprints:
            raise IntegrityError("duplicate published musical composition")
        fingerprints.add(fingerprint)
        checked.append({"sample_id": sample_id, **quality})
    coverage = coverage_from_outcomes(outcomes, plan.content.get("target_quotas"), plan_parents=plan.parents)
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        from score_data_generator.planning.capture_observed import capture_coverage
        coverage["capture"] = capture_coverage(plan, outcomes, root)
        coverage["schema_version"] = plan.content["schema_version"].replace("factory_plan", "observed_coverage")
        coverage["auxiliary_masks"] = coverage["capture"]["mandatory_staff_masks"]
    if plan.content["schema_version"] in {"sdg_factory_plan"}:
        from score_data_generator.planning.broad_observed import broad_score_coverage
        coverage["broad_score"] = broad_score_coverage(plan, outcomes)
    _verify_result(read_json(root / "run_result.json"), plan, binding, journal, coverage)
    return {"schema_version": "omr_existing_factory_verification_v1", "status": "PASSED",
        "plan_id": plan.plan_id, "checked_samples": len(checked), "samples": checked,
        "coverage": coverage, "read_only": True, "new_corpus_images": 0,
        "rerasterized_existing_pages": sum(row["checked_pages"] + row.get("checked_part_view_pages", 0) for row in checked),
        "verovio_invocations": 0, "file_writes": 0,
        "training_admitted": False}
