"""Explicit fretted-instrument point and span instructions on real leaves."""
from dataclasses import dataclass

POLICY = 'fretted-instructions-v1'
CHART_POLICY = 'fretted-instructions-v2'
AUTO_FINGER = 'first-fresh-guitar-finger'
POINTS = {'finger', 'string', 'fret', 'tapping'}
CHART_POINTS = {'stroke', 'section'}
SPANS = {'barre', 'palm_mute', 'let_ring'}


@dataclass(frozen=True, slots=True)
class GuitarAnchor:
    measure_index: int
    voice_number: int = 1
    event_index: int = 0
    note_index: int = 0


@dataclass(frozen=True, slots=True)
class GuitarInstructionSelection:
    id: str
    kind: str
    value: str
    start: GuitarAnchor
    end: GuitarAnchor | None = None


@dataclass(frozen=True, slots=True)
class GuitarInstructionPlan:
    policy_id: str
    part_id: str
    occurrences: tuple[GuitarInstructionSelection, ...]


@dataclass(frozen=True, slots=True)
class GuitarInstruction:
    instruction_id: str
    kind: str
    value: str
    part_id: str
    voice_id: str
    event_ids: tuple[str, ...]
    note_ids: tuple[str, ...]
    string_numbers: tuple[int, ...]
    frets: tuple[int, ...]
    policy_id: str = POLICY
    performance: str = 'NOT_COMPUTED_TECHNIQUE_EXECUTION'
    end_semantics: str = 'point_attack'
    barre_strings: tuple[int, ...] = ()


def normalize(value):
    import re
    if (type(value) is not dict or set(value) != {'policy_id','part_id','occurrences'}
            or value['policy_id'] not in {POLICY, CHART_POLICY, AUTO_FINGER} or type(value['part_id']) is not str
            or type(value['occurrences']) is not list or not 1 <= len(value['occurrences']) <= 24):
        raise ValueError('GUITAR_INSTRUCTION_SELECTION')
    result = []
    for original in value['occurrences']:
        if type(original) is not dict or set(original)-{'id','kind','value','start','end'}:
            raise ValueError('GUITAR_INSTRUCTION_FIELDS')
        row = {'end':None, **original}
        if (set(row) != {'id','kind','value','start','end'} or type(row['id']) is not str
                or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}', row['id'])
                or row['kind'] not in POINTS | SPANS | (CHART_POINTS if value['policy_id'] == CHART_POLICY else set())
                or type(row['value']) is not str):
            raise ValueError('GUITAR_INSTRUCTION_KIND')
        expected = {'finger':set('pima'), 'string':{'actual'}, 'fret':{'actual'}, 'tapping':{'T'},
            'barre':{'C'}, 'palm_mute':{'P.M.'}, 'let_ring':{'let ring'},
            'stroke':{'upstroke', 'downstroke'}, 'section':{'Intro', 'Verse', 'Chorus', 'Bridge', 'Outro'}}
        if row['value'] not in expected[row['kind']] or (row['end'] is not None) != (row['kind'] in SPANS):
            raise ValueError('GUITAR_INSTRUCTION_VALUE_OR_SPAN')
        for name in ('start','end'):
            if row[name] is None:
                continue
            if type(row[name]) is not dict or set(row[name])-set(GuitarAnchor.__dataclass_fields__):
                raise ValueError('GUITAR_INSTRUCTION_ANCHOR')
            a = {'voice_number':1,'event_index':0,'note_index':0, **row[name]}
            if (set(a) != set(GuitarAnchor.__dataclass_fields__)
                    or any(type(a[k]) is not int or not low <= a[k] <= high for k,low,high in
                        [('measure_index',1,128),('voice_number',1,2),('event_index',0,63),('note_index',0,5)])):
                raise ValueError('GUITAR_INSTRUCTION_ANCHOR')
            row[name] = a
        if row['start'] is None:
            raise ValueError('GUITAR_INSTRUCTION_ANCHOR')
        if value['policy_id'] == AUTO_FINGER and (
                row['kind'] != 'finger' or row['start']['voice_number'] != 1
                or row['start']['event_index'] or row['start']['note_index']):
            raise ValueError('GUITAR_INSTRUCTION_AUTO_TARGET')
        result.append(row)
    if len({r['id'] for r in result}) != len(result):
        raise ValueError('GUITAR_INSTRUCTION_DUPLICATE')
    return {**value, 'occurrences':result}


