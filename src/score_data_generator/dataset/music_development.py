"""Independent observations of whole-piece development and bounded clone checks."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from .contract import require
from .grouped_graph import _ratio

POLICY='purpose-driven-development-v1'
SAMPLER='rule-sampled-development-music-v1'

def validate(source):
    variation=source.get('score_variation',{})
    from score_data_generator.notation.music_development import selected
    if not selected(variation):return None
    if source.get('view_projection') is not None:
        return {'status':'PROJECTED_DEVELOPMENT_BOUND_TO_FULL_AUTHORITY'}
    if 'variety' in variation['policy'].get('sampling', {}):
        from .functional_dialogue import validate as validate_dialogue
        validate_dialogue(source)
    plan=variation.get('development')
    require(type(plan) is dict and plan['policy_id']==POLICY,'DEVELOPMENT_TYPED_INTENT')
    from score_data_generator.notation.music_development import sentence_selected
    phrase_observations=_validate_phrases(source) if sentence_selected(variation) else None
    sections=variation['sections'];purposes=plan['sections']
    require(len(sections)==len(purposes) and 2<=len(sections)<=16,'DEVELOPMENT_SECTION_COUNT')
    form=source['grammar_plan']['policy']['section_form'];materials=form['motives'];resolved={}
    voices={v['voice_id']:v for v in source['voices']}
    from score_data_generator.notation.phrase_texture import support_motives
    support = support_motives(plan,form)
    from score_data_generator.notation.music_development import answering_dynamics
    replies = answering_dynamics(plan)
    held={n for r in source['relations'] if r['kind']=='tie' for n in r.get('note_ids',[])[1:]}
    cursor=1;observations=[]
    for sec,p in zip(sections,purposes,strict=True):
        require(sec['section_id']==p['section_id'] and sec['start_measure']==cursor,'DEVELOPMENT_CONTIGUOUS_SOURCE_TIME')
        end=cursor+sec['measure_count'];cursor=end
        require(p['lead_voice'] in voices, 'DEVELOPMENT_LEAD_ROLE')
        role = voices[p['lead_voice']]['role']
        if role == 'broken_chord':
            from score_data_generator.notation.music_development import compatible_flexible_harmony
            sampling = variation['policy']['sampling']
            choices = sampling['variety']
            require(sentence_selected(variation) and sampling['logical_family']=='grouped_piano'
                and choices['accompaniment']=='auto' and sampling['harmony_mode']=='auto'
                and compatible_flexible_harmony(sampling) and not choices['repetition_windows']
                and choices.get('phrase_interaction')!='ostinato'
                and p['purpose'] in ('response','contrast','development','transition','climax'),
                'DEVELOPMENT_CHORD_FOREGROUND_AUTHORITY')
            lanes = [b for b in variation['bars'] if b['section_id']==sec['section_id']
                     and b['phrase_role']=='lead']
            require(len(lanes)==sec['measure_count'] and all(b['voice_id']==p['lead_voice']
                and b['development']['rhythm_relation']=='material' for b in lanes)
                and all(r['responder']==p['lead_voice'] for r in plan.get('interactions',())
                        if r['section_id']==sec['section_id']), 'DEVELOPMENT_CHORD_FOREGROUND_BINDING')
        elif role=='bass':
            from .guitar_surface import check_bass_lead
            check_bass_lead(source,sec,p,voices)
        else:
            require(role!='rhythm', 'DEVELOPMENT_LEAD_ROLE')
        require(p['reference'] is None or p['reference'] in resolved,'DEVELOPMENT_EARLIER_REFERENCE')
        require(p['material_ref']==('develop_'+p['reference'] if p['reference'] else p['material_ref']) and (p['reference'] is not None or not p['material_ref'].startswith('develop_'))
            and p['material_ref'] in materials,'DEVELOPMENT_MATERIAL_REFERENCE')
        values=list(resolved[p['reference']] if p['reference'] else materials[p['material_ref']])
        for op in p['operations']:
            kind=op['kind']
            if kind=='fragment':
                require(2<=op['value']<=len(values),'DEVELOPMENT_FRAGMENT_SCOPE');values=values[:op['value']]
            elif kind=='sequence':
                step=op.get('value')
                require(len(values)==3 and type(step) is int and step in (-2,-1,1,2),
                        'DEVELOPMENT_SEQUENCE_SCOPE')
                values=values+[n+step for n in values]
            elif kind=='retrograde':values=list(reversed(values))
            elif kind=='inversion':values=[2*op['value']-v for v in values]
            elif kind=='rotate':
                i=op['value'];require(0<=i<len(values),'DEVELOPMENT_ROTATION');values=values[i:]+values[:i]
            elif kind=='diatonic_shift':values=[v+op['value'] for v in values]
            else:require(False,'DEVELOPMENT_OPERATION')
        require(materials['develop_'+sec['section_id']]==values,'DEVELOPMENT_ORDERED_MOTIVE')
        resolved[sec['section_id']]=values
        events=[e for e in source['events'] if sec['start_measure']<=e['measure_index']<end]
        voice_rows=[]
        for identity,voice in voices.items():
            actual=sorted((e for e in events if e['voice_id']==identity),key=lambda e:(e['measure_index'],_ratio(e['onset'])))
            notes=[n['sounding_midi'] for e in actual for n in e['notes'] if 'sounding_midi' in n]
            rest=sum((_ratio(e['duration']) for e in actual if not e['notes']),Fraction(0))
            attacks=sum(n['note_id'] not in held for e in actual for n in e['notes'])
            planned=form['motives']['develop_'+sec['section_id']]
            part=next(p for p in source['parts'] if p['part_id']==voice['part_id'])
            pitched=[e for e in actual if len(e['notes'])==1 and 'written_pitch' in e['notes'][0]]
            from score_data_generator.notation.musical_variety import selected as varied
            if varied(variation):
                from score_data_generator.notation.tonal_grammar import metric_groups
                groups=metric_groups(variation['meter'])
                anchors={sum(groups[:i],Fraction(0)) for i in range(len(groups))}
                harmonic={(h['measure_index'],Fraction(*h['onset'])) for h in variation['theory']['intervals']}
                pitched=[e for e in pitched if _ratio(e['onset']) in anchors or
                    (e['measure_index'],_ratio(e['onset'])) in harmonic]
            directions=[]
            phase_start = 0
            for ordinal,(a,b) in enumerate(zip(pitched,pitched[1:]),1):
                if (identity,b['measure_index']) in support:
                    current,planned = support[identity,b['measure_index']]
                    if support[identity,a['measure_index']][0] != current:
                        phase_start = ordinal
                        continue
                if b['notes'][0]['note_id'] in held:continue
                pa,pb=(e['notes'][0]['written_pitch'] for e in (a,b))
                actual_delta=7*(pb['octave']-pa['octave'])+'cdefgab'.index(pb['step'])-'cdefgab'.index(pa['step'])
                index=ordinal-phase_start
                wanted=planned[index%len(planned)]-planned[(index-1)%len(planned)]
                directions.append((wanted,actual_delta))
            moving=[(a,b) for a,b in directions if a]
            voice_rows.append(dict(voice_id=identity,role=voice['role'],new_leaf_attacks=attacks,
                held_leaf_continuations=sum(n['note_id'] in held for e in actual for n in e['notes']),
                rest_whole=[rest.numerator,rest.denominator],range=[min(notes),max(notes)] if notes else None,
                ordered_contour=[b-a for a,b in zip(notes,notes[1:])],
                harmonically_adapted_motive=dict(nonzero_direction_targets=len(moving),
                    matching_directions=sum((a>0)-(a<0)==(b>0)-(b<0) for a,b in moving),
                    repeated_material_targets=sum(a==0 for a,b in directions),
                    **({'target_scope':'structural_metric_or_harmony_attacks'} if varied(variation) else {}),
                    excludes_tie_continuations=True,literal_pitch_copy_claim=False)))
            declared=[b for b in variation['bars'] if b['voice_id']==identity and b['section_id']==sec['section_id']]
            for bar in declared:
                if bar['activity']=='silence':
                    require(not any(e['notes'] for e in actual if e['measure_index']==bar['measure_index']),
                        'DEVELOPMENT_DECLARED_REST_ACTUALLY_SOUNDED')
        lead=next(v for v in voice_rows if v['voice_id']==p['lead_voice'])
        require(lead['new_leaf_attacks']>0,'DEVELOPMENT_LEAD_MUST_ACTUALLY_ATTACK')
        controls=[c for c in source['notation_controls'] if any(e['event_id'] in c.get('event_ids',[]) for e in events)]
        lead_events=[e for e in events if e['voice_id']==p['lead_voice'] and e['notes']]
        from score_data_generator.notation.musical_variety import selected as varied, options
        expression_enabled=not varied(variation) or options(variation)['expression']
        response_mark = None
        if expression_enabled:
            reply = replies.get(sec['section_id'])
            if reply:
                from .expression_plan_graph import require_response_dynamic
                response_mark = require_response_dynamic(events, controls, held, reply['responder'],
                    reply['measure_index'], Fraction(*reply['response_onset']), p['dynamic'])
            else:
                require(any(c['kind']=='dynamic' and c['value']==p['dynamic']
                    and any(e['event_id'] in c.get('event_ids',[]) for e in lead_events) for c in controls),
                    'DEVELOPMENT_SECTION_DYNAMIC_ACTUALLY_ATTACHED')
        harmonies=[h for h in variation['theory']['intervals'] if h['section_ref']==sec['section_id']]
        observations.append(dict(section_id=sec['section_id'],purpose=p['purpose'],
            source_bars=[sec['start_measure'],end-1],material_reference=p['material_ref'],
            ordered_operations=p['operations'],rhythm_transform=p['rhythm_transform'],
            planned_lead=p['lead_voice'],tension_design_proxy=p['tension_proxy'],
            actual_harmonic_intervals=len(harmonies),voices=voice_rows,
            actual_control_kinds=dict(Counter(c['kind'] for c in controls)),
            **({'response_dynamic_id': response_mark} if response_mark else {})))
    require(cursor==len(source['measures'])+1,'DEVELOPMENT_WHOLE_SOURCE_COUNT')
    return dict(status='ACTUAL_DEVELOPMENT_SOURCE_VERIFIED',sections=observations,
        source_measures=len(source['measures']),human_tension='NOT_COMPUTED',
        human_musicality='NOT_COMPUTED',**({'phrases':phrase_observations} if phrase_observations is not None else {}))


def _validate_phrases(source):
    """Independently bind phrase references and literal source time to music."""
    from score_data_generator.notation.music_development import SENTENCE_ALGORITHM
    variation=source['score_variation'];development=variation['development']
    require(development.get('phrase_algorithm')==SENTENCE_ALGORITHM,'DEVELOPMENT_PHRASE_ALGORITHM')
    phrases=development.get('phrases')
    require(type(phrases) is list and phrases,'DEVELOPMENT_PHRASE_PLAN')
    required={'phrase_id','voice_id','section_id','start_measure','end_measure','minimum_attack_bars'}
    from score_data_generator.notation.music_development import interlocking
    from score_data_generator.notation.phrase_texture import MOTIVE_TRANSFORMS
    from score_data_generator.notation.pulse_plan import selected as pulse_selected
    pulses = pulse_selected(variation)
    support = {v['voice_id'] for v in source['voices'] if v['role']=='support'} if interlocking(variation) else set()
    for p in phrases:
        require(type(p) is dict and type(p.get('voice_id')) is str,'DEVELOPMENT_PHRASE_FIELDS')
        if p['voice_id'] in support:
            require(set(p)==required|{'motive_transform'} and p['motive_transform'] in MOTIVE_TRANSFORMS,
                'DEVELOPMENT_SUPPORT_MOTIVE_TRANSFORM')
        else:
            require(set(p)==required,'DEVELOPMENT_PHRASE_FIELDS')
    by_id={p['phrase_id']:p for p in phrases}
    require(len(by_id)==len(phrases),'DEVELOPMENT_PHRASE_IDENTITY')
    rows={(r['voice_id'],r['measure_index']):r for r in variation['bars']}
    sections={s['section_id']:s for s in variation['sections']}
    voices={v['voice_id']:v for v in source['voices']}
    incoming={n for r in source['relations'] if r['kind']=='tie' for n in r['note_ids'][1:]}
    covered=set();observations=[]
    for phrase in phrases:
        voice=phrase['voice_id'];sec=sections.get(phrase['section_id'])
        start,end=phrase['start_measure'],phrase['end_measure'];minimum=phrase['minimum_attack_bars']
        require(voice in voices and sec is not None and type(start) is int and type(end) is int
            and sec['start_measure']<=start<=end<sec['start_measure']+sec['measure_count']
            and end-start<(6 if pulses else 4) and type(minimum) is int and 0<=minimum<=min(2,end-start+1),
            'DEVELOPMENT_PHRASE_FRAME')
        actual=[e for e in source['events'] if e['voice_id']==voice and start<=e['measure_index']<=end]
        attack_bars={e['measure_index'] for e in actual if any(n['note_id'] not in incoming for n in e['notes'])}
        require(len(attack_bars)>=minimum,'DEVELOPMENT_PHRASE_ACTUAL_ATTACK_BARS')
        rests=[];factors=[]
        for number in range(start,end+1):
            key=voice,number;require(key in rows and key not in covered,'DEVELOPMENT_PHRASE_PARTITION')
            covered.add(key);row=rows[key];d=row['development']
            require(('pulse_contour' in d)==pulses,'DEVELOPMENT_PULSE_CONTEXT')
            if pulses:
                from score_data_generator.notation.tonal_grammar import metric_groups
                from score_data_generator.notation.rule_sampling import RHYTHM_LIMITS
                groups = metric_groups(variation['meter'])
                limit = RHYTHM_LIMITS[int(variation['policy']['difficulty'][1])-1]
                require(type(d['pulse_contour']) is list and len(d['pulse_contour'])==len(groups)
                    and all(type(n) is int and 0 < n <= limit*span
                            for n,span in zip(d['pulse_contour'],groups)),
                    'DEVELOPMENT_PULSE_DOMAIN')
            require(d.get('phrase_id')==phrase['phrase_id'] and row['section_id']==phrase['section_id'],
                'DEVELOPMENT_PHRASE_MEMBERSHIP')
            wanted={'identity':[1,1],'augment':[2,1],'diminish':[1,2]}.get(d['rhythm_transform'])
            require(wanted is not None and d.get('duration_factor')==wanted,'DEVELOPMENT_PHRASE_DURATION_FACTOR')
            require(d.get('rhythm_material_scope')=='latent-metric-packet','DEVELOPMENT_PHRASE_MATERIAL_SCOPE')
            material=by_id.get(d.get('material_phrase_id'))
            require(material is not None and material['voice_id']==d['material_voice']
                and material['section_id']==d['material_section']
                and material['start_measure']<=d['material_measure']<=material['end_measure'],
                'DEVELOPMENT_PHRASE_MATERIAL_OWNER')
            original=rows.get((d['material_voice'],d['material_measure']))
            require(original is not None and original['activity']==d['material_activity']
                and original['activity']!='silence','DEVELOPMENT_PHRASE_MATERIAL_ACTIVITY')
            if row['activity']=='silence':
                require(not any(e['notes'] for e in actual if e['measure_index']==number),
                    'DEVELOPMENT_PHRASE_DECLARED_SILENCE')
                rests.append(number)
            factors.append(wanted)
        observations.append(dict(phrase_id=phrase['phrase_id'],voice_id=voice,
            source_measures=[start,end],actual_attack_bars=sorted(attack_bars),silent_bars=rests,
            reentry_bars=[m for m in sorted(attack_bars) if m-1 in rests],duration_factors=factors,
            rhythm_material_scope='latent-metric-packet',performed_bar_copy_claim=False))
    require(covered==set(rows),'DEVELOPMENT_PHRASE_COMPLETE_PARTITION')
    _validate_phrase_packets(source,rows)
    return observations


def _expected_phrase_packet(selection, reference, span, group, *, role,
        force_attacks=False, min_atoms=1, max_base_override=None,
        reserve_carrier=True, material_scale=Fraction(1)):
    """Reuse only this reader's exact latent sampler calculation, not Cells."""
    from score_data_generator.notation.rule_sampling import _ordinary_packet
    def calculate():
        return _ordinary_packet(selection, reference, span, group, role=role,
            force_attacks=force_attacks, min_atoms=min_atoms,
            max_base_override=max_base_override, reserve_carrier=reserve_carrier,
            material_scale=material_scale)
    if type(span) is not Fraction or type(material_scale) is not Fraction:
        return calculate()  # Preserve the pure sampler's original rejection.
    from .validation_session import operation_computation_result
    inputs = dict(selection=selection, reference=reference,
        span=dict(numerator=span.numerator, denominator=span.denominator), group=group, role=role,
        force_attacks=force_attacks, min_atoms=min_atoms, max_base_override=max_base_override,
        reserve_carrier=reserve_carrier,
        material_scale=dict(numerator=material_scale.numerator, denominator=material_scale.denominator))
    def compute():
        material, rests, beam = calculate()
        return dict(material=[[
            ['fraction', base.numerator, base.denominator] if type(base) is Fraction else ['int', base],
            dots, list(ratio) if ratio is not None else None] for base,dots,ratio in material],
            rests=list(rests), beam=beam)
    value, _ = operation_computation_result('dataset.music_development.expected_latent_packet',
        'complete_ordinary_packet_inputs_v1', inputs, compute)
    material = tuple((Fraction(base[1],base[2]) if base[0]=='fraction' else base[1],
        dots, tuple(ratio) if ratio is not None else None) for base,dots,ratio in value['material'])
    return material, tuple(value['rests']), value['beam']


