"""Public native-free physical print allocation over a saved source PLAN."""
import argparse
from pathlib import Path


def main(argv):
    from .general import _repository, _new_output, _protected, _emit
    parser = argparse.ArgumentParser(prog="score-data-generator plan-print-allocation",
        description="Create a source-bound print PLAN; source music stays fixed, physical pages are explicit.")
    _repository(parser)
    parser.add_argument("--source-plan", type=Path, required=True)
    parser.add_argument("--allocations", type=Path, required=True,
        help="JSON allocation list: fixed full-score page counts, or ordered per-view document_context candidates")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument('--policy', default='source-bound-print-allocation-v1',
        choices=('source-bound-print-allocation-v1', 'bounded-document-context-v1',
            'bounded-document-context-v2','bounded-document-context-v3'))
    args = parser.parse_args(argv)
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.planning.print_allocation import compile_print_allocation
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain
    profile = load_profile(args.repository_root)
    source = FactoryPlan.load(args.source_plan)
    if source.content["resource_binding"] != profile.execution_binding():
        raise ValueError("PRINT_ALLOCATION_RESOURCE_BINDING")
    plan = compile_print_allocation(source, read_json(args.allocations), policy_id=args.policy)
    plan.validate()
    destination = _new_output(args.output, (*_protected(profile.repository),
        args.source_plan.absolute(), args.allocations.absolute()))
    safe_mkdir_chain(destination.parent)
    write_json(destination, plan.as_mapping())
    _emit({"plan_id": plan.plan_id, "predecessor_plan_id": source.plan_id,
        "output": str(destination), "projected_counts": plan.content["projected_counts"], "native_invocations": 0})
    return 0
