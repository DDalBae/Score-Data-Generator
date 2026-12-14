"""Explicit player, instrument-instance and section semantics, without I/O.

Semantic parts and voices remain the event owners. A player may change its
active instrument; a section has bounded subgroups. Display staff assignments
are a separate projection and never determine these identities.
"""
from copy import deepcopy
from fractions import Fraction
import re

from .instrument_registry import INSTRUMENTS

POLICY = 'player-instrument-context-v1'
DISPLAY_POLICY = 'bounded-ensemble-display-v1'
INSTRUMENT_IDS = frozenset(('flute','oboe','clarinet_bb','alto_sax_eb',
    'trumpet_bb','horn_f','violin','viola','cello'))


def require(ok, code):
    if not ok:
        raise ValueError('ENSEMBLE_CONTEXT_' + code)


def identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,39}', value) is not None


def fraction(value):
    require(type(value) is list and len(value)==2 and all(type(n) is int for n in value)
        and value[1]>0 and value[0]>=0, 'FRACTION')
    q=Fraction(*value)
    require(value==[q.numerator,q.denominator] and q.denominator<=2**20, 'CANONICAL_FRACTION')
    return q


def normalize(value, *, instrumentation=None, measure_count=None):
    require(type(value) is dict and set(value)=={'policy_id','players','section_states','unison_windows'}
        and value['policy_id']==POLICY, 'SELECTION_FIELDS')
    players=value['players']
    require(type(players) is list and 2<=len(players)<=4, 'PLAYER_COUNT')
    part_ids=[];player_ids=[];instances=[];subgroups=[]
    for p in players:
        require(type(p) is dict and set(p)=={'player_id','part_id','kind','instruments','changes','subgroups'}
            and identifier(p['player_id']) and identifier(p['part_id'])
            and p['kind'] in {'individual','section'}, 'PLAYER_FIELDS')
        player_ids.append(p['player_id']);part_ids.append(p['part_id'])
        rows=p['instruments']
        require(type(rows) is list and 1<=len(rows)<=3, 'INSTRUMENT_INSTANCES')
        for r in rows:
            require(type(r) is dict and set(r)=={'instance_id','instrument_id'}
                and identifier(r['instance_id']) and r['instrument_id'] in INSTRUMENT_IDS, 'INSTRUMENT_INSTANCE')
            instances.append(r['instance_id'])
        owned={r['instance_id'] for r in rows}
        changes=p['changes']
        require(type(changes) is list and 1<=len(changes)<=8, 'INSTRUMENT_CHANGE_COUNT')
        previous=None
        for c in changes:
            require(type(c) is dict and set(c)=={'measure_index','onset','instance_id'}
                and type(c['measure_index']) is int and 1<=c['measure_index']<=(measure_count or 128)
                and c['instance_id'] in owned, 'INSTRUMENT_CHANGE')
            key=(c['measure_index'],fraction(c['onset']))
            require(previous is None and key==(1,Fraction(0)) or previous is not None and previous<key,
                'ORDERED_INITIAL_INSTRUMENT')
            previous=key
        require({c['instance_id'] for c in changes}==owned, 'UNUSED_INSTRUMENT_INSTANCE')
        require(type(p['subgroups']) is list and (len(p['subgroups']) in {2,3} if p['kind']=='section' else not p['subgroups'])
            and all(identifier(s) for s in p['subgroups']), 'SUBGROUPS')
        subgroups.extend(p['subgroups'])
        if p['kind']=='section':
            require(len(rows)==1 and rows[0]['instrument_id'] in {'violin','viola','cello'}, 'SECTION_INSTRUMENT')
    require(len(set(part_ids))==len(part_ids) and len(set(player_ids))==len(player_ids)
        and len(set(instances))==len(instances) and len(set(subgroups))==len(subgroups), 'DUPLICATE_IDENTITY')
    require(sum(len(p['subgroups']) or 1 for p in players)<=8, 'SEMANTIC_STAFF_CAP')
    states=value['section_states']
    require(type(states) is list and len(states)<=32, 'SECTION_STATE_COUNT')
    sections={p['player_id']:p for p in players if p['kind']=='section'}
    for row in states:
        require(type(row) is dict and set(row)=={'player_id','measure_index','mode','active_subgroups'}
            and row['player_id'] in sections and type(row['measure_index']) is int
            and 1<=row['measure_index']<=(measure_count or 128)
            and row['mode'] in {'divisi','unis','tutti','solo'} and type(row['active_subgroups']) is list,
            'SECTION_STATE')
        members=sections[row['player_id']]['subgroups']
        active=row['active_subgroups']
        require(active and len(active)==len(set(active)) and all(s in members for s in active)
            and active==[s for s in members if s in active]
            and (len(active)==1 if row['mode']=='solo' else active==members), 'SECTION_PARTICIPANTS')
    for pid in sections:
        local=[r for r in states if r['player_id']==pid]
        require(local and local[0]['measure_index']==1
            and [r['measure_index'] for r in local]==sorted({r['measure_index'] for r in local}), 'SECTION_INITIAL_OR_ORDER')
    windows=value['unison_windows']
    require(type(windows) is list and len(windows)<=16, 'UNISON_COUNT')
    occupied=set()
    for row in windows:
        require(type(row) is dict and set(row)=={'leader_part_id','follower_part_id','start_measure','end_measure'}
            and row['leader_part_id'] in part_ids and row['follower_part_id'] in part_ids
            and part_ids.index(row['leader_part_id'])<part_ids.index(row['follower_part_id'])
            and all(type(row[k]) is int for k in ('start_measure','end_measure'))
            and 1<=row['start_measure']<=row['end_measure']<=(measure_count or 128), 'UNISON_WINDOW')
        for m in range(row['start_measure'],row['end_measure']+1):
            key=(row['follower_part_id'],m)
            require(key not in occupied, 'UNISON_OVERLAP')
            occupied.add(key)
    if instrumentation is not None:
        declared=instrumentation['parts']
        require([p['part_id'] for p in players]==[p['part_id'] for p in declared], 'DECLARED_PART_ORDER')
        for p,r in zip(players,declared,strict=True):
            first=next(i for i in p['instruments'] if i['instance_id']==p['changes'][0]['instance_id'])
            require(first['instrument_id']==r['instrument_id'] and r['voice_count']==1
                and r['staff_type']=='standard', 'INITIAL_DECLARATION')
    return deepcopy(value)


