"""Native-free dataset product commands, separate from generation setup."""
import argparse
import json
from pathlib import Path


def main(argv):
    command = argv[0]
    parser = argparse.ArgumentParser(prog="score-data-generator " + command)
    if command == "export":
        sources = parser.add_mutually_exclusive_group(required=True)
        sources.add_argument("--run-root", type=Path, action="append", help="real run; repeat for distinct accepted sources")
        sources.add_argument("--capture-root", type=Path, help="self-contained accepted-clean capture product")
        sources.add_argument("--source-selection", type=Path,
            help="JSON list of {run_root, parent_ids} for explicit origins when runs overlap")
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--parent", action="append", help="accepted parent ID; repeat for a bounded subset")
        parser.add_argument("--storage", choices=("tar", "directory", "shared-tar"), default="tar")
        parser.add_argument("--max-shard-bytes", type=int, default=64 * 1024 * 1024)
        parser.add_argument("--max-payload-bytes", type=int, default=1_500_000_000)
        parser.add_argument("--max-physical-bytes", type=int, help="shared-tar physical package budget")
        parser.add_argument("--resume", action="store_true",
            help="explicit recoverable shared-tar export; current inputs and completed shards are reverified")
        args = parser.parse_args(argv[1:])
        from score_data_generator.dataset.exporter import export_dataset
        parent_ids = args.parent
        if args.source_selection is not None:
            from score_data_generator.dataset.source_set import parse_source_selections
            from score_data_generator.filesystem.records import read_json
            from score_data_generator.dataset.contract import require
            require(args.parent is None, "SOURCE_SELECTION_WITH_GLOBAL_PARENTS")
            selected = parse_source_selections(read_json(args.source_selection))
        elif args.capture_root is not None:
            if args.parent is not None:
                parser.error("capture products export their complete immutable source selection")
            selected = args.capture_root
        elif len(args.run_root) == 1:
            selected = args.run_root[0]
        else:
            from score_data_generator.dataset.source_set import selections_from_roots
            selected = selections_from_roots(args.run_root, args.parent)
            parent_ids = None
        result = export_dataset(selected, args.output, parent_ids=parent_ids, storage=args.storage,
            max_shard_bytes=args.max_shard_bytes, max_payload_bytes=args.max_payload_bytes,
            max_physical_bytes=args.max_physical_bytes, **({"resume": True} if args.resume else {}))
    else:
        parser.add_argument("--package", type=Path, required=True)
        parser.add_argument("--metadata-only", action="store_true", help="verify bytes/graphs without optional Pillow/NumPy array checks")
        args = parser.parse_args(argv[1:])
        from score_data_generator.dataset.reader import verify_package
        result = verify_package(args.package, decode_images=not args.metadata_only)
    print(json.dumps(result, sort_keys=True))
    return 0
