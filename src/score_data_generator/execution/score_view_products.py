"""Run required projections through the common clean and capture phases."""
from copy import deepcopy
from pathlib import Path
import time

from score_data_generator.contracts import canonical_sha256
from score_data_generator.execution.quality_io import require, same


def projected_parent(parent, score, spec):
    result = deepcopy(parent)
    result["page_count"] = spec["page_count"]
    result["score_view_id"] = spec["view_id"]
    result["score_views"] = []
    intent = result["intent"]
    if "page_layout" in spec:
        intent["page_layout"] = deepcopy(spec["page_layout"])
        if 'print_page_layout' in result:
            result['print_page_layout'] = deepcopy(spec['page_layout'])
    if "registers" in intent:
        voices = {v.voice_id for v in score.voices}
        intent["registers"] = [r for r in intent["registers"] if r["voice_id"] in voices]
    return result


def source_projection(source, engraving, parent, spec):
    from score_data_generator.core.score_views import project_score, engraving_for_view
    require(type(spec) is dict and spec in parent.get("score_views", []), "UNPLANNED_REQUIRED_SCORE_VIEW")
    if spec.get('kind')=='ensemble_display':
        from score_data_generator.core.ensemble_display import project
        score=project(source,spec['ensemble_display'],page_count=spec['page_count'])
    elif spec.get("kind") == "compact_satb":
        from score_data_generator.core.compact_satb import project_compact_satb
        score = project_compact_satb(source, page_count=spec["page_count"])
    else:
        repeat_control=spec['view_id'].endswith('_repeat_expanded')
        if repeat_control:
            from score_data_generator.notation.repeat_display import POLICY as DISPLAY_POLICY
            require(spec.get('bundle_policy')=={'policy_id':'instrumental-all-parts-v2'}
                and spec.get('page_layout',{}).get('repeat_display')=={'policy_id':DISPLAY_POLICY,'mode':'expanded'},
                'REPEAT_CONTROL_DISPLAY_BINDING')
        score = project_score(source, spec["part_index"], page_count=spec["page_count"],
            compress_rests=spec["compress_rests"], written_policy=spec["written_policy"],
            harmony_policy=spec.get("harmony_policy"), notation_representation=spec.get("notation_representation", "standard"),
            uncompressed_control=spec['view_id'].endswith('_uncompressed'), repeat_expanded_control=repeat_control,
            **({'ossia_display':spec['ossia_display']} if 'ossia_display' in spec else {}),
            **({'cue_overlay': spec['cue_overlay']} if 'cue_overlay' in spec else {}))
    require(score.view_projection.view_id == spec["view_id"], "SCORE_VIEW_ID_BINDING")
    return score, engraving_for_view(engraving, score,
        **({"page_layout": spec["page_layout"]} if "page_layout" in spec else {})), projected_parent(parent, score, spec)


def retained_working_bytes(states):
    """All prepared pages coexist with one bounded capture working slab."""
    from .page_memory import capture_working_bytes
    retained = largest_capture = 0
    for state in states:
        for render in state["renders"]:
            for page in render["pages"]:
                width, height = page["raster_size"]
                retained += width * height * 22
                if state["capture"]:
                    largest_capture = max(largest_capture, capture_working_bytes(width, height,
                        state.get("parent", {}).get("capture_specs", ())))
    return retained + largest_capture