def selection(value):
    if hasattr(value,'ensemble_context'):
        context=value.ensemble_context
        return context.as_mapping()['selection'] if context is not None else None
    if type(value) is not dict:
        return None
    context=value.get('ensemble_context')
    return context.get('selection',context) if type(context) is dict else None


def player_for(selected, part_id):
    return next(p for p in selected['players'] if p['part_id']==part_id)


def effective_instrument(selected, part_id, measure, onset=Fraction(0)):
    p=player_for(selected,part_id)
    candidates=[c for c in p['changes'] if (c['measure_index'],Fraction(*c['onset']))<=(measure,onset)]
    require(bool(candidates),'MISSING_ACTIVE_INSTRUMENT')
    c=candidates[-1]
    item=next(r for r in p['instruments'] if r['instance_id']==c['instance_id'])
    instrument=item['instrument_id']
    label,short,family,bounds,ch,di,octave,clef=INSTRUMENTS[instrument]
    return {'player_id':p['player_id'],'part_id':part_id,**item,'label':label,'abbreviation':short,
        'family':family,'written_range':list(bounds),'sounding_range':[n+ch+12*octave for n in bounds],
        'transposition_semitones':ch+12*octave,'transposition_diatonic':di+7*octave,
        'clef_shape':clef,'clef_line':{'G':2,'C':3,'F':4}[clef]}


def subgroup_state(selected, player_id, measure):
    rows=[r for r in selected['section_states'] if r['player_id']==player_id and r['measure_index']<=measure]
    require(bool(rows),'MISSING_SECTION_STATE')
    return rows[-1]


