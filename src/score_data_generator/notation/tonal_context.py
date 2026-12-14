"""Explicit bounded tonal sections; key_changes remains the sole value owner."""
POLICY = 'tonal-sections-v1'


def normalize_policy(value):
    if type(value) is dict and value.get('policy_id') in ('tonal-sections-v2','tonal-sections-v3'):
        from .modulation import normalize
        return normalize(value)
    if type(value) is not dict or value != {'policy_id': POLICY}:
        raise ValueError('TONAL_CONTEXT_POLICY_FIELDS')
    return {'policy_id': POLICY}


def selected(grammar):
    value = grammar.get('tonal_context') if type(grammar) is dict else getattr(grammar, 'tonal_context', None)
    if value is None:
        return False
    if type(value) is dict:
        normalize_policy(value)
    elif getattr(value, 'policy_id', None) not in {POLICY, 'tonal-sections-v2','tonal-sections-v3'}:
        raise ValueError('TONAL_CONTEXT_POLICY_FIELDS')
    return True


def _get(value, key, default=None):
    return value.get(key, default) if type(value) is dict else getattr(value, key, default)


def extended(grammar):
    return _get(_get(grammar, 'tonal_context', {}), 'policy_id') in ('tonal-sections-v2','tonal-sections-v3')


def validate_route(grammar, initial_fifths, measure_count):
    if not selected(grammar):
        return
    wide = extended(grammar); limit = 7 if wide else 4
    if type(initial_fifths) is not int or not -limit <= initial_fifths <= limit or type(measure_count) is not int or (not 4 <= measure_count <= 128 if wide else measure_count != 8):
        raise ValueError('TONAL_CONTEXT_FRAME_BOUND')
    mode, minor = _get(grammar, 'mode', 'major'), _get(grammar, 'minor_policy', 'natural')
    if (mode not in {'major', 'minor'} or minor not in {'natural', 'harmonic', 'melodic'}
            or mode == 'major' and minor != 'natural'):
        raise ValueError('TONAL_CONTEXT_INITIAL_MODE')
    changes = _get(grammar, 'key_changes', ())
    if type(changes) not in (tuple, list) or len(changes) > (16 if wide else 3):
        raise ValueError('TONAL_CONTEXT_CHANGE_BOUND')
    previous = 1
    for change in changes:
        number, fifths = _get(change, 'measure_index'), _get(change, 'concert_fifths')
        if (type(number) is not int or not previous < number <= (measure_count if wide else 8)
                or type(fifths) is not int or not -limit <= fifths <= limit
                or _get(change, 'mode', mode) not in {'major', 'minor'}
                or _get(change, 'minor_policy', minor) not in {'natural', 'harmonic', 'melodic'}
                or _get(change, 'mode', mode) == 'major' and _get(change, 'minor_policy', minor) != 'natural'):
            raise ValueError('TONAL_CONTEXT_CHANGE_VALUE_OR_ORDER')
        previous = number


def grammar_scope(grammar, *, family=None, meter=None, measures=None, fifths=None):
    if not selected(grammar):
        return
    validate_route(grammar, 0 if fifths is None else fifths, 8 if measures is None else measures)
    from .sectional_form import selected_v2
    from .metric_rhythm import pickup_selected, validate_pickup_context
    form = selected_v2(grammar)
    pickup = pickup_selected(grammar)
    if pickup:
        validate_pickup_context(grammar, meter=meter, measure_count=measures)
    if (_get(grammar, 'pickup_duration') is not None and not pickup or _get(grammar, 'midbar_clef', False)
            or _get(grammar, 'rhythm_targets', ())
            or any(_get(grammar, k) is not None for k in ('mixed_tuplet', 'nested_tuplet'))
            or _get(grammar, 'tuplet_presentation') is not None and not form):
        raise ValueError('TONAL_CONTEXT_GRAMMAR_SCOPE')
    if family is not None and family not in {'piano_grand_staff', 'ensemble_score_bounded'}:
        raise ValueError('TONAL_CONTEXT_FAMILY_SCOPE')
    if meter is not None:
        from .meter_timeline import GROUPED_METERS
        if tuple(meter) not in GROUPED_METERS:
            raise ValueError('TONAL_CONTEXT_METER_SCOPE')


def check_context(family, intent):
    grammar = intent.get('grammar')
    if not selected(grammar):
        return
    grammar_scope(grammar, family=family, meter=(intent['meter_count'], intent['meter_unit']), measures=intent['measure_count'], fifths=intent['concert_fifths'])
    from .sectional_form import selected_v2
    form = selected_v2(grammar)
    from .rule_music import instrumental_route
    rule_route = instrumental_route(intent, family)
    rule_tab = rule_route is not None and rule_route.logical_family == 'fretted_guitar'
    if extended(grammar):
        if intent.get('harmony', {}).get('policy_id') != 'structured-harmony-timeline-v1' or 'harmony_bass' in intent:
            raise ValueError('MODULATION_TIMELINE_SINGLE_AUTHORITY')
        if intent['measure_count'] != 8 and (not form):
            raise ValueError('MODULATION_LENGTH_REQUIRES_SECTION_FORM_V2')
    if intent.get('composition', {}).get('policy_id') != 'composable-music-v1' or any((k in intent for k in (*(() if rule_tab else ('tablature',)), 'rhythm_section', 'ensemble_interaction'))):
        raise ValueError('TONAL_CONTEXT_COMPOSABLE_SCOPE')
    if family == 'piano_grand_staff':
        continuity = grammar.get('continuity', {})
        if continuity.get('policy_id') != 'role-aware-phrase-continuity-v3' or continuity.get('register_radius') != 12 or (intent.get('voicing', {}).get('policy_id') not in {'spelled-four-note-voicing-v1', 'constrained-spelled-voicing-v2'} and (not ('score_variation' in intent and 'voicing' not in intent and (intent.get('polyphony', {}).get('policy_id') in {'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'})))) or (intent.get('polyphony', {}).get('policy_id') not in {'grouped-piano-accompaniment-v2', *({'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} if 'score_variation' in intent else set())}) or ('piano_layout' in intent):
            raise ValueError('TONAL_CONTEXT_PIANO_COMPONENTS')
        if grammar.get('state_context', {}).get('ties') and (not form):
            raise ValueError('TONAL_CONTEXT_C1_TIE_NOT_IMPLEMENTED')
    elif 'part_rhythm_plan' not in grammar and (not (form and 'metric_rhythm' in grammar)) or 'instrumentation' not in intent:
        raise ValueError('TONAL_CONTEXT_INSTRUMENTAL_COMPONENTS')


def common_spelled_pitches(before, after):
    """Exact neutral (written MIDI, diatonic, alter, sounding MIDI) intersection.

    Callers independently construct each actual directional scale/range domain.
    Enharmonic equality alone is insufficient for a leaf tie.
    """
    left, right = tuple(before), tuple(after)
    if any(type(p) is not tuple or len(p) != 4 or any(type(n) is not int for n in p) for p in (*left, *right)):
        raise ValueError('TONAL_CONTEXT_TIE_PITCH_TUPLE')
    return tuple(sorted(set(left) & set(right)))
