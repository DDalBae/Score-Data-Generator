"""Event-level role and seed observations, independent of the producer.

Whole-voice and fixed two-bar denominators never depend on a new phrase
partition. These are symbolic observations, not a musicality/ink score.
"""
from fractions import Fraction


def _q(value):
    return Fraction(value['numerator'], value['denominator'])


def streams(source):
    tied={n for r in source.get('relations',[]) if r['kind']=='tie'
        for n in r.get('note_ids',[])[1:]}
    rows={v['voice_id']:[] for v in source['voices']}
    for event in sorted(source['events'],key=lambda e:(e['measure_index'],_q(e['onset']),e['event_id'])):
        # Nonmetrical grace groups live outside these metrical events.
        fresh=tuple(n['sounding_midi'] for n in event['notes'] if n['note_id'] not in tied and 'sounding_midi' in n)
        rows[event['voice_id']].append((event['measure_index'],_q(event['onset']),_q(event['duration']),
            event['kind'],fresh,tuple(n['sounding_midi'] for n in event['notes'] if 'sounding_midi' in n)))
    return rows


def unpitched_observations(source):
    """Keep actual typed hits separate from pitched attack statistics."""
    result=[]
    for voice in source['voices']:
        events=sorted((e for e in source['events'] if e['voice_id']==voice['voice_id']),
            key=lambda e:(e['measure_index'],_q(e['onset']),e['event_id']))
        hits=[(e,tuple((n['instrument_id'],n['technique'],n['notehead_kind'])
            for n in e['notes'] if n.get('sound_kind')=='unpitched')) for e in events]
        attacks=[h for _,h in hits if h]
        if attacks:
            result.append(dict(voice_id=voice['voice_id'],hit_attacks=len(attacks),
                hit_leaves=sum(map(len,attacks)),distinct_hit_tuples=len(set(attacks)),
                adjacent_same_hit=dict(numerator=sum(a==b for a,b in zip(attacks,attacks[1:])),
                    denominator=max(0,len(attacks)-1)),sounding_pitch='UNSPECIFIED_BY_NOTATION'))
    return result


def statistics(rows):
    attacks=[r[4] for r in rows if r[4]]
    pairs=list(zip(attacks,attacks[1:])); triples=list(zip(attacks,attacks[1:],attacks[2:]))
    run=longest=0;previous=None
    for pitch in attacks:
        run=run+1 if pitch==previous else 1;longest=max(longest,run);previous=pitch
    return dict(attack_events=len(attacks),fresh_note_leaves=sum(map(len,attacks)),
        rest_events=sum(r[3]=='rest' for r in rows),distinct_pitch_tuples=len(set(attacks)),
        distinct_sounding_pitches=len({p for row in attacks for p in row}),
        nonzero_transitions=sum(a!=b for a,b in pairs),
        adjacent_same=dict(numerator=sum(a==b for a,b in pairs),denominator=len(pairs)),
        period_two=dict(numerator=sum(a==c and a!=b for a,b,c in triples),denominator=len(triples)),
        maximum_equal_run=longest)


def attack_motion(source):
    """Rest-separated melodic motion from the upper fresh note of each attack.

    A tied-only event carries the previous attack. Chords count once for
    melodic motion and by fresh leaf for activity. Hits have a separate observer.
    """
    result = {}
    for voice, rows in streams(source).items():
        by_bar = [0] * len(source['measures'])
        intervals = []
        previous = None
        longest = run = 0
        classes = set()
        for bar, _, _, kind, fresh, _ in rows:
            if kind in ('rest','mrest'):
                previous = None
                run = 0
            if not fresh:
                continue
            by_bar[bar-1] += len(fresh)
            classes.update(p % 12 for p in fresh)
            current = max(fresh)
            if previous is not None:
                intervals.append(abs(current-previous))
            run = run+1 if current == previous else 1
            longest = max(longest,run)
            previous = current
        result[voice] = dict(attack_leaves_per_bar=by_bar, pitch_classes=sorted(classes),
            adjacent_pairs=len(intervals), same=intervals.count(0),
            step=sum(1<=d<=2 for d in intervals), octave_or_more=sum(d>=12 for d in intervals),
            longest_equal_run=longest)
    return result


def signature(rows, *, contour=False):
    origin=next((r[4][0] for r in rows if r[4]),0)
    return tuple((bar,at.numerator,at.denominator,duration.numerator,duration.denominator,kind,
        tuple(p-origin for p in fresh) if contour else fresh) for bar,at,duration,kind,fresh,_ in rows)