def continuation_owner(rules, voice_id, left_measure, right_measure):
    """Resolve one stable attack owner across an adjacent carrier pair.

    ``rules`` maps (voice, measure) to (mode, source voice). Entering/leaving
    unison is a new attack boundary, not permission to join a target's latent
    sustain window. The finite source-reference chain must be acyclic.
    """
    visited=set()
    while voice_id not in visited:
        visited.add(voice_id)
        left=rules.get((voice_id,left_measure),('independent',None))
        right=rules.get((voice_id,right_measure),('independent',None))
        if left[0]=='inactive' or right[0]=='inactive':return None
        if left[0]!='unison' and right[0]!='unison':return voice_id
        if left[0]!='unison' or right[0]!='unison' or left[1]!=right[1]:return None
        if left[1] is None:raise ValueError('ENSEMBLE_CONTINUATION_SOURCE_OWNER')
        voice_id=left[1]
    raise ValueError('ENSEMBLE_CONTINUATION_OWNER_CYCLE')


def voice_owners(selected, staves, voices):
    """Bind declared subgroup order to original stable semantic voices."""
    result=[]
    for p in selected['players']:
        local=[v for v in voices if v['part_id']==p['part_id']]
        require(len(local)==(len(p['subgroups']) or 1), 'REALIZED_VOICE_COUNT')
        for ordinal,v in enumerate(local):
            require(any(s['staff_id']==v['semantic_staff_id'] and s['part_id']==p['part_id'] for s in staves), 'VOICE_STAFF')
            result.append({'voice_id':v['voice_id'],'semantic_staff_id':v['semantic_staff_id'],
                'part_id':p['part_id'],'player_id':p['player_id'],
                'subgroup_id':p['subgroups'][ordinal] if p['subgroups'] else None})
    return result


def normalize_display(value):
    require(type(value) is dict and set(value)=={'policy_id','selection','groups','section_mode','hide_empty'}
        and value['policy_id']==DISPLAY_POLICY and value['selection'] in {'declared','bounded_auto'}
        and value['section_mode'] in {'split','shared'} and type(value['hide_empty']) is bool,
        'DISPLAY_FIELDS')
    require(type(value['groups']) is list and len(value['groups'])<=2, 'CONDENSE_GROUPS')
    used=set()
    for row in value['groups']:
        require(type(row) is dict and set(row)=={'part_ids','boundaries','modes'}
            and type(row['part_ids']) is list and len(row['part_ids'])==2
            and all(identifier(x) for x in row['part_ids']) and len(set(row['part_ids']))==2,
            'CONDENSE_PAIR')
        require(not used.intersection(row['part_ids']),'CONDENSE_PART_REUSE');used.update(row['part_ids'])
        b=row['boundaries']
        require(type(b) is list and 1<=len(b)<=16 and all(type(n) is int and 1<=n<=128 for n in b)
            and b==sorted(set(b)) and b[0]==1, 'PHRASE_BOUNDARIES')
        require(type(row['modes']) is list and (len(row['modes'])==len(b) if value['selection']=='declared' else not row['modes'])
            and all(m in {'a2','shared_stem','two_voice','separate'} for m in row['modes']), 'DECLARED_MODES')
    return deepcopy(value)
def context_labels(context, staves):
    """Source-owned instance and section instructions, separate from tempo."""
    if context is None:return []
    selected=context.get('selection',context)
    rows=[]
    for player in selected['players']:
        local=[s for s in staves if s['part_id']==player['part_id']]
        if not local:continue
        staff=local[0]['staff_id']
        for ordinal,change in enumerate(player['changes'][1:],1):
            instrument=next(i['instrument_id'] for i in player['instruments'] if i['instance_id']==change['instance_id'])
            from .instrument_registry import INSTRUMENTS
            rows.append({'control_id':f"ensemble_instance_{player['player_id']}_{ordinal}",
                'text':INSTRUMENTS[instrument][0],'measure_index':change['measure_index'],
                'onset':change['onset'],'part_id':player['part_id'],'staff_id':staff})
        for ordinal,state in enumerate((s for s in selected['section_states'] if s['player_id']==player['player_id']),1):
            rows.append({'control_id':f"ensemble_section_{player['player_id']}_{ordinal}",
                'text':{'divisi':'div.','unis':'unis.','tutti':'tutti','solo':'solo'}[state['mode']],
                'measure_index':state['measure_index'],'onset':[0,1],'part_id':player['part_id'],'staff_id':staff})
    return rows

