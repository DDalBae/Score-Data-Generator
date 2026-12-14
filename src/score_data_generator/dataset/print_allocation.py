"""Portable source-plan and physical-page bindings for explicit allocation."""
from copy import deepcopy
import re

from .contract import canonical_digest, require
from score_data_generator.notation.print_allocation import POLICY, PrintAllocation
from score_data_generator.notation.document_context import LONG_POLICY, POLICIES as DOCUMENT_POLICIES

_FIELDS = {"policy_id", "source_page_count", "print_page_count", "plan_id",
    "predecessor_plan_id", "source_semantic_sha256", "view_page_counts"}


def validate_run_allocation(plan):
    """Reconstruct the exact physical delta using only portable arithmetic.

    This verifies the new derivation and both content identities. It does not
    claim to rerun the historical predecessor's composition request compiler.
    """
    from score_data_generator.contracts import canonical_json_bytes
    from score_data_generator.notation.print_allocation import projected_print_counts
    current = {k: deepcopy(v) for k, v in plan.items() if k != "execution_binding"}
    allocation = current.get("print_allocation")
    if type(allocation) is dict and allocation.get('policy_id') in DOCUMENT_POLICIES:
        return _validate_document_allocation(current)
    require(type(allocation) is dict and set(allocation) == {"policy_id", "predecessor_plan", "allocations"}
        and allocation["policy_id"] == POLICY, "PRINT_ALLOCATION_RUN_DESCRIPTOR")
    predecessor = allocation["predecessor_plan"]
    require(type(predecessor) is dict and predecessor.get("schema_version") == "sdg_factory_plan"
        and "print_allocation" not in predecessor and "execution_binding" not in predecessor,
        "PRINT_ALLOCATION_PREDECESSOR_SCOPE")
    for value in (current, predecessor):
        require(value.get("plan_id") == "factory-plan-sha256-" + canonical_digest(
            {k: v for k, v in value.items() if k != "plan_id"}), "PRINT_ALLOCATION_RUN_CONTENT_ID")
    rows = allocation["allocations"]
    require(type(rows) is list and rows and len(rows) <= len(predecessor["parents"])
        and all(type(r) is dict and set(r) == {"score_id", "full_score_page_count"}
            and type(r["score_id"]) is str and type(r["full_score_page_count"]) is int
            and 1 <= r["full_score_page_count"] <= 4 for r in rows), "PRINT_ALLOCATION_RUN_ALLOCATION_ROWS")
    requested = {r["score_id"]: r["full_score_page_count"] for r in rows}
    require(len(requested) == len(rows) and [p["score_id"] for p in predecessor["parents"]
        if p["score_id"] in requested] == [r["score_id"] for r in rows], "PRINT_ALLOCATION_RUN_MEMBERSHIP")
    expected = {k: deepcopy(v) for k, v in predecessor.items() if k not in {"plan_id", "job_batch"}}
    from .page_policy import validate_page_policy
    for parent in expected["parents"]:
        intent = parent.get("intent", {})
        require(intent.get("schema_version") in {'sdg_musical_intent'}
            and intent.get("page_count") == parent["page_count"] and "page_layout" in intent,
            "PRINT_ALLOCATION_RUN_SOURCE_POLICY")
        validate_page_policy(intent["page_layout"])
        if parent["score_id"] not in requested:
            continue
        require(not intent["page_layout"]["exact_breaks"]
            and requested[parent["score_id"]] <= intent["measure_count"], "PRINT_ALLOCATION_RUN_TOKEN_BOUND")
        parent["page_count"] = requested[parent["score_id"]]
    budgets = expected["budgets"]
    counts = projected_print_counts(expected["parents"], budgets["max_image_pixels"])
    for key, actual in (("max_images", counts["total_images"]), ("max_clean_pages", counts["clean_page_images"]),
            ("max_total_score_pixels", counts["score_pixels_upper_bound"]),
            ("max_pages_per_parent", max([p["page_count"] for p in expected["parents"]]
                + [v["page_count"] for p in expected["parents"] for v in p.get("score_views", ())]))):
        budgets[key] = max(budgets[key], actual)
    expected["projected_counts"] = counts
    expected["algorithms"]["planning"] = POLICY
    expected["print_allocation"] = deepcopy(allocation)
    require(canonical_digest({k: v for k, v in current.items() if k != "plan_id"}) == canonical_digest(expected),
        "PRINT_ALLOCATION_RUN_EXACT_DERIVATION")
    require(len(canonical_json_bytes(current)) <= budgets["max_plan_metadata_bytes"], "PRINT_ALLOCATION_RUN_METADATA_BOUND")


