"""Explicit base-note bend curves, including pre-bend and an entire tie chain."""
from fractions import Fraction
from .string_positions import q, tie_predecessors

POLICY = 'fretted-tie-chain-bend-v2'
KINDS = ('prebend_release', 'tied_bend_release')


def normalize(value):
    from .guitar_instructions import GuitarAnchor
    if (type(value) is not dict or set(value)-{'policy_id','occurrences','kinds'}
            or value.get('policy_id')!=POLICY or type(value.get('occurrences')) is not list
            or not 1<=len(value['occurrences'])<=12):
        raise ValueError('FRETTED_BEND_REQUEST')
    rows=[]
    for raw in value['occurrences']:
        if type(raw) is not dict or set(raw)-{'part_id','kind','amount_semitones',*GuitarAnchor.__dataclass_fields__}:
            raise ValueError('FRETTED_BEND_REQUEST_FIELDS')
        r={'voice_number':1,'event_index':0,'note_index':0,**raw}
        if (set(r)!={'part_id','kind','amount_semitones',*GuitarAnchor.__dataclass_fields__}
                or type(r['part_id']) is not str or r['kind'] not in KINDS
                or type(r['amount_semitones']) is not int or r['amount_semitones'] not in (1,2)
                or any(type(r[k]) is not int or not lo<=r[k]<=hi for k,lo,hi in
                    [('measure_index',1,128),('voice_number',1,2),('event_index',0,63),('note_index',0,5)])):
            raise ValueError('FRETTED_BEND_REQUEST_SCOPE')
        rows.append(r)
    kinds=sorted({r['kind'] for r in rows})
    if 'kinds' in value and value['kinds']!=kinds:
        raise ValueError('FRETTED_BEND_DERIVED_KINDS')
    return dict(policy_id=POLICY,occurrences=rows,kinds=kinds)


def resolve(source, selection, assignments):
    request=normalize(selection);voices={v['voice_id']:v for v in source['voices']}
    assigned={r['note_id']:r for r in assignments}
    notes={n['note_id']:(e,n) for e in source['events'] for n in e['notes']}
    predecessors=tie_predecessors(source);successors={a:b for b,a in predecessors.items()}
    result=[];selected=set()
    for choice in request['occurrences']:
        candidates=sorted((e for e in source['events'] if e['measure_index']==choice['measure_index']
            and voices[e['voice_id']]['part_id']==choice['part_id']
            and voices[e['voice_id']]['number']==choice['voice_number'] and e['notes']),key=lambda e:q(e['onset']))
        if choice['event_index']>=len(candidates):raise ValueError('FRETTED_BEND_MISSING_ATTACK')
        event=candidates[choice['event_index']]
        if choice['note_index']>=len(event['notes']):raise ValueError('FRETTED_BEND_MISSING_LEAF')
        note=event['notes'][choice['note_index']];nid=note['note_id'];chain=[nid]
        if nid in predecessors:raise ValueError('FRETTED_BEND_STARTS_INSIDE_TIE')
        while chain[-1] in successors:
            chain.append(successors[chain[-1]])
            if len(chain)>32 or len(set(chain))!=len(chain):raise ValueError('FRETTED_BEND_TIE_CYCLE_OR_BOUND')
        if (choice['kind']=='tied_bend_release') != (len(chain)>1):
            raise ValueError('FRETTED_BEND_WHOLE_TIE_CHAIN_REQUIRED')
        if selected.intersection(chain):raise ValueError('FRETTED_BEND_OVERLAPPING_SELECTION')
        selected.update(chain)
        rows=[assigned[n] for n in chain];events=[notes[n][0] for n in chain]
        if rows[0]['fret']<1 or any((r['part_id'],r['string_number'],r['fret'])!=
                (choice['part_id'],rows[0]['string_number'],rows[0]['fret']) for r in rows):
            raise ValueError('FRETTED_BEND_CHAIN_POSITION')
        if any(e['voice_id']!=event['voice_id'] or e['semantic_staff_id']!=event['semantic_staff_id'] for e in events):
            raise ValueError('FRETTED_BEND_CHAIN_OWNER')
        if len({e['measure_index'] for e in events})!=1:raise ValueError('FRETTED_BEND_V2_SINGLE_BAR_CHAIN')
        duration=sum((q(e['duration']) for e in events),Fraction())
        if duration<Fraction(1,8):raise ValueError('FRETTED_BEND_DURATION')
        amount=choice['amount_semitones']
        offsets=[amount,amount,amount,0] if choice['kind']=='prebend_release' else [0,amount,amount,0]
        times=[Fraction(),duration/3,2*duration/3,duration]
        result.append(dict(bend_id='bend_'+nid,kind=choice['kind'],part_id=choice['part_id'],
            voice_id=event['voice_id'],event_id=event['event_id'],note_id=nid,
            string_number=rows[0]['string_number'],fret=rows[0]['fret'],amount_semitones=amount,
            knots=[dict(time=dict(numerator=t.numerator,denominator=t.denominator),offset_semitones=o)
                for t,o in zip(times,offsets)],policy_id=POLICY,display_policy='source-owned-tab-bend-svg-v2',
            playback='NOT_COMPUTED',event_ids=[e['event_id'] for e in events],note_ids=chain))
    return result


