"""Public automatic request and immutable replay-plan entry point."""
import argparse
from pathlib import Path


def main(argv):
    from .general import _repository, _new_output, _protected, _emit
    parser=argparse.ArgumentParser(prog='score-data-generator plan-auto')
    _repository(parser, select_host=True)
    parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--receipt',type=Path,required=True)
    args=parser.parse_args(argv)
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.filesystem.records import read_json,write_json,safe_mkdir_chain
    from score_data_generator.planning.automatic_music import compile_automatic_plan, resolve_request
    profile=load_profile(args.repository_root, host_profile=args.host_profile)
    protected=(*_protected(profile.repository),args.request.absolute())
    output=_new_output(args.output,protected)
    receipt=_new_output(args.receipt,(*protected,output))
    seed_receipt=_new_output(receipt.with_name(receipt.name+'.resolved.json'),(*protected,output,receipt))
    resolved=resolve_request(read_json(args.request))
    safe_mkdir_chain(seed_receipt.parent)
    write_json(seed_receipt,resolved.as_mapping())
    try:plan,selection=compile_automatic_plan(profile.execution_binding(),resolved)
    except Exception as error:
        write_json(receipt,dict(status='FAILED_BEFORE_NATIVE',resolved=resolved.as_mapping(),error=repr(error)))
        raise
    for path,value in ((output,plan.as_mapping()),(receipt,selection)):
        safe_mkdir_chain(path.parent);write_json(path,value)
    _emit(dict(plan_id=plan.plan_id,output=str(output),selection_receipt=str(receipt),native_invocations=0,
        qualification='SOURCE_PLAN_ONLY_NATIVE_NOT_RUN'))
    return 0