def validate_allocation(value):
    require(type(value) is dict and set(value) == _FIELDS, "PRINT_ALLOCATION_SOURCE_FIELDS")
    PrintAllocation.from_mapping({key: value[key] for key in
        ("policy_id", "source_page_count", "print_page_count")})
    for key in ("plan_id", "predecessor_plan_id"):
        require(type(value[key]) is str and re.fullmatch(r"factory-plan-sha256-[a-f0-9]{64}", value[key]),
            "PRINT_ALLOCATION_PLAN_ID")
    require(value["plan_id"] != value["predecessor_plan_id"], "PRINT_ALLOCATION_NEW_PLAN_REQUIRED")
    require(type(value["source_semantic_sha256"]) is str
        and re.fullmatch(r"[a-f0-9]{64}", value["source_semantic_sha256"]), "PRINT_ALLOCATION_SOURCE_HASH")
    views = value["view_page_counts"]
    document=value['policy_id'] in DOCUMENT_POLICIES
    rest_control=document and type(views) is dict and set(views)=={'full_score','part_001','part_002','part_003','part_002_uncompressed'}
    # The document plan already binds these to four selected source parts.
    # Keep the generic view limit: a fifth arbitrary or alternate view is not
    # an all-parts bundle, and membership is independently checked below.
    four_parts=(document and type(views) is dict and set(views)=={
        'full_score', 'part_001', 'part_002', 'part_003', 'part_004'})
    from score_data_generator.notation.repeat_display import repeat_control_index
    controls=[k for k in views if repeat_control_index(k) is not None] if type(views) is dict else []
    part_count=len(views)-2 if type(views) is dict else 0
    repeat_control=(document and len(controls)==1 and 2<=part_count<=4
        and repeat_control_index(controls[0])<=part_count and views[controls[0]]==1
        and set(views)=={'full_score',controls[0],*(f'part_{i:03d}' for i in range(1,part_count+1))})
    mixed_parts = (value['policy_id'] == LONG_POLICY and type(views) is dict
        and 6 <= len(views) <= 13 and set(views) == {'full_score', *(f'part_{i:03d}' for i in range(1, len(views)))})
    from score_data_generator.notation.ensemble_display import is_view
    displays = [key for key in views if is_view(key)] if type(views) is dict else []
    original_parts = len(views)-1-len(displays) if type(views) is dict else 0
    ensemble_parts = (document and 1 <= len(displays) <= 2 and 2 <= original_parts <= 4
        and set(views) == {'full_score', *displays,
            *(f'part_{i:03d}' for i in range(1, original_parts+1))})
    # Structural allocation only. Source/view validators separately bind every
    # declared part/display to its exact source owners and immutable predecessor.
    require(type(views) is dict and "full_score" in views and len(views) <= (13 if mixed_parts else 1+original_parts+len(displays) if ensemble_parts else 2+part_count if repeat_control else 5 if rest_control or four_parts else 4 if document else 3)
        and all(type(k) is str and k and type(v) is int and 1 <= v <= (16 if value['policy_id']==LONG_POLICY else 6 if value['policy_id']=='bounded-document-context-v2' else 4) for k, v in views.items())
        and views["full_score"] == value["print_page_count"], "PRINT_ALLOCATION_VIEW_COUNTS")
    return value


def source_allocation(plan, parent, semantic):
    """Called only after the run adapter validates the complete derived PLAN."""
    if "print_allocation" not in plan:
        return None
    predecessor = plan["print_allocation"]["predecessor_plan"]
    original = [p for p in predecessor["parents"] if p["score_id"] == parent["score_id"]]
    require(len(original) == 1, "PRINT_ALLOCATION_PREDECESSOR_PARENT")
    views = {"full_score": parent["page_count"]}
    views.update({v["view_id"]: v["page_count"] for v in parent.get("score_views", ())})
    if len(views) >= 6 and all(k == 'full_score' or re.fullmatch(r'part_[0-9]{3}', k) for k in views):
        require(set(views) == {'full_score', *(f'part_{i:03d}' for i in range(1, len(semantic['parts']) + 1))}
            and all(v.get('part_index') == int(v['view_id'][5:]) for v in parent['score_views']),
            'DOCUMENT_FULL_ROSTER_PROJECTIONS')
    value = {**PrintAllocation(original[0]["page_count"], parent["page_count"], plan['print_allocation']['policy_id']).as_mapping(),
        "plan_id": plan["plan_id"], "predecessor_plan_id": predecessor["plan_id"],
        "source_semantic_sha256": canonical_digest(semantic), "view_page_counts": views}
    validate_allocation(value)
    require(semantic.get("input_plan_id") == value["plan_id"], "PRINT_ALLOCATION_SOURCE_PLAN")
    return value


