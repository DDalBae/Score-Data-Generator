"""Independent portable joins to the exact new quartet RUN/request/plan bytes."""
from score_data_generator.contracts.json_codec import canonical_json_bytes, parse_json_strict
from score_data_generator.notation.quartet_source_identity import (
    component_seed, intent_and_views, rank, source_identity)
from .contract import canonical_digest, digest, portable_text, require

POLICY = "quartet-source-authority-v1"
MAX_OWNER_BYTES = 64 * 1024 * 1024
ALGORITHM = "chronological-quartet-interaction-v1"


def _active(parents):
    return any(type(p) is dict and "ensemble_interaction" in p.get("intent", {}) for p in parents)


def validate_run_owner(owner, result=None, journal=None):
    """Recheck actual serialized ownership; historical omission is unchanged."""
    plan = owner.get('plan', {}) if type(owner) is dict else {}
    parents = plan.get('parents', ()) if type(plan) is dict else ()
    if not _active(parents):
        return None
    require(set(owner) == {'schema_version', 'plan'} and owner['schema_version'] == 'omr_active_run_owner_v1' and (type(plan) is dict) and (plan.get('schema_version') == 'sdg_factory_plan'), 'QUARTET_RUN_OWNER_SCHEMA')
    plan_fields = {'plan_id', 'execution_binding', 'schema_version', 'root_seed', 'families', 'requested_parents', 'parents', 'variants', 'resource_binding', 'algorithms', 'budgets', 'projected_counts', 'font_mode', 'target_quotas', 'capture_quotas', 'development_view', 'generation_request', 'generation_request_id', 'repair_sources'}
    require(set(plan) == plan_fields, 'QUARTET_RUN_PLAN_SCHEMA')
    require(len(canonical_json_bytes(owner)) <= MAX_OWNER_BYTES, 'QUARTET_RUN_OWNER_BOUND')
    portable_text(owner)
    binding = plan.get('execution_binding')
    require(type(binding) is dict and set(binding) == {'algorithms', 'resource_binding', 'runtime_identity'} and (binding['algorithms'] == plan.get('algorithms')) and (binding['resource_binding'] == plan.get('resource_binding')) and (type(binding['runtime_identity']) is dict), 'QUARTET_RUN_EXECUTION_BINDING')
    content = {k: v for k, v in plan.items() if k not in {'plan_id', 'execution_binding'}}
    require(plan.get('plan_id') == 'factory-plan-sha256-' + canonical_digest(content), 'QUARTET_RUN_PLAN_CONTENT_ID')
    request = plan.get('generation_request')
    require(type(request) is dict and set(request) == {'schema_version', 'root_seed', 'families', 'fonts', 'capture', 'split', 'budgets', 'product_profile'} and (request['schema_version'] == 'sdg_generation_request') and (type(request['root_seed']) is int) and (0 <= request['root_seed'] < 2 ** 63) and (request['product_profile'] == 'generator_pretraining_full_v1') and (plan.get('generation_request_id') == 'generation-request-sha256-' + canonical_digest(request)) and (plan.get('root_seed') == request['root_seed']) and (plan.get('budgets') == request['budgets']) and (plan.get('repair_sources') == []), 'QUARTET_RUN_REQUEST_BINDING')
    require(type(parents) is list and type(request['families']) is list and request['families'] and all((type(r) is dict and set(r) == {'family', 'count', 'music'} and (type(r['count']) is int) and (1 <= r['count'] <= 1000000) for r in request['families'])), 'QUARTET_RUN_REQUEST_FAMILIES')
    count = sum((r['count'] for r in request['families']))
    require(type(plan.get('requested_parents')) is int and len(parents) == plan['requested_parents'] == count and (count * 8192 <= request['budgets'].get('max_plan_metadata_bytes', 0)) and (count * 8192 <= MAX_OWNER_BYTES) and (len({p.get('score_id') for p in parents}) == count), 'QUARTET_RUN_PARENT_MEMBERSHIP')
    algorithms = plan.get('algorithms', {})
    require(type(algorithms) is dict, 'QUARTET_RUN_ALGORITHM_BINDING')
    document_selected = any((any((key in page for key in ('part_label_display', 'tempo_presentation'))) for group in request['families'] for page in (group['music'].get('page_layout', {}), group['music'].get('views', {}).get('page_layout', {}))))
    require(algorithms.get('document_presentation') == 'document-presentation-v1' if document_selected else 'document_presentation' not in algorithms, 'DOCUMENT_PRESENTATION_RUN_ALGORITHM_BINDING')
    require(algorithms.get('ensemble_interaction') == algorithms.get('composition') == ALGORITHM, 'QUARTET_RUN_ALGORITHM_BINDING')
    font = request['fonts']
    split = request['split']
    require(type(font) is dict and set(font) == {'ids', 'mode', 'paired_count'} and (type(font['ids']) is list) and font['ids'] and all((type(v) is str for v in font['ids'])) and (len(font['ids']) == len(set(font['ids']))) and (font['mode'] in {'one', 'explicit_list', 'balanced_qualified', 'paired_subset'}) and (type(font['paired_count']) is int) and (0 <= font['paired_count'] <= count) and (font['mode'] != 'one' or len(font['ids']) == 1) and (font['mode'] == 'paired_subset' or font['paired_count'] == 0) and (type(split) is dict) and (set(split) == {'validation_per_thousand'}) and (type(split['validation_per_thousand']) is int) and (0 <= split['validation_per_thousand'] <= 1000), 'QUARTET_RUN_ALLOCATION_REQUEST')
    require(plan['variants'] == ['clean'] and plan['font_mode'] == font['mode'] and (plan['families'] == list(dict.fromkeys((r['family'] for r in request['families'])))) and (plan['development_view'] == {'training_admitted': False, 'image_only_model': 'NOT_IMPLEMENTED'}), 'QUARTET_RUN_PLAN_ALLOCATION')
    expected, index = ({}, 0)
    for group in request['families']:
        for local in range(group['count']):
            parent = parents[index]
            require(type(parent) is dict and type(parent.get('score_index')) is int and (parent['score_index'] == index) and (parent.get('family') == group['family']), 'QUARTET_RUN_PARENT_ORDER')
            if 'ensemble_interaction' in group['music']:
                try:
                    if 'page_layout' in group['music']:
                        from .page_policy import validate_page_policy
                        validate_page_policy(group['music']['page_layout'])
                    intent, views, density = intent_and_views(group['music'], request['root_seed'], group['count'], local)
                except (KeyError, TypeError, AttributeError, ValueError) as exc:
                    raise ValueError('DATASET_QUARTET_RUN_CLOSED_REQUEST') from exc
                identity, seed = source_identity(request['root_seed'], group['family'], local, intent)
                paired = font['mode'] == 'explicit_list' or (font['mode'] == 'paired_subset' and rank(request['root_seed'], count, 'paired', index) < font['paired_count'])
                selected_fonts = font['ids'] if paired else [font['ids'][rank(request['root_seed'], count, 'font', index) % len(font['ids'])]]
                validation_count = (count * split['validation_per_thousand'] + 500) // 1000
                selected_split = 'validation' if rank(request['root_seed'], count, 'split', index) < validation_count else 'train'
                require(parent.get('intent') == intent and parent.get('score_views') == views and (parent.get('score_id') == identity) and (type(parent.get('seed')) is int) and (parent['seed'] == seed) and (type(parent.get('page_count')) is int) and (parent['page_count'] == 1) and (parent.get('complexity') == density) and (parent.get('scenario') == 'current_music_document') and (type(parent.get('engraving_seed')) is int) and (parent['engraving_seed'] == component_seed(request['root_seed'], f"engraving/{group['family']}/{local}")) and (parent.get('split') == selected_split) and (parent.get('fonts') == selected_fonts) and (parent.get('continuity') is None) and True, 'QUARTET_RUN_COMPILED_PARENT_BINDING')
                expected[identity] = parent
            else:
                require('ensemble_interaction' not in parent.get('intent', {}), 'QUARTET_RUN_UNREQUESTED_SOURCE')
            index += 1
    require(expected, 'QUARTET_RUN_REQUESTED_SOURCE_REQUIRED')
    bundle = any(('bundle_policy' in v for p in expected.values() for v in p['score_views']))
    require((algorithms.get('view_bundle') == 'quartet-all-parts-v1') == bundle, 'QUARTET_RUN_BUNDLE_REQUEST_BINDING')
    for value in (result, journal):
        if value is not None:
            require(value.get('plan_id') == plan['plan_id'] and value.get('execution_binding') == binding, 'QUARTET_RUN_RESULT_OWNER_BINDING')
    return expected


