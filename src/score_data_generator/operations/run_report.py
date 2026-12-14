"""Read-only run aggregation; stdout only, no native work or result edits.

Supply each cohort once with --run NAME=ROOT. Optional schedule evidence is
reported separately because rerendering the same plan adds no independent music.
Existing support, inventory, coverage and same-music repair readers own checks.
"""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from score_data_generator.operations.run_records import verified_payload_records, run_observations
from score_data_generator.operations.same_music import repair_report
from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json
from score_data_generator.planning.musical_coverage import musical_score_coverage
from score_data_generator.planning.observed import coverage_from_outcomes


def named_path(value):
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError("expected NAME=PATH")
    return name, Path(path).absolute()


def distribution(values):
    return {"count": len(values), "sum": sum(values), "min": min(values), "median": median(values),
        "max": max(values)} if values else {"count": 0, "status": "NOT_RECORDED"}


def native_summary(result, options, snapshots):
    timings = {}
    for snapshot in snapshots:
        if snapshot["plan_id"] != result["plan_id"]:
            raise ValueError("REPORT_TIMING_SNAPSHOT_PLAN_BINDING")
        for identity, row in snapshot["timings"].items():
            if identity in timings and timings[identity] != row:
                raise ValueError("REPORT_CONFLICTING_TIMING_SNAPSHOTS")
            timings[identity] = row
    timings.update(result["timings"])
    passed = {i for i, o in result["outcomes"].items() if o["status"] == "PASSED"}
    if not set(timings) <= passed:
        raise ValueError("REPORT_TIMING_WITHOUT_ACCEPTED_SOURCE")
    counts = {i: row["native_load_calls"] for i, row in timings.items() if "native_load_calls" in row}
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("REPORT_INVALID_EXACT_NATIVE_COUNTER")
    diagnostic = options["diagnostic_summary"]
    publication_missing = sorted(i for i, outcome in result["outcomes"].items()
        if outcome["status"] != "PASSED" and any(a["status"] == "PASSED" for a in outcome.get("attempts", [])))
    exact = (set(counts) == passed and diagnostic["confirmed_unknown_counter_attempts"] == 0
        and diagnostic["not_recorded_failure_attempts"] == 0 and not publication_missing)
    stages = {key: distribution([row[key] for row in timings.values() if key in row])
        for key in sorted({key for row in timings.values() for key in row if key.endswith("_ms")})}
    recorded = sum(counts.values()) + diagnostic["confirmed_recorded_native_load_calls"]
    return {"counter_status": "EXACT_LOAD_DATA_ENTRIES" if exact else "INCOMPLETE_RECORDED_COUNTERS",
        "total_native_load_calls": recorded if exact else None, "recorded_native_load_calls": recorded,
        "missing_success_counter_ids": sorted(passed - set(counts)), "success_calls_by_parent": counts,
        "publication_rejection_without_worker_native_counter_ids": publication_missing,
        "rejection_evidence": diagnostic, "accepted_worker_stage_ms": stages,
        "timings_are_worker_elapsed_not_sum_wall_time": True}


def actual_music(outcomes):
    parents, directions = {}, {"lower": set(), "upper": set()}
    for identity, outcome in outcomes.items():
        if outcome["status"] != "PASSED":
            continue
        metadata = outcome["metadata"]
        products = [("full_score", metadata), *((v["view_id"], v["metadata"]) for v in metadata.get("score_views", []))]
        harmonies, tokens, controls, navigation = {}, {}, {}, {}
        register_rows = []
        for view_id, product in products:
            for font, audit in product.get("breadth", {}).get("fonts", {}).items():
                for check in audit.get("register_checks", []):
                    if "longest_target_event_phrase" not in check:
                        continue
                    register_rows.append({"view_id": view_id, "font_id": font, **check})
                    if check["status"] == "PASSED" and check["direction"] in directions:
                        directions[check["direction"]].add(identity)
            for render in product["renders"]:
                for page in render["pages"]:
                    facts = page.get("joint_page_facts", {}).get("musical", {})
                    for key, field, target in (("harmonies", "harmony_id", harmonies),
                            ("multi_rests", "token_id", tokens), ("navigation", "relation_id", navigation),
                            ("time_controls", "control_id", controls)):
                        for row in facts.get(key, []):
                            target.setdefault(row[field], row)
        phrase = metadata.get("breadth", {}).get("semantic", {}).get("phrase_plan")
        parents[identity] = {"music": metadata["music"], "accepted_full_source_features": metadata["breadth"]["accepted_feature_keys"],
            "phrase": None if phrase is None else {key: phrase[key] for key in
                ("grammar_version", "texture", "motive_id", "motive_degrees", "ledger_policy")},
            "actual_register_checks": register_rows,
            "actual_harmony_count": len(harmonies), "actual_harmony_quality_counts": dict(sorted(Counter(h["quality"] for h in harmonies.values()).items())),
            "actual_slash_harmony_count": sum(h["slash_bass"] for h in harmonies.values()),
            "actual_harmony_ids": sorted(harmonies), "actual_multi_rest_tokens": list(tokens.values()),
            "actual_navigation_ids": sorted(navigation), "actual_time_control_ids": sorted(controls),
            "actual_metronome_glyph_control_ids": sorted(i for i, row in controls.items() if row["metronome_glyph"])}
    return {"basis": "accepted_source_bound_metadata_actual_view_font_page_ink",
        "ledger_phrase_independent_parents": {key: len(value) for key, value in directions.items()},
        "ledger_phrase_parent_ids": {key: sorted(value) for key, value in directions.items()}, "parents": parents}


