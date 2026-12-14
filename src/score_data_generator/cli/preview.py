"""Preview a score with Verovio (GNU LGPLv3). This command cannot publish a dataset."""
from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import platform

from .general import _emit, _new_output, _protected, _repository
from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.records import read_json, safe_mkdir_chain, write_json
from score_data_generator.filesystem.safety import IntegrityError, hash_regular, safe_parts


def _check_composition(root, receipt, views):
    required = {"source.json", "engraving.json", "score.mei", "plan.json",
                "request.json", "options.json", "selection.json", "resolved.json"}
    for name in views[1:]:
        if len(safe_parts(name, "view id")) != 1:
            raise IntegrityError("Invalid view name")
        required.update(f"views/{name}/{part}" for part in ("source.json", "score.mei", "engraving.json"))
    if receipt["midi"] is not None:
        required.update(("preview.mid", "timing.json"))
    if set(receipt["sha256"]) != required:
        raise IntegrityError("Composition files differ")
    for path in sorted(required):
        if hash_regular(root / path, "composition input") != receipt["sha256"][path]:
            raise IntegrityError("Composition input changed: " + path)


def _runtime():
    # Preview has an explicit, separate identity. A release RUN still needs
    # its pinned interpreter, native binaries and host via verify_native.
    packages = {"verovio": "6.2.1", "resvg-py": "0.3.2", "Pillow": "11.3.0",
                "svgpathtools": "1.7.2", "fonttools": "4.60.1", "Brotli": "1.2.0",
                "numpy": "2.3.4"}
    for package, expected in packages.items():
        try:
            actual = version(package)
        except PackageNotFoundError:
            actual = "missing"
        if actual != expected:
            raise RuntimeError(f"Preview requires {package}=={expected} (found {actual}). See requirements-render.txt")
    identity = dict(mode="installed-wheel-preview", python=platform.python_version(),
                    system=platform.system(), machine=platform.machine(), packages=packages)
    return {**identity, "identity": canonical_sha256(identity)}


def main(argv):
    from score_data_generator.filesystem.operation_lock import operation_lock
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.resources.profile_cache import wheel_resources

    parser = argparse.ArgumentParser(prog="score-data-generator preview", description=__doc__)
    _repository(parser)
    parser.add_argument("--composition", type=Path, required=True, help="output directory from compose")
    parser.add_argument("--output", type=Path, required=True, help="new external preview directory")
    args = parser.parse_args(argv)
    root = args.composition.absolute()
    profile = load_profile(args.repository_root)
    receipt = read_json(root / "composition.json")
    plan = FactoryPlan.load(root / "plan.json")
    if (receipt["status"] != "SOURCE_AND_MEI" or receipt["plan_id"] != plan.plan_id
            or len(plan.parents) != 1 or plan.content["resource_binding"] != profile.execution_binding()):
        raise IntegrityError("Expected one unpinned preview composition with the current resource binding")
    parent = plan.parents[0]
    views = ["full_score", *(v["view_id"] for v in parent.get("score_views", ()))]
    if receipt["source_id"] != parent["score_id"] or receipt["views"] != views:
        raise IntegrityError("Composition identity or view set differs")
    _check_composition(root, receipt, views)
    runtime = _runtime()
    resources = wheel_resources()
    protected = (*_protected(profile.repository), root, resources.parent)
    output = _new_output(args.output, protected)
    safe_mkdir_chain(output.parent)
    with operation_lock(output, "run", protected=protected):
        from score_data_generator.execution.factory_worker import FactoryProducer

        producer = FactoryProducer(str(resources), str(profile.repository), profile.execution_binding(),
                                   runtime, list(profile.rows))
        output.mkdir()
        stage = output / "music"
        stage.mkdir()
        result = producer.produce(dict(parent=parent, request=plan.request(parent),
            variants=plan.content["variants"], plan=plan.as_mapping(), output_root=str(stage),
            _attempt_number=1, _attempt_offset=0))
        if hash_regular(stage / "semantic.json", "rendered source") != receipt["sha256"]["source.json"]:
            raise IntegrityError("Preview source differs from the composed score")
        pages = []
        for name in views:
            prefix = "" if name == "full_score" else f"views/{name}/"
            part = stage / prefix
            if hash_regular(part / "semantic.json", "rendered view") != receipt["sha256"][prefix + "source.json"]:
                raise IntegrityError("Rendered view differs from the composed score")
            for page in sorted(part.glob("fonts/*/raster/page_*.png")):
                pages.append(page.relative_to(output).as_posix())
        expected_pages = parent["page_count"] + sum(v["page_count"] for v in parent.get("score_views", ()))
        if len(pages) != expected_pages * len(parent["fonts"]):
            raise IntegrityError("Incomplete preview")
        _check_composition(root, receipt, views)
        summary = dict(status="LOCAL_PREVIEW_ONLY", plan_id=plan.plan_id, views=views, png=pages,
                       native_invocations=producer.renderer.native_load_calls, runtime=runtime,
                       quality=result["metadata"]["quality"]["status"], package_verified=False)
        write_json(output / "preview.json", summary)
        _emit(summary)
    return 0