def cell_coverage(source):
    """Bind every planned atom to its actual carrier; do not count ties as attacks.

    The existing sectional-form reader reconstructs the cells and rest choices
    from the immutable selection. This additional join measures complete
    realization, separately from fresh-attack motion observations.
    """
    from .contract import require
    events={e['event_id']:e for e in source['events']};seen=[];counts={}
    for cell in source['grammar_plan']['cells']:
        at=_q(cell['onset']);voice=cell['voice_id']
        row=counts.setdefault(voice,dict(planned_atoms=0,realized_atoms=0,pitched_atoms=0,unpitched_atoms=0,rest_atoms=0))
        require(len(cell['durations'])==len(cell['event_ids']),'ROLE_PLANNED_ATOM_COUNT')
        for duration,identity in zip(cell['durations'],cell['event_ids'],strict=True):
            value=Fraction(2**(duration['dots']+1)-1,duration['base']*2**duration['dots'])
            if duration['tuplet_ratio'] is not None:
                num,den=duration['tuplet_ratio'];value*=Fraction(den,num)
            require(identity in events,'ROLE_PLANNED_EVENT_MISSING')
            event=events[identity]
            require(event['voice_id']==voice and event['measure_index']==cell['measure_index']
                and _q(event['onset'])==at and _q(event['duration'])==value,'ROLE_PLANNED_EVENT_TIME')
            require(bool(event['notes'])==(event['kind']!='rest'),'ROLE_PLANNED_EVENT_KIND')
            seen.append(identity);at+=value;row['planned_atoms']+=1;row['realized_atoms']+=1
            kind=('unpitched_atoms' if event['notes'] and event['notes'][0].get('sound_kind')=='unpitched'
                else 'pitched_atoms' if event['notes'] else 'rest_atoms')
            row[kind]+=1
    require(len(seen)==len(set(seen)) and set(seen)==set(events),'ROLE_PLANNED_EVENT_BIJECTION')
    return [dict(voice_id=v,**row) for v,row in counts.items()]


def observe(source):
    from score_data_generator.notation.role_motion import selected, MOVING
    from score_data_generator.notation.advanced_tonality import held_measure
    plan=source.get('score_variation',{})
    events=streams(source);count=len(source['measures'])
    whole=[dict(voice_id=v,**statistics(rows)) for v,rows in events.items()]
    fixed=[dict(voice_id=v,measure_numbers=list(range(start,min(count,start+1)+1)),
        **statistics([r for r in rows if start<=r[0]<=start+1]))
        for v,rows in events.items() for start in range(1,count+1,2)]
    moving=[];relations=[];bass=[]
    if selected(plan):
        theory=plan.get('theory',{});parts={p['part_id']:p for p in source['parts']}
        pitched={v['voice_id'] for v in source['voices'] if parts[v['part_id']].get('sound_kind')!='unpitched'}
        ties={(s['voice_id'],m) for s in theory.get('suspensions',[]) for m in (s['from_measure'],s['from_measure']+1)}
        for sec in plan['sections']:
            start=sec['start_measure'];end=start+sec['measure_count']
            lead=next(s['lead_voice'] for s in plan.get('development',{}).get('sections',[]) if s['section_id']==sec['section_id']) if plan.get('development') else None
            for vid,rows in events.items():
                declared=[b for b in plan['bars'] if b['voice_id']==vid and start<=b['measure_index']<end]
                eligible=[b['measure_index'] for b in declared if vid in pitched and b['phrase_role'] in MOVING
                    and (vid,b['measure_index']) not in ties and not held_measure(theory,vid,b['measure_index'])]
                if eligible:
                    moving.append(dict(voice_id=vid,section_id=sec['section_id'],measure_numbers=eligible,
                        roles=sorted({b['phrase_role'] for b in declared if b['measure_index'] in eligible}),
                        **statistics([r for r in rows if r[0] in eligible])))
                selected_relations={b.get('development',{}).get('rhythm_relation') for b in declared}
                if lead and vid!=lead and selected_relations & {'independent','complementary'}:
                    own=[r for r in rows if start<=r[0]<end];other=[r for r in events[lead] if start<=r[0]<end]
                    relations.append(dict(voice_id=vid,lead_voice=lead,section_id=sec['section_id'],
                        relation=sorted(selected_relations & {'independent','complementary'}),
                        attack_events=statistics(own)['attack_events'],lead_attacks=statistics(other)['attack_events'],
                        identical_onset_duration_rest=tuple(r[:4] for r in own)==tuple(r[:4] for r in other)))
        cadential={c[k] for c in theory.get('cadences',[]) for k in ('from_harmony','to_harmony')}
        declarations=source.get('structured_harmony',{}).get('policy',{}).get('events',[])
        for voice in source['voices']:
            if voice['role']!='bass':continue
            for declaration,h in zip(declarations,source['harmonies'],strict=True):
                authority=declaration.get('bass')
                if (declaration['event_id'] in cadential or authority is None or authority.get('degree')!=1
                        or authority.get('octave_policy')!='phrase-register-bass-v1'):continue
                at=_q(h['anchor']['onset']);end=at+_q(h['duration']);bar=h['anchor']['measure_index']
                local=[r for r in events[voice['voice_id']] if r[0]==bar and at<=r[1]<end]
                internal=sum(bool(r[4]) and r[1]>at for r in local)
                bass.append(dict(voice_id=voice['voice_id'],harmony_id=h['harmony_id'],measure_index=bar,
                    onset=[at.numerator,at.denominator],internal_attack_events=internal,**statistics(local)))
    from .phrase_flow import observe as observe_flow
    return dict(status='ACTUAL_EVENT_OBSERVATIONS_NOT_PRODUCT_QUALIFICATION',whole_voice=whole,
        phrase_flow=observe_flow(source),
        **({'planned_cell_coverage':cell_coverage(source)} if selected(plan) else {}),
        fixed_two_bar_windows=fixed,moving_windows=moving,rhythm_relations=relations,bass_windows=bass,
        unpitched_voices=unpitched_observations(source),
        definition='Fresh untied leaves; rests do not reset history; grace excluded; partial tie counts only new leaves.',
        human_musicality='NOT_COMPUTED',physical_playability='NOT_COMPUTED',exact_ink='NOT_COMPUTED')
