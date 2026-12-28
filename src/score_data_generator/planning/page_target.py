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


def adaptive_piano_target(score, page, prior, budgets):
    """Refine an automatic target after the voice and pulse plan is known.

    Four independent layers may need more horizontal room *and* fewer
    systems than the two-staff body estimate. Keep explicit page requests
    and candidate maps with the caller. Return only a planning estimate;
    measured margins, envelopes and minimum spacing remain mandatory.
    """
    if (score.family != 'piano_grand_staff' or 'adaptive_staff_gap' not in page
            or page.get('systems_per_page') or page.get('exact_breaks')
            or score.measure_repeats is not None or score.view_projection is not None):
        return None
    from collections import defaultdict
    from score_data_generator.core.page_layout import body_system_estimate

    layers = defaultdict(set)
    for event in score.events:
        if event.notes:
            layers[event.semantic_staff_id].add(event.voice_id)
    if len(layers) != 2 or not any(len(ids) > 1 for ids in layers.values()):
        return None

    systems = max(1, body_system_estimate(2, page_format=page['page_format'], polyphony=True)
                  - sum(len(ids) > 1 for ids in layers.values()))
    return _pressure_target(score, page, prior, budgets, systems, 5)


def _ledger_grace_bars(score, readings):
    """Find short, unmetered inserts sharing a ledger with the preceding attack.

    The attack grid has no column for these notes. The measure remains
    intact and both the principal and the grace must keep their own ink.
    """
    groups = [g for g in getattr(score, 'grace_groups', ())
              if g.placement == 'before' and hasattr(g.notes[0], 'written_pitch')]
    if not groups:
        return set()
    from dataclasses import asdict
    from score_data_generator.core.notation import active_state
    from score_data_generator.geometry.pitch_alignment import expected_staff_step
    from score_data_generator.geometry.ledger_alignment import ledger_steps

    def levels(note, event):
        staff = event.display_staff_id
        if staff in readings:
            shape, line = readings[staff]
            line = int(line)
        else:
            state = active_state(score, staff, event.measure_index, event.onset)
            shape, line = state.clef_shape, state.clef_line
        if shape not in ('C', 'F', 'G'):
            return ()
        context = dict(clef_shape=shape, clef_line=line, written_pitch_is_display_pitch=True)
        return ledger_steps(expected_staff_step(asdict(note.written_pitch), context))

    by_end = {}
    anchors = {g.anchor_event_id: g for g in groups}
    focused = set()
    for event in score.events:
        by_end[event.voice_id, event.measure_index, event.onset + event.duration] = event
    for event in score.events:
        group = anchors.get(event.event_id)
        if group is None:
            continue
        previous = by_end.get((event.voice_id, event.measure_index, event.onset))
        if previous is None or previous.display_staff_id != event.display_staff_id:
            continue
        first = set(levels(group.notes[0], event))
        if first and any(first.intersection(levels(n, previous)) for n in previous.notes
                         if hasattr(n, 'written_pitch')):
            focused.add(event.measure_index)
    return focused


def adaptive_ensemble_target(score, page, prior, budgets, *, readings=None):
    """Use the actual combined onset grid for an unpaginated ensemble.

    A bar count alone cannot distinguish four parts in unison from
    interleaved short notes, rests and tuplets on separate staves.
    """
    if (score.family != 'ensemble_score_bounded' or len(score.staves) < 3
            or page.get('systems_per_page') or page.get('exact_breaks')
            or score.measure_repeats is not None or score.view_projection is not None):
        return None
    from score_data_generator.core.page_layout import body_system_estimate

    # Three single-voice staves can fill the four lines already estimated
    # for A4. Reserve an extra lane for larger groups or polyphonic parts.
    systems = body_system_estimate(len(score.staves), page_format=page['page_format'])
    if len(score.staves) > 3 or len(score.voices) > len(score.staves):
        systems = max(1, systems - 1)
    return _pressure_target(score, page, prior, budgets, systems, 2,
                            protected=_ledger_grace_bars(score, readings or {}))


