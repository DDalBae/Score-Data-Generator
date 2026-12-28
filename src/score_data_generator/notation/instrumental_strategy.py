"""Closed instrumental context for the common material/Cell planner.

No event producer, rendered cache or per-family composition engine lives here.
The portable reader also uses these selected domains before checking real events.
"""
POLICY = 'instrumental-section-strategy-v1'
ALGORITHM = 'section-contextual-owned-plan'
VOICES = 'bounded-instrumental-voices-v1'
STRATEGIES = ('functional', 'line_first', 'sonority_process_first')


def measure_limit(strategy, independent):
    """Only the independent linear planner can distribute a longer line.

    The 32-bar ceiling per section and all event/page limits still apply.
    """
    return 48 if independent and strategy == 'line_first' else 32


def print_page_limit(selection, family, measure_count):
    """Long independent ensemble lines can use the full v3 document size."""
    if (family == 'ensemble_score_bounded' and selection.get('policy_id') == POLICY
            and 32 < measure_count <= frame_limit(selection)):
        return 16
    return 8


def frame_limit(selection):
    return measure_limit(selection.get('strategy'), selection.get('development_scope') == 'independent')


def sample_organization(address, bars, mode, seed, *, lead_sheet=False):
    """Condition one section at a time; a lead sheet needs a reachable chord row."""
    from .selection_law import draw, laws_for
    count = min(8, bars // 2)
    result = []
    for i, law in enumerate(laws_for(mode, seed, 'section_organization', range(count))):
        domain = STRATEGIES
        if i == 1:
            domain = (('functional',) if lead_sheet and result[0] != 'functional'
                      else tuple(s for s in STRATEGIES if s != result[0]))
        # Contextual writing can prolong an authority without making the
        # entire piece alternate between a fixed pair. Free has no such bias.
        result.append(draw(law, [*address, i, tuple(result)], domain,
                           costs=[result.count(s) + 2 * (result[-2:] == [s, s]) for s in domain]))
    return result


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
