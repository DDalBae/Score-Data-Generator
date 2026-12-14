"""A bounded existing ottava display over a planned common expression source."""
from copy import deepcopy

POLICY = 'planned-expression-ottava-v1'


def selected(value):
    return type(value) is dict and value.get('combination_policy') == {'policy_id': POLICY}


def expression_targets(value):
    return [t for t in value['targets'] if not t.startswith('ottava:')] if selected(value) else value['targets']


def check_selection(value, *, measure_count=64):
    from .expression_plan import normalize_plan
    if (not selected(value) or set(value) - {'policy', 'policy_id', 'targets', 'joints', 'spans',
            'fingering', 'attachments', 'combination_policy', 'expression_plan'}
            or value.get('policy', value.get('policy_id')) != 'common-pitched-notation-v1'
            or value.get('joints', []) or value.get('fingering') is not None or value.get('attachments')
            or type(value.get('targets')) is not list or any(type(t) is not str for t in value['targets'])
            or len(value['targets']) != len(set(value['targets']))
            or type(value.get('spans')) is not list or len(value['spans']) != 1
            or set(t for t in value['targets'] if t.startswith('ottava:')) != {'ottava:up'}):
        raise ValueError('PLANNED_OTTAVA_SELECTION')
    span = value['spans'][0]
    if (type(span) is not dict or span.get('target') != 'ottava:up'
            or set(span) - {'target', 'start_measure', 'measure_span', 'direction', 'label', 'auxiliary_upper', 'auxiliary_lower', 'endpoint_selection'}
            or type(span.get('start_measure')) is not int or not 1 <= span['start_measure'] <= min(16, measure_count)
            or type(span.get('measure_span')) is not int or not 1 <= span['measure_span'] <= 4
            or span['start_measure'] + span['measure_span'] > measure_count + 1
            or any(span.get(k) is not None for k in ('direction', 'label', 'auxiliary_upper', 'auxiliary_lower', 'endpoint_selection'))):
        raise ValueError('PLANNED_OTTAVA_RANGE')
    normalize_plan(value['expression_plan'], expression_targets(value), measure_count=measure_count)


def annotation(declaration):
    """Extract only the public explicit display selection, never automatic points."""
    if not selected(declaration):
        return None
    return {'policy': 'common-pitched-notation-v1', 'combination_policy': {'policy_id': POLICY},
        'targets': ['ottava:up'], 'spans': deepcopy(declaration['spans'])}


def merge(automatic, declaration):
    if declaration != annotation(declaration):
        raise ValueError('SCORE_VARIATION_DUPLICATE_NOTATION_AUTHORITY')
    result = {**automatic, 'combination_policy': deepcopy(declaration['combination_policy']),
        'targets': sorted([*automatic['targets'], *declaration['targets']]),
        'spans': deepcopy(declaration['spans'])}
    check_selection(result)
    # Closed portable wire defaults for this bounded span. The independent
    # reader must reconstruct them without importing the typed producer core.
    result['spans'] = [{k: s.get(k) for k in ('target', 'start_measure', 'measure_span',
        'direction', 'label', 'auxiliary_upper', 'auxiliary_lower')} for s in result['spans']]
    return result


def undisplaced_source(source):
    """Replay a verified display transform for pre-annotation musical owners.

    Actual display and exact membership remain independently checked. This is
    a temporary reader projection; the serialized source is never modified.
    """
    if not selected(source.get('musical_notation')):
        return source
    from score_data_generator.dataset.span_context import validate_source
    validate_source(source)
    offsets = {i: int(r['value']) for r in source['relations'] if r['kind'] == 'ottava' for i in r['event_ids']}
    result = deepcopy(source)
    for event in result['events']:
        for note in event['notes']:
            note['written_pitch']['octave'] += offsets.get(event['event_id'], 0)
    return result
