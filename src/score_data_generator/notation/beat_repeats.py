"""Portable request vocabulary for one previous beat within the same measure."""

POLICY = "previous-beat-repeat-v1"
ALGORITHM = "source-complete-native-previous-beat-repeat-v1"
PRINT = "native_previous_beat_repeat"
SOURCE_CELLS = frozenset({"quarter_note", "eighth_rest_note"})
V2_POLICY = "previous-beat-repeat-v2"
V2_ALGORITHM = "source-complete-metric-group-beat-chain-v2"


def selected_v2(value):
    return isinstance(value, dict) and value.get("policy_id") == V2_POLICY


def metric_intervals(meter, measure_count, number, groups=None):
    """The common meter owner determines the repeat unit, never glyph width."""
    from .meter_timeline import group_intervals
    if (tuple(meter) not in {(2, 4), (3, 4), (4, 4), (6, 8)}
            or type(measure_count) is not int or not 4 <= measure_count <= 32
            or type(number) is not int or not 1 <= number <= measure_count):
        raise ValueError("BEAT_REPEAT_V2_METRIC_SCOPE")
    expected = (3, 3) if tuple(meter) == (6, 8) else (1,) * meter[0]
    if groups is not None and tuple(groups) != expected:
        raise ValueError("BEAT_REPEAT_V2_METRIC_GROUPS")
    return group_intervals(tuple(meter), expected)


def _normalize_v2(value, measure_count):
    from fractions import Fraction
    if (set(value) != {"policy_id", "part_id", "voice_id", "targets"}
            or type(value['part_id']) is not str or type(value['voice_id']) is not str
            or not value['part_id'] or not value['voice_id']
            or type(value['targets']) is not list or not 1 <= len(value['targets']) <= 64
            or measure_count is not None and not 4 <= measure_count <= 32):
        raise ValueError("BEAT_REPEAT_V2_FIELDS")
    seen = {}; result = []
    for row in value['targets']:
        if (type(row) is not dict or set(row) != {'measure_index', 'beat_index', 'prototype'}
                or type(row['measure_index']) is not int or not 1 <= row['measure_index'] <= (measure_count or 32)
                or type(row['beat_index']) is not int or not 2 <= row['beat_index'] <= 4
                or type(row['prototype']) is not list or not 1 <= len(row['prototype']) <= 8):
            raise ValueError('BEAT_REPEAT_V2_TARGET')
        for event in row['prototype']:
            if (type(event) is not dict or set(event) != {'kind', 'base', 'dots'}
                    or event['kind'] not in {'note', 'rest'} or type(event['base']) is not int
                    or event['base'] not in {1, 2, 4, 8, 16} or type(event['dots']) is not int
                    or not 0 <= event['dots'] <= 2):
                raise ValueError('BEAT_REPEAT_V2_PROTOTYPE')
        if (not any(e['kind'] == 'note' for e in row['prototype'])
                or sum((Fraction(2 - Fraction(1, 2 ** e['dots']), e['base']) for e in row['prototype']), Fraction())
                    not in {Fraction(1, 4), Fraction(3, 8)}):
            raise ValueError('BEAT_REPEAT_V2_PROTOTYPE_DURATION')
        key = row['measure_index'], row['beat_index']
        if seen and key <= max(seen):
            raise ValueError('BEAT_REPEAT_V2_ORDER_OR_DUPLICATE')
        previous = seen.get((key[0], key[1] - 1))
        if previous is not None and previous['prototype'] != row['prototype']:
            raise ValueError('BEAT_REPEAT_V2_CHAIN_PROTOTYPE')
        seen[key] = row
        result.append({**row, 'prototype': [dict(e) for e in row['prototype']]})
    return {**value, 'targets': result}


def group_plan(policy, intervals, number):
    """Compile prototype and immediate-antecedent slots before events exist."""
    from fractions import Fraction
    rows = [r for r in policy['targets'] if r['measure_index'] == number]
    result = {}
    for row in rows:
        beat = row['beat_index']
        if beat > len(intervals):
            raise ValueError('BEAT_REPEAT_V2_GROUP_INDEX')
        total = sum((Fraction(2 - Fraction(1, 2 ** e['dots']), e['base']) for e in row['prototype']), Fraction())
        if any(b-a != total for a,b in intervals[beat-2:beat]):
            raise ValueError('BEAT_REPEAT_V2_METRIC_DURATION')
        root = beat - 1
        while root in result and result[root]['antecedent'] is not None:
            root = result[root]['antecedent']
        result.setdefault(beat-1, {'prototype': row['prototype'], 'antecedent': None, 'root': root})
        result[beat] = {'prototype': row['prototype'], 'antecedent': beat-1, 'root': root}
    return result


