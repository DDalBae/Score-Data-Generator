"""Positive fields of a current single-source composition operation.

Nested intent, temporal and engraving values retain their own typed validators.
This boundary does not recognize retired feature names or rewrite unknown data.
"""

FIELDS = frozenset({
    'score_id', 'seed', 'split', 'family', 'score_index', 'complexity', 'scenario',
    'page_count', 'intent', 'engraving_seed', 'continuity', 'input_plan_id',
    'composition', 'print_page_count', 'print_page_layout', 'state_display',
    'font_id', 'font_family', 'temporal_domain',
})


def validate_request_fields(request):
    if type(request) is not dict or set(request) - FIELDS:
        raise ValueError('COMPOSITION_REQUEST_FIELDS')
