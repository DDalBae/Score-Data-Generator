"""Explicit physical-page allocation over one validated musical source plan.

Composition intent and source identities remain predecessor-owned. This is a
new plan, with its own identity and exact physical expansion, not a job retry.
"""
from copy import deepcopy

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.notation.print_allocation import POLICY, projected_print_counts


def _content(predecessor, allocations, policy_id=POLICY):
    from .factory import FactoryPlan
    from score_data_generator.core.page_layout import PageLayout

    value = predecessor.as_mapping() if isinstance(predecessor, FactoryPlan) else predecessor
    # Check this before constructing a predecessor to bound validation depth.
    if (type(value) is not dict or value.get("schema_version") != "sdg_factory_plan"
            or "print_allocation" in value):
        raise ValueError("PRINT_ALLOCATION_PREDECESSOR_SCOPE_OR_CHAIN")
    source = FactoryPlan.from_mapping(deepcopy(value))
    from score_data_generator.notation.document_context import POLICIES
    if policy_id in POLICIES:
        return _document_content(source, allocations, policy_id)
    if policy_id != POLICY:
        raise ValueError('PRINT_ALLOCATION_POLICY')
    if (type(allocations) is not list or not allocations or len(allocations) > len(source.parents)
            or any(type(row) is not dict or set(row) != {"score_id", "full_score_page_count"}
                or type(row["score_id"]) is not str or type(row["full_score_page_count"]) is not int
                or not 1 <= row["full_score_page_count"] <= 4 for row in allocations)):
        raise ValueError("PRINT_ALLOCATION_FIELDS_OR_PAGE_BOUND")
    requested = {row["score_id"]: row["full_score_page_count"] for row in allocations}
    order = [p["score_id"] for p in source.parents if p["score_id"] in requested]
    if len(requested) != len(allocations) or order != [r["score_id"] for r in allocations]:
        raise ValueError("PRINT_ALLOCATION_SOURCE_MEMBERSHIP_OR_ORDER")
    result = deepcopy(source.content)
    result.pop("job_batch", None)
    for parent in result["parents"]:
        intent = parent.get("intent", {})
        if (intent.get("schema_version") not in {'sdg_musical_intent'}
                or "page_layout" not in intent or intent["page_count"] != parent["page_count"]):
            raise ValueError("PRINT_ALLOCATION_REQUIRES_MUSICAL_PAGE_POLICY")
        policy = PageLayout.from_mapping(intent["page_layout"])
        if parent["score_id"] not in requested:
            continue
        if policy.exact_breaks or requested[parent["score_id"]] > intent["measure_count"]:
            raise ValueError("PRINT_ALLOCATION_INHERITED_EXACT_BREAKS_OR_TOKEN_BUDGET")
        parent["page_count"] = requested[parent["score_id"]]
    budgets = result["budgets"]
    counts = projected_print_counts(result["parents"], budgets["max_image_pixels"])
    for key, actual in (("max_images", counts["total_images"]),
            ("max_clean_pages", counts["clean_page_images"]),
            ("max_total_score_pixels", counts["score_pixels_upper_bound"]),
            ("max_pages_per_parent", max([p["page_count"] for p in result["parents"]]
                + [v["page_count"] for p in result["parents"] for v in p.get("score_views", ())]))):
        budgets[key] = max(budgets[key], actual)
    result["projected_counts"] = counts
    result["algorithms"]["planning"] = POLICY
    result["print_allocation"] = {"policy_id": POLICY,
        "predecessor_plan": deepcopy(source.as_mapping()), "allocations": deepcopy(allocations)}
    if len(canonical_json_bytes(FactoryPlan(result).as_mapping())) > budgets["max_plan_metadata_bytes"]:
        raise ValueError("PRINT_ALLOCATION_METADATA_BYTE_BUDGET")
    return result


def compile_print_allocation(predecessor, allocations, *, policy_id=POLICY):
    """Build an immutable plan; no composition, render or automatic admission."""
    from .factory import FactoryPlan
    return FactoryPlan(_content(predecessor, allocations, policy_id))


def validate_print_allocation(plan):
    from score_data_generator.notation.document_context import POLICIES
    value = plan.content.get("print_allocation")
    if (type(value) is not dict or set(value) != {"policy_id", "predecessor_plan", "allocations"}
            or value["policy_id"] not in (POLICY, *POLICIES)):
        raise ValueError("PRINT_ALLOCATION_DESCRIPTOR_FIELDS")
    expected = _content(value["predecessor_plan"], value["allocations"], value['policy_id'])
    if canonical_sha256(plan.content) != canonical_sha256(expected):
        raise ValueError("PRINT_ALLOCATION_PREDECESSOR_DERIVATION_BINDING")


