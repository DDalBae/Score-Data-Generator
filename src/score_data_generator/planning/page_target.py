"""Exact primary-page requests over common generation and document owners.

No native call or source patch occurs here. Candidate membership is frozen in
the existing source-bound print allocation before rendering.
"""
from copy import deepcopy
from math import ceil

from score_data_generator.execution.outcomes import CandidateRejected

POLICY = 'page-target-v1'


def _pages(number):
    if type(number) is not int or not 1 <= number <= 16:
        raise CandidateRejected('UNSUPPORTED', 'primary_pages must be an integer in 1..16')
    return number


def _partition(total, groups):
    q, r = divmod(total, groups)
    return [q + (i < r) for i in range(groups)]


def _candidates(count, pages, preferred_systems):
    if pages > count or count > pages * 48:
        raise CandidateRejected('FIXED_CONDITION_CONFLICT', 'nonempty pages and 8 systems x 6 bars')
    lengths = _partition(count, pages)
    result = []
    for offset in (0, -1, 1, -2):
        candidate = []
        for length in lengths:
            systems = min(length, 8, max(ceil(length / 6), preferred_systems + offset))
            candidate.append(_partition(length, systems))
        if candidate not in result:
            result.append(candidate)
    return result


def pressure_candidates(score, rows):
    """Rebalance a derived full score after composition, before rendering.

    Keep the first partition's vertical capacity (systems on each page).
    A new candidate must improve horizontal balance without making the
    busiest system busier. The original remains a declared fallback.
    Compressed measures and part projections have separate token owners.
    """
    if score.measure_repeats is not None or score.view_projection is not None:
        return rows
    first = rows[0]
    systems = sum(map(len, first))
    if systems == 1 or systems == len(score.measures):
        return rows
    from score_data_generator.core.notation_packing import balanced_token_lines, measure_pressures
    weights = measure_pressures(score, tuplet_labels=True)
    tokens = tuple((measure.number,) for measure in score.measures)
    lines = balanced_token_lines(tokens, weights, systems)
    replacement = []
    index = 0
    for page in first:
        replacement.append([len(line) for line in lines[index:index + len(page)]])
        index += len(page)
    if replacement == first:
        return rows

    def costs(pages):
        cursor = 0
        loads = []
        for page in pages:
            for size in page:
                loads.append(sum(weights[n] for (n,) in tokens[cursor:cursor + size]))
                cursor += size
        return max(loads), sum(v * v for v in loads)

    old_max, old_total = costs(first)
    new_max, new_total = costs(replacement)
    if new_max > old_max or new_total >= old_total:
        return rows
    return [replacement, *[row for row in rows if row != replacement][:3]]


def fixed_music_reflow(source_plan, primary_pages, *, sibling_pages=None, candidates=None):
    """Keep source intent/IDs; change only explicit physical document layout.

    Sibling keys are the actual view IDs in the source plan. N is full_score's
    exact page count, never the sum of parts, TAB or captures.
    """
    from .factory import FactoryPlan
    from .print_allocation import compile_print_allocation
    from .page_request import estimated_systems
    from score_data_generator.core.page_layout import PageLayout
    from score_data_generator.notation.document_context import DocumentContext, LONG_POLICY, POLICY as SHORT

    number = _pages(primary_pages)
    source_plan = source_plan if isinstance(source_plan, FactoryPlan) else FactoryPlan.from_mapping(source_plan)
    source_plan.validate()
    observed_parent = source_plan.parents[0] if len(source_plan.parents) == 1 else None
    if observed_parent is None:
        raise CandidateRejected('UNSUPPORTED', 'one original source per page-target request')
    original = source_plan.content.get('print_allocation', {}).get('predecessor_plan')
    base = FactoryPlan.from_mapping(original) if original is not None else source_plan
    parent = base.parents[0]
    intent = parent.get('intent', {})
    count = intent.get('measure_count')
    if type(count) is not int or not 4 <= count <= 128 or 'page_layout' not in intent:
        raise CandidateRejected('UNSUPPORTED', 'bounded musical source and printable page policy required')
    order = ['full_score', *(v['view_id'] for v in parent.get('score_views', []))]
    existing = {v['view_id']: v['page_count'] for v in observed_parent.get('score_views', [])}
    siblings = {} if sibling_pages is None else sibling_pages
    explicit = {} if candidates is None else candidates
    if (type(siblings) is not dict or set(siblings) - set(order[1:])
            or type(explicit) is not dict or set(explicit) - set(order)):
        raise CandidateRejected('FIXED_CONDITION_CONFLICT', 'unknown or primary sibling view authority')
    page_counts = {'full_score': number, **existing, **siblings}
    policy = SHORT if parent['family'] == 'drumset' else LONG_POLICY
    docs = []
    parts = intent.get('instrumentation', {}).get('parts', [])
    for view in order:
        n = _pages(page_counts[view])
        if policy == SHORT and (count != 8 or n > 3):
            raise CandidateRejected('UNSUPPORTED', 'existing kit document owner supports 8 bars and 1..3 pages')
        if view == 'full_score':
            staves = sum(2 if p['instrument_id'] == 'piano' else 1 for p in parts) if parts else None
        else:
            staves = 1
        preferred = min(8, estimated_systems(parent['family'], PageLayout.from_mapping(intent['page_layout']),
            intent, display_staves=staves))
        rows = deepcopy(explicit[view]) if view in explicit else _candidates(count, n, preferred)
        context = {'policy_id': policy, 'candidates': rows, **({'measure_count': count} if policy == LONG_POLICY else {})}
        parsed = DocumentContext.from_mapping(context)
        if parsed.page_count != n:
            raise CandidateRejected('FIXED_CONDITION_CONFLICT', 'candidate pages differ from the declared target')
        docs.append({'view_id': view, 'document_context': context})
    plan = compile_print_allocation(base, [{'score_id': parent['score_id'], 'documents': docs}], policy_id=policy)
    plan.validate()
    return plan