def validate_origin_allocation(identity, parents):
    required = identity.get("algorithms", {}).get("planning") in (POLICY, *DOCUMENT_POLICIES)
    for parent in parents:
        present = "source_print_allocation" in parent
        require(required == present, "PRINT_ALLOCATION_ORIGIN_REQUIRED")
        if present:
            value = parent["source_print_allocation"]
            validate_allocation(value)
            require(value["plan_id"] == identity.get("plan_id")
                and value['policy_id'] == identity.get('algorithms', {}).get('planning'), "PRINT_ALLOCATION_ORIGIN_PLAN")
    from .document_authority import validate_origin
    validate_origin(identity,parents)


def _validate_document_allocation(current):
    """Independently reconstruct the sole allowed physical delta, without planner imports."""
    from score_data_generator.notation.document_context import POLICY as DOCUMENT, DocumentContext
    from score_data_generator.notation.print_allocation import projected_document_counts
    from score_data_generator.contracts import canonical_json_bytes
    from .page_policy import validate_page_policy
    allocation = current['print_allocation']
    require(set(allocation) == {'policy_id','predecessor_plan','allocations'}, 'DOCUMENT_ALLOCATION_FIELDS')
    predecessor = allocation['predecessor_plan']
    require(type(predecessor) is dict and predecessor.get('schema_version') == 'sdg_factory_plan'
        and 'print_allocation' not in predecessor and 'execution_binding' not in predecessor,
        'DOCUMENT_ALLOCATION_PREDECESSOR')
    for value in (current, predecessor):
        require(value.get('plan_id') == 'factory-plan-sha256-' + canonical_digest(
            {k:v for k,v in value.items() if k != 'plan_id'}), 'DOCUMENT_ALLOCATION_CONTENT_ID')
    rows = allocation['allocations']
    require(type(rows) is list and len(rows) == len(predecessor['parents'])
        and all(type(r) is dict and set(r) == {'score_id','documents'} for r in rows)
        and [r['score_id'] for r in rows] == [p['score_id'] for p in predecessor['parents']],
        'DOCUMENT_ALLOCATION_PARENT_ORDER')
    expected = {k:deepcopy(v) for k,v in predecessor.items() if k not in {'plan_id','job_batch'}}
    for parent, row in zip(expected['parents'], rows, strict=True):
        intent = parent.get('intent', {})
        percussion = intent.get('schema_version') == 'omr-percussion-intent-v2' and parent['family'] == 'drumset'
        extended = allocation['policy_id']=='bounded-document-context-v2'
        long_form = allocation['policy_id'] == LONG_POLICY
        require(type(intent.get('measure_count')) is int
            and intent['measure_count'] in (range(4,129) if long_form else {8,16,32} if extended else {8}) and parent['page_count'] == 1 and (percussion or intent.get('page_count') == 1)
            and 'page_layout' in intent, 'DOCUMENT_ALLOCATION_SOURCE_SCOPE')
        docs = row['documents']
        require(type(docs) is list and all(type(d) is dict and set(d) == {'view_id','document_context'} for d in docs)
            and [d['view_id'] for d in docs] == ['full_score', *(v['view_id'] for v in parent['score_views'])],
            'DOCUMENT_ALLOCATION_VIEW_ORDER')
        for item, doc in zip([parent,*parent['score_views']], docs, strict=True):
            context = DocumentContext.from_mapping(doc['document_context'])
            require(context.policy_id==allocation['policy_id'] and context.measure_count==intent['measure_count'],
                'DOCUMENT_ALLOCATION_SOURCE_LENGTH_BINDING')
            if extended:
                from score_data_generator.notation.sectional_form import selected
                require(selected(intent) and intent.get('grammar', {}).get('section_form', {}).get('policy_id')
                    == 'sectional-form-plan-v1', 'DOCUMENT_V2_SECTIONAL_SOURCE_REQUIRED')
            if long_form and 'composition_strategy' in intent:
                from score_data_generator.notation.composition_strategy import validate_intent
                validate_intent(intent, parent['family'])
            elif long_form and 'register_plan' in intent:
                from score_data_generator.notation.register_plan import check_context
                check_context(parent['family'], intent)
            elif long_form and 'form' in intent.get('rhythm_section', {}):
                from score_data_generator.notation.rhythm_section import validate_band_document
                validate_band_document(intent, parent['family'])
            elif long_form and intent.get('grammar', {}).get('metric_rhythm', {}).get('policy_id') == 'bounded-rational-rhythm-v1':
                from score_data_generator.notation.metric_rhythm import check_context
                check_context(parent['family'], intent)
            elif long_form:
                from score_data_generator.notation.sectional_form import normalize
                form = intent.get('grammar', {}).get('section_form')
                require(type(form) is dict and form.get('policy_id') == 'sectional-form-plan-v2'
                    and normalize(form, intent['measure_count']) == form, 'DOCUMENT_V3_SECTIONAL_SOURCE_REQUIRED')
            require(context.as_mapping() == doc['document_context'], 'DOCUMENT_ALLOCATION_CANONICAL_CONTEXT')
            page = deepcopy(intent['page_layout'] if item is parent else item.get('page_layout',intent['page_layout']))
            validate_page_policy(page)
            page.pop('fit_policy',None)
            page.update(systems_per_page=0,exact_breaks=[],document_context=context.as_mapping())
            validate_page_policy(page)
            item['page_count'] = context.page_count
            item['print_page_layout' if item is parent else 'page_layout'] = page
    budgets = expected['budgets']
    counts = projected_document_counts(expected['parents'], budgets['max_image_pixels'])
    for key, actual in (('max_images',counts['total_images']),('max_clean_pages',counts['clean_page_images']),
            ('max_total_score_pixels',counts['score_pixels_upper_bound']),
            ('max_pages_per_parent',max(v['page_count'] for p in expected['parents'] for v in [p,*p['score_views']]))):
        budgets[key] = max(budgets[key],actual)
    expected['projected_counts'] = counts
    expected['algorithms']['planning'] = allocation['policy_id']
    expected['print_allocation'] = deepcopy(allocation)
    require(canonical_digest({k:v for k,v in current.items() if k!='plan_id'}) == canonical_digest(expected),
        'DOCUMENT_ALLOCATION_EXACT_DERIVATION')
    require(len(canonical_json_bytes(current)) <= budgets['max_plan_metadata_bytes'], 'DOCUMENT_ALLOCATION_METADATA_BOUND')