def _pressure_target(score, page, prior, budgets, systems, column_mm, *, protected=()):
    from score_data_generator.core.notation_packing import measure_pressures

    width = (210 if page['page_format'] == 'A4_portrait' else 297) - 2*page['margin_mm']
    cells = max(1, width // column_mm)
    weights = measure_pressures(score, tuplet_labels=True)
    cost = sum(weights.values())
    bars = len(score.measures)
    lines = min(bars, max(ceil(bars/6), ceil(cost / (12*cells))))
    target = ceil(lines / systems)
    limit = min(16, bars, budgets['max_pages_per_parent'], budgets['max_clean_pages'])
    pages = max(prior, min(limit, target))
    if pages == prior:
        return None
    # A partial last page must not turn a total of four required lines
    # into six short ones. Include taller and shorter alternatives as usual.
    preferred = (min(systems, ceil(lines / pages))
                 if score.family == 'ensemble_score_bounded' else systems)
    rows = _candidates(bars, pages, preferred)
    estimate = dict(primary_pages=pages, body_estimate=prior, pressure_units=cost,
                preferred_columns=cells, preferred_systems=preferred, line_estimate=lines,
                unconstrained_pages=target, page_limit=limit)
    balanced = _balanced_candidates(score, rows, weights)
    if protected:
        estimate['ledger_grace_measures'] = sorted(protected)
        first = balanced[0]
        alternative = _reserve_columns(first, weights, protected, 12*cells)
        if alternative != first:
            # Replace the horizontal split only. Keep the other vertical
            # choices and do not retry the same crowded line on failure.
            balanced = [alternative, *[x for x in balanced[1:] if x != alternative]]
    return estimate, balanced


def _reserve_columns(pages, weights, protected, preferred):
    from score_data_generator.notation.packing import balanced_token_lines

    cursor, limit, spills = 1, 0, False
    for page in pages:
        for size in page:
            bars = range(cursor, cursor + size)
            load = sum(weights[n] for n in bars)
            limit = max(limit, load)
            if load > preferred and not protected.isdisjoint(bars):
                spills = True
            cursor += size
    if not spills:
        return pages

    tokens = tuple((n,) for n in range(1, cursor))
    lines = balanced_token_lines(tokens, weights, sum(map(len, pages)),
                                 overflow=(protected, preferred, limit))
    sizes = iter(map(len, lines))
    return [[next(sizes) for _ in page] for page in pages]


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
    from score_data_generator.core.notation_packing import measure_pressures
    return _balanced_candidates(score, rows, measure_pressures(score, tuplet_labels=True))


def _balanced_candidates(score, rows, weights):
    from score_data_generator.notation.packing import balanced_token_lines
    first = rows[0]
    systems = sum(map(len, first))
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
    options = [replacement, *[row for row in rows if row != replacement]]
    # A better horizontal partition must not evict the only short layout.
    # Keep the original first choice as fallback, then reserve a slot for
    # reducing the number of systems if the taller alternatives overflow.
    if len(options) > 4 and getattr(score, 'family', None) == 'piano_grand_staff':
        heights = [max(map(len, option)) for option in options]
        shortest = heights.index(min(heights))
        if shortest >= 4:
            options[3] = options[shortest]
    return options[:4]


def view_pressure_candidates(score, view):
    """Rank automatic, uncompressed part layouts using only the visible player.

    Projecting each Score merely to count columns would run the source
    validators again. Staff ownership is enough for this estimate. Leave
    condensed systems, overlays and compressed tokens to their own owners.
    """
    from score_data_generator.core.notation_packing import measure_pressures
    rows = view['page_layout']['document_context']['candidates']
    number = view.get('part_index')
    if (not number or score.view_projection is not None or score.measure_repeats is not None
            or view.get('compress_rests') or view.get('cue_overlay') or view.get('ossia_display')
            or view.get('kind') or view.get('repeat_expanded_control')):
        return rows
    tab = view.get('notation_representation') == 'tablature'
    weights = measure_pressures(score, part_id=score.parts[number-1].part_id, tablature=tab,
                                tuplet_labels=True)
    # Retain the source-level line limits. A derived TAB has exterior stem
    # lanes on both sides and a different system estimate from its staff.
    # Prefer a complete page without stretching a handful of beat columns
    # to an entire line. Fit still has to qualify every printed page.
    pages = len(rows[0])
    if tab:
        from score_data_generator.core.page_layout import body_system_estimate
        limit = body_system_estimate(1, tablature=True,
            page_format=view['page_layout']['page_format'])
    else:
        limit = max(len(p) for p in rows[0])
    columns = 18  # preferred density only, in the 12-unit column cost
    target = min(limit, max(5, ceil(sum(weights.values())/(12*columns*pages))))
    choices = _candidates(len(score.measures), pages, target)
    balanced = _balanced_candidates(score, choices, weights)
    # A supplied exact order never comes here. Keep the previous automatic
    # partition available if the compact candidate is too crowded.
    result = []
    for row in (balanced[0], rows[0], *balanced[1:], *rows[1:]):
        if row not in result:
            result.append(row)
            if len(result) == 4:
                break
    return result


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
        elif view == 'compact_satb':
            # SATB has two physical staves in the condensed view. Counting
            # a single part here previously exhausted all fits at 6–8 systems.
            staves = 2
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
