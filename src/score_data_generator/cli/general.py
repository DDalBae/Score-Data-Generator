"""Bounded general commands; reference/native imports occur only when needed."""

from __future__ import annotations

import argparse
from pathlib import Path


def _bounded(low, high):
    def parse(value):
        try:
            number = int(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError("must be an integer") from exc
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be in {low}..{high}")
        return number
    return parse


def _csv(value):
    result = tuple(value.split(","))
    if not all(result) or any(item != item.strip() for item in result) or len(set(result)) != len(result):
        raise argparse.ArgumentTypeError("use unique, nonempty comma-separated names without spaces")
    return result


def _repository(parser, *, select_host=False):
    parser.add_argument("--repository-root", type=Path, default=Path.cwd(),
        help="repository containing the active resource profile (default: current directory)")
    if select_host:
        from score_data_generator.contracts.host_profile import CURRENT_LOCAL_HOST
        parser.add_argument("--host-profile", choices=(CURRENT_LOCAL_HOST,),
            help="explicit pinned local ambient dependencies for this plan and execution")


def _protected(repository):
    from score_data_generator.filesystem.locations import protected_output_roots
    return protected_output_roots(repository)


def _emit(value):
    from score_data_generator.contracts import canonical_json_bytes
    print(canonical_json_bytes(value).decode("utf-8"), end="", flush=True)


def _summary(result, work):
    """CLI-sized view; the owned run_result retains every detailed outcome."""
    keys = ("schema_version", "status", "plan_id", "counts", "workers", "wall_ms",
        "checked_samples", "read_only", "new_corpus_images", "rerasterized_existing_pages",
        "verovio_invocations", "file_writes")
    value = {key: result[key] for key in keys if key in result}
    if "coverage" in result:
        coverage = {key: item for key, item in result["coverage"].items() if key not in {"music", "notation"}}
        if "notation" in result["coverage"]:
            notation = result["coverage"]["notation"]
            coverage["notation"] = {key: notation[key] for key in
                ("status", "feature_unit", "parent_target_counts", "target_quotas", "coverage_debt")}
        value["coverage"] = coverage
    value["detailed_run_result"] = str(work / "run_result.json")
    return value


def _new_output(path, protected):
    from score_data_generator.filesystem.safety import validate_external_root
    candidate = path.absolute()
    if candidate.exists() or candidate.is_symlink():
        raise FileExistsError("refusing to overwrite an existing output: " + str(candidate))
    return validate_external_root(candidate, protected)


def _plan(argv):
    from score_data_generator.cli.generation import plan_request
    return plan_request(argv)


def _execution_parser(command):
    parser = argparse.ArgumentParser(prog="score-data-generator " + command, description=(
        "Run only unfinished general-plan candidates, or explicitly verify existing outputs. "
        "Uses active locks and verified materialized resources; no migration reference capture or CAS access."))
    _repository(parser, select_host=True)
    parser.add_argument("--plan", type=Path, required=True, help="immutable FactoryPlan JSON")
    parser.add_argument("--resource-cache", type=Path, required=True,
        help="verified cache root containing RESOURCE_CACHE.json and resources/")
    parser.add_argument("--work-root", type=Path, required=True, help="dedicated external run output root")
    if command != "verify-run":
        parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
        parser.add_argument("--stop-after", type=_bounded(1, 1_000_000), help="bounded interruption after this many new candidates (within the immutable plan)")
        parser.add_argument("--timeout-seconds", type=_bounded(1, 600), default=120)
    return parser


def _execute(command, argv):
    if '--source-only' in argv:
        from .music_batch import source_only
        return source_only(command, argv)
    args = _execution_parser(command).parse_args(argv)
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.resources.profile_cache import verify_cache, verify_native
    from score_data_generator.filesystem.safety import IntegrityError, directory, validate_external_root
    profile = load_profile(args.repository_root, host_profile=args.host_profile)
    plan = FactoryPlan.load(args.plan)
    if command != "verify-run" and plan.content["schema_version"] not in {"sdg_factory_plan"}:
        raise IntegrityError("PLAN_VERSION_MISMATCH: Core-v1 outputs remain inspectable; compile a new Core-v2/v3 plan and output root")
    if plan.content["resource_binding"] != profile.execution_binding():
        raise IntegrityError("plan/current active resource binding differs")
    cache, _ = directory(args.resource_cache.absolute(), "active resource cache")
    work = validate_external_root(args.work_root.absolute(), (*_protected(profile.repository), cache, args.plan.absolute()))
    if command in {"resume", "verify-run"}:
        directory(work, "existing general run")
        if not (work / "RUN.json").is_file():
            raise IntegrityError("resume/verify-run requires an existing owned run")
    if command != "verify-run" and args.workers > plan.content["budgets"]["max_workers"]:
        raise ValueError("worker budget exceeded")
    resources = verify_cache(profile, cache)
    runtime = verify_native(profile)
    if command == "verify-run":
        from score_data_generator.execution.factory_verification import verify_existing_factory
        result = verify_existing_factory(plan, work, profile.execution_binding(), runtime,
            resource_root=resources, resource_inventory=list(profile.rows))
        _emit(_summary(result, work))
        return 0 if result.get("passed") is True or result.get("status") in {"PASSED", "VERIFIED"} else 1
    from score_data_generator.execution.factory_runner import execute_factory
    setup = {"repository_root": str(profile.repository), "resource_root": str(resources),
        "resource_binding": profile.execution_binding(), "runtime_identity": runtime,
        "resource_inventory": list(profile.rows)}
    result = execute_factory(plan, work, setup, workers=args.workers,
        stop_after=args.stop_after, timeout_seconds=args.timeout_seconds)
    summary = _summary(result, work)
    from score_data_generator.planning.page_target import outcome_summary
    page_outcomes = outcome_summary(plan, result)
    if page_outcomes:
        summary['page_target_outcomes'] = page_outcomes
    _emit(summary)
    return 0 if result["status"] in {"COMPLETE", "INTERRUPTED"} else 1


def _recover_publication(argv):
    parser = argparse.ArgumentParser(prog="score-data-generator recover-publication",
        description="Verify an existing sealed RUN; apply performs one reviewed rename without generation.")
    _repository(parser, select_host=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--resource-cache", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--sample-id", required=True)
    parser.add_argument("--report", type=Path, required=True, help="new external dry-run/recovery receipt")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--review-sha256")
    parser.add_argument("--quiescence-ack", type=Path,
        help="current task-owner acknowledgement bound to this worker PID and exact RUN; scanners must retain its lease")
    args = parser.parse_args(argv)
    if args.apply and not (args.review_sha256 and args.quiescence_ack):
        parser.error("--apply requires --review-sha256 and --quiescence-ack")
    if not args.apply and (args.review_sha256 or args.quiescence_ack):
        parser.error("apply-only acknowledgement supplied to dry-run")
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.resources.profile_cache import verify_cache, verify_native
    from score_data_generator.filesystem.safety import IntegrityError, directory, validate_external_root
    from score_data_generator.filesystem.records import write_json
    from score_data_generator.execution.publication_recovery import recover_publication, file_quiescence
    profile = load_profile(args.repository_root, host_profile=args.host_profile)
    plan = FactoryPlan.load(args.plan)
    if plan.content["resource_binding"] != profile.execution_binding():
        raise IntegrityError("recovery plan/current resource binding differs")
    cache, _ = directory(args.resource_cache.absolute(), "active resource cache")
    work = validate_external_root(args.work_root.absolute(), (*_protected(profile.repository), cache))
    directory(work, "existing recovery RUN")
    report = _new_output(args.report, (*_protected(profile.repository), cache, work))
    directory(report.parent, "recovery report parent")
    resources = verify_cache(profile, cache)
    setup = {"repository_root": str(profile.repository), "resource_root": str(resources),
        "resource_binding": profile.execution_binding(), "runtime_identity": verify_native(profile),
        "resource_inventory": list(profile.rows)}
    ack = args.quiescence_ack.absolute() if args.quiescence_ack else None
    result = recover_publication(plan, work, setup, args.sample_id, apply=args.apply,
        review_sha256=args.review_sha256,
        quiescence=(lambda review: file_quiescence(ack, review)) if ack else None)
    write_json(report, result)
    _emit(result)
    return 0


def _inspect(argv):
    parser = argparse.ArgumentParser(prog="score-data-generator inspect",
        description="Read-only existing general run summary. No generation or native/CAS access.")
    parser.add_argument("--work-root", type=Path, action="append", default=[],
        help="existing run; repeat for a source/PNG atlas hub with separate run counts")
    parser.add_argument("--job-root", type=Path, action="append", default=[],
        help="existing recorded job; include its recipe counts, deficits, and executed batch runs")
    parser.add_argument("--capture-root", type=Path, action="append", default=[],
        help="existing capture-only product; combine exact clean-content pairs across origins")
    parser.add_argument("--report", type=Path, action="append", default=[],
        help="existing local comparison/validation report linked from the same HTML hub")
    parser.add_argument("--html", type=Path, help="explicitly export a new static inspection HTML file; never overwrite")
    parser.add_argument("--first-accepted", action="store_true",
        help="multi-run atlas selects the first accepted product per unchanged source in argument order")
    _repository(parser)
    args = parser.parse_args(argv)
    if not args.work_root and not args.job_root and not args.capture_root:
        parser.error("at least one --work-root, --job-root or --capture-root is required")
    from score_data_generator.filesystem.records import read_json
    from score_data_generator.filesystem.safety import directory
    runs = []
    for path in args.work_root:
        work, _ = directory(path.absolute(), "existing run")
        if any(root == work for root, _ in runs):
            raise ValueError("inspection run roots must be distinct")
        result = read_json(work / "run_result.json")
        if result.get("schema_version") not in {f"omr_factory_run_core_v{i}" for i in range(1, 7)}:
            raise ValueError("unsupported run result schema")
        runs.append((work, result))
    jobs = []
    from score_data_generator.dataset.capture_source import CaptureSource
    capture_sources = [CaptureSource(path.absolute()) for path in args.capture_root]
    if len({source.root for source in capture_sources}) != len(capture_sources):
        raise ValueError("inspection capture roots must be distinct")
    from score_data_generator.execution.inspection_jobs import recorded_job
    for path in args.job_root:
        job, batches = recorded_job(path)
        if any(root == job[0] for root, _ in jobs):
            raise ValueError("inspection job roots must be distinct")
        jobs.append(job)
        for batch in batches:
            if not any(root == batch[0] for root, _ in runs):
                runs.append(batch)
    summary = _summary(runs[0][1], runs[0][0]) if len(runs) == 1 else {
        "runs": [_summary(result, work) for work, result in runs], "counts_scope": "SEPARATE_RECORDED_RUNS"}
    summary["integrity_verification"] = "NOT_RUN; use verify-run for an explicit check"
    if capture_sources:
        summary["captures"] = [{"root": str(source.root), **{k: v for k, v in source.record["result"].items()
            if k != "observations"}} for source in capture_sources]
    if jobs:
        summary["jobs"] = [{"root": str(root), "job_id": value["job_id"], "status": value["status"],
            "counts": value["counts"], "recipes": value["recipes"]} for root, value in jobs]
    if args.html is not None:
        from score_data_generator.execution.general_inspection import write_inspection
        destination = _new_output(args.html, _protected(args.repository_root.absolute()))
        if len(runs) == 1 and not args.first_accepted and not jobs and not args.report and not capture_sources:
            summary["inspection"] = str(write_inspection(runs[0][0], runs[0][1], destination))
        else:
            from score_data_generator.execution.inspection_hub import write_inspection_hub
            summary["inspection"] = str(write_inspection_hub(runs, destination, first_accepted=args.first_accepted,
                job_reports=jobs, report_links=[path.absolute() for path in args.report], capture_sources=capture_sources))
    _emit(summary)
    return 0


def _prepare(argv):
    parser = argparse.ArgumentParser(prog="score-data-generator prepare-resources", description=(
        "Create a verified cache from the installed Verovio wheel or an existing content store."))
    _repository(parser)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-verovio", action="store_true", help="use installed verovio==6.2.1 data")
    source.add_argument("--asset-store-root", type=Path, help="read-only CAS sha256 root")
    parser.add_argument("--resource-cache", type=Path, required=True)
    args = parser.parse_args(argv)
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.resources.profile_cache import prepare_cache
    from score_data_generator.filesystem.safety import validate_external_root
    profile = load_profile(args.repository_root)
    cache = validate_external_root(args.resource_cache.absolute(), _protected(profile.repository))
    store = None if args.from_verovio else args.asset_store_root.absolute()
    resources = prepare_cache(profile, store, cache)
    _emit({"status": "RESOURCE_CACHE_VERIFIED", "resource_root": str(resources),
        "resource_binding": profile.execution_binding(), "cas_mutated": False})
    return 0


def main(argv):
    command, tail = argv[0], argv[1:]
    if command == "plan":
        return _plan(tail)
    if command in {"run", "resume", "verify-run"}:
        return _execute(command, tail)
    if command == "recover-publication":
        return _recover_publication(tail)
    if command == "inspect":
        return _inspect(tail)
    if command == "prepare-resources":
        return _prepare(tail)
    raise ValueError("unsupported general command")
