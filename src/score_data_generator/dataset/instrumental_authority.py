"""Independent opt-in request/plan/source joins for instrumental documents."""
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.notation.instrumental_views import (POLICY as BUNDLE, IDENTITY_POLICY,
    intent_and_views, source_identity, component_seed, rank, validate_manifest_selection)
from .contract import canonical_digest, digest, portable_text, require
from .quartet_authority import identity_for_parent

POLICY='instrumental-source-authority-v1'
MAX_OWNER_BYTES=64*1024*1024

def planned(parent):
    return any(v.get('bundle_policy',{}).get('policy_id')==BUNDLE for v in parent.get('score_views',()))

def selected(parent):
    return parent.get('source_view_bundle_policy',{}).get('policy_id')==BUNDLE

def validate_run_owner(owner, result=None, journal=None):
    plan = owner.get('plan', {}) if type(owner) is dict else {}
    parents = plan.get('parents', ())
    algorithms = plan.get('algorithms', {})
    from score_data_generator.notation.instrumental_views import selected as music_selected
    request_selected = any((music_selected(g.get('music', {})) for g in plan.get('generation_request', {}).get('families', ())))
    if not (request_selected or any((planned(p) for p in parents)) or algorithms.get('source_music_identity') == IDENTITY_POLICY or (algorithms.get('view_bundle') == BUNDLE)):
        return None
    require(set(owner) == {'schema_version', 'plan'} and owner['schema_version'] == 'omr_active_run_owner_v1' and (plan.get('schema_version') == 'sdg_factory_plan') and (len(canonical_json_bytes(owner)) <= MAX_OWNER_BYTES), 'INSTRUMENTAL_RUN_OWNER')
    portable_text(owner)
    content = {k: v for k, v in plan.items() if k not in {'plan_id', 'execution_binding'}}
    require(plan.get('plan_id') == 'factory-plan-sha256-' + canonical_digest(content), 'INSTRUMENTAL_RUN_PLAN_ID')
    binding = plan.get('execution_binding')
    request = plan.get('generation_request')
    require(type(binding) is dict and set(binding) == {'algorithms', 'resource_binding', 'runtime_identity'} and (binding['algorithms'] == algorithms) and (binding['resource_binding'] == plan.get('resource_binding')) and (type(binding['runtime_identity']) is dict), 'INSTRUMENTAL_RUN_EXECUTION')
    require(type(request) is dict and set(request) == {'schema_version', 'root_seed', 'families', 'fonts', 'capture', 'split', 'budgets', 'product_profile'} and (request['schema_version'] == 'sdg_generation_request') and (request['product_profile'] == 'generator_pretraining_full_v1') and (type(request['root_seed']) is int) and (0 <= request['root_seed'] < 2 ** 63) and (plan.get('generation_request_id') == 'generation-request-sha256-' + canonical_digest(request)) and (plan.get('root_seed') == request['root_seed']) and (plan.get('budgets') == request['budgets']) and (plan.get('repair_sources') == []), 'INSTRUMENTAL_RUN_REQUEST')
    require(algorithms.get('view_bundle') == BUNDLE and algorithms.get('source_music_identity') == IDENTITY_POLICY and (algorithms.get('composition') == 'planned-source-owned-phrases') and (algorithms.get('views') == 'bounded-part-projection-v1') and ('ensemble_interaction' not in algorithms), 'INSTRUMENTAL_RUN_ALGORITHMS')
    groups = request['families']
    require(type(groups) is list and groups and all((type(g) is dict and set(g) == {'family', 'count', 'music'} and (g['family'] == 'ensemble_score_bounded') and (type(g['count']) is int) and (1 <= g['count'] <= 1000000) for g in groups)), 'INSTRUMENTAL_RUN_FAMILIES')
    count = sum((g['count'] for g in groups))
    require(type(parents) is list and len(parents) == count == plan.get('requested_parents') and (count * 8192 <= request['budgets'].get('max_plan_metadata_bytes', 0)) and (count * 8192 <= MAX_OWNER_BYTES) and (len({p.get('score_id') for p in parents}) == count), 'INSTRUMENTAL_RUN_PARENT_COUNT')
    fonts = request['fonts']
    split = request['split']
    root = request['root_seed']
    require(type(fonts) is dict and set(fonts) == {'ids', 'mode', 'paired_count'} and (type(fonts['ids']) is list) and fonts['ids'] and all((type(f) is str for f in fonts['ids'])) and (len(set(fonts['ids'])) == len(fonts['ids'])) and (fonts['mode'] in {'one', 'explicit_list', 'balanced_qualified', 'paired_subset'}) and (type(fonts['paired_count']) is int) and (0 <= fonts['paired_count'] <= count) and (fonts['mode'] != 'one' or len(fonts['ids']) == 1) and (fonts['mode'] == 'paired_subset' or fonts['paired_count'] == 0) and (type(split) is dict) and (set(split) == {'validation_per_thousand'}) and (type(split['validation_per_thousand']) is int) and (0 <= split['validation_per_thousand'] <= 1000), 'INSTRUMENTAL_RUN_ALLOCATION')
    require(plan.get('variants') == ['clean'] and plan.get('font_mode') == fonts['mode'] and (plan.get('families') == ['ensemble_score_bounded']), 'INSTRUMENTAL_RUN_PLAN_ALLOCATION')
    expected = {}
    index = 0
    for group in groups:
        for local in range(group['count']):
            intent, views, density = intent_and_views(group['music'], root, group['count'], local)
            identity, seed = source_identity(root, group['family'], local, density, intent)
            paired = fonts['mode'] == 'explicit_list' or (fonts['mode'] == 'paired_subset' and rank(root, count, 'paired', index) < fonts['paired_count'])
            selected_fonts = fonts['ids'] if paired else [fonts['ids'][rank(root, count, 'font', index) % len(fonts['ids'])]]
            selected_split = 'validation' if rank(root, count, 'split', index) < (count * split['validation_per_thousand'] + 500) // 1000 else 'train'
            parent = parents[index]
            require(parent.get('score_id') == identity and type(parent.get('seed')) is int and (parent['seed'] == seed) and (parent.get('intent') == intent) and (parent.get('score_views') == views) and (parent.get('score_index') == index) and (parent.get('family') == group['family']) and (parent.get('complexity') == density) and (parent.get('page_count') == 1) and (parent.get('scenario') == 'current_music_document') and (parent.get('fonts') == selected_fonts) and (parent.get('split') == selected_split) and (parent.get('engraving_seed') == component_seed(root, f"engraving/{group['family']}/{local}")) and (parent.get('continuity') is None), 'INSTRUMENTAL_RUN_COMPILED_PARENT')
            expected[identity] = parent
            index += 1
    for value in (result, journal):
        if value is not None:
            require(value.get('plan_id') == plan['plan_id'] and value.get('execution_binding') == binding, 'INSTRUMENTAL_RUN_RESULT_BINDING')
    return expected

