"""Print-only repeat selection, shared by engraving and independent readers."""
from dataclasses import dataclass
from copy import deepcopy
from fractions import Fraction

POLICY = 'repeat-abbreviation-display-v1'
SOURCE_POLICY = 'previous-measure-repeat-v2'
SOURCE_POLICIES = {SOURCE_POLICY, 'previous-measure-repeat-v3'}


def repeat_control_index(view_id):
    """The optional control belongs to one of the bounded 2..4 instrumental parts.

    This recognizes only its wire name. Source/projection authorities separately
    require the explicit selection and the corresponding original part.
    """
    if type(view_id) is str and view_id in {f'part_{i:03d}_repeat_expanded' for i in range(1,5)}:
        return int(view_id[5:8])
    return None


@dataclass(frozen=True, slots=True)
class RepeatDisplay:
    policy_id: str = POLICY
    mode: str = 'abbreviated'

    def validate(self):
        if self.policy_id != POLICY or self.mode not in {'abbreviated', 'expanded'}:
            raise ValueError('REPEAT_DISPLAY_POLICY')

    def as_mapping(self):
        self.validate()
        return {'policy_id': self.policy_id, 'mode': self.mode}

    @classmethod
    def from_mapping(cls, value):
        if type(value) is not dict or set(value) != {'policy_id', 'mode'}:
            raise ValueError('REPEAT_DISPLAY_FIELDS')
        result = cls(**value)
        result.validate()
        return result


def print_expanded(engraving):
    if engraving is None:
        return False
    if not isinstance(engraving, dict):
        engraving = engraving.as_mapping()
    value = engraving.get('page_layout', {}).get('repeat_display')
    return value is not None and RepeatDisplay.from_mapping(value).mode == 'expanded'


def displayed_repeats(source, engraving=None):
    return () if print_expanded(engraving) else tuple(source.get('measure_repeats', {}).get('repeats', ()))


def printed_tokens(source, engraving=None):
    """Derive native print coverage without changing the complete music source.

    A native mRpt2 consumes a pair in one printed measure. Other displayed
    voices retain both ordinary bars inside that container, separated by a
    source-bound native barLine; only the repeat owner's events are represented.
    """
    if not isinstance(source, dict):
        source=source.as_mapping()
    projection=source.get('view_projection')
    rows=[r for r in displayed_repeats(source,engraving) if r.get('unit_measures',1)==2]
    if not rows:
        return deepcopy(projection['printed_tokens']) if projection is not None else [
            {'token_id':m['measure_id'],'kind':'measure','source_measure_ids':[m['measure_id']],
                'source_measure_numbers':[m['number']]} for m in source['measures']]
    if projection is not None:
        tokens=deepcopy(projection['printed_tokens'])
    else:
        tokens=[{'token_id':f"print_{source['score_id']}_full_score_{m['number']:03d}",
            'kind':'measure','source_measure_ids':[m['measure_id']],
            'source_measure_numbers':[m['number']], 'source_measure_durations':[deepcopy(m['duration'])],
            'source_event_ids':[e['event_id'] for e in source['events'] if e['measure_index']==m['number']],
            'staff_ids':[s['staff_id'] for s in source['staves']], 'duration':deepcopy(m['duration'])}
            for m in source['measures']]
    voices={v['voice_id']:v for v in source['voices']}
    staves={s['staff_id']:s for s in source['staves']}
    parts={p['part_id']:p for p in source['parts']}
    part_scope = source.get('measure_repeats',{}).get('policy',{}).get('policy_id') == 'previous-measure-repeat-v3'
    if (source.get('measure_repeats',{}).get('policy',{}).get('policy_id') not in SOURCE_POLICIES
            or len(voices)!=len(source['voices']) or len(staves)!=len(source['staves'])
            or len(parts)!=len(source['parts'])
            or any(sum(v['semantic_staff_id']==staff_id for v in voices.values())!=(2 if part_scope else 1) for staff_id in staves)
            or part_scope and (len(parts)!=1 or len(staves)!=1 or source['family']!='drumset'
                or any(r.get('scope')!='part' or r.get('voice_ids')!=list(voices) for r in rows))
            or any(r['voice_id'] not in voices or r['staff_id'] not in staves
                or voices[r['voice_id']].get('part_id',staves[r['staff_id']]['part_id'])!=r['part_id']
                or voices[r['voice_id']]['semantic_staff_id']!=r['staff_id']
                or staves[r['staff_id']]['part_id']!=r['part_id'] for r in rows)):
        raise ValueError('MEASURE_REPEAT_TWO_BAR_DISPLAYED_TOPOLOGY')
    events_by_id={e['event_id']:e for e in source['events']}
    for row in rows:
        numbers=row['target_measure_numbers']
        if len(numbers)!=2 or numbers[1]!=numbers[0]+1:
            raise ValueError('MEASURE_REPEAT_TWO_BAR_TOKEN_SOURCE')
        positions=[i for i,t in enumerate(tokens) if set(t['source_measure_numbers']) & set(numbers)]
        if len(positions)!=2 or positions[1]!=positions[0]+1:
            raise ValueError('MEASURE_REPEAT_TWO_BAR_TOKEN_OVERLAP')
        pair=[tokens[i] for i in positions]
        ids=[identity for t in pair for identity in t['source_measure_ids']]
        events=[identity for t in pair for identity in t['source_event_ids']]
        selected_events=[identity for identity in events if events_by_id[identity]['voice_id'] in row.get('voice_ids',[row['voice_id']])]
        if (any(t['kind']!='measure' or t['source_measure_numbers']!=[n] for t,n in zip(pair,numbers,strict=True))
                or ids!=row['target_measure_ids'] or selected_events!=row['target_event_ids']):
            raise ValueError('MEASURE_REPEAT_TWO_BAR_TOKEN_SOURCE')
        if (any(s['measure_index']==numbers[1] or (s['measure_index']==numbers[0]
                and Fraction(s['onset']['numerator'],s['onset']['denominator'])!=0)
                for s in source['state_timeline'])
                or any(c['anchor']['measure_index'] in numbers for c in source.get('time_controls',()))):
            raise ValueError('MEASURE_REPEAT_TWO_BAR_INTERNAL_STATE_OR_TIME')
        durations=[d for t in pair for d in t['source_measure_durations']]
        duration=sum((Fraction(d['numerator'],d['denominator']) for d in durations),Fraction())
        value={'numerator':duration.numerator,'denominator':duration.denominator}
        if value!=row['effective_duration']:
            raise ValueError('MEASURE_REPEAT_TWO_BAR_TOKEN_DURATION')
        tokens[positions[0]:positions[1]+1]=[{'token_id':row['repeat_id'],'kind':'measure_repeat',
            'source_measure_ids':ids,'source_measure_numbers':list(numbers),
            'source_measure_durations':durations,'source_event_ids':events,
            'staff_ids':[s['staff_id'] for s in source['staves']],'duration':value}]
    return tokens


