"""Render one explicit, eventless harmony source using the shared chart producer."""
import argparse
from pathlib import Path

from .general import _emit, _new_output, _protected, _repository


def render(argv):
    parser = argparse.ArgumentParser(prog="score-data-generator render-harmony-chart")
    _repository(parser, select_host=True)
    parser.add_argument("--request", type=Path, required=True, help="sdg_harmony_chart JSON")
    parser.add_argument("--resource-cache", type=Path, required=True, help="existing verified resource cache")
    parser.add_argument("--output-root", type=Path, required=True, help="previously absent external directory")
    args = parser.parse_args(argv)

    from score_data_generator.contracts.harmony_chart import HarmonyChart
    from score_data_generator.filesystem.records import read_json, safe_mkdir_chain, write_json
    from score_data_generator.filesystem.safety import directory
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.resources.profile_cache import verify_cache, verify_native

    request = args.request.absolute()
    chart = HarmonyChart.from_mapping(read_json(request))
    profile = load_profile(args.repository_root, host_profile=args.host_profile)
    cache, _ = directory(args.resource_cache.absolute(), "active resource cache")
    root = _new_output(args.output_root, (*_protected(profile.repository), cache, request))
    resources = verify_cache(profile, cache)
    runtime = verify_native(profile)

    from score_data_generator.execution.chord_grid_product import write_chord_grid_product
    from score_data_generator.rendering.text_outline import TextOutliner
    from score_data_generator.resources.verified_read import VerifiedResourceReader

    member_hash = profile.execution_binding()["resource_membership_sha256"]
    reader = VerifiedResourceReader(resources, profile.rows, member_hash)
    outliner = TextOutliner(resources, reader=reader)
    safe_mkdir_chain(root.parent)
    root.mkdir()
    _, owner = directory(root, "new chart source directory")
    write_json(root / "source.json", chart.as_mapping())
    if directory(root, "chart source directory")[1] != owner:
        raise ValueError("CHORD_GRID_OUTPUT_IDENTITY")
    result = write_chord_grid_product(chart, outliner, root / "chart")
    _emit(dict(**result, source=str(root / "source.json"), runtime_identity=runtime["identity"]))
    return 0
