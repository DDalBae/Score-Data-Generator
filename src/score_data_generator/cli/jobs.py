"""One request and destination; native setup stays lazy for dry runs."""
import argparse
from pathlib import Path
import sys


def generate(argv):
    from .general import _repository, _protected, _emit, _bounded
    parser = argparse.ArgumentParser(prog="score-data-generator generate",
        description="Generate finite recipe quotas using bounded ordinary plan/run batches.")
    _repository(parser)
    parser.add_argument("--request", type=Path, required=True, help="omr_generation_job_v1 JSON")
    parser.add_argument("--destination", type=Path, help="new job root, or the exact same job to resume")
    parser.add_argument("--resource-cache", type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument("--plan-only", action="store_true", help="validate and show conservative bounds; no native imports")
    parser.add_argument("--stop-after", type=_bounded(1, 1_000_000), help="intentional interruption after new candidate outcomes")
    parser.add_argument("--timeout-seconds", type=_bounded(1, 600), default=120)
    args = parser.parse_args(argv)
    from score_data_generator.filesystem.records import read_json
    from score_data_generator.planning.job_request import GenerationJob
    from score_data_generator.resources.profile import load_profile
    job = GenerationJob.from_mapping(read_json(args.request))
    profile = load_profile(args.repository_root)
    if any(not set(recipe["fonts"]["ids"]) <= set(profile.execution_binding()["font_candidates"])
           for recipe in job.content["recipes"]):
        raise ValueError("UNBOUND_REQUEST_FONT")
    if args.plan_only:
        _emit(job.preview())
        return 0
    if args.destination is None or args.resource_cache is None:
        parser.error("generation requires --destination and --resource-cache")
    from score_data_generator.filesystem.safety import directory, validate_external_root
    from score_data_generator.resources.profile_cache import verify_cache, verify_native
    from score_data_generator.execution.job_runner import execute_job
    cache, _ = directory(args.resource_cache.absolute(), "active resource cache")
    work = validate_external_root(args.destination.absolute(), (*_protected(profile.repository), cache))
    resources = verify_cache(profile, cache)
    runtime = verify_native(profile)
    setup = {"repository_root": str(profile.repository), "resource_root": str(resources),
        "resource_binding": profile.execution_binding(), "runtime_identity": runtime,
        "resource_inventory": list(profile.rows)}
    def progress(recipe, counts):
        print(f"{recipe}: candidates={counts.get('candidates', 0)} accepted={counts.get('accepted', 0)} "
              f"selected={counts.get('selected', 0)}", file=sys.stderr, flush=True)
    result = execute_job(job, work, setup, workers=args.workers, stop_after=args.stop_after,
                         timeout_seconds=args.timeout_seconds, progress=progress)
    _emit(result)
    return 0 if result["status"] == "COMPLETE" else 2
