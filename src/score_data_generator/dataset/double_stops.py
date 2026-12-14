"""Reconstruct two-leaf string ownership without producer imports."""
from .contract import require
from .grouped_graph import _ratio
from score_data_generator.notation.instrument_techniques import BOWED_STRINGS


def requested_events(source, request):
    from fractions import Fraction
    parts={p['part_id']:p for p in source['parts']}
    voices={v['voice_id']:v for v in source['voices']}
    rows=[]
    for i,r in enumerate(request,1):
        if r['part_id'] not in parts:continue
        candidates=[e for e in source['events'] if voices[e['voice_id']]['part_id']==r['part_id']
            and voices[e['voice_id']]['number']==r['voice_index'] and e['measure_index']==r['measure_index']
            and _ratio(e['onset'])==Fraction(*r['onset'])]
        require(len(candidates)==1,'DOUBLE_STOP_EXACT_ATTACK')
        e=candidates[0]
        require(e['kind']=='chord' and len(e['notes'])==2,'DOUBLE_STOP_TWO_REAL_LEAVES')
        actual=sorted((n['written_pitch']['step'],n['written_pitch']['octave'],n['written_pitch']['alter']) for n in e['notes'])
        require(actual==sorted((p['step'],p['octave'],p['alter']) for p in r['pitches']),'DOUBLE_STOP_REQUEST_PITCHES')
        rows.append((i,r['part_id'],e))
    return rows


def validate(source, request=None):
    feature=source.get('instrument_techniques',{})
    rows=feature.get('double_stops',[])
    require(type(rows) is list and len(rows)<=24,'DOUBLE_STOP_BOUND')
    parts={p['part_id']:p for p in source['parts']};staves={s['staff_id']:s['part_id'] for s in source['staves']}
    events={e['event_id']:e for e in source['events']};seen=set()
    for row in rows:
        require(set(row)=={'control_id','part_id','event_id','note_ids'} and row['event_id'] in events
            and row['event_id'] not in seen,'DOUBLE_STOP_TYPED_FIELDS')
        e=events[row['event_id']];seen.add(e['event_id'])
        require(staves[e['semantic_staff_id']]==row['part_id'] and parts[row['part_id']]['instrument_id'] in BOWED_STRINGS
            and e['kind']=='chord' and len(e['notes'])==2 and row['note_ids']==[n['note_id'] for n in e['notes']],
            'DOUBLE_STOP_LEAF_OWNER')
    if request is not None:
        expected=[{'control_id':f"double_stop_{source['score_id']}_{i:03d}",'part_id':part,'event_id':e['event_id'],
            'note_ids':[n['note_id'] for n in e['notes']]} for i,part,e in requested_events(source,request)]
        require(rows==expected,'DOUBLE_STOP_REQUEST_REALIZATION')
