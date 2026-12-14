"""Source-derived multi-page candidates for the common bounded layout path."""
from score_data_generator.contracts import canonical_sha256
from score_data_generator.notation.document_context import POLICY
from .layout_candidates import musical_projection


def derive_candidates(score, policy, pages):
    from .page_fit import require_scope
    policy.validate()
    context = policy.document_context
    if context is None or pages != context.page_count or len(score.measures) != context.measure_count:
        raise ValueError('DOCUMENT_CONTEXT_PAGE_COUNT')
    # Reuse the existing source-family contract; physical pages are a new,
    # explicitly selected authority, not a relaxation of old fit-v1.
    require_scope(score, policy, 1, document=True)
    numbers = tuple(m.number for m in score.measures)
    digest = canonical_sha256(musical_projection(score))
    rows = []
    for i, candidate in enumerate(context.candidates, 1):
        lines, page_numbers, cursor = [], [], 0
        for page, sizes in enumerate(candidate, 1):
            for size in sizes:
                lines.append(list(numbers[cursor:cursor + size]))
                page_numbers.append(page)
                cursor += size
        if cursor != len(numbers):
            raise ValueError('DOCUMENT_CONTEXT_MEASURE_COVERAGE')
        if score.view_projection is not None:
            for token in score.view_projection.printed_tokens:
                if not any(set(token.source_measure_numbers)<=set(line) for line in lines):
                    raise ValueError('DOCUMENT_CONTEXT_SPLIT_PRINT_TOKEN')
        rows.append({'candidate_id': f'doc_{i:02d}', 'systems': len(lines), 'packing': 'declared',
            'measure_numbers': lines, 'page_numbers': page_numbers, 'music_sha256': digest})
    return {'policy_id': context.policy_id, 'music_sha256': digest, 'candidates': rows, 'deduplicated': []}
