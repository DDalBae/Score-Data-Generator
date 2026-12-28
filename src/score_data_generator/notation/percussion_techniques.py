"""Explicit unpitched technique occurrences, separate from instrument identity."""
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
import re

POLICY = 'unpitched-technique-plan-v1'
# This is a declared local notation/preview convention, not a universal drum map.
VARIANTS = MappingProxyType({'ghost':(0,'normal','ghost',38),
    'rimshot':(0,'x','rimshot',38), 'cross_stick':(0,'x','cross_stick',37)})
LEGENDS = MappingProxyType({'ghost':'ghost', 'rimshot':'rimshot', 'cross_stick':'cross-stick'})


@dataclass(frozen=True, slots=True)
class HitTechnique:
    id: str
    measure_index: int
    voice_id: str
    instrument_id: str
    attack_index: int
    technique: str


@dataclass(frozen=True, slots=True)
class HitTechniquePlan:
    policy_id: str
    occurrences: tuple[HitTechnique, ...]


def normalize(value):
    if type(value) is not dict or set(value) != {'policy_id','occurrences'} or value['policy_id'] != POLICY:
        raise ValueError('PERCUSSION_TECHNIQUE_PLAN_FIELDS')
    rows = value['occurrences']
    if type(rows) is not list or not 1 <= len(rows) <= 16:
        raise ValueError('PERCUSSION_TECHNIQUE_PLAN_BOUND')
    seen, names = set(), set()
    for row in rows:
        if (type(row) is not dict or set(row) != {'id','measure_index','voice_id','instrument_id','attack_index','technique'}
                or type(row['id']) is not str or re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}', row['id']) is None
                or type(row['measure_index']) is not int or not 1 <= row['measure_index'] <= 8
                or row['voice_id'] not in {'voice_1_1','voice_1_2'} or row['instrument_id'] != 'snare'
                or type(row['attack_index']) is not int or not 0 <= row['attack_index'] <= 63
                or row['technique'] not in VARIANTS):
            raise ValueError('PERCUSSION_TECHNIQUE_OCCURRENCE_FIELDS')
        key = row['measure_index'],row['voice_id'],row['instrument_id'],row['attack_index']
        if key in seen or row['id'] in names:
            raise ValueError('PERCUSSION_TECHNIQUE_DUPLICATE_TARGET')
        seen.add(key); names.add(row['id'])
    return {'policy_id':POLICY,'occurrences':[dict(r) for r in rows]}


def typed(value):
    value = normalize(value)
    return HitTechniquePlan(POLICY, tuple(HitTechnique(**r) for r in value['occurrences']))


def selected_hit(plan, measure, voice, instrument, attack_index, ordinary):
    if plan is None:
        return ordinary
    rows = [r for r in plan['occurrences'] if (r['measure_index'],r['voice_id'],r['instrument_id'],r['attack_index'])
        == (measure,voice,instrument,attack_index)]
    return VARIANTS[rows[0]['technique']] if rows else ordinary


def anchors(plan, events):
    result=[]
    for row in normalize(plan)['occurrences']:
        candidates = [(e,n) for e in events if e['measure_index']==row['measure_index'] and e['voice_id']==row['voice_id']
            for n in e['notes'] if n.get('instrument_id')==row['instrument_id']]
        candidates.sort(key=lambda pair:(Fraction(**pair[0]['onset']),pair[0]['event_id'],pair[1]['note_id']))
        if row['attack_index'] >= len(candidates):
            raise ValueError('PERCUSSION_TECHNIQUE_ATTACK_UNAVAILABLE')
        event,note = candidates[row['attack_index']]
        if note.get('sound_kind') != 'unpitched' or event['semantic_staff_id'] != event['display_staff_id']:
            raise ValueError('PERCUSSION_TECHNIQUE_UNPITCHED_HOME_STAFF')
        result.append((row,event,note))
    return result


def control_id(score_id, row):
    return 'hit_technique_'+score_id+'_'+row['id']


def expected_hit_map(source):
    plan = source.get('percussion_technique_plan')
    return {} if plan is None else {n['note_id']:VARIANTS[r['technique']] for r,e,n in anchors(plan,source['events'])}


def validate_source(source):
    """Reconstruct exact hits and annotations from the declaration and events."""
    from .percussion_registry import kit_mapping, METERED_KIT_MAP_ID
    plan = source.get('percussion_technique_plan')
    controls = source.get('notation_controls',[])
    rows = [c for c in controls if c['kind']=='percussion_legend'
            or c['control_id'].startswith('hit_technique_')]
    owned = {c['control_id']: c for c in rows}
    if len(owned) != len(rows):
        raise ValueError('PERCUSSION_TECHNIQUE_CONTROL_MEMBERSHIP')
    if plan is None:
        if owned:
            raise ValueError('PERCUSSION_TECHNIQUE_UNDECLARED_CONTROL')
        return {}
    if source.get('sound_kind')!='unpitched' or source.get('kit_map_id')!=METERED_KIT_MAP_ID:
        raise ValueError('PERCUSSION_TECHNIQUE_SOURCE_CONTEXT')
    rows=anchors(plan,source['events']); expected={}
    for row,event,note in rows:
        identity=control_id(source['score_id'],row)
        common={'event_ids':[event['event_id']], 'note_ids':[note['note_id']],
            'staff_id':event['display_staff_id'], 'voice_id':event['voice_id'],
            'placement':'above','strokes':None,'display_policy':'ordinary',
            'performance_policy':'NOT_COMPUTED_PERFORMANCE'}
        expected[identity]={**common,'kind':'percussion_legend','value':row['technique']}
        if row['technique']=='ghost':
            expected[identity+'_paren']={**common,'kind':'editorial','value':'notehead_parentheses',
                'performance_policy':'ordinary_metrical'}
    if set(owned)!=set(expected):
        raise ValueError('PERCUSSION_TECHNIQUE_CONTROL_MEMBERSHIP')
    for identity, fields in expected.items():
        actual=owned[identity]
        if any(actual.get(k)!=v for k,v in fields.items()) or actual.get('span') is not None or actual.get('occurrence') is not None:
            raise ValueError('PERCUSSION_TECHNIQUE_CONTROL_OWNER')
    mapped=expected_hit_map(source);kit=kit_mapping(source['kit_map_id'])
    for event in source['events']:
        for note in event['notes']:
            value=mapped.get(note['note_id'],kit[note['instrument_id']])
            if tuple(note[k] for k in ('display_staff_step','notehead_kind','technique','playback_midi_key')) != value:
                raise ValueError('PERCUSSION_TECHNIQUE_HIT_REALIZATION')
    if source.get('measure_repeats') is not None:
        from .measure_repeats import repeat_occurrences
        protected={m for r in repeat_occurrences(source['measure_repeats']['policy'])
            for key in ('source_measures','target_measures') for m in r[key]}
        if any(r['measure_index'] in protected for r,e,n in rows):
            raise ValueError('PERCUSSION_TECHNIQUE_REPEAT_BARRIER')
    return expected