def printed_measure_ids(source, engraving=None):
    """Map logical source bars to actual native measure containers."""
    return {identity:token['source_measure_ids'][0]
        for token in printed_tokens(source,engraving) for identity in token['source_measure_ids']}


def expected_native_glyphs(row):
    """Pinned carrier vocabulary; publication still checks actual native ink."""
    if row.get('unit_measures', 1) == 2:
        return ['E501', 'E082']
    count = row['target_measure_number'] - row['antecedent_measure_number'] + 1
    return ['E500', f'E88{count:X}']


def expected_native_shapes(row):
    # Observed pinned mRpt2: repeat2Bars, central vertical stroke, meter-form 2.
    return ['E501', None, 'E082'] if row.get('unit_measures', 1) == 2 else expected_native_glyphs(row)


def expected_native_classes(row):
    return (['measure_repeat', 'barline', 'measure_repeat_number']
        if row.get('unit_measures', 1) == 2 else ['measure_repeat', 'measure_repeat_number'])


def validate_layout(source, engraving):
    """A two-bar symbol must retain both real bars in one system and page."""
    if not isinstance(engraving, dict):
        engraving = engraving.as_mapping()
    selection = engraving.get('page_layout', {}).get('repeat_display')
    component = source.get('measure_repeats', {})
    if selection is not None:
        RepeatDisplay.from_mapping(selection)
        if (component.get('policy', {}).get('policy_id') not in SOURCE_POLICIES
                and source.get('beat_repeats',{}).get('policy',{}).get('policy_id') != 'previous-beat-repeat-v2'):
            raise ValueError('REPEAT_DISPLAY_REQUIRES_V2_SOURCE')
    systems = {n: (s['page_number'], s['number']) for s in engraving['systems'] for n in s['measure_numbers']}
    for row in displayed_repeats(source, engraving):
        if row.get('unit_measures', 1) == 2:
            numbers = row['target_measure_numbers']
            if len(numbers) != 2 or numbers[1] != numbers[0] + 1 or any(n not in systems for n in numbers) or len({systems[n] for n in numbers}) != 1:
                raise ValueError('MEASURE_REPEAT_TWO_BAR_SYSTEM_PAGE_ATOMICITY')
