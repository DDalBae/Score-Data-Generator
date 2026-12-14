"""Actual phrase/role observations; no composition, rendering or task imports."""
from collections import Counter
from fractions import Fraction

from .contract import require
from .music_density import measure_source_density


def observe(source):
    from score_data_generator.notation.phrase_texture import selected
    plan=source.get('score_variation')
    if not selected(plan): return None
    from score_data_generator.notation.role_motion import selected as role_selected
    def identity(note):
        if role_selected(plan) and note.get('sound_kind')=='unpitched':
            return ('unpitched',note['instrument_id'],note['technique'],note['notehead_kind'])
        return note['sounding_midi']
    q=lambda x:Fraction(x['numerator'],x['denominator'])
    tied={n for r in source.get('relations',[]) if r['kind']=='tie' for n in r.get('note_ids',[])[1:]}
    rows=[];patterns={};parts={p['part_id']:p['instrument_id'] for p in source['parts']}
    for voice in source['voices']:
        vid=voice['voice_id'];events=sorted((e for e in source['events'] if e['voice_id']==vid),
            key=lambda e:(e['measure_index'],q(e['onset'])))
        attacks=[e for e in events if any(n['note_id'] not in tied for n in e['notes'])]
        for sec in plan['sections']:
            bars=list(range(sec['start_measure'],sec['start_measure']+sec['measure_count']))
            local=[e for e in events if e['measure_index'] in bars]
            fresh=[e for e in attacks if e['measure_index'] in bars]
            pitches=[tuple(identity(n) for n in e['notes'] if n['note_id'] not in tied) for e in fresh]
            pairs=list(zip(pitches,pitches[1:]));ab=list(zip(pitches,pitches[1:],pitches[2:]))
            signatures=[]
            for bar in bars:
                at=[e for e in local if e['measure_index']==bar]
                signature=tuple((q(e['onset']),q(e['duration']),e['kind'],tuple(identity(n) for n in e['notes'])) for e in at)
                patterns[vid,bar]=signature;signatures.append(signature)
            intent=[b for b in plan['bars'] if b['voice_id']==vid and b['measure_index'] in bars]
            rows.append(dict(voice_id=vid,part_id=voice['part_id'],instrument=parts[voice['part_id']],
                role=voice['role'],section_id=sec['section_id'],measure_numbers=bars,
                selected_roles=sorted({b.get('phrase_role',voice['role']) for b in intent}),
                selected_patterns=sorted({b['texture'] for b in intent}),
                selected_activity=[b['activity'] for b in intent],
                actual_attacks=len(fresh),rest_events=sum(e['kind']=='rest' for e in local),
                rest_to_attack=sum(a['kind']=='rest' and bool(b['notes']) for a,b in zip(local,local[1:])),
                chord_sizes={str(n):count for n,count in sorted(Counter(len(e['notes']) for e in fresh).items())},
                distinct_bar_contents=len(set(signatures)),
                adjacent_same=dict(numerator=sum(a==b for a,b in pairs),denominator=len(pairs)),
                period_two=dict(numerator=sum(a==c and a!=b for a,b,c in ab),denominator=len(ab)),
                source_window=measure_source_density(source,measure_numbers=bars,voice_ids=[vid])))
    declarations=[]
    for w in plan['policy']['sampling']['variety']['repetition_windows']:
        bars=list(range(w['start_measure'],w['end_measure']+1))
        require(len(bars)>=2,'PHRASE_REPETITION_OBSERVABLE_WINDOW')
        target=[patterns[w['voice_id'],n] for n in bars]
        context=[patterns[w['context_voice_id'],n] for n in bars]
        require(len(set(context))>1,'PHRASE_REPETITION_CONTEXT_NOT_CHANGING')
        if w['intent']=='ostinato': require(len(set(target))==1,'PHRASE_OSTINATO_ACTUAL_MATERIAL')
        else:
            pitches={p for bar in target for _,_,_,notes in bar for p in notes}
            require(len(pitches)==1,'PHRASE_PEDAL_OR_REPEATED_NOTE_PITCH')
        section=next(s for s in plan['sections'] if s['section_id']==w['material_section'])
        require(any(t==patterns[w['voice_id'],n] for t in target for n in
            range(section['start_measure'],section['start_measure']+section['measure_count'])),
            'PHRASE_REPETITION_MATERIAL_REFERENCE')
        declarations.append(dict(**w,status='ACTUAL_MATERIAL_AND_CONTEXT_VERIFIED',cost_exemption=False))
    return dict(status='ACTUAL_PHRASE_ROLE_OBSERVED',policy_id=plan['policy']['policy_id'],
        voices=rows,repetition_declarations=declarations,
        repeated_attack_definition='fresh untied leaf; rests excluded; chord pitch tuple; tie/grace not attacks',
        human_musicality='NOT_COMPUTED',physical_playability='NOT_COMPUTED',exact_ink='NOT_COMPUTED')