def _validate_phrase_packets(source,rows):
    """Recover latent atoms with the pure sampler, scale independently, compare Cells.

    Explicit tuplet windows, holds and chord-texture cells keep their own exact
    readers. Ordinary metrical melody packets are compared in full here; this
    does not replace any pitch, tie, cadence or Cell ownership check.
    """
    from score_data_generator.notation.rule_music import roll_measure
    from score_data_generator.notation.advanced_tonality import held_measure
    from .grammar_plan import _active
    from .phrase_flow import entry_audit
    entry_audit(source)
    variation=source['score_variation'];policy=source['grammar_plan']['policy']
    metric=policy.get('metric_rhythm')
    if metric is None:return
    theory=variation['theory'];selection=variation['policy']
    # A cadence can now land on beat one. Recover its preceding melody
    # obligation by reference, independently of the producer descriptor.
    from score_data_generator.notation.music_development import evolving, interlocking
    approaches = set()
    if interlocking(variation):
        origins = {c['from_harmony'] for c in theory['cadences']}
        approaches = {h['measure_index'] for h in theory['intervals']
                      if h['harmony_ref'] in origins}
    arrivals = {c['to_harmony'] for c in theory['cadences']}
    landings = {h['measure_index'] for h in theory['intervals']
                if h['harmony_ref'] in arrivals}
    if not evolving(variation):
        landings.update(s['start_measure']+s['measure_count']-1 for s in variation['sections'])
    voices={v['voice_id']:v for v in source['voices']}
    ties=(policy.get('state_context') or {}).get('ties',())
    for (voice,number),row in rows.items():
        if voices[voice]['role']!='melody' or held_measure(theory,voice,number):continue
        from .functional_dialogue import binding
        if binding(source, voice, number) is not None:
            # The full performed motif/release is checked by validate_dialogue.
            continue
        state=_active(source['state_timeline'],voices[voice]['semantic_staff_id'],number,Fraction(0))
        if any(s['staff_id']==voices[voice]['semantic_staff_id'] and s['measure_index']==number
                and _ratio(s['onset']) for s in source['state_timeline']):continue
        full_force=(number in approaches
            or number in landings
            or any(t['voice_id']==voice and number in (t['from_measure'],t['from_measure']+1) for t in ties)
            or any(s['voice_id']==voice and s['measure_index']==number and 'group' not in s
                   for s in metric.get('slurs') or ()))
        d=row['development'];factor=Fraction(*d['duration_factor'])
        reference={**row,'voice_id':d['material_voice'],'reference_section':d['material_section'],
            'measure_index':d['material_measure'],'activity':d['material_activity'],
            'phrase_id':d['material_phrase_id']}
        reference.pop('development')
        at=Fraction(0)
        for group,beats in enumerate(state['beat_groups']):
            linked = any(s['voice_id']==voice and s['measure_index']==number and s.get('group')==group
                         for s in metric.get('slurs') or ())
            force = full_force or linked
            if 'pulse_contour' in d:
                reference['pulse_count']=d['pulse_contour'][group]
            span=Fraction(beats,state['meter_unit']);end=at+span
            if 'pulse_join' in d and d['entry_plan'][group] in ('span_head','span_tail'):
                # entry_audit reconstructed all attacks over *both* pulses.
                # A cadence can forbid rests without requiring a new attack on
                # each beat. Still reject any displaced mandatory local span.
                require(not linked and not any(s['voice_id']==voice and s['measure_index']==number
                    for s in metric.get('slurs') or ()) and not any(
                    w['voice_id']==voice and w['measure_index']==number for w in metric['windows'])
                    and not any(t['voice_id']==voice and number in (t['from_measure'],t['from_measure']+1)
                    for t in ties),'DEVELOPMENT_JOIN_PROTECTED_WINDOW')
                at=end
                continue
            if group==0 and number==roll_measure(selection, theory):at=end;continue
            windows=[w for w in metric['windows'] if w['voice_id']==voice and w['measure_index']==number
                and max(at,Fraction(*w['onset']))<min(end,Fraction(*w['onset'])+Fraction(*w['span']))]
            if windows:at=end;continue
            minimum=2 if group==0 and any(t['voice_id']==voice and t['from_measure']+1==number
                for t in theory.get('suspensions',())) else 1
            if minimum == 2:
                # Reconstruct the need for a departing attack from the actual
                # meter, dominant duration and cadence endpoint, not a receipt.
                incomplete = {c['from_harmony'] for c in theory['cadences']
                              if c['kind'] in ('IAC', 'modal_IAC')}
                if any(h['measure_index'] == number and h['degree'] == 5
                       and h['harmony_ref'] in incomplete and Fraction(*h['onset']) == at
                       and Fraction(*h['duration']) == span for h in theory['intervals']):
                    minimum = 3
            if linked:
                minimum = max(2, minimum)
            if not force and minimum==1 and d.get('entry_plan') and d['entry_plan'][group]!='material':
                # Both melodic and inner entries were checked above.
                at=end
                continue
            material,rests,_=_expected_phrase_packet(selection,reference,span/factor,group,role='melody',
                force_attacks=force,min_atoms=minimum,material_scale=factor,reserve_carrier=False)
            durations=tuple(Fraction(2**(dots+1)-1,2**dots)/base*factor for base,dots,_ in material)
            if 'pulse_contour' not in d and d.get('rhythm_relation')=='complementary' and len(durations)>1:
                durations=durations[1:]+durations[:1]
                rests=tuple(sorted((i-1)%len(durations) for i in rests))
            if not force and row['activity']=='silence':rests=tuple(range(len(durations)))
            events=sorted((e for e in source['events'] if e['voice_id']==voice and e['measure_index']==number
                and at<=_ratio(e['onset'])<end),key=lambda e:_ratio(e['onset']))
            cursor=at;expected=[]
            for index,duration in enumerate(durations):
                expected.append((cursor,duration,index in rests));cursor+=duration
            if evolving(variation) and len(rests)>1 and not force and minimum==1:
                # Rebuild silent intervals from absolute boundaries. They
                # may contract only inside this group, with no lost attack.
                from score_data_generator.notation.binary_rhythm import split_binary
                from itertools import groupby
                result=[]
                for resting,rows_ in groupby(expected,key=lambda v:v[2]):
                    run=list(rows_)
                    if resting and len(run)>1:
                        t=run[0][0]
                        atoms=split_binary(run[-1][0]+run[-1][1]-t,max_dots=1)
                        limit=(8,16,16,32,32)[int(selection['difficulty'][1])-1]
                        if (len(atoms)<len(run) and ((t-at)*atoms[0][0]).denominator==1
                                and all(a[0]<=limit for a in atoms)):
                            run=[]
                            for base,dots,_ in atoms:
                                duration=Fraction(2**(dots+1)-1,base*2**dots)
                                run.append((t,duration,True));t+=duration
                    result.extend(run)
                expected=result
            require(cursor==end and [(_ratio(e['onset']),_ratio(e['duration']),not bool(e['notes'])) for e in events]==expected,
                'DEVELOPMENT_PHRASE_LITERAL_PACKET')
            at=end

