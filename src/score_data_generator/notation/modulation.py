"""Closed modulation references; key_changes owns all tonal values."""
from copy import deepcopy
import re

POLICY = 'tonal-sections-v2'
ADVANCED_POLICY = 'tonal-sections-v3'
KINDS = {'common_chord_pivot', 'enharmonic_diminished_seventh'}


def normalize(value):
    if (type(value) is not dict or set(value) != {'policy_id', 'modulations'} or value['policy_id'] not in (POLICY,ADVANCED_POLICY)
            or type(value['modulations']) is not list or len(value['modulations']) > 16):
        raise ValueError('MODULATION_POLICY_FIELDS')
    seen = set(); last = 2
    advanced=value['policy_id']==ADVANCED_POLICY
    for row in value['modulations']:
        if (type(row) is not dict or set(row) != {'relation_id','kind','key_change_measure','before_harmony',
                'after_harmony','old_degree','new_degree','old_function','new_function','cadence'}
                or row['kind'] not in (KINDS|{'chromatic_pivot','direct','enharmonic_dominant_augmented_sixth'} if advanced else KINDS) or type(row['key_change_measure']) is not int
                or not last <= row['key_change_measure'] <= 128
                or type(row['cadence']) is not list or len(row['cadence']) != 2
                or any(type(n) is not int or not 1 <= n <= 7 for n in (row['old_degree'],row['new_degree']))
                or any(type(row[k]) is not str or re.fullmatch(r'(?:[ivIV]+(?:o7|7|maj7)?|Ger\+6)' if advanced else r'[ivIV]+(?:o7|7|maj7)?',row[k]) is None
                    for k in ('old_function','new_function'))):
            raise ValueError('MODULATION_RELATION_FIELDS')
        for ref in (row['relation_id'],row['before_harmony'],row['after_harmony'],*row['cadence']):
            if type(ref) is not str or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}',ref) is None:
                raise ValueError('MODULATION_REFERENCE')
        pivot=row['kind'] in ('common_chord_pivot','chromatic_pivot') if advanced else row['kind']=='common_chord_pivot'
        if row['relation_id'] in seen or pivot != (row['before_harmony']==row['after_harmony']):
            raise ValueError('MODULATION_ID_OR_REINTERPRETATION')
        seen.add(row['relation_id']); last=row['key_change_measure']
    return deepcopy(value)
