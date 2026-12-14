"""Compact actual-event observations; no composer or image dependencies.

Rhythm fingerprints exclude pitches, identifiers and intentional copied events.
Pitch repetition counts are note-leaf attacks; rests break strict adjacency and
tie continuations are excluded. Partial chord ties retain the new-leaf attacks.
"""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def observe(source):
    tied={n for r in source['relations'] if r['kind']=='tie' for n in r.get('note_ids',[])[1:]}
    copied={e for field in ('beat_repeats','measure_repeats') for r in source.get(field,{}).get('repeats',[])
        for e in r.get('target_event_ids',[])}
    bars=[]; voices=[]
    from .music_complexity import source_complexity
    complexity=source_complexity(source)
    for voice in source['voices']:
        events=[e for e in source['events'] if e['voice_id']==voice['voice_id']]
        written=[];sounding=[];previous=None;repeat=0;adjacent=0;run=0;longest=0;attacks=0;continuations=0;rests=0;attack_events=0
        for event in events:
            if not event['notes']:
                previous=None;run=0;rests+=1
            new=[]
            for note in event['notes']:
                if 'written_pitch' not in note:continue
                p=note['written_pitch'];m=12*(p['octave']+1)+dict(zip('cdefgab',(0,2,4,5,7,9,11)))[p['step']]+p['alter']
                written.append(m);sounding.append(note['sounding_midi'])
                if note['note_id'] in tied:
                    continuations+=1;continue
                attacks+=1
                new.append(note['sounding_midi'])
            if new:
                current=tuple(sorted(new));attack_events+=1
                if previous is not None:
                    adjacent+=1;repeat+=int(current==previous)
                run=run+1 if current==previous else 1
                longest=max(longest,run);previous=current
        def stats(values):
            if not values:return 'NOT_APPLICABLE'
            values=sorted(values)
            return {'min':values[0],'max':values[-1],'p10':values[(len(values)-1)//10],
                'p50':values[(len(values)-1)//2],'p90':values[9*(len(values)-1)//10],
                'unique':len(set(values)),'pitch_classes':len({n%12 for n in values})}
        for measure in source['measures']:
            local=[e for e in events if e['measure_index']==measure['number'] and e['event_id'] not in copied]
            rows=[[e['onset'],e['duration'],e['kind'],len(e['notes']),
                sum(n['note_id'] not in tied for n in e['notes']),e['notated_duration'],
                # Unpitched instrument identities are concrete surfaces, not pitches.
                [n.get('instrument_id') for n in e['notes']] if source['family']=='drumset' else []] for e in local]
            bars.append({'voice_role':voice['role'],'voice_number':voice['number'],'measure':measure['number'],
                'fingerprint':digest(rows),'events':len(local),'rests':sum(not e['notes'] for e in local),
                'note_leaves':sum(len(e['notes']) for e in local)})
        voices.append({'voice_id':voice['voice_id'],'role':voice['role'],'written':stats(written),'sounding':stats(sounding),
            'pitched_leaf_attacks':attacks,'pitched_attack_events':attack_events,'tie_continuations':continuations,'strict_equal':repeat,
            'strict_adjacent_pairs':adjacent,'longest_equal_attack_run':longest,'rest_events':rests})
    bands=[]
    for window in source.get('register_plan',{}).get('windows',[]):
        selection=next(r for v in source['register_plan']['policy']['voices'] if v['voice_id']==window['voice_id']
            for r in v['regions'] if r['start_measure']==window['start_measure'])
        notes=[n['sounding_midi'] for e in source['events'] if e['voice_id']==window['voice_id']
            and window['start_measure']<=e['measure_index']<=window['end_measure'] for n in e['notes']]
        bands.append({'voice_id':window['voice_id'],'band':selection['band'],'start':window['start_measure'],
            'center':window['center_midi'],'actual_sounding':stats(notes)})
    return {'rhythm_fingerprint':digest([b['fingerprint'] for b in bars]),'bars':bars,'voices':voices,'bands':bands,
        'intentional_copied_events':len(copied),'relations':dict(Counter(r['kind'] for r in source['relations'])),
        'grace_groups':len(source.get('grace_groups',[])),
        'textures':sorted({b['texture'] for b in source.get('score_variation',{}).get('bars',[]) if b['texture']!='NOT_APPLICABLE'}),
        'sustained_profile':source.get('polyphony',{}).get('policy',{}).get('texture'),
        'rapid_windows':source.get('polyphony',{}).get('windows',[]),
        'complexity':{k:complexity[k] for k in ('density','partial_tied_chord_events','event_count','note_leaves','source_control_count')},
        'cross_staff_events':len(complexity['cross_staff_events']),
        'actual_tuplet_ratios':[r['ratio'] for r in complexity['tuplets']],
        'repetition_definition':'Adjacent pitched attack events within a voice; compare sorted new-leaf pitch tuples; rest breaks; tie-continuation leaves excluded; grace outside metrical events',
        'intentional_copy_definition':'Target events excluded from rhythm fingerprint; retained in separate source and pitch totals',
        'native_qualification':'NOT_RUN','ink_and_human_performance':'NOT_COMPUTED'}


def distance(a,b):
    def indexed(value):
        return {(r['voice_role'],r['voice_number'],r['measure']):r['fingerprint'] for r in value['bars']}
    x,y=indexed(a),indexed(b)
    return sum(x.get(key)!=y.get(key) for key in x.keys()|y.keys())
