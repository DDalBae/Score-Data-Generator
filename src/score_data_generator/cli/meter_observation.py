"""Read-only meter observation of portable package sample identities."""
import argparse
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(prog='score-data-generator observe-meter')
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--sample-id', action='append', required=True)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument('--output', type=Path, help='new JSON outside repository/package')
    output.add_argument('--verify', type=Path, help='independently replay every field of a prior report')
    args = parser.parse_args(argv)
    if not 1 <= len(args.sample_id) <= 16 or len(set(args.sample_id)) != len(args.sample_id):
        parser.error('supply 1 to 16 distinct sample IDs')
    from score_data_generator.dataset.reader import Dataset
    from score_data_generator.dataset.meter_observation import observe_meter
    from score_data_generator.dataset.contract import require
    from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
    from score_data_generator.filesystem.safety import validate_external_root
    if args.output:
        validate_external_root(args.output.parent.absolute(), (args.dataset, Path(__file__).resolve().parents[3]))
        require(not args.output.resolve().is_relative_to(args.dataset.resolve()), 'METER_OUTPUT_OUTSIDE_PACKAGE')
        require(not args.output.exists(), 'METER_OUTPUT_EXISTS')
    dataset = Dataset(args.dataset)
    report = {'policy': 'meter-observation-v1', 'samples': [observe_meter(dataset, s) for s in args.sample_id]}
    payload = canonical_json_bytes(report)
    if args.verify:
        require(args.verify.stat().st_size <= 8 * 1024 * 1024, 'METER_REPORT_BYTE_BOUND')
        expected = parse_json_strict(args.verify.read_bytes())
        require(canonical_json_bytes(expected) == payload, 'METER_OBSERVATION_PIXEL_REPLAY')
        print('METER_OBSERVATION_REPLAY_PASSED')
    else:
        with args.output.open('xb') as stream:
            stream.write(payload)
        print(str(args.output))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