def resolve(source, request):
    value = normalize(request)
    tab = source['tablature']; part = value['part_id']
    if tab['policy_id'] != 'modern-string-tab-v2' or part not in {s['part_id'] for s in tab['setups']}:
        raise ValueError('GUITAR_INSTRUCTION_SETUP')
    voices = {v['voice_id']:v for v in source['voices']}
    by_note = {r['note_id']:r for r in tab['assignments']}
    from .string_positions import q
    held = {note for tie in source.get('relations', ()) if tie['kind'] == 'tie'
            for note in tie['note_ids'][1:]}
    def anchor(a):
        if value['policy_id'] == AUTO_FINGER:
            # Prefer the first voice when active. A resting voice or an
            # incoming tie has no new attack to carry the right-hand mark.
            eligible = ((e, n) for e in source['events']
                        if e['measure_index'] == a['measure_index']
                        and voices[e['voice_id']]['part_id'] == part
                        for n in e['notes'] if n['note_id'] not in held)
            choice = min(eligible, key=lambda en: (
                voices[en[0]['voice_id']]['number'], q(en[0]['onset'])), default=None)
            if not choice:
                raise ValueError('GUITAR_INSTRUCTION_MISSING_LEAF')
            e, n = choice
            return e, n, by_note[n['note_id']]
        events = sorted((e for e in source['events'] if e['measure_index']==a['measure_index']
            and voices[e['voice_id']]['part_id']==part and voices[e['voice_id']]['number']==a['voice_number']
            and e['notes']), key=lambda e:q(e['onset']))
        if a['event_index'] >= len(events) or a['note_index'] >= len(events[a['event_index']]['notes']):
            raise ValueError('GUITAR_INSTRUCTION_MISSING_LEAF')
        e = events[a['event_index']]; n = e['notes'][a['note_index']]
        return e,n,by_note[n['note_id']]
    result = []
    for row in value['occurrences']:
        leaves = [anchor(row['start'])]
        if row['end'] is not None:
            leaves.append(anchor(row['end']))
            a,b = (r[0] for r in leaves)
            if (a['voice_id'] != b['voice_id'] or a['semantic_staff_id'] != b['semantic_staff_id']
                    or (a['measure_index'],q(a['onset'])) >= (b['measure_index'],q(b['onset']))):
                raise ValueError('GUITAR_INSTRUCTION_SPAN_ORDER')
        barre_strings=[]
        if row['kind']=='barre':
            e = leaves[0][0]
            assigned = [by_note[n['note_id']] for n in e['notes']]
            first = leaves[0][2]
            same = [r['string_number'] for r in assigned if r['fret']==first['fret']]
            if first['fret']==0 or len(same)<2:
                raise ValueError('GUITAR_BARRE_REQUIRES_ACTUAL_SHARED_FRET')
            barre_strings=list(range(min(same),max(same)+1))
            from .string_positions import timed_leaves
            timed={n['note_id']:(start,end) for start,end,_,n,_ in timed_leaves(source,part)}
            begin=timed[leaves[0][1]['note_id']][0];end=timed[leaves[-1][1]['note_id']][0]
            for start,stop,_,n,_ in timed_leaves(source,part):
                a=by_note[n['note_id']]
                if start<end and begin<stop and a['string_number'] in barre_strings and a['fret']<first['fret']:
                    raise ValueError('GUITAR_BARRE_HELD_POSITION_CONFLICT')
        result.append(dict(instruction_id='guitar_'+source['score_id']+'_'+row['id'],kind=row['kind'],
            value=row['value'],part_id=part,voice_id=leaves[0][0]['voice_id'],
            event_ids=[r[0]['event_id'] for r in leaves],note_ids=[r[1]['note_id'] for r in leaves],
            string_numbers=[r[2]['string_number'] for r in leaves],frets=[r[2]['fret'] for r in leaves],
            policy_id=value['policy_id'],performance='NOT_COMPUTED_TECHNIQUE_EXECUTION',
            end_semantics='exclusive_onset' if row['kind'] in SPANS else 'point_attack',barre_strings=barre_strings))
    return result


def validate(source):
    tab = source.get('tablature',{})
    if 'instruction_plan' not in tab:
        if tab.get('instructions'):
            raise ValueError('GUITAR_INSTRUCTION_MISSING_SELECTION')
        return
    plan = normalize(tab['instruction_plan'])
    if plan['part_id'] not in {p['part_id'] for p in source['parts']}:
        if source.get('view_projection') is None:
            raise ValueError('GUITAR_INSTRUCTION_PROJECTED_OWNER')
        return
    if tab.get('instructions') != resolve(source,plan):
        raise ValueError('GUITAR_INSTRUCTION_SOURCE_BINDING')


def references(source):
    tab = source.get('tablature') or {}
    if tab.get('policy_id') != 'modern-string-tab-v2':
        return []
    return [(r['instruction_id'], r['kind'], r['event_ids'], r['note_ids']) for r in tab.get('instructions', [])] + [
        (r['bend_id'], r['kind'], r.get('event_ids', [r['event_id']]), r.get('note_ids', [r['note_id']]))
        for r in tab.get('bends', [])]