def composition_request_pages(content, parent):
    """Physical loops use parent.page_count; composition keeps source intent."""
    value = content.get("print_allocation")
    if value is not None and any(row["score_id"] == parent["score_id"] for row in value["allocations"]):
        original = next(p for p in value['predecessor_plan']['parents'] if p['score_id']==parent['score_id'])
        return {"page_count": original['page_count'], "print_page_count": parent["page_count"],
            **({'print_page_layout': parent['print_page_layout']} if 'print_page_layout' in parent else {})}
    return {}


def _document_content(source, allocations, document_policy='bounded-document-context-v1'):
    from score_data_generator.notation.print_allocation import projected_document_counts
    from score_data_generator.notation.document_context import LONG_POLICY, DocumentContext, physical_page_policy
    from score_data_generator.core.page_layout import PageLayout
    if (type(allocations) is not list or len(allocations) != len(source.parents)
            or any(type(r) is not dict or set(r) != {'score_id','documents'} for r in allocations)
            or [r['score_id'] for r in allocations] != [p['score_id'] for p in source.parents]):
        raise ValueError('DOCUMENT_ALLOCATION_PARENT_ORDER')
    result = deepcopy(source.content)
    result.pop('job_batch', None)
    for parent, row in zip(result['parents'], allocations, strict=True):
        intent = parent['intent']
        percussion = intent.get('schema_version') == 'omr-percussion-intent-v2' and parent['family'] == 'drumset'
        extended = document_policy == 'bounded-document-context-v2'
        long_form = document_policy == LONG_POLICY
        if (type(intent.get('measure_count')) is not int
                or intent['measure_count'] not in (range(4,129) if long_form else {8,16,32} if extended else {8}) or parent['page_count'] != 1
                or (not percussion and intent.get('page_count') != 1) or 'page_layout' not in intent):
            raise ValueError('DOCUMENT_ALLOCATION_SOURCE_SCOPE')
        expected = ['full_score', *(v['view_id'] for v in parent['score_views'])]
        docs = row['documents']
        if (type(docs) is not list or any(type(d) is not dict or set(d) != {'view_id','document_context'} for d in docs)
                or [d['view_id'] for d in docs] != expected):
            raise ValueError('DOCUMENT_ALLOCATION_VIEW_ORDER')
        for item, doc in zip([parent, *parent['score_views']], docs, strict=True):
            context = DocumentContext.from_mapping(doc['document_context'])
            if context.policy_id != document_policy or context.measure_count != intent['measure_count']:
                raise ValueError('DOCUMENT_ALLOCATION_SOURCE_LENGTH_BINDING')
            if extended:
                from score_data_generator.notation.sectional_form import selected
                if (not selected(intent) or intent.get('grammar', {}).get('section_form', {}).get('policy_id')
                        != 'sectional-form-plan-v1'):
                    raise ValueError('DOCUMENT_V2_SECTIONAL_SOURCE_REQUIRED')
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
                if (type(form) is not dict or form.get('policy_id') != 'sectional-form-plan-v2'
                        or normalize(form, intent['measure_count']) != form):
                    raise ValueError('DOCUMENT_V3_SECTIONAL_SOURCE_REQUIRED')
            base = intent['page_layout'] if item is parent else item.get('page_layout', intent['page_layout'])
            policy = physical_page_policy(base, context.as_mapping())
            PageLayout.from_mapping(policy)
            item['page_count'] = context.page_count
            item['print_page_layout' if item is parent else 'page_layout'] = policy
    budgets = result['budgets']
    counts = projected_document_counts(result['parents'], budgets['max_image_pixels'])
    for key, actual in (('max_images', counts['total_images']), ('max_clean_pages', counts['clean_page_images']),
            ('max_total_score_pixels', counts['score_pixels_upper_bound']),
            ('max_pages_per_parent', max(v['page_count'] for p in result['parents'] for v in [p,*p['score_views']]))):
        budgets[key] = max(budgets[key], actual)
    result['projected_counts'] = counts
    result['algorithms']['planning'] = document_policy
    result['print_allocation'] = {'policy_id': document_policy, 'predecessor_plan': source.as_mapping(),
        'allocations': deepcopy(allocations)}
    from .factory import FactoryPlan
    if len(canonical_json_bytes(FactoryPlan(result).as_mapping())) > budgets['max_plan_metadata_bytes']:
        raise ValueError('DOCUMENT_ALLOCATION_METADATA_BYTE_BUDGET')
    return result