def compose_to_pages(binding, logical_family, primary_pages, *, root_seed,
                     difficulty='D3', body_measures=None, seed_index=0,
                     candidate_index=0, meter=None, parts=None, all_parts=False,
                     sibling_pages=None, candidates=None, capture=None, budgets=None,
                     music_style=None, concert_fifths=0, mode='major', minor_policy='natural',development_policy=None,
                     advanced_harmony=None):
    """One addressed musical plan, then at most four ordered layout candidates.

    The explicit v2 address includes body length and PRIMARY target N. Changing
    N may change music; presentation changes on a fixed plan do not.
    """
    from .rule_request import build_request
    from .generation_plan import compile_generation_plan
    from score_data_generator.notation.rule_sampling import LONG_POLICY, TONAL_POLICY, DEVELOPMENT_POLICY, ADVANCED_POLICY
    if development_policy is not None and (development_policy!='purpose-driven-development-v1' or music_style is None):
        raise ValueError('PAGE_TARGET_EXPLICIT_DEVELOPMENT_STYLE_REQUIRED')
    if advanced_harmony is not None and development_policy is not None:
        raise ValueError('PAGE_TARGET_ADVANCED_DEVELOPMENT_SINGLE_AUTHORITY')

    n = _pages(primary_pages)
    short = logical_family in ('sustained_piano', 'two_voice_drum_kit')
    count = (8 if short else min(128, 8 * n)) if body_measures is None else body_measures
    request = build_request(logical_family, difficulty, root_seed=root_seed, seed_index=seed_index,
        candidate_index=candidate_index, meter=meter, parts=parts, all_parts=all_parts,
        capture=capture, budgets=budgets, policy_id=ADVANCED_POLICY if advanced_harmony is not None else DEVELOPMENT_POLICY if development_policy is not None else TONAL_POLICY if music_style is not None else LONG_POLICY,
        body_measures=count, primary_pages=n, music_style=music_style,
        concert_fifths=concert_fifths, mode=mode, minor_policy=minor_policy,advanced_harmony=advanced_harmony)
    base = compile_generation_plan(binding, request)
    return fixed_music_reflow(base, n, sibling_pages=sibling_pages, candidates=candidates)


def classify_failure(value):
    """Keep common fatal/rejection distinctions; finite exhaustion is not impossibility."""
    from score_data_generator.execution.outcomes import failure, AttemptBudgetExhausted
    if isinstance(value, AttemptBudgetExhausted):
        return {'status': 'REJECTED', 'reason_code': 'RESOURCE_BUDGET_EXHAUSTED', 'detail': str(value)}
    result = failure(value) if isinstance(value, BaseException) else deepcopy(value)
    if result.get('status') == 'REJECTED' and result.get('reason_code') in (
            'LAYOUT_CANDIDATES_EXHAUSTED', 'PAGE_FIT_CANDIDATES_EXHAUSTED'):
        result['reason_code'] = 'PAGE_SEARCH_EXHAUSTED'
        result['impossibility_proved'] = False
    return result


def outcome_summary(plan, result):
    """CLI/API projection of existing terminal outcomes, retaining original reasons.

    This reports no impossibility from a finite search and grants no retry.
    The owned run result and attempt journals remain unchanged.
    """
    rows = {}
    for parent in plan.parents:
        selected = parent.get('intent', {}).get('score_variation', {})
        if selected.get('policy_id') != 'rule-sampled-music-v2':
            continue
        raw = result.get('outcomes', {}).get(parent['score_id'])
        if raw is not None:
            value = dict(raw)
            if 'reason_code' not in value and 'reason' in value:
                value['reason_code'] = value['reason']
            rows[parent['score_id']] = {'requested_primary_pages': parent['page_count'],
                'original_outcome': raw, 'classification': classify_failure(value)}
    return rows