def check_context(family, intent):
    policy = normalize_policy(intent['beat_repeats'], intent['measure_count'])
    if not selected_v2(policy):
        raise ValueError('BEAT_REPEAT_V2_REQUIRED')
    grammar = intent.get('grammar', {})
    controlled = 'score_variation' in intent and family == 'ensemble_score_bounded' and ('section_form' in grammar)
    if family not in {'lead_sheet', 'ensemble_score_bounded'} or intent.get('composition', {}).get('policy_id') != 'composable-music-v1' or (not grammar) or (grammar.get('pickup_duration') is not None) or (intent['navigation'] != 'none') or (intent['register_profile'] != 'normal') or (intent['rest_plan'] != 'none') or any((k in intent for k in ('polyphony', 'piano_layout', 'tablature', 'rhythm_section', 'ensemble_interaction', 'harmony_bass', 'harmony_response', 'repedal'))) or any((k in grammar for k in ('continuity', 'mixed_tuplet', 'nested_tuplet', *(() if controlled else ('metric_rhythm',))))):
        raise ValueError('BEAT_REPEAT_V2_CONTEXT')
    if family == 'lead_sheet':
        if intent['part_count'] != 1 or policy['part_id'] != 'part_1' or policy['voice_id'] != 'voice_1_1':
            raise ValueError('BEAT_REPEAT_V2_LEAD_OWNER')
    else:
        parts = intent.get('instrumentation', {}).get('parts', [])
        if [p['instrument_id'] for p in parts] != ['flute', 'clarinet_bb', 'cello'] or policy['part_id'] != parts[1]['part_id'] or policy['voice_id'] != 'voice_2_1' or ('part_rhythm_plan' not in grammar and (not (controlled and 'metric_rhythm' in grammar))):
            raise ValueError('BEAT_REPEAT_V2_INSTRUMENT_OWNER')
    for number in sorted({r['measure_index'] for r in policy['targets']}):
        meter = (intent['meter_count'], intent['meter_unit'])
        timeline = grammar.get('meter_timeline')
        groups = grammar.get('beat_groups')
        if timeline:
            from .meter_timeline import metric_context
            ctx = metric_context(timeline, meter, groups, intent['measure_count'], section_form=grammar.get('section_form'))[number - 1]
            meter, groups = (ctx.meter, ctx.beat_groups)
        group_plan(policy, metric_intervals(meter, intent['measure_count'], number, groups), number)
        if controlled:
            if tuple(meter) != (6, 8) or any((w['voice_id'] == policy['voice_id'] and w['measure_index'] == number for w in grammar['metric_rhythm']['windows'])):
                raise ValueError('SCORE_VARIATION_BEAT_CHAIN_WINDOW_CONFLICT')
    if 'notation' in intent:
        from .composable_expressions import check_selection
        check_selection(intent['notation'], measure_count=intent['measure_count'])


def normalize_policy(value, measure_count=None):
    if selected_v2(value):
        return _normalize_v2(value, measure_count)
    if type(value) is not dict or set(value) != {"policy_id", "targets"} or value["policy_id"] != POLICY:
        raise ValueError("BEAT_REPEAT_POLICY")
    targets = value["targets"]
    if type(targets) is not list or not 1 <= len(targets) <= 4:
        raise ValueError("BEAT_REPEAT_TARGETS")
    result = []
    for target in targets:
        if (type(target) is not dict or set(target) != {"measure_index", "beat_index", "source_cell"}
                or type(target["measure_index"]) is not int or type(target["beat_index"]) is not int
                or not 2 <= target["measure_index"]
                or measure_count is not None and target["measure_index"] >= measure_count
                or not 2 <= target["beat_index"] <= 4
                or type(target["source_cell"]) is not str or target["source_cell"] not in SOURCE_CELLS):
            raise ValueError("BEAT_REPEAT_TARGETS")
        result.append((target["measure_index"], target["beat_index"]))
    if result != sorted(set(result)) or any(m1 == m2 and b2 <= b1 + 1
            for (m1, b1), (m2, b2) in zip(result, result[1:])):
        raise ValueError("BEAT_REPEAT_OVERLAP_OR_CHAIN")
    return {"policy_id": POLICY, "targets": [dict(target) for target in targets]}


def displayed_repeats(source, engraving=None):
    from .repeat_display import print_expanded
    return () if print_expanded(engraving) else tuple(source.get('beat_repeats', {}).get('repeats', ()))


def represented_event_ids(source, engraving=None):
    """Return only events printed by a native beat-repeat carrier."""
    return frozenset(event_id for row in displayed_repeats(source, engraving)
        for event_id in row["target_event_ids"])