def summarize_run(name, root, snapshots, *, allow_incomplete=False):
    result, options = run_observations(root)
    plan = options["plan"]
    planned_ids = {p["score_id"] for p in plan.parents}
    observed_ids = set(result["outcomes"])
    interrupted_subset = allow_incomplete and result["status"] == "INTERRUPTED"
    if (not observed_ids <= planned_ids or result["status"] == "FATAL"
            or not interrupted_subset and (result["status"] == "INTERRUPTED" or observed_ids != planned_ids)):
        raise ValueError("REPORT_REQUIRES_COMPLETE_TERMINAL_RUN:" + name)
    # The same inventory reader checks every actual publication and rejects any
    # folder without an observed PASSED outcome, including unattempted parents.
    payload_plan = SimpleNamespace(plan_id=plan.plan_id,
        parents=[p for p in plan.parents if p["score_id"] in observed_ids]) if interrupted_subset else plan
    records = verified_payload_records(root, payload_plan, result)
    files = [row for record in records.values() for row in record["files"]]
    repairs = {r["source_parent"]["score_id"] for r in plan.content.get("repair_sources", [])}
    native = native_summary(result, options, snapshots)
    coverage = result["coverage"]
    keys = ("distinct_composition_parents", "score_views", "part_views", "composition_pages", "view_pages", "font_render_variants",
        "font_page_images", "clean_page_images", "degraded_images", "total_images", "auxiliary_masks", "families", "split_parent_counts")
    summary = {"name": name, "root": str(root), "plan_id": plan.plan_id, "result_sha256": canonical_sha256(result),
        "status": result["status"], "counts": result["counts"], "planned": plan.content["projected_counts"],
        "actual": {k: coverage[k] for k in keys if k in coverage}, "payload_bytes_verified": sum(f["size_bytes"] for f in files),
        "payload_files_verified": len(files), "wall_ms": result["wall_ms"], "native_and_timing": native,
        "new_source_parents": len(plan.parents) - len(repairs), "same_music_repair_parent_ids": sorted(repairs),
        "notation_target_debt": coverage.get("notation", {}).get("coverage_debt", {}),
        "capture_target_debt": coverage.get("capture", {}).get("coverage_debt", {}),
        "strength_target_debt": coverage.get("broad_score", {}).get("strength_target_debt", []),
        "rejections": [{"source_id": i, "status": o["status"], "reason_code": o["reason_code"], "attempts": o["attempts"]}
            for i, o in result["outcomes"].items() if o["status"] != "PASSED"],
        "joint_cells": coverage.get("broad_score", {}).get("musical", {}).get("cells", {}),
        "capture": coverage.get("capture", {})}
    if interrupted_subset:
        summary.update(cohort_scope="accepted_subset_of_interrupted_run; original_plan_not_complete",
            unattempted_source_parent_ids=sorted(planned_ids - observed_ids),
            observed_source_parents=len(observed_ids))
    return summary, plan, result, records


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", type=named_path, required=True)
    parser.add_argument("--allow-incomplete", action="store_true",
        help="include verified accepted subsets of INTERRUPTED runs; preserve their status and full requested counts")
    parser.add_argument("--timing-snapshot", action="append", type=named_path, default=[])
    parser.add_argument("--schedule-summary", type=Path)
    parser.add_argument("--original-r6-root", type=Path)
    parser.add_argument("--original-r6-plan", type=Path)
    parser.add_argument("--repair-run", help="NAME of the explicitly supplied run containing original R6 repairs")
    parser.add_argument("--repair-plan", type=Path)
    args = parser.parse_args(argv)
    roots = dict(args.run)
    if len(roots) != len(args.run) or len({p.resolve() for p in roots.values()}) != len(roots):
        raise ValueError("REPORT_RUN_NAMES_AND_ROOTS_MUST_BE_DISTINCT")
    tracked = [root / name for root in roots.values() for name in ("RUN.json", "OUTCOMES.json", "run_result.json")]
    tracked += [path for _, path in args.timing_snapshot]
    if args.schedule_summary:
        tracked.append(args.schedule_summary)
    digests = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in tracked}
    snapshots = {name: [] for name in roots}
    for name, path in args.timing_snapshot:
        if name not in snapshots:
            raise ValueError("REPORT_UNKNOWN_SNAPSHOT_RUN")
        snapshots[name].append(read_json(path))
    runs, unique, parents, inventories, memberships = {}, {}, {}, {}, {}
    attempted_ids, selected_runs = set(), {}
    for name, root in roots.items():
        report, plan, result, records = summarize_run(name, root, snapshots[name], allow_incomplete=args.allow_incomplete)
        runs[name] = report
        for parent in plan.parents:
            identity = parent["score_id"]
            parents.setdefault(identity, parent)
            row = result["outcomes"].get(identity)
            memberships.setdefault(identity, []).append({"run": name, "status": row["status"] if row else "NOT_ATTEMPTED"})
            if row is None:
                continue
            if row["attempts"]:
                attempted_ids.add(identity)
            if identity in unique and unique[identity]["status"] == "PASSED":
                if row["status"] == "PASSED" and row["metadata"]["semantic_fingerprint"] != unique[identity]["metadata"]["semantic_fingerprint"]:
                    raise ValueError("REPORT_SAME_SOURCE_DIFFERENT_MUSIC")
            else:
                unique[identity] = row
                if row["status"] == "PASSED":
                    parents[identity] = parent
                    inventories[identity] = records[identity]["files"]
                    selected_runs[identity] = name
    coverage = coverage_from_outcomes(unique)
    coverage.pop("auxiliary_masks")  # This base helper's historical one-mask count is not current capture truth.
    files = [f for rows in inventories.values() for f in rows]
    combined = {k: v for k, v in coverage.items() if k not in {"music", "schema_version"}}
    combined.update(unique_semantic_fingerprints=len({o["metadata"]["semantic_fingerprint"] for o in unique.values() if o["status"] == "PASSED"}),
        requested_unique_source_parents=len(parents),
        attempted_unique_source_parents=len(attempted_ids),
        requested_family_counts=dict(sorted(Counter(p["family"] for p in parents.values()).items())),
        mandatory_staff_masks=sum("staff_targets/" in f["path"] and f["path"].endswith(".png") for f in files),
        appearance_support_maps=sum("/appearance/" in f["path"] and f["path"].endswith(".png") for f in files),
        payload_bytes_one_accepted_product_set_per_source=sum(f["size_bytes"] for f in files),
        repeated_source_product_policy="first_accepted_run_in_argument_order; physical_run_totals_remain_separate",
        source_run_memberships=memberships)
    from score_data_generator.planning.notation_support import common_notation_summary
    notation = common_notation_summary(unique)
    if notation["exact_witnesses"]:
        combined["common_notation"] = notation
    if args.allow_incomplete:
        combined.update(unobserved_unique_source_parent_ids=sorted(set(parents) - set(unique)),
            selected_accepted_run_by_source=selected_runs,
            incomplete_runs_included=[name for name, report in runs.items() if report["status"] == "INTERRUPTED"])
    repairs = None
    if any((args.original_r6_root, args.original_r6_plan, args.repair_run, args.repair_plan)):
        if not all((args.original_r6_root, args.original_r6_plan, args.repair_run in roots, args.repair_plan)):
            raise ValueError("REPORT_REPAIR_REQUIRES_BOTH_ORIGINAL_PATHS_AND_NAMED_REPAIR_RUN_PLAN")
        repairs = repair_report(args.original_r6_plan, args.original_r6_root, args.repair_plan, roots[args.repair_run])
    schedule = read_json(args.schedule_summary) if args.schedule_summary else None
    if schedule is not None and (schedule.get("status") != "PASSED" or not schedule.get("exact_outcomes_coverage_and_payload_equal")):
        raise ValueError("REPORT_SCHEDULE_EVIDENCE_NOT_PASSED")
    if any(hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest for path, digest in digests.items()):
        raise ValueError("REPORT_INPUT_CHANGED_DURING_READ")
    totals = {key: sum(r["counts"][key] for r in runs.values()) for key in
        ("requested_parents", "actual_attempts", "new_attempts", "passed", "rejected", "retryable_failures", "fatal", "reused_successes")}
    native_counts = [r["native_and_timing"]["total_native_load_calls"] for r in runs.values()]
    totals.update(native_load_calls=sum(native_counts) if all(n is not None for n in native_counts) else None,
        summed_run_wall_ms=sum(r["wall_ms"] for r in runs.values()),
        verified_physical_payload_bytes=sum(r["payload_bytes_verified"] for r in runs.values()),
        scope="sum_of_reported_run_executions; reused_and_repeated_sources_are_not_new_music")
    output = {"schema_version": "omr_r8_acceptance_read_only_report_v1", "read_only": True, "native_invocations": 0,
        "input_file_sha256": digests, "runs": runs, "reported_execution_totals": totals, "unique_source_cohort": combined,
        "actual_music": actual_music(unique), "joint_coverage": musical_score_coverage(SimpleNamespace(parents=list(parents.values())), unique),
        "original_r6_repair_union_separate": repairs, "schedule_repeats_not_new_music": schedule,
        "verification_scope": "existing_run_journal_and_published_payload_inventory; metadata_does_not_replay_native_quality",
        "training_admitted": False}
    print(canonical_json_bytes(output).decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