def validate_row(source, row):
    from score_data_generator.dataset.contract import require
    tab=source['tablature'];events={e['event_id']:e for e in source['events']}
    assignments={a['note_id']:a for a in tab['assignments']}
    require(tab['policy_id']=='modern-string-tab-v2' and row['kind'] in KINDS
        and row['policy_id']==POLICY and row['display_policy']=='source-owned-tab-bend-svg-v2'
        and row['playback']=='NOT_COMPUTED','FRETTED_BEND_TYPED_POLICY')
    ids=row['note_ids'];eids=row['event_ids']
    require(type(ids) is list and 1<=len(ids)<=32 and len(set(ids))==len(ids) and len(eids)==len(ids)
        and row['note_id']==ids[0] and row['event_id']==eids[0] and row['bend_id']=='bend_'+ids[0],
        'FRETTED_BEND_TYPED_CHAIN')
    predecessors=tie_predecessors(source)
    require(ids[0] not in predecessors and ids[-1] not in predecessors.values()
        and all(predecessors.get(b)==a for a,b in zip(ids,ids[1:]))
        and (row['kind']=='tied_bend_release')==(len(ids)>1),'FRETTED_BEND_COMPLETE_TIE')
    require(len({events[e]['measure_index'] for e in eids if e in events})==1,'FRETTED_BEND_V2_SINGLE_BAR_CHAIN')
    duration=Fraction();previous_end=None
    prefixes={};cursor=Fraction()
    for m in source['measures']:
        prefixes[m['number']]=cursor;cursor+=q(m['duration'])
    for eid,nid in zip(eids,ids):
        event=events.get(eid);a=assignments.get(nid)
        require(event is not None and a is not None and any(n['note_id']==nid for n in event['notes'])
            and a['event_id']==eid and event['voice_id']==row['voice_id']
            and all(a[k]==row[k] for k in ('part_id','string_number','fret')),'FRETTED_BEND_LEAF_OWNER')
        start=prefixes[event['measure_index']]+q(event['onset'])
        require(previous_end is None or start==previous_end,'FRETTED_BEND_TIE_TIME')
        previous_end=start+q(event['duration']);duration+=q(event['duration'])
    a=row['amount_semitones'];knots=row['knots']
    require(type(a) is int and a in (1,2) and type(row['fret']) is int and row['fret']>=1
        and len(knots)==4 and [q(k['time']) for k in knots]==[0,duration/3,2*duration/3,duration]
        and [k['offset_semitones'] for k in knots]==([a,a,a,0] if row['kind']=='prebend_release' else [0,a,a,0]),
        'FRETTED_BEND_PHASES')
