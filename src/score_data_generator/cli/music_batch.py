"""Explicit source-only batch run/resume; native remains FactoryPlan-owned."""
import argparse
from pathlib import Path

def source_only(command, argv):
    from .general import _repository, _protected, _emit, _bounded
    p=argparse.ArgumentParser(prog='score-data-generator '+command+' --source-only')
    _repository(p);p.add_argument('--source-only',action='store_true',required=True)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--work-root',type=Path,required=True)
    p.add_argument('--max-output-bytes',type=_bounded(1,2**63-1),required=True)
    p.add_argument('--stop-after',type=_bounded(1,1_000_000))
    args=p.parse_args(argv)
    if command not in ('run','resume'):raise ValueError('SOURCE_SURVEY_RUN_OR_RESUME_ONLY')
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.filesystem.records import read_json
    from score_data_generator.filesystem.safety import validate_external_root
    from score_data_generator.planning.diverse_batch import MusicBatchPlan
    from score_data_generator.operations.source_survey import survey
    profile=load_profile(args.repository_root);plan=MusicBatchPlan.from_mapping(read_json(args.plan))
    if plan.resource_binding!=profile.execution_binding():raise ValueError('SOURCE_SURVEY_RESOURCE_BINDING')
    root=validate_external_root(args.work_root.absolute(),_protected(profile.repository))
    result=survey(plan,root,resume=command=='resume',stop_after=args.stop_after,max_output_bytes=args.max_output_bytes)
    _emit({k:result[k] for k in ('status','plan_id','requested_slots','accepted_slots','new_candidates','candidate_attempts','cells','native','qualification')})
    return 0
