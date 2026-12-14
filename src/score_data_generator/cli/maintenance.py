"""Explicit maintenance; no broad run-root discovery or automatic cleanup."""
import argparse
import json
from pathlib import Path


def main(argv):
    parser = argparse.ArgumentParser(prog='score-data-generator compact-capture')
    parser.add_argument('--capture-root', type=Path, required=True,
        help='exact completed product, not the .capture-work directory or omr_runs root')
    parser.add_argument('--apply', action='store_true',
        help='remove only exact duplicate child payloads after rechecking; default is dry-run')
    parser.add_argument('--protected-root', action='append', type=Path, default=[],
        help='additional root which must not overlap the product or its scratch')
    args = parser.parse_args(argv)
    from score_data_generator.maintenance.capture_retention import compact_capture
    result = compact_capture(args.capture_root, apply=args.apply, protected=tuple(args.protected_root))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0
