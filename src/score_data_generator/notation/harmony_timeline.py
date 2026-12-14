"""Explicit recipe references in musical time; no event or rendering owner."""
from copy import deepcopy
from fractions import Fraction
import re

POLICY = 'structured-harmony-timeline-v1'


def selected(value):
    return (value.get('policy_id') if type(value) is dict else getattr(value, 'policy_id', None)) == POLICY


def rational(value, *, positive=False):
    if (type(value) is not list or len(value) != 2 or any(type(n) is not int for n in value)
            or not 1 <= value[1] <= 4096 or not 0 <= value[0] <= 131072):
        raise ValueError('HARMONY_TIMELINE_FRACTION')
    result = Fraction(*value)
    if list((result.numerator, result.denominator)) != value or positive and result <= 0:
        raise ValueError('HARMONY_TIMELINE_CANONICAL_FRACTION')
    return result


def normalize(value):
    from .structured_harmony import normalize_recipe, EXTENSIONS_POLICY, recipe_tones, SUFFIXES
    fields = {'policy_id', 'symbols', 'events', 'display', 'suffix_convention', 'slash_bass'}
    if (type(value) is not dict or set(value) - fields or not selected(value)
            or type(value.get('symbols')) is not list or not 1 <= len(value['symbols']) <= 32
            or type(value.get('events')) is not list or not 1 <= len(value['events']) <= 256
            or value.get('slash_bass', False) is not False
            or type(value.get('display', True)) is not bool
            or value.get('suffix_convention', 'letters') not in SUFFIXES):
        raise ValueError('HARMONY_TIMELINE_FIELDS_OR_CAP')
    symbols = [normalize_recipe(s, policy_id=EXTENSIONS_POLICY) for s in value['symbols']]
    seen, previous = set(), (0, Fraction(0))
    for row in value['events']:
        if (type(row) is not dict or set(row) != {'event_id', 'measure_index', 'onset', 'duration',
                'root_degree', 'root_alter', 'recipe_ref', 'bass'}
                or type(row['event_id']) is not str or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}', row['event_id']) is None
                or row['event_id'] in seen or type(row['measure_index']) is not int or not 1 <= row['measure_index'] <= 128
                or type(row['root_degree']) is not int or not 1 <= row['root_degree'] <= 7
                or type(row['root_alter']) is not int or not -2 <= row['root_alter'] <= 2
                or type(row['recipe_ref']) is not int or not 0 <= row['recipe_ref'] < len(symbols)):
            raise ValueError('HARMONY_TIMELINE_EVENT')
        start = rational(row['onset']); rational(row['duration'], positive=True)
        key = row['measure_index'], start
        if key <= previous:
            raise ValueError('HARMONY_TIMELINE_ORDER')
        previous = key; seen.add(row['event_id'])
        recipe = symbols[row['recipe_ref']]; bass = row['bass']
        if recipe['kind'] == 'no_chord':
            if bass is not None or row['root_degree'] != 1 or row['root_alter'] != 0:
                raise ValueError('HARMONY_TIMELINE_NC_AUTHORITY')
        elif (type(bass) is not dict or set(bass) not in ({'degree', 'octave'}, {'degree', 'octave_policy'})
                or type(bass['degree']) is not int or bass['degree'] not in dict(recipe_tones(recipe, policy_id=EXTENSIONS_POLICY))
                or ('octave' in bass and (type(bass['octave']) is not int or not 1 <= bass['octave'] <= 5))
                or ('octave_policy' in bass and bass['octave_policy'] != 'phrase-register-bass-v1')):
            raise ValueError('HARMONY_TIMELINE_STRUCTURAL_BASS')
    return {'policy_id': POLICY, 'symbols': symbols, 'events': deepcopy(value['events']),
        'display': value.get('display', True), 'suffix_convention': value.get('suffix_convention', 'letters'), 'slash_bass': False}


def validate_partition(value, durations):
    row = normalize(value)
    if any(e['measure_index'] not in durations for e in row['events']):
        raise ValueError('HARMONY_TIMELINE_OUTSIDE_SCORE')
    for number, duration in durations.items():
        cursor = Fraction(0)
        for event in (e for e in row['events'] if e['measure_index'] == number):
            if rational(event['onset']) != cursor:
                raise ValueError('HARMONY_TIMELINE_GAP_OR_OVERLAP')
            cursor += rational(event['duration'], positive=True)
        if cursor != duration:
            raise ValueError('HARMONY_TIMELINE_MEASURE_CLOSURE')
    return row


def recipe_index(value, index):
    return value['events'][index]['recipe_ref'] if selected(value) else index % len(value['symbols'])


def structural_pitch(value, index, harmony):
    """Explicit structural bass octave, independent of incidental passing notes."""
    if not selected(value):
        return None
    bass = value['events'][index]['bass']
    if bass is None or 'octave_policy' in bass:
        return None
    from .voicing import pitch
    return pitch(harmony.bass_step or harmony.root_step, bass['octave'],
        harmony.bass_alter if harmony.bass_step else harmony.root_alter)
