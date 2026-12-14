"""Ordinal winners and explicit duplicate/surplus dispositions over actual sources."""
from collections import Counter
from hashlib import sha256
from pathlib import Path

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import directory, hash_regular
from score_data_generator.planning.factory import FactoryPlan
from score_data_generator.planning.job_request import GenerationJob
from score_data_generator.planning.job_plan import compile_job_batch
from .job_store import require, read_signed, verified_batch, verify_batch_execution, product_counts, SelectionIndex


def select_batch(index, job_id, recipe_index, recipe, run_root, plan, result, records, selected_before):
    selected, rejected, totals = [], [], Counter()
    deficits = max(0, recipe["count"] - selected_before)
    for parent in plan.parents:
        identity = parent["score_id"]
        outcome = result["outcomes"].get(identity)
        if outcome is None:
            continue
        totals["candidates"] += 1
        if outcome["status"] != "PASSED":
            totals["rejected" if outcome["status"] == "REJECTED" else "failed"] += 1
            continue
        record = records[identity]
        totals.update(product_counts(record))
        metadata = record["metadata"]
        fingerprint, split = metadata["semantic_fingerprint"], metadata["split"]
        prior = index.winner(fingerprint)
        reason = None
        if prior is not None:
            reason = "CROSS_SPLIT_MUSIC_LEAKAGE" if prior["split"] != split else "DUPLICATE_MUSIC"
        elif recipe["count_mode"] == "accepted" and len(selected) >= deficits:
            reason = "SURPLUS_ACCEPTED_IN_DECLARED_BATCH"
        if reason:
            rejected.append({"source_id": identity, "disposition": reason,
                             **({"winner": prior} if prior is not None else {})})
            totals["duplicate" if prior is not None else "surplus"] += 1
        else:
            index.remember(fingerprint, split, job_id, run_root, identity,
                           selection=(recipe_index, parent["score_index"]))
            selected.append(identity)
    totals["selected"] = len(selected)
    return {"selected_parent_ids": selected, "accepted_not_selected": rejected,
            "counts": dict(totals)}


def comparison_bindings(paths):
    bindings = []
    for raw in paths:
        root, _ = directory(Path(raw).absolute(), "comparison job")
        owner, result = read_json(root / "JOB.json"), read_signed(root / "job_result.json")
        require(result["status"] in {"COMPLETE", "PARTIAL", "QUOTA_UNMET"}, "COMPARISON_JOB_NOT_TERMINAL")
        job = GenerationJob.from_canonical_mapping(owner["request"])
        require(result["job_id"] == owner["job_id"] == job.job_id, "COMPARISON_JOB_ID")
        bindings.append({"root": str(root), "job_id": owner["job_id"],
            "owner_sha256": canonical_sha256(owner),
            "selection_sha256": hash_regular(root / "source-selection.json", "comparison selection")})
    return bindings


def ingest_comparisons(index, bindings, *, audit=None):
    """Stream authoritative ordinal batches; never load an all-source selection.

    Reconstruct the exported selection bytes from batch records, then compare
    their digest with the externally bound file. Paths and IDs in an arbitrary
    selection file cannot introduce unrelated payloads into the comparison.
    """
    audit = {"nodes": 0, "active": set()} if audit is None else audit
    for binding in bindings:
        audit["nodes"] += 1
        key = binding["owner_sha256"]
        require(audit["nodes"] <= 128 and len(audit["active"]) < 8 and key not in audit["active"],
                "COMPARISON_GRAPH_BOUND_OR_CYCLE")
        audit["active"].add(key)
        local = SelectionIndex(index.path.parent / (".comparison-" + key + ".sqlite"))
        try:
            _ingest_comparison(index, local, binding, audit)
        finally:
            local.close()
            audit["active"].remove(key)


def _ingest_comparison(index, local, binding, audit):
    root = Path(binding["root"])
    owner = read_json(root / "JOB.json")
    require(canonical_sha256(owner) == binding["owner_sha256"], "COMPARISON_OWNER_CHANGED")
    job = GenerationJob.from_canonical_mapping(owner["request"])
    inherited = comparison_bindings(job.content["comparison_jobs"])
    require(inherited == owner["comparison_bindings"], "COMPARISON_INHERITED_BINDING")
    ingest_comparisons(local, inherited, audit=audit)
    digest, first, selected = sha256(b"[\n"), True, 0
    for recipe_index, recipe in enumerate(job.content["recipes"]):
        start, recipe_selected = 0, 0
        while start < recipe["max_candidates"]:
            batch = root / "batches" / recipe["recipe_id"] / f"{start:09d}"
            if not (batch / "PLAN.json").exists():
                break
            plan = FactoryPlan.load(batch / "PLAN.json")
            descriptor = plan.content["job_batch"]
            expected = compile_job_batch(owner["execution_binding"]["resource_binding"], job,
                recipe_index, start, descriptor["size"], remaining=descriptor["remaining"])
            require(expected.as_mapping() == plan.as_mapping(), "COMPARISON_BATCH_STREAM")
            run = batch / "run"
            if not run.exists() and not (batch / "RESULT.json").exists():
                # A wall deadline can expire after the immutable plan is
                # published but before its first worker starts. Only an empty
                # prepared tail is admissible; executed/interior gaps fail.
                require(not run.is_symlink() and all(sibling.name <= batch.name
                    for sibling in batch.parent.iterdir()), "COMPARISON_MISSING_INTERIOR_BATCH")
                break
            result, _, records = verified_batch(run, plan)
            verify_batch_execution(result, plan, owner["execution_binding"])
            final = read_signed(batch / "RESULT.json")
            require(final["plan_id"] == plan.plan_id and final["outcome_digest"] == canonical_sha256(result["outcomes"]),
                    "COMPARISON_BATCH_OUTCOMES")
            selection = select_batch(local, job.job_id, recipe_index, recipe, run, plan, result,
                                     records, recipe_selected)
            require(all(final[key] == value for key, value in selection.items()), "COMPARISON_WINNER_REPLAY")
            ids = selection["selected_parent_ids"]
            recipe_selected += len(ids)
            if ids:
                if not first:
                    digest.update(b",\n")
                digest.update(canonical_json_bytes({"run_root": str(run), "parent_ids": ids}).rstrip())
                first = False
            selected += len(ids)
            for identity in ids:
                metadata = records[identity]["metadata"]
                fingerprint, split = metadata["semantic_fingerprint"], metadata["split"]
                prior = index.winner(fingerprint)
                if prior is None:
                    index.remember(fingerprint, split, binding["job_id"], run, identity)
                else:
                    require(prior["split"] == split, "COMPARISON_ALREADY_CONTAINS_CROSS_SPLIT_LEAKAGE")
            start += descriptor["size"]
    digest.update(b"\n]\n")
    require(digest.hexdigest() == binding["selection_sha256"] == hash_regular(
        root / "source-selection.json", "comparison selection"), "COMPARISON_SELECTION_CHANGED")
    require(selected == read_signed(root / "job_result.json")["counts"].get("selected", 0),
            "COMPARISON_SELECTED_COUNT")
