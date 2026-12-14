"""Public source-bound print comparison command."""
import argparse
import json
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="score-data-generator print-study",
        description="Compare print effects against the same-map control in a portable package; no native generation.",
        epilog="Example: score-data-generator print-study --package package-moved --control CONTROL_ID "
            "--effect DENSITY_ID --effect THIN_ID --output new-print-report")
    parser.add_argument("--package", type=Path, required=True, help="verified directory, tar or shared-tar package root")
    parser.add_argument("--control", required=True, help="capture sample ID with omitted or zero print effects")
    parser.add_argument("--effect", action="append", required=True,
        help="same-source/map/seed effect sample ID; repeat for 1 to 10 distinct effects")
    parser.add_argument("--output", type=Path, required=True,
        help="new report directory outside the package and repository; existing paths are rejected")
    args = parser.parse_args(argv)
    if not 1 <= len(args.effect) <= 10 or len(set(args.effect)) != len(args.effect) or args.control in args.effect:
        parser.error("supply 1 to 10 distinct effects, different from the control")
    from score_data_generator.operations.print_report import write_print_study
    result = write_print_study(args.package, args.control, args.effect, args.output)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
