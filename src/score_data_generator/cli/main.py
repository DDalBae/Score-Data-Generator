"""Current generator commands; retired workflows are never dispatched."""

from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["compose"]:
        from .compose import main as compose
        return compose(argv[1:])
    if argv[:1] == ["preview"]:
        from .preview import main as preview
        return preview(argv[1:])
    if argv[:1] == ["plan-auto"]:
        from score_data_generator.cli.automatic_music import main as plan_auto
        return plan_auto(argv[1:])
    if argv[:1] == ["plan-pages"]:
        from score_data_generator.cli.page_target import main as plan_pages
        return plan_pages(argv[1:])
    if argv[:1] == ["observe-meter"]:
        from score_data_generator.cli.meter_observation import main as observe_meter
        return observe_meter(argv[1:])
    if argv[:1] == ["render-harmony-chart"]:
        from score_data_generator.cli.chord_grid import render
        return render(argv[1:])
    if argv[:1] == ["print-study"]:
        from score_data_generator.cli.print_study import main as print_study
        return print_study(argv[1:])
    if argv[:1] == ["plan-print-allocation"]:
        from score_data_generator.cli.print_allocation import main as print_allocation
        return print_allocation(argv[1:])
    if argv[:1] == ["compact-capture"]:
        from score_data_generator.cli.maintenance import main as maintenance_main
        return maintenance_main(argv[1:])
    if argv[:1] == ["capture"]:
        from score_data_generator.cli.capture import capture
        return capture(argv[1:])
    if argv[:1] == ["generate"]:
        from score_data_generator.cli.jobs import generate
        return generate(argv[1:])
    if argv[:1] == ["support"]:
        from score_data_generator.cli.generation import support
        return support(argv[1:])
    if argv and argv[0] in {"export", "verify-package"}:
        from score_data_generator.cli.dataset import main as dataset_main
        return dataset_main(argv)
    general = {"plan", "run", "resume", "inspect", "verify-run", "recover-publication", "prepare-resources"}
    if argv and argv[0] in general:
        from score_data_generator.cli.general import main as general_main
        return general_main(argv)
    parser = argparse.ArgumentParser(prog="score-data-generator", description=(
        "Synthetic score and pre-training data generator product. No model/OCR/training. "
        "Only current input and product contracts are supported."),
        epilog="Music engraving by Verovio (GNU LGPLv3). See THIRD_PARTY_NOTICES.md.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("compose", "write one typed score, MEI views and optional source-timed MIDI"),
        ("preview", "render a single composed plan locally using installed wheels"),
        ("observe-meter", "observe state-owned 3/4 and 4/4 meter pixel proxies from a verified Dataset"),
        ("generate", "generate/resume finite recipe quantities from one job request; --plan-only previews bounds"),
        ("compact-capture", "plan or explicitly remove proven duplicate completed-child scratch"),
        ("capture", "reuse exact accepted clean pages for bounded new captures with zero native generation"),
        ("render-harmony-chart", "render a timed harmony-only source as a staffless chart and neutral child"),
        ("print-study", "compare same-map print effects from portable samples with source-bound JSON/HTML reports"),
        ("plan", "compile an immutable plan from a current request"),
        ("plan-print-allocation", "derive explicit physical pages from an immutable musical source PLAN"),
        ("plan-pages", "compose to exact PRIMARY pages or reflow a fixed source with bounded candidates"),
        ("plan-auto", "resolve explicit/automatic music and separate presentation into a replayable plan"),
        ("run", "generate/resume a general plan using a verified resource cache"),
        ("resume", "resume only an already owned general run"),
        ("inspect", "read an existing run summary; optionally export HTML explicitly"),
        ("verify-run", "explicit read-only integrity, quality and observed-coverage check"),
        ("recover-publication", "dry-run or explicitly apply one reviewed sealed RUN publication"),
        ("prepare-resources", "verify and cache installed Verovio or content-store resources"),
        ("export", "export accepted data as a portable directory or bounded deterministic tar shards"),
        ("verify-package", "read and verify portable bytes/schema/lineage without native engines"),
        ("support", "join current registered support to optional recorded observed coverage"),
    ):
        commands.add_parser(name, help=description, add_help=False)
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