def source_descriptor(payload, ids):
    require(type(payload) is str and len(payload.encode('utf8'))<=MAX_OWNER_BYTES,'INSTRUMENTAL_OWNER_BOUND')
    return {'policy_id':POLICY,'run_owner_payload_utf8':payload,'selected_parent_ids':list(ids)}

def _origin(identity, parents):
    ids=[p['parent_id'] for p in parents if selected(p)]
    value=identity.get('instrumental_source_authority')
    required=bool(ids) or identity.get('algorithms',{}).get('source_music_identity')==IDENTITY_POLICY or identity.get('algorithms',{}).get('view_bundle')==BUNDLE
    require((value is not None)==required,'INSTRUMENTAL_ORIGIN_AUTHORITY_REQUIRED')
    if not required:return None
    require(ids and len(ids)==len(parents) and type(value) is dict
        and set(value)=={'policy_id','run_owner_payload_utf8','selected_parent_ids'}
        and value['policy_id']==POLICY and value['selected_parent_ids']==ids,'INSTRUMENTAL_ORIGIN_MEMBERSHIP')
    raw=value['run_owner_payload_utf8'];require(type(raw) is str and len(raw.encode('utf8'))<=MAX_OWNER_BYTES
        and digest(raw.encode('utf8'))==identity.get('run_owner_sha256'),'INSTRUMENTAL_ORIGIN_RAW_HASH')
    owner=parse_json_strict(raw.encode('utf8'));expected=validate_run_owner(owner);plan=owner['plan']
    require(expected is not None and set(ids)<=set(expected) and identity.get('plan_id')==plan['plan_id']
        and identity.get('algorithms')==plan['algorithms'] and identity.get('resource_binding')==plan['resource_binding']
        and identity.get('execution_binding_sha256')==canonical_digest(plan['execution_binding']),'INSTRUMENTAL_ORIGIN_OWNER_BINDING')
    return expected,plan