def ordered_signature(source):
    """No IDs, titles, global transpose, tempo, font or capture in content keys."""
    role={v['voice_id']:(i,v['role']) for i,v in enumerate(source['voices'])}
    events={v:sorted((e for e in source['events'] if e['voice_id']==v),key=lambda e:(e['measure_index'],_ratio(e['onset']))) for v in role}
    first={v:next((n['sounding_midi'] for e in rows for n in e['notes'] if 'sounding_midi' in n),0) for v,rows in events.items()}
    rows=[]
    for m in source['measures']:
        token=[]
        for voice,values in events.items():
            for e in values:
                if e['measure_index']!=m['number']:continue
                pitches=tuple(n['sounding_midi']-first[voice] if 'sounding_midi' in n else
                    ('hit',n['instrument_id'],n['technique'],n['notehead_kind'])
                    for n in e['notes'])
                token.append((role[voice],_ratio(e['onset']),_ratio(e['duration']),pitches))
        theory=source.get('score_variation',{}).get('theory',{})
        harmonic=[(h['onset'],h['duration'],h['degree'],h['function']) for h in theory.get('intervals',[]) if h['measure_index']==m['number']]
        value=(token,harmonic)
        rows.append(sha256(json.dumps(value,default=str,sort_keys=True,separators=(',',':')).encode()).hexdigest())
    plan=source.get('score_variation',{})
    return dict(bar_tokens=rows,section_order=[s['function'] for s in plan.get('sections',[])],
        role_activity=[(role[b['voice_id']],b['section_id'],b['activity']) for b in plan.get('bars',[])],
        musical_values_sha256=sha256(''.join(rows).encode()).hexdigest(),
        intentional_within_piece_references=[(p['section_id'],p['reference']) for p in plan.get('development',{}).get('sections',[]) if p['reference']])