def source_descriptor(owner_payload_utf8, selected_parent_ids):
    require(type(owner_payload_utf8) is str and len(owner_payload_utf8.encode("utf8")) <= MAX_OWNER_BYTES,
        "QUARTET_ORIGIN_OWNER_BOUND")
    value = {"policy_id": POLICY, "run_owner_payload_utf8": owner_payload_utf8,
        "selected_parent_ids": list(selected_parent_ids)}
    portable_text(value)
    return value


def _origin(identity, parents):
    selected = [p["parent_id"] for p in parents
        if "source_ensemble_interaction_request" in p or p.get("source_view_bundle_policy",{}).get('policy_id') == 'quartet-all-parts-v1']
    required = bool(selected)
    value = identity.get("quartet_source_authority")
    require((value is not None) == required, "QUARTET_ORIGIN_AUTHORITY_REQUIRED")
    if not required:
        return None
    require(type(value) is dict and set(value) == {"policy_id", "run_owner_payload_utf8", "selected_parent_ids"}
        and value["policy_id"] == POLICY and type(value["selected_parent_ids"]) is list
        and value["selected_parent_ids"] == selected, "QUARTET_ORIGIN_AUTHORITY_SCHEMA")
    payload = value["run_owner_payload_utf8"]
    require(type(payload) is str and len(payload.encode("utf8")) <= MAX_OWNER_BYTES
        and digest(payload.encode("utf8")) == identity.get("run_owner_sha256"), "QUARTET_ORIGIN_OWNER_RAW_HASH")
    portable_text(payload)
    owner = parse_json_strict(payload.encode("utf8"))
    expected = validate_run_owner(owner)
    require(expected is not None and set(value["selected_parent_ids"]) <= set(expected), "QUARTET_ORIGIN_SELECTED_PARENT")
    plan = owner["plan"]
    require(identity.get("plan_id") == plan["plan_id"] and identity.get("algorithms") == plan["algorithms"]
        and identity.get("resource_binding") == plan["resource_binding"]
        and identity.get("execution_binding_sha256") == canonical_digest(plan["execution_binding"]),
        "QUARTET_ORIGIN_PLAN_RUNTIME_BINDING")
    return expected, plan