def validate_origin_authority(identity, parents):
    checked=_origin(identity,parents)
    if checked is None:return
    expected,_=checked
    for parent in parents:
        frozen=expected[parent['parent_id']];intent=frozen['intent'];parts=intent['instrumentation']['parts']
        require(parent.get('family')==frozen['family'] and parent.get('split')==frozen['split']
            and parent.get('source_page_policy')==intent.get('page_layout')
            and parent.get('part_order')==[p['part_id'] for p in parts],'INSTRUMENTAL_ORIGIN_SOURCE_REQUEST')
        views=parent.get('score_views',[])
        require([v.get('view_id') for v in views]==[v['view_id'] for v in frozen['score_views']]
            and [v.get('part_order') for v in views]==[[parts[v['part_index']-1]['part_id']] for v in frozen['score_views']], 'INSTRUMENTAL_ORIGIN_ALL_VIEWS')
        for actual,planned_view in zip(views,frozen['score_views'],strict=True):
            require(actual.get('source_page_policy')==planned_view.get('page_layout'),'INSTRUMENTAL_ORIGIN_VIEW_PAGE')
        for actual in (parent,*views):
            require([r.get('font_id') for r in actual.get('renders',())]==frozen['fonts']
                and all(len(r.get('page_order',()))==1 for r in actual.get('renders',())),'INSTRUMENTAL_ORIGIN_FONT_PAGE')

def validate_sample_authority(identity, parent, source, semantic=None):
    if not selected(parent):return
    value=identity.get('instrumental_source_authority',{})
    siblings=[{'parent_id':i,'source_view_bundle_policy':{'policy_id':BUNDLE}} for i in value.get('selected_parent_ids',())]
    checked=_origin(identity,siblings);require(checked is not None and parent['parent_id'] in checked[0],'INSTRUMENTAL_SAMPLE_OWNER')
    frozen=checked[0][parent['parent_id']];plan=checked[1];intent=frozen['intent']
    require(source.get('view_projection') is None,'INSTRUMENTAL_SAMPLE_FULL_SOURCE')
    for actual in (source,source if semantic is None else semantic):
        require(actual.get('score_id')==actual.get('document_id')==frozen['score_id'] and actual.get('input_plan_id')==plan['plan_id']
            and actual.get('seed')==frozen['seed'] and actual.get('family')==frozen['family'] and actual.get('split')==frozen['split']
            and actual.get('instrumentation')==intent['instrumentation'] and len(actual.get('measures',()))==intent['measure_count']
            and actual.get('phrase_plan',{}).get('texture')==intent['texture'] and all(h.get('display') is False for h in actual.get('harmonies',())), 'INSTRUMENTAL_SAMPLE_IDENTITY_INTENT')
        require(all(s.get('concert_key_fifths')==intent['concert_fifths'] and s.get('meter_count')==4 and s.get('meter_unit')==4
            for s in actual.get('state_timeline',())),'INSTRUMENTAL_SAMPLE_CONCERT_TIME')
        from .instrumentation import validate_instrumentation
        validate_instrumentation(actual)
    controls=source.get('time_controls',());requested=intent['time_controls'][0]
    require(all(h.get('quality') in intent['harmony']['qualities']
        and (intent['harmony']['slash_bass'] or h.get('bass_step') is None)
        for h in source.get('harmonies',())), 'INSTRUMENTAL_SAMPLE_HARMONY_REQUEST')
    require(len(controls)==1 and all(controls[0].get(k)==requested[k] for k in ('kind','text','scope','placement','beat_unit','beat_dots'))
        and controls[0].get('control_id')==f"time_{source['score_id']}_001"
        and controls[0].get('anchor',{}).get('staff_id')==source['staves'][0]['staff_id']
        and controls[0].get('anchor',{}).get('part_id')==source['staves'][0]['part_id']
        and controls[0].get('metronome_bpm')==requested['bpm'] and controls[0].get('anchor',{}).get('measure_index')==1
        and controls[0]['anchor'].get('onset')=={'numerator':0,'denominator':1},'INSTRUMENTAL_SAMPLE_INITIAL_TEMPO')
    if semantic is not None and semantic is not source:
        from .views_graph import validate_source_projection
        validate_source_projection(source,semantic)
