"""Explicit capability routes into existing families; no composer or execution.

Logical survey families are not wire family IDs. Eligibility describes legal
planner inputs, never a claim that a native product has been observed.
"""
from copy import deepcopy
from .capability_types import CapabilityPart, CapabilityRoute
from .instrument_registry import INSTRUMENTS

POLICY = 'capability-routing-v2'
MIXED_POLICY = 'mixed-ensemble-capability-v1'
MIXED_PARTS = {
    'mixed_chamber_six': (('flute', 'melody'), ('horn_f', 'support'),
        ('violin', 'support'), ('viola', 'support'), ('cello', 'bass'), ('snare', 'rhythm')),
    'mixed_chamber_eight': (('flute', 'melody'), ('clarinet_bb', 'support'),
        ('horn_f', 'support'), ('violin', 'support'), ('violin', 'support'),
        ('viola', 'support'), ('cello', 'bass'), ('snare', 'rhythm')),
}


# A custom wind pair can have two players of the same instrument. Keep
# eligibility separate from the independently checked names and ordinals.
NUMBERED_PART_FAMILIES = frozenset(('wind_string_trio', 'string_quartet', *MIXED_PARTS))


def policy_for(logical_family):
    """The two new explicit routes never widen a historical family."""
    return MIXED_POLICY if logical_family in MIXED_PARTS else POLICY


def mixed_selected(selection):
    if not isinstance(selection, dict):
        return False
    value = selection.get('policy', selection)
    return value.get('sampling', value).get('logical_family') in MIXED_PARTS


FAMILIES = ('grouped_piano', 'sustained_piano', 'solo_pitched_wind_brass',
    'wind_string_trio', 'string_quartet', 'fretted_guitar',
    'two_voice_drum_kit', 'pitched_marimba')
DEFAULT_PARTS = {
    'grouped_piano': (('piano', 'melody'),),
    'sustained_piano': (('piano', 'melody'),),
    'solo_pitched_wind_brass': (('clarinet_bb', 'melody'),),
    'wind_string_trio': (('flute', 'melody'), ('clarinet_bb', 'support'), ('cello', 'bass')),
    'string_quartet': (('violin', 'melody'), ('violin', 'support'), ('viola', 'support'), ('cello', 'bass')),
    'fretted_guitar': (('guitar', 'melody'),),
    'two_voice_drum_kit': (('drumset', 'rhythm'),),
    'pitched_marimba': (('marimba', 'melody'),),
}


def instrument_capabilities(instrument_id, role, part_id):
    import re
    if type(instrument_id) is not str or instrument_id not in INSTRUMENTS:
        raise ValueError('CAPABILITY_UNKNOWN_INSTRUMENT')
    if type(part_id) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,39}', part_id):
        raise ValueError('CAPABILITY_PART_ID')
    row = INSTRUMENTS[instrument_id]
    _, _, section, bounds, chromatic, diatonic, octave, clef = row
    if instrument_id == 'drumset':
        if role != 'rhythm':
            raise ValueError('CAPABILITY_UNPITCHED_ROLE')
    else:
        from .instrument_registry import valid_role
        if not valid_role(instrument_id, role):
            raise ValueError('INSTRUMENTATION_ROLE_OR_ID')
    from .instrument_profiles import resource_bounds
    resource = resource_bounds(instrument_id)
    written, sounding = (resource[:2], resource[2:]) if resource else (None, None)
    tags = {'typed_unpitched', 'rudiment', 'unpitched_technique'} if bounds is None else {
        'pitched', 'written_sounding', 'point_expression', 'pitched_span'}
    if instrument_id == 'drumset':
        tags.add('independent_kick')
    if section in ('woodwind', 'brass'):
        tags.update(('monophonic', 'breath', 'wind_gesture', 'wind_state'))
    if section == 'strings':
        tags.update(('bowing', 'pizz_arco', 'harmonic', 'double_stop'))
    if instrument_id == 'guitar':
        tags.update(('fretted', 'tab_view', 'string_resource', 'bend', 'harmonic', 'finger_label'))
    if instrument_id == 'piano':
        tags.update(('polyphonic', 'two_staves', 'hand', 'finger', 'pedal', 'piano_display'))
    if instrument_id == 'marimba':
        tags.update(('pitched_mallet', 'measured_roll'))
    return CapabilityPart(part_id, instrument_id, role, 'pitched' if bounds else 'unpitched',
        written, sounding, chromatic + 12 * octave, diatonic + 7 * octave, clef, tuple(sorted(tags)))