def produce_score_views(producer, payload):
    from score_data_generator.planning.factory import FactoryPlan
    from .candidate_quality import validate_candidate
    tick = time.perf_counter()
    from score_data_generator.core.page_fit import selected, derive_candidates
    from score_data_generator.composition.general import compose_general
    policy = payload['parent'].get('print_page_layout', payload['parent'].get('intent',{}).get('page_layout',{}))
    fit = 'fit_policy' in policy or 'document_context' in policy
    if not fit and any(any(key in spec.get('page_layout',{}) for key in ('fit_policy','document_context'))
            for spec in payload['parent'].get('score_views',[])):
        raise ValueError('PAGE_FIT_VIEW_ONLY_SELECTION_UNSUPPORTED')
    projections = None
    compose_before_prepare_ms = projection_ms = 0.0
    if fit:
        # Construct once and freeze every view before any native invocation.
        started = time.perf_counter()
        source, original = compose_general(payload['request'])
        compose_before_prepare_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        projections = [source_projection(source,original,payload['parent'],spec)
            for spec in payload['parent'].get('score_views',[])]
        projection_ms = (time.perf_counter() - started) * 1000
        rows=[('full_score',(source,original,payload['parent'])),
            *((spec['view_id'],projection) for spec,projection in zip(payload['parent'].get('score_views',[]),projections,strict=True))]
        plans={}
        for identity,(score,engraving,parent) in rows:
            if not selected(engraving) or parent['fonts']!=['bravura']:
                raise ValueError('PAGE_FIT_ALL_VIEW_FONT_POLICY')
            plans[identity]=derive_candidates(score,engraving.layout.page_layout,engraving.page_count)
        from score_data_generator.filesystem.records import safe_mkdir_chain,write_json,read_json
        evidence_root=Path(payload['output_root']).parent/(Path(payload['output_root']).name+'.page-fit')
        safe_mkdir_chain(evidence_root)
        frozen={'plans':plans,'plan_id':payload['plan']['plan_id'],'runtime':producer.runtime_identity,'resources':producer.resource_binding}
        frozen_path=evidence_root/'frozen_views.json'
        if frozen_path.exists():
            require(read_json(frozen_path)==frozen,'PAGE_FIT_RESUME_BINDING_CHANGED')
        else:
            require(not any(evidence_root.iterdir()),'PAGE_FIT_UNSEALED_PRIOR_PLAN')
            write_json(frozen_path,frozen)
        payload={**payload,'_page_fit_root':evidence_root,'_page_fit_plans':plans}
        full=producer._prepare(payload,projected=(source,original,payload['parent']))
    else:
        full = producer._prepare(payload)
    prepared = []
    states = [full]
    require(retained_working_bytes(states) <= payload["plan"]["budgets"]["max_worker_buffer_bytes"],
            "REQUIRED_VIEW_WORKER_BUFFER_BUDGET")
    for ordinal,spec in enumerate(payload["parent"].get("score_views", [])):
        if projections is None:
            started = time.perf_counter()
            projection = source_projection(full["score"], full["original_engraving"], payload["parent"], spec)
            projection_ms += (time.perf_counter() - started) * 1000
        else:
            projection = projections[ordinal]
        directory = Path(payload["output_root"]) / "views" / spec["view_id"]
        directory.mkdir(parents=True)
        view_payload = {**payload, "output_root": str(directory)}
        state = producer._prepare(view_payload, projected=projection)
        states.append(state)
        require(retained_working_bytes(states) <= payload["plan"]["budgets"]["max_worker_buffer_bytes"],
                "REQUIRED_VIEW_WORKER_BUFFER_BUDGET")
        prepared.append((spec, view_payload, state))
    # This point is reached only after every required view/font has passed
    # actual clean checks. No capture child exists before the full barrier.
    if any(slot.get("profile") == "single-page-optics-v1"
            for state in states for slot in state.get("parent", {}).get("capture_specs", ())):
        from .page_memory import retained_clean_bytes
        retained = sum(retained_clean_bytes(state["renders"]) for state in states)
        for state in states:
            state["capture_retained_bytes"] = retained
    result = producer._finish(payload, full, validate=False)
    entries, contexts = [], {}
    for spec, view_payload, state in prepared:
        item = producer._finish(view_payload, state, validate=False)
        entries.append({"view_id": spec["view_id"], "directory": "views/" + spec["view_id"],
            "semantic": "views/" + spec["view_id"] + "/semantic.json",
            "part_order": list(state["score"].view_projection.selected_part_ids), "metadata": item["metadata"]})
        contexts[spec["view_id"]] = state["contexts"]
        for key, value in item["timing"].items():
            if key != "total_ms":
                result["timing"][key] = result["timing"].get(key, 0) + value
    result["metadata"]["score_views"] = entries
    full["contexts"]["score_view_contexts"] = contexts
    quality_tick = time.perf_counter()
    result["metadata"]["quality"] = validate_candidate(Path(payload["output_root"]), result["metadata"],
        payload["parent"], payload["request"], FactoryPlan.from_mapping(payload["plan"]),
        producer.runtime_identity, contexts=full["contexts"])
    result["timing"]["quality_ms"] += (time.perf_counter() - quality_tick) * 1000
    if fit:
        # _prepare received the already composed full score and measured
        # only its own validation and serialization, not the composition.
        result["timing"]["composition_ms"] += compose_before_prepare_ms
    result["timing"]["projection_ms"] = projection_ms
    result["timing"]["total_ms"] = (time.perf_counter() - tick) * 1000
    return result


def validate_score_view_bindings(metadata, parent):
    """Publication/resume binds every required view's clean/children evidence."""
    from .readability_quality import verify_readability_binding
    from .capture_quality import verify_capture_binding
    entries = metadata.get("score_views", [])
    specs = parent.get("score_views", [])
    same([e["view_id"] for e in entries], [s["view_id"] for s in specs], "REQUIRED_VIEW_MEMBERSHIP_MISMATCH")
    for entry, spec in zip(entries, specs, strict=True):
        require(entry["directory"] == "views/" + spec["view_id"]
            and entry["semantic"] == entry["directory"] + "/semantic.json", "VIEW_STORAGE_PATH_BINDING")
        item = entry["metadata"]
        require(item["split_family"] == parent["score_id"] and item["split"] == parent["split"], "VIEW_SPLIT_LINEAGE")
        effective = {**parent, "page_count": spec["page_count"]}
        verify_readability_binding(item, effective)
        verify_capture_binding(item, effective)
        require(item.get("quality", {}).get("status") == "PASSED", "REQUIRED_VIEW_QUALITY_MISSING")
    same(metadata.get("quality", {}).get("validated_score_views_sha256"), canonical_sha256(entries),
         "PREPUBLICATION_SCORE_VIEW_BINDING")
