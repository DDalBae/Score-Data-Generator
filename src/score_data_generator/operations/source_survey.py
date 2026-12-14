"""Bounded source-only qualification around the existing public engine.

This does not render or publish an accepted RUN. Immutable per-candidate files
are revalidated on resume; exceptions not known to be domain failures stop.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import time
import json
from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain
from score_data_generator.filesystem.safety import read_regular, files, directory
from score_data_generator.filesystem.operation_lock import operation_lock
from score_data_generator.planning.diverse_batch import MusicBatchPlan, slots, candidate_request

DOMAIN_FAILURES = frozenset({'CONSTRAINED_EMPTY_CANDIDATE_DOMAIN','CONTINUITY_NO_LEGAL_CANDIDATE',
    'REGISTER_PLAN_HARMONIC_CAPACITY','REGISTER_PLAN_REQUIRED_PITCH_OR_TIE_CONFLICT',
    'GRAMMAR_OTTAVA_HARMONIC_REGISTER_CONFLICT','CONSTRAINED_DP_NO_PATH',
    'SECTION_FORM_REQUIRED_DEGREE_CAPACITY','DIFFICULTY_REQUIRED_ACTIVITY_CONTRAST'})


def source_authority(plan, source):
    """Portable request/source authority, not a stored PASS boolean."""
    from score_data_generator.dataset.composition_source_authority import source_descriptor, validate_sample_authority
    value=plan.as_mapping();p=value['parents'][0]
    value['execution_binding']={'algorithms':value['algorithms'],'resource_binding':value['resource_binding'],'runtime_identity':{}}
    payload=canonical_json_bytes({'schema_version':'omr_active_run_owner_v1','plan':value})
    public={'parent_id':p['score_id'], 'source_composition':p.get('composition'),
        'source_engraving_key':p.get('engraving_key'),'source_page_policy':p.get('print_page_layout')}
    public.update({'source_'+k:p['intent'][k] for k in ('voicing','register_plan','score_variation',
        'piano_layout','piano_hand_plan','fingering_plan','harmony_response','harmony_bass',
        'pitch_motion','phrase_distribution','rhythm_slash','tempo_timeline') if k in p['intent']})
    identity={'plan_id':value['plan_id'],'algorithms':value['algorithms'],'resource_binding':value['resource_binding'],
        'run_owner_sha256':sha256(payload).hexdigest(),'execution_binding_sha256':canonical_sha256(value['execution_binding']),
        'composition_source_authority':source_descriptor(payload.decode(),[p['score_id']])}
    if 'composition' in p:validate_sample_authority(identity,public,source)
    from score_data_generator.dataset.score_variation import validate_source
    validate_source(source)


def qualify(plan):
    from score_data_generator.composition.general import compose_general
    from score_data_generator.core.score import Score
    from score_data_generator.core.engraving import EngravingPlan
    from score_data_generator.mei.general import write_general_mei
    from score_data_generator.dataset.difficulty import validate
    from score_data_generator.dataset.music_diversity import observe
    score,engraving=compose_general(plan.request(plan.parents[0]));source=score.as_mapping()
    if Score.from_mapping(source).as_mapping()!=source or EngravingPlan.from_mapping(engraving.as_mapping(),score)!=engraving:
        raise ValueError('SOURCE_SURVEY_CODEC_ROUNDTRIP')
    source_authority(plan,source)
    mei=write_general_mei(score,engraving)
    payloads={'source.json':canonical_json_bytes(source),'engraving.json':canonical_json_bytes(engraving.as_mapping()),'score.mei':mei}
    # Histogram keys are numeric in the in-memory observation API. The survey
    # persists JSON object keys and compares their wire representation on resume.
    return payloads, json.loads(json.dumps({'difficulty':validate(source),'diversity':observe(source)},allow_nan=False))


def implementation_binding():
    root=Path(__file__).resolve().parents[1]
    inventory={p.relative_to(root).as_posix():sha256(read_regular(p,'survey source revision')[0]).hexdigest()
        for p in sorted(root.rglob('*.py'))}
    return canonical_sha256(inventory)


def survey(plan, root, *, resume=False, stop_after=None, max_output_bytes=256*1024**2, before_candidate=None, progress=None):
    plan=MusicBatchPlan.from_mapping(plan.as_mapping());root=Path(root).absolute()
    if type(max_output_bytes) is not int or max_output_bytes<=0:raise ValueError('SOURCE_SURVEY_BYTE_BOUND')
    if stop_after is not None and (type(stop_after) is not int or stop_after<1):raise ValueError('SOURCE_SURVEY_STOP_BOUND')
    safe_mkdir_chain(root.parent)
    execution={'plan':plan.as_mapping(),'implementation':implementation_binding(),'max_output_bytes':max_output_bytes}
    selected=[];outcomes=[];new=0;seen=set();used=0
    with operation_lock(root,'run'):
        if root.exists():
            directory(root,'source survey')
            if not resume:raise FileExistsError('SOURCE_SURVEY_EXPLICIT_RESUME_REQUIRED')
            if read_json(root/'SURVEY.json')!=execution:raise ValueError('SOURCE_SURVEY_RESUME_BINDING')
        else:
            if resume:raise ValueError('SOURCE_SURVEY_RESUME_MISSING')
            root.mkdir();write_json(root/'SURVEY.json',execution)
        used=sum(len(read_regular(p,'source survey retained bytes')[0]) for p in files(root))
        def put(path,payload):
            nonlocal used
            if used+len(payload)>max_output_bytes:raise ValueError('SOURCE_SURVEY_BYTE_RESERVATION')
            with path.open('xb') as f:f.write(payload)
            if read_regular(path,'survey write readback')[0]!=payload:raise ValueError('SOURCE_SURVEY_WRITE_BINDING')
            used+=len(payload)
        interrupted=False
        for slot in slots(plan.request):
            accepted=False
            for candidate in range(plan.request['max_candidates_per_slot']):
                local=root/f"slot_{slot['slot']:06d}_candidate_{candidate:02d}";record=local/'RESULT.json'
                request=candidate_request(plan.request,slot,candidate)
                if record.exists():
                    r=read_json(record)
                    if r['slot']!=slot or r['candidate']!=candidate or r['request_sha256']!=canonical_sha256(request):raise ValueError('SOURCE_SURVEY_SAVED_ADDRESS')
                    if read_json(local/'request.json') != request:raise ValueError('SOURCE_SURVEY_SAVED_REQUEST')
                    for name,identity in r['files'].items():
                        raw=read_regular(local/name,'resumed survey payload')[0]
                        if len(raw)!=identity['bytes'] or sha256(raw).hexdigest()!=identity['sha256']:raise ValueError('SOURCE_SURVEY_SAVED_PAYLOAD')
                    if r['status']=='SOURCE_QUALIFIED':
                        from score_data_generator.dataset.music_diversity import observe
                        from score_data_generator.dataset.difficulty import validate
                        from score_data_generator.core.score import Score
                        from score_data_generator.core.engraving import EngravingPlan
                        from score_data_generator.mei.general import write_general_mei
                        expected_plan=plan.slot_plan(slot,candidate)
                        if (set(r['files']) != {'request.json','plan.json','source.json','engraving.json','score.mei'}
                                or read_json(local/'plan.json') != expected_plan.as_mapping()):
                            raise ValueError('SOURCE_SURVEY_SAVED_PLAN')
                        source=read_json(local/'source.json')
                        source_authority(expected_plan,source)
                        score=Score.from_mapping(source)
                        engraving=EngravingPlan.from_mapping(read_json(local/'engraving.json'),score)
                        if (observe(source)!=r['observations']['diversity'] or json.loads(json.dumps(validate(source)))!=r['observations']['difficulty']
                                or write_general_mei(score,engraving)!=read_regular(local/'score.mei','resumed MEI')[0]):
                            raise ValueError('SOURCE_SURVEY_READER_REPLAY')
                    elif r['status'] not in ('DOMAIN_REJECTED','DUPLICATE_EXACT'):raise ValueError('SOURCE_SURVEY_UNRESOLVED_IMPLEMENTATION_FAILURE')
                else:
                    if local.exists():raise ValueError('SOURCE_SURVEY_INCOMPLETE_CANDIDATE_PRESERVED')
                    if stop_after is not None and new>=stop_after:interrupted=True;break
                    if before_candidate:before_candidate(slot,candidate)
                    new+=1;local.mkdir();put(local/'request.json',canonical_json_bytes(request));started=time.perf_counter()
                    r={'slot':slot,'candidate':candidate,'request_sha256':canonical_sha256(request),'files':{},'status':'IMPLEMENTATION_ERROR'}
                    try:
                        source_plan=plan.slot_plan(slot,candidate);put(local/'plan.json',canonical_json_bytes(source_plan.as_mapping()))
                        payloads,observed=qualify(source_plan)
                        for name,payload in payloads.items():put(local/name,payload)
                        r.update(status='SOURCE_QUALIFIED',observations=observed,source_id=source_plan.parents[0]['score_id'])
                        fingerprint=observed['diversity']['fingerprints']['exact_content']
                        if plan.request['duplicate_policy']=='reject_exact' and fingerprint in seen:r['status']='DUPLICATE_EXACT'
                    except Exception as error:
                        reason=str(error);r.update(reason=reason,exception_type=type(error).__name__)
                        if type(error) is ValueError and reason in DOMAIN_FAILURES:r['status']='DOMAIN_REJECTED'
                        else:raise
                    finally:
                        r['elapsed_seconds']=time.perf_counter()-started
                        for p in sorted(local.iterdir()):
                            raw=read_regular(p,'survey result payload')[0];r['files'][p.name]={'bytes':len(raw),'sha256':sha256(raw).hexdigest()}
                        put(record,canonical_json_bytes(r))
                outcomes.append({**r,'path':str(local)})
                if progress:progress(slot,candidate,r['status'])
                if r['status']=='SOURCE_QUALIFIED':
                    seen.add(r['observations']['diversity']['fingerprints']['exact_content']);selected.append({**r,'path':str(local)});accepted=True;break
            if interrupted:break
        cell_rows=[]
        for cell in plan.request['cells']:
            requested=[s for s in slots(plan.request) if s['cell_id']==cell['cell_id']]
            rows=[r for r in selected if r['slot']['cell_id']==cell['cell_id']]
            fps=[r['observations']['diversity']['fingerprints'] for r in rows]
            cell_rows.append({'cell_id':cell['cell_id'],'requested':len(requested),'accepted':len(rows),
                'normalized_music':len({f['normalized_music'] for f in fps}),
                'rhythm_activity_texture':len({f['rhythm_activity_texture'] for f in fps})})
        result={'status':'INTERRUPTED' if interrupted else 'SOURCE_SURVEY_COMPLETE','plan_id':plan.plan_id,'implementation':execution['implementation'],
            'requested_slots':plan.request['count'],'accepted_slots':len(selected),'new_candidates':new,'candidate_attempts':len(outcomes),
            'dispositions':dict(Counter(r['status'] for r in outcomes)),'cells':cell_rows,'selected':selected,'outcomes':outcomes,
            'actual_bytes':used,'native':0,'qualification':'SOURCE_ONLY_NOT_NATIVE_PRODUCT'}
        number=0
        while (root/f'summary_{number:04d}.json').exists():number+=1
        put(root/f'summary_{number:04d}.json',canonical_json_bytes(result))
        return result