def validate_origin_authority(identity, parents):
    checked = _origin(identity, parents)
    if checked is None:
        return
    expected, _ = checked
    for parent in parents:
        if "source_ensemble_interaction_request" not in parent and parent.get("source_view_bundle_policy",{}).get('policy_id') != 'quartet-all-parts-v1':
            continue
        frozen = expected[parent["parent_id"]]
        intent = frozen["intent"]
        require(parent.get("family") == frozen["family"] and parent.get("split") == frozen["split"]
            and parent.get("source_ensemble_interaction_request") == intent["ensemble_interaction"]
            and parent.get("source_page_policy") == intent.get("page_layout"), "QUARTET_ORIGIN_PARENT_REQUEST_BINDING")
        bundle = frozen["score_views"][0].get("bundle_policy") if frozen["score_views"] else None
        require(parent.get("source_view_bundle_policy") == bundle, "QUARTET_ORIGIN_BUNDLE_AUTHORITY")
        views = parent.get("score_views", [])
        require([v.get("view_id") for v in views] == [v["view_id"] for v in frozen["score_views"]]
            and [v.get("part_order") for v in views] == [[f"part_{v['part_index']}"] for v in frozen["score_views"]],
            "QUARTET_ORIGIN_SELECTED_VIEWS")
        for actual, planned in zip(views, frozen["score_views"], strict=True):
            require(actual.get("source_page_policy") == planned.get("page_layout"), "QUARTET_ORIGIN_VIEW_PAGE_POLICY")
        for actual in (parent, *views):
            require([r.get("font_id") for r in actual.get("renders", [])] == frozen["fonts"]
                and all(len(r.get("page_order", [])) == 1 for r in actual.get("renders", [])),
                "QUARTET_ORIGIN_RENDER_SELECTION")


