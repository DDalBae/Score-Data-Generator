"""Closed instrumental context for the common material/Cell planner.

No event producer, rendered cache or per-family composition engine lives here.
The portable reader also uses these selected domains before checking real events.
"""
POLICY = 'instrumental-section-strategy-v1'
ALGORITHM = 'section-contextual-owned-plan'
VOICES = 'bounded-instrumental-voices-v1'
STRATEGIES = ('functional', 'line_first', 'sonority_process_first')


def check_selection(value):
    selected = value.get('instrumental_polyphony', False)
    if type(selected) is not bool:
        raise ValueError('INSTRUMENTAL_POLYPHONY_BOOL')
    pattern = value.get('section_strategy_pattern')
    if value.get('strategy') == 'section_sequence':
        if (type(pattern) is not list or not 2 <= len(pattern) <= 8
                or any(type(s) is not str or s not in STRATEGIES for s in pattern) or len(set(pattern)) < 2):
            raise ValueError('INSTRUMENTAL_SECTION_STRATEGY_PATTERN')
    elif pattern is not None:
        raise ValueError('INSTRUMENTAL_SECTION_DUAL_AUTHORITY')


def section_authorities(selection, count):
    """Resolve the declared cycle on actual sections before event allocation."""
    pattern = selection.get('section_strategy_pattern', [selection['strategy']])
    result = tuple(pattern[index % len(pattern)] for index in range(count))
    if selection['strategy'] == 'section_sequence' and len(set(result)) < 2:
        raise ValueError('INSTRUMENTAL_SECTION_TRANSITION_NOT_REALIZED')
    return result