def resolve(selection):
    mixed = isinstance(selection, dict) and selection.get('policy_id') == MIXED_POLICY
    if (type(selection) is not dict or set(selection) - {'policy_id', 'logical_family', 'parts'}
            or selection.get('policy_id') not in (POLICY, MIXED_POLICY)
            or selection.get('logical_family') not in (MIXED_PARTS if mixed else FAMILIES)):
        raise ValueError('CAPABILITY_ROUTE_SELECTION')
    logical = selection['logical_family']
    defaults = MIXED_PARTS[logical] if mixed else DEFAULT_PARTS[logical]
    declared = selection.get('parts', [dict(part_id='part_'+str(i), instrument_id=n, role=r)
        for i, (n, r) in enumerate(defaults, 1)])
    if (type(declared) is not list or len(declared) != len(defaults)
            or any(type(p) is not dict or set(p) != {'part_id', 'instrument_id', 'role'} for p in declared)):
        raise ValueError('CAPABILITY_ROUTE_PARTS')
    parts = tuple(instrument_capabilities(p['instrument_id'], p['role'], p['part_id']) for p in declared)
    if len({p.part_id for p in parts}) != len(parts):
        raise ValueError('CAPABILITY_ROUTE_DUPLICATE_PART')
    instruments = tuple(p.instrument_id for p in parts)
    roles = tuple(p.role for p in parts)
    tags = [set(p.capabilities) for p in parts]
    if mixed:
        valid = tuple(zip(instruments, roles)) == defaults
    elif logical in ('grouped_piano', 'sustained_piano'):
        valid = instruments == ('piano',) and roles == ('melody',) and parts[0].part_id == 'part_1'
    elif logical == 'solo_pitched_wind_brass':
        valid = 'wind_state' in tags[0] and roles == ('melody',)
    elif logical == 'wind_string_trio':
        valid = ('wind_state' in tags[0] and 'wind_state' in tags[1]
                 and 'bowing' in tags[2] and roles == ('melody', 'support', 'bass'))
    elif logical == 'string_quartet':
        valid = all('bowing' in t for t in tags) and roles == ('melody', 'support', 'support', 'bass')
    elif logical == 'fretted_guitar':
        valid = 'fretted' in tags[0] and roles[0] in ('melody', 'block_chord', 'broken_chord')
    elif logical == 'pitched_marimba':
        valid = 'pitched_mallet' in tags[0] and roles == ('melody',)
    else:
        valid = instruments == ('drumset',) and roles == ('rhythm',) and parts[0].part_id == 'part_1'
    if not valid:
        raise ValueError('CAPABILITY_ROLE_OR_INSTRUMENT_MISMATCH')
    wire = ('piano_grand_staff' if logical.endswith('_piano') else
            'drumset' if logical == 'two_voice_drum_kit' else 'ensemble_score_bounded')
    views = ('standard', 'TAB') if logical == 'fretted_guitar' else (
        'full_score', 'original_parts') if len(parts) > 1 else ('full_score',)
    return CapabilityRoute(MIXED_POLICY if mixed else POLICY, logical, wire, parts, roles,
        ('D4', 'D5') if logical == 'sustained_piano' else ('D1', 'D2', 'D3', 'D4', 'D5'),
        (4, 8) if mixed else (8,), ((4, 4), (6, 8)), views)


def validate_skeleton(route, *, grade=None, measures=8, meter=(4, 4), rule_selection=None):
    from .rule_sampling import long_selected, validate_length
    from .tonal_grammar import selected as tonal_selected
    long_form = long_selected(rule_selection)
    meters = (*route.meters, (3, 4)) if tonal_selected(rule_selection) else route.meters
    if long_form:
        validate_length(rule_selection, measures)
    if (type(measures) is not int or not long_form and measures not in route.body_measures
            or not isinstance(meter, (tuple, list)) or any(type(v) is not int for v in meter)
            or tuple(meter) not in meters
            or grade is not None and grade not in route.grades):
        raise ValueError('CAPABILITY_ROUTE_METRIC_OR_GRADE_SCOPE')


def family_request(selection, music):
    """Route explicit music without consuming random state or overwriting locks."""
    route = resolve(selection)
    if type(music) is not dict:
        raise ValueError('CAPABILITY_ROUTE_MUSIC')
    result = deepcopy(music)
    if any(type(result.get(k, d)) is not list or not result.get(k, d)
           for k, d in (('measure_counts', [8]), ('meters', [[4, 4]]))):
        raise ValueError('CAPABILITY_ROUTE_METRIC_CHOICES')
    for n in result.get('measure_counts', [8]):
        for meter in result.get('meters', [[4, 4]]):
            validate_skeleton(route, measures=n, meter=meter, rule_selection=result.get('score_variation'))
    if route.wire_family == 'ensemble_score_bounded':
        from score_data_generator.core.instrumentation import normalize_instrumentation
        declared = {'policy_id': 'declarative-instruments-v1', 'preset': 'custom',
            'parts': [dict(part_id=p.part_id, instrument_id=p.instrument_id, role=p.role) for p in route.parts]}
        if 'instrumentation' in result:
            current = normalize_instrumentation(result['instrumentation'])
            if [(p['part_id'], p['instrument_id'], p['role']) for p in current['parts']] != [
                    (p.part_id, p.instrument_id, p.role) for p in route.parts]:
                raise ValueError('CAPABILITY_ROUTE_INSTRUMENT_AUTHORITY_CONFLICT')
        else:
            result['instrumentation'] = declared
        if result.get('part_counts', [len(route.parts)]) != [len(route.parts)]:
            raise ValueError('CAPABILITY_ROUTE_PART_COUNT_AUTHORITY_CONFLICT')
        result['part_counts'] = [len(route.parts)]
    if route.logical_family == 'two_voice_drum_kit' and 'instrumentation' in result:
        raise ValueError('CAPABILITY_KIT_TYPED_UNPITCHED_OWNER')
    return {'family': route.wire_family, 'count': 1, 'music': result}


def explain(selection):
    from score_data_generator.core.wire import json_value
    from score_data_generator.planning.capability_catalog import catalog
    route = resolve(selection)
    return {'status': 'SUPPORTED_ROUTE_NOT_PRODUCT_QUALIFICATION', 'route': json_value(route),
        'catalog': catalog(selection),
        'automatic_music': 'DECLARED_ONLY_UNTIL_SAMPLER_SELECTED', 'required_validation': 'NOT_RUN',
        'native_invocations': 0, 'limits': {
            'ossia_internal_state': 'UNSUPPORTED_COMBINATION',
            'ossia_below': 'SOURCE_ONLY_PRIOR_NC1', 'divisi_three_subgroups': 'SOURCE_ONLY_PRIOR_NC1',
            'physical_performer_range': 'NOT_CLAIMED', 'all_combinations': 'NOT_CLAIMED'}}
