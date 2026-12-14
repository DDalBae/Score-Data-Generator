"""Explicit new-destination capture reuse; native generation is never initialized."""
import argparse
from pathlib import Path


def capture(argv):
    parser = argparse.ArgumentParser(prog="score-data-generator capture",
        description="Apply bounded captures to exact accepted clean pages in a new self-contained product.")
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--workers",type=int,choices=(1,2,3,4),default=1)
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--stop-after",type=int)
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    from score_data_generator.filesystem.records import read_json
    from score_data_generator.execution.clean_capture import validate_request, execute_clean_capture
    from score_data_generator.cli.general import _protected, _emit
    raw = read_json(args.request)
    scene_request = None
    if raw.get("schema_version") == "omr_clean_capture_request_v2":
        from score_data_generator.planning.book_scene_request import normalize_scene_request, ordinary_request
        scene_request = normalize_scene_request(raw)
    # The executor owns final request normalization.  Keep the original v3
    # wire for its strict raw-optics admission instead of passing the
    # prechecked, expanded appearance back through that boundary.
    execution_request = ordinary_request(scene_request) if scene_request else raw
    request = validate_request(execution_request)
    if args.plan_only:
        from score_data_generator.optics.capture_policy import planned_children
        from score_data_generator.geometry.fold_capture_policy import REQUESTS
        if request.get("schema_version") in REQUESTS:
            from score_data_generator.execution.fold_request import planned_children
        _emit({"status": "REQUEST_VALIDATED_NOT_MEASURED", "selected_pages": len(request["pages"]),
            "new_capture_children": len(planned_children(request)), "native_generation_loads": 0,
            "existing_clean_content_verification": "NOT_RUN", **({"raw_scenes":len(scene_request["scenes"]),
                "page_crops":2*len(scene_request["scenes"])} if scene_request else {})})
        return 0
    if args.destination is None:
        parser.error("--destination is required unless --plan-only")
    extension = None
    if scene_request:
        from score_data_generator.execution.book_scene_product import SceneProductExtension
        extension = SceneProductExtension(scene_request["scenes"], args.destination.parent/(args.destination.name+".scene-attempts"))
    result = execute_clean_capture(execution_request, args.destination, protected=_protected(args.repository_root.absolute()),
        workers=args.workers,resume=args.resume,stop_after=args.stop_after,extension=extension)
    _emit({k: v for k, v in result.items() if k != "observations"} | {"product": str(args.destination.absolute()),
        "operation_times":{"generation":"NOT_RUN_ACCEPTED_CLEAN_REUSED",
            "capture_seconds":result.get("timing_ms",{}).get("total",0.)/1000 if "timing_ms" in result else "NOT_COMPLETED",
            "export":"NOT_RUN_BY_CAPTURE_COMMAND","relocated_package_readback":"NOT_RUN_BY_CAPTURE_COMMAND"}})
    return 0