def identity_for_parent(source, parent):
    while source.get("kind") in {"accepted_clean_capture_source_v1", "accepted_clean_capture_scene_source_v1"}:
        source = source["base"]
    if source.get("kind") == "accepted_run_source_set_v1":
        origins = [r for r in source["runs"] if r["origin_id"] == parent.get("source_origin_id")]
        require(len(origins) == 1, "QUARTET_SAMPLE_ORIGIN")
        return origins[0]["identity"]
    return source


def validate_sample_authority(identity, parent, source, semantic=None):
    if "source_ensemble_interaction_request" not in parent and "ensemble_interaction" not in source:
        return
    value = identity.get("quartet_source_authority", {})
    ids = value.get("selected_parent_ids", []) if type(value) is dict else []
    # Origin membership was checked against the complete parent set at open.
    siblings = [{"parent_id": i, "source_ensemble_interaction_request": {}} for i in ids]
    checked = _origin(identity, siblings)
    require(checked is not None and parent["parent_id"] in checked[0], "QUARTET_SAMPLE_PLAN_AUTHORITY")
    frozen, plan = checked[0][parent["parent_id"]], checked[1]
    intent = frozen["intent"]
    for actual in (source, source if semantic is None else semantic):
        require(actual.get("input_plan_id") == plan["plan_id"] and actual.get("score_id") == frozen["score_id"]
            and actual.get("document_id") == frozen["score_id"] and actual.get("seed") == frozen["seed"]
            and actual.get("family") == frozen["family"] and actual.get("split") == frozen["split"],
            "QUARTET_SAMPLE_SOURCE_IDENTITY")
        require(actual.get("instrumentation") == intent["instrumentation"]
            and len(actual.get("measures", [])) == intent["measure_count"]
            and all(s.get("key_fifths") == intent["concert_fifths"]
                and s.get("meter_count") == intent["meter_count"] and s.get("meter_unit") == intent["meter_unit"]
                for s in actual.get("state_timeline", []))
            and actual.get("phrase_plan", {}).get("texture") == intent["texture"],
            "QUARTET_SAMPLE_INTENT_BINDING")
    require(source.get("view_projection") is None, "QUARTET_SAMPLE_FULL_SOURCE")
    controls = source.get("time_controls", [])
    require(len(controls) == len(intent["time_controls"]), "QUARTET_SAMPLE_TIME_CONTROLS")
    for actual, requested in zip(controls, intent["time_controls"], strict=True):
        require(all(actual.get(k) == requested[k] for k in ("kind", "text", "scope", "placement", "beat_unit", "beat_dots"))
            and actual.get("metronome_bpm") == requested["bpm"]
            and actual.get("anchor", {}).get("measure_index") == requested["measure_index"]
            and actual.get("anchor", {}).get("onset") == {"numerator": requested["onset"][0], "denominator": requested["onset"][1]}
            and (requested["part_id"] is None or actual.get("anchor", {}).get("part_id") == requested["part_id"]),
            "QUARTET_SAMPLE_TIME_CONTROLS")
    require(all(h.get("quality") in intent["harmony"]["qualities"]
        and h.get("display") == intent["harmony"]["display"]
        and (intent["harmony"]["slash_bass"] or h.get("bass_step") is None)
        for h in source.get("harmonies", [])), "QUARTET_SAMPLE_HARMONY_REQUEST")