def validate_render_allocations(parent):
    if "source_print_allocation" not in parent:
        return
    value = parent["source_print_allocation"]
    validate_allocation(value)
    views = {"full_score": parent, **{v["view_id"]: v for v in parent.get("score_views", ())}}
    require(set(views) == set(value["view_page_counts"]), "PRINT_ALLOCATION_VIEW_MEMBERSHIP")
    for key, view in views.items():
        require(bool(view["renders"]), "PRINT_ALLOCATION_RENDER_REQUIRED")
        for render in view["renders"]:
            require(len(render["page_order"]) == value["view_page_counts"][key], "PRINT_ALLOCATION_PHYSICAL_PAGE_COUNT")


def validate_sample_allocation(parent, source, semantic, render, engraving, view_id):
    if "source_print_allocation" not in parent:
        return
    value = parent["source_print_allocation"]
    view_id = 'full_score' if view_id is None else view_id
    validate_render_allocations(parent)
    require(source.get("input_plan_id") == semantic.get("input_plan_id") == value["plan_id"]
        and canonical_digest(source) == value["source_semantic_sha256"], "PRINT_ALLOCATION_ACTUAL_SOURCE_BINDING")
    from .page_policy import validate_document_engraving
    _, _, pages, projection = validate_document_engraving(engraving, semantic, render)
    require(pages == value["view_page_counts"].get(view_id), "PRINT_ALLOCATION_ACTUAL_ENGRAVING_PAGES")
    require((view_id == "full_score") == (projection is None), "PRINT_ALLOCATION_ACTUAL_VIEW")