def compare_signatures(signatures,*,max_pairs=256,threshold=(9,10)):
    """Histogram prefilter followed by bounded ordered common-subsequence DP."""
    require(type(signatures) is list and 1<=len(signatures)<=64 and type(max_pairs) is int and 1<=max_pairs<=2048,
        'DEVELOPMENT_COMPARISON_BOUND')
    require(tuple(threshold)==(9,10),'DEVELOPMENT_DECLARED_CLONE_THRESHOLD')
    rows=[];prefiltered=0
    for i,a in enumerate(signatures):
        require(1<=len(a['bar_tokens'])<=128,'DEVELOPMENT_SIGNATURE_LENGTH')
        for j,b in enumerate(signatures[:i]):
            shared=sum((Counter(a['bar_tokens'])&Counter(b['bar_tokens'])).values())
            if shared*2<max(len(a['bar_tokens']),len(b['bar_tokens'])):
                prefiltered+=1;continue
            require(len(rows)<max_pairs,'DEVELOPMENT_COMPARISON_BUDGET_EXHAUSTED')
            table=[0]*(len(b['bar_tokens'])+1)
            for x in a['bar_tokens']:
                before=0
                for k,y in enumerate(b['bar_tokens'],1):
                    old=table[k];table[k]=before+1 if x==y else max(table[k],table[k-1]);before=old
            common=table[-1];den=max(len(a['bar_tokens']),len(b['bar_tokens']))
            rows.append(dict(a=i,b=j,ordered_common_bars=common,denominator=den,
                near_clone=common*threshold[1]>=den*threshold[0],
                same_section_order=a['section_order']==b['section_order']))
    return dict(comparisons=rows,prefiltered_pairs=prefiltered,total_pairs=len(signatures)*(len(signatures)-1)//2,
        threshold=list(threshold),within_piece_return_is_not_cross_piece_clone=True)

