"""Whole-piece purposes compiled into the existing form/Cell/expression owners.

This is a component planner, never an event builder. Its tension values are
design controls, not measurements of human listening. Historical samplers do
not enter this explicitly selected policy.
"""
from copy import deepcopy
from fractions import Fraction

POLICY = 'purpose-driven-development-v1'
SENTENCE_ALGORITHM = 'bounded-phrase-material-rhythm-v1'


def sentence_selected(value):
    from .selection_law import mode_for
    return (isinstance(value,dict)
        and value.get('policy',value).get('policy_id')=='rule-sampled-varied-tonal-music-v4'
        and mode_for(value) is not None and selected(value))
SAMPLER = 'rule-sampled-development-music-v1'


def motive_cost(current, target, previous=None, delta=None):
    """Harmonically adapted ordered motive preference in the new profile.

    Candidate legality, tendency, range and cadence stay outside this cost.
    A material's direction must influence the path, rather than being swamped
    by the old near-centre/minimum-motion preference. Repeated material degrees
    still prefer repetition. This is not literal pitch copying across harmony.
    """
    distance=(current[1]-target)%7
    cost=16*min(distance,7-distance)
    if previous is not None and delta is not None:
        actual=current[1]-previous[1]
        cost+=6*abs(actual-delta)
        if delta and (actual>0)-(actual<0)!=(delta>0)-(delta<0):cost+=12
    return cost


def selected(value):
    if not isinstance(value,dict):return False
    s=value.get('policy',value)
    if s.get('policy_id') in ('rule-sampled-varied-tonal-music-v1','rule-sampled-varied-tonal-music-v2','rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4'):
        return s.get('sampling',s)['variety']['development']
    return s.get('policy_id')==SAMPLER or (s.get('policy_id')=='rule-sampled-advanced-tonal-music-v1'
        and s.get('sampling',s).get('advanced_harmony',{}).get('development') is True)


def movable_phrases(selection):
    """Only move boundaries for automatic tonal plans without fixed windows."""
    if not sentence_selected(selection):
        return False
    sampling = selection.get('policy', selection)['sampling']
    variety = sampling['variety']
    return (sampling['logical_family'] == 'grouped_piano'
            and sampling.get('harmony_mode') == 'auto'
            and not sampling.get('advanced_harmony')
            and not variety.get('repetition_windows')
            and variety.get('phrase_interaction') != 'ostinato')


def _phrase_lengths(selection, purposes, count):
    """A short close still has two functional intervals in its final bar."""
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    law, = laws_for(mode_for(selection), selection['root_seed'], 'form', ('span',))
    if 'contrast' in purposes and 'return' not in purposes and count >= 8:
        purposes.insert(-1, 'return')
    # Optional elaboration always precedes a structural goal. A fragment
    # needs a complete bar to speak and another for its cadence.
    if len(purposes) < 16 and 2 * len(purposes) + 1 <= count:
        at = next((i for i, p in enumerate(purposes) if p in ('return','climax')), len(purposes)-1)
        kind = draw(law, address(selection, 'structure', 'elaboration'),
                    (None, 'development', 'transition'), costs=(0, 1, 1))
        if kind:
            purposes.insert(at, kind)
    lengths = [2] * len(purposes)
    lengths[-1] = 1
    for ordinal in range(count - sum(lengths)):
        domain = tuple(i for i, n in enumerate(lengths) if n < 32)
        at = draw(law, address(selection, 'structure', 'phrase_extension', ordinal), domain,
                  costs=[lengths[i] + int(purposes[i] in ('transition', 'closure')) for i in domain])
        lengths[at] += 1
    return lengths


def sections(selection, count):
    from .rule_sampling import address, choose
    purposes = ['exposition', 'closure']
    if count >= 8:
        purposes = ['exposition', 'response', 'return', 'closure']
    if count >= 16:
        purposes = ['exposition', 'response', 'development', 'climax', 'return', 'closure']
    if count >= 32:
        extras = choose(address(selection, 'structure', 'development_extent'), (1, 2, 3))
        if extras >= 1: purposes.insert(3, 'contrast')
        if extras >= 2: purposes.insert(0, 'introduction')
        if extras >= 3: purposes.insert(-2, 'transition')
    if count >= 80:
        purposes[4:4] = ['development', 'response', 'contrast']
    from .role_motion import selected as role_selected, purposes as role_purposes
    if role_selected(selection):
        purposes = role_purposes(selection, count)
    lengths = (_phrase_lengths(selection, purposes, count)
               if movable_phrases(selection) and count >= 8 else [2] * len(purposes))
    for ordinal in range(count-sum(lengths)):
        legal = [i for i, length in enumerate(lengths) if length < 32]
        at = choose(address(selection, 'structure', 'development_length', ordinal), legal,
            weights=[3 if purposes[i] in ('exposition','development','return') else 1 for i in legal])
        lengths[at] += 1
    assert sum(lengths) == count and len(lengths) <= 16
    functions = dict(exposition='statement', closure='coda', climax='development')
    rows=[]; start=1
    for i, (purpose, length) in enumerate(zip(purposes,lengths,strict=True)):
        rows.append(dict(section_id='s'+str(i+1),start_measure=start,measure_count=length,
            function=functions.get(purpose,purpose)))
        start += length
    return rows, purposes


def intent(selection, spans, voices):
    from .rule_sampling import address, choose
    actual,purposes=sections(selection,sum(s['measure_count'] for s in spans))
    if actual != spans: raise ValueError('DEVELOPMENT_SECTION_BINDING')
    moving=[v for v,role in voices if role not in ('bass','rhythm','broken_chord')]
    if not moving: raise ValueError('DEVELOPMENT_MELODIC_TOPOLOGY')
    exposition=purposes.index('exposition'); first=spans[exposition]['section_id']
    values=[]; previous=None
    for i,(sec,purpose) in enumerate(zip(spans,purposes,strict=True)):
        independent=purpose in ('introduction','exposition','contrast')
        reference=None if independent else first
        if movable_phrases(selection) and purpose in ('transition','development','climax','closure'):
            from .selection_law import draw, laws_for, mode_for
            law, = laws_for(mode_for(selection), selection['root_seed'], 'form', ('span',))
            sources = [s['section_id'] for s in spans[exposition:i]]
            reference = draw(law, address(selection, 'motive', 'earlier_phrase', sec['section_id']),
                             sources, costs=[int(j not in (0,len(sources)-1)) for j in range(len(sources))])
        operations=[]
        if purpose=='response': operations=[dict(kind='retrograde')]
        elif purpose=='development': operations=[dict(kind='inversion',value=0),dict(kind='fragment',value=3)]
        elif purpose=='climax': operations=[dict(kind='rotate',value=1),dict(kind='diatonic_shift',value=1)]
        elif purpose=='closure': operations=[dict(kind='fragment',value=2)]
        elif purpose=='transition': operations=[dict(kind='retrograde'),dict(kind='rotate',value=1)]
        from .musical_variety import selected as varied
        if varied(selection) and purpose in ('development','climax','transition'):
            operations=choose(address(selection,'motive','development_operation',sec['section_id']),(
                [dict(kind='inversion',value=0)], [dict(kind='retrograde')],
                [dict(kind='rotate',value=1)], [dict(kind='diatonic_shift',value=1)],
                [dict(kind='fragment',value=3)]))
        lead=choose(address(selection,'activity','development_lead',sec['section_id']),
            [v for v in moving if v!=previous] or moving)
        previous=lead
        tension={'introduction':1,'exposition':2,'response':3,'development':4,
            'contrast':2,'climax':5,'transition':3,'return':2,'closure':1}[purpose]
        rhythm=('augment' if purpose in ('introduction','closure') else 'diminish'
            if purpose in ('development','climax') else 'identity')
        if varied(selection) and purpose in ('development','climax','response','contrast'):
            rhythm=choose(address(selection,'rhythm','development_transform',sec['section_id']),
                ('identity','augment','diminish'),weights=(3,1,2))
        dynamic = 'f' if tension>=4 else 'mf' if tension==3 else 'p'
        if movable_phrases(selection):
            from .selection_law import draw, laws_for, mode_for
            laws = laws_for(mode_for(selection), selection['root_seed'], 'phrase_expression', (sec['section_id'],))
            levels = ('p','mf') if purpose == 'closure' else ('mf','f') if tension >= 4 else ('p','mf','f')
            dynamic = draw(laws[0],address(selection,'expression','phrase_dynamic',sec['section_id'],purpose),
                levels,costs=[3*int(level != dynamic) + 2*int(bool(values) and level == values[-1]['dynamic'])
                              for level in levels])
        values.append(dict(section_id=sec['section_id'],purpose=purpose,reference=reference,
            material_ref='m'+str(1+i%2) if independent else 'develop_'+reference,
            operations=operations,rhythm_transform=rhythm,lead_voice=lead,
            harmonic_activity=tension,tension_proxy=tension*200,
            dynamic=dynamic))
    return dict(policy_id=POLICY,sections=values)


def condition_bars(selection, spans, voices, rows, development, theory=None):
    """Reserve role activity, register and actual material addresses before cells."""
    by_id={s['section_id']:s for s in spans}
    plans={s['section_id']:s for s in development['sections']}
    roles=dict(voices)
    tied={(s['voice_id'], m) for s in (theory or {}).get('suspensions',[])
        for m in (s['from_measure'],s['from_measure']+1)}
    if sentence_selected(selection):
        # A pedal owns two consecutive ties, including their final arrival.
        # This sounding obligation does not extend held_measure's duration.
        tied.update((d['voice_id'],m) for d in (theory or {}).get('pedals',())
            for m in range(d['start_measure'],d['start_measure']+3))
    preferences={(r['voice_id'],r['measure_index']):r['activity'] for r in rows}
    for row in rows:
        sec=by_id[row['section_id']];plan=plans[row['section_id']]
        root=by_id[plan['reference'] or plan['section_id']]
        local=row['measure_index']-sec['start_measure'];role=roles[row['voice_id']]
        lead=row['voice_id']==plan['lead_voice']
        row['reference_section']=root['section_id']
        row['register_band']='middle' if role in ('bass','rhythm','broken_chord') else (
            'upper' if lead and plan['tension_proxy']>=800 else 'lower' if plan['tension_proxy']<=200 else 'middle')
        if local==sec['measure_count']-1:
            row['activity']='response'  # Preserve actual cadence attacks.
        elif (role not in ('bass','broken_chord') and not lead and local==0
                and sec['start_measure']>1 and (row['voice_id'],row['measure_index']) not in tied):
            row['activity']='silence'
        elif plan['purpose'] in ('introduction','closure'):
            row['activity']='release'
        elif lead and plan['tension_proxy']>=800:
            row['activity']='dense'
        elif lead:
            row['activity']='response'
        else:
            row['activity']='sparse'
        row['development']=dict(material_section=root['section_id'],
            material_voice=plans[root['section_id']]['lead_voice'],
            material_measure=root['start_measure']+local%min(2,root['measure_count']),
            material_activity='response',rhythm_transform=plan['rhythm_transform'])
        from .musical_variety import selected as varied
        if varied(selection):
            # Address the complete declared reference section, not only its
            # first two bars. This is a pre-event material derivation.
            row['development']['material_measure']=root['start_measure']+local%root['measure_count']
    if sentence_selected(selection):
        _phrase_materials(selection,spans,voices,rows,development,theory or {},preferences)
    return rows


def _phrase_materials(selection,spans,voices,rows,development,theory,preferences):
    """Plan finite multi-bar activity paths and concrete material references.

    Section purposes are costs, not a table that overwrites every sampled bar.
    A phrase owns two to four bars (a short section owns its complete span).
    Tied preparations, harmonic cadences and structural bass entry remain hard.
    """
    from .rule_sampling import address
    from .selection_law import mode_for,laws_for,draw
    from .path_sampling import sample_paths
    from .advanced_tonality import held_measure
    mode=mode_for(selection);policy=selection.get('policy',selection);seed=policy['root_seed']
    plans={p['section_id']:p for p in development['sections']}
    by_key={(r['voice_id'],r['measure_index']):r for r in rows}
    pedal_endpoints={(d['voice_id'],m) for d in theory.get('pedals',())
        for m in range(d['start_measure'],d['start_measure']+3)}
    phrases=[];by_section={}
    for voice,role in voices:
        for sec in spans:
            start=sec['start_measure'];end=start+sec['measure_count']-1;cursor=start
            section_phrases=[]
            while cursor<=end:
                remaining=end-cursor+1
                lengths=tuple(n for n in range(2,min(4,remaining)+1) if remaining-n!=1)
                if not lengths:lengths=(remaining,)
                identity=f'phrase_{voice}_{sec["section_id"]}_{cursor}'
                law=laws_for(mode,seed,'phrase_activity',(identity,))[0]
                length=draw(law,address(selection,'activity','phrase_length',voice,sec['section_id'],cursor),
                    lengths,costs=[abs(n-3) for n in lengths])
                bars=tuple(range(cursor,cursor+length));lead=plans[sec['section_id']]['lead_voice']==voice
                held={m for m in bars if held_measure(theory,voice,m) or any(
                    d['voice_id']==voice and m in (d['from_measure'],d['from_measure']+1)
                    for d in theory.get('suspensions',()))}
                moving=role in ('melody','support','vocal_melody')
                minimum=min(2,sum(m not in held for m in bars)) if moving else 0
                domains=[]
                for m in bars:
                    if m in held:domain=(by_key[voice,m]['activity'],)
                    elif m==end:domain=('response',)
                    else:domain=('sparse','dense','response','release')+(
                        ('silence',) if moving and m!=1 and not (lead and m==start)
                        and (voice,m) not in pedal_endpoints else ())
                    domains.append(domain)
                def advance(state,activity,index):
                    previous,rest_run,attacks=state;m=bars[index]
                    if activity=='silence' and rest_run:return None
                    active=activity!='silence' and m not in held
                    attacks=min(minimum,attacks+int(active))
                    if attacks+sum(n not in held for n in bars[index+1:])<minimum:return None
                    preferred=preferences[voice,m]
                    cost=0 if activity==preferred else 3
                    purpose=plans[sec['section_id']]['purpose']
                    if purpose in ('introduction','closure') and activity not in ('release','sparse'):cost+=3
                    if lead and activity=='silence':cost+=8
                    if previous=='silence' and activity!='response':cost+=3
                    if previous is not None and previous!=activity:cost+=1
                    return (activity,int(activity=='silence'),attacks),cost
                result=sample_paths(tuple(domains),(None,0,0),advance,law=law,
                    address=[SENTENCE_ALGORITHM,address(selection,'activity',identity)],
                    terminal=lambda state:state[2]>=minimum)
                for m,domain,index in zip(bars,domains,result.path,strict=True):
                    row=by_key[voice,m];row['activity']=domain[index]
                    row['development']['phrase_id']=identity
                phrase=dict(phrase_id=identity,voice_id=voice,section_id=sec['section_id'],
                    start_measure=cursor,end_measure=cursor+length-1,minimum_attack_bars=minimum)
                phrases.append(phrase);section_phrases.append(phrase);cursor+=length
            by_section[voice,sec['section_id']]=section_phrases
    development['phrases']=phrases
    development['phrase_algorithm']=SENTENCE_ALGORITHM
    bind_phrase_materials(rows,development)


def bind_phrase_materials(rows,development):
    """Finalize references after the shared role owner selects lane relations."""
    if development is None or development.get('phrase_algorithm')!=SENTENCE_ALGORITHM:return
    phrases=development['phrases'];by_section={}
    by_key={(r['voice_id'],r['measure_index']):r for r in rows}
    for phrase in phrases:
        by_section.setdefault((phrase['voice_id'],phrase['section_id']),[]).append(phrase)
    # Bind a contiguous earlier-reference phrase. Material activity is the
    # source bar's activity; a target rest is imposed separately when realized.
    for phrase in phrases:
        own=by_section[phrase['voice_id'],phrase['section_id']]
        ordinal=own.index(phrase)
        for offset,m in enumerate(range(phrase['start_measure'],phrase['end_measure']+1)):
            d=by_key[phrase['voice_id'],m]['development']
            # A held inner bar borrows the lead; a moving bar may own its
            # material. The role owner can change that relation inside a
            # phrase, so bind every bar to its actual declared material owner.
            sources=by_section[d['material_voice'],d['material_section']]
            source=sources[ordinal%len(sources)]
            candidates=tuple(n for n in range(source['start_measure'],source['end_measure']+1)
                if by_key[source['voice_id'],n]['activity']!='silence')
            if not candidates:raise ValueError('DEVELOPMENT_PHRASE_NO_SOUNDING_MATERIAL')
            material=candidates[offset%len(candidates)]
            d['material_measure']=material
            d['material_activity']=by_key[source['voice_id'],material]['activity']
            d['material_phrase_id']=source['phrase_id']
            d['rhythm_material_scope']='latent-metric-packet'
            d['duration_factor']={'identity':[1,1],'augment':[2,1],'diminish':[1,2]}[d['rhythm_transform']]


def answering_dynamic(development):
    """The response section carries its phrase dynamic; keep other section heads."""
    replies = {row['section_id']: row for row in development.get('interactions', ())
        if row['mode'] in ('held_answer', 'handoff')}
    sections = development['sections']
    return next((replies[s['section_id']] for s in sections
        if s['purpose'] == 'response' and s['section_id'] in replies),
        next((replies[s['section_id']] for s in sections
            if s['section_id'] in replies and s['purpose'] != 'closure'), None))


def expression_occurrences(resolved, voices, parts):
    """Bind section dynamics and bounded propulsion spans before allocation."""
    points=[];hairpins=[];part_by={v:parts[i]['part_id'] for i,(v,_) in enumerate(voices)} if parts else {}
    role_by=dict(voices)
    reply=answering_dynamic(resolved['development'])
    for i,(sec,intent) in enumerate(zip(resolved['sections'],resolved['development']['sections'],strict=True)):
        voice=intent['lead_voice'];start=sec['start_measure'];end=start+sec['measure_count']-1
        def anchor(bar,position,target_voice=voice):
            return dict(**({'part_id':part_by[target_voice]} if parts else {}),voice_role=role_by[target_voice],
                measure_index=bar,event_selector=position)
        dynamic_anchor = (anchor(reply['measure_index'], 'response_attack', reply['responder'])
            if reply and reply['section_id'] == sec['section_id'] else anchor(start,'first_pitched'))
        points.append(dict(id='dev_dynamic_'+str(i),target='dynamic:'+intent['dynamic'],anchor=dynamic_anchor))
        if len(hairpins)<4 and intent['purpose'] in ('development','climax','closure','transition'):
            hairpins.append(dict(id='dev_span_'+str(i),target='hairpin:'+('dim' if intent['purpose']=='closure' else 'cres'),
                start=anchor(start,'first_pitched'),end=anchor(min(end,start+3),'last_pitched')))
    return points,hairpins


def develop_form(form, development):
    """Keep form-v2 references; material fragments retain an explicit derivation."""
    from .sectional_form import transform_motive
    result=deepcopy(form);materials={}
    for sec,plan in zip(result['sections'],development['sections'],strict=True):
        if plan['reference'] is None:
            motive=tuple(result['motives'][plan['material_ref']])
        else:
            motive=materials[plan['reference']]
        for op in plan['operations']:
            kind=op['kind']
            if kind=='fragment': motive=motive[:op['value']]
            else:
                key={'inversion':'axis','rotate':'index','diatonic_shift':'steps'}.get(kind)
                motive=transform_motive(motive,[{'kind':kind,**({key:op['value']} if key else {})}])
        materials[sec['section_id']]=motive
        name='develop_'+sec['section_id'];result['motives'][name]=list(motive)
        for voice in sec['voices']:
            if voice['motive_ref'] is not None:
                voice['motive_ref']={'kind':'motive','ref':name}
                voice['operations']=[{'kind':'identity'}]
    return result


def role_register_domains(music,harmony,voices,domains,offsets):
    """Reserve noncrossing sounding bands before any notes are selected.

    These are phrase domains within the original instrument capabilities.
    The bass's explicit octave/root remains authoritative; no pitch is moved
    after allocation and every actual sustain is still checked by the DP.
    """
    from .tonal_grammar import scale_spell
    from .voicing import pitch
    grammar=music.get('grammar',{});fifths=music.get('concert_fifths',[0])[0]
    mode=grammar.get('mode','major');minor=grammar.get('minor_policy','natural')
    tonic=(4*fifths+(5 if mode=='minor' else 0))%7
    bass=[]
    for h in harmony['events']:
        root=scale_spell(tonic+h['root_degree']-1,fifths,mode,minor)
        bass.append(pitch('cdefgab'[root[1]%7],h['bass']['octave'],root[2]+h['root_alter'])[0])
    result={v:list(d) for v,d in domains.items()}
    floors=[]
    for v,role in voices:
        if v not in domains or role!='melody':continue
        lo,hi=domains[v];floor=max(lo,min(hi-12,(lo+hi)//2))
        result[v]=[floor,hi];floors.append(floor+offsets[v])
    if not floors:raise ValueError('DEVELOPMENT_MELODY_REGISTER_REQUIRED')
    for v,role in voices:
        if v not in domains or role!='support':continue
        lo,hi=domains[v];shift=offsets[v]
        from .selection_law import mode_for
        if mode_for(music.get('score_variation')) is not None:
            # The phrase domain stays inside this actual instrument's range.
            # Simultaneous bass/order constraints belong to timed sustained
            # candidates, not a maximum taken over unrelated future bars.
            result[v]=[lo,hi]
            if hi-lo<12:
                raise ValueError('NO_FEASIBLE_DOMAIN:development_role_register')
            continue
        result[v]=[max(lo,max(bass)+1-shift),min(hi,min(floors)-1-shift)]
        from .phrase_texture import selected as phrase_selected
        if phrase_selected(music.get('score_variation')):
            # A register window is a candidate domain, not simultaneous ink or
            # a promise that every note lies below every possible lead note.
            # Two violin domains may overlap; the existing joint allocator
            # still checks actual sounding order over every sustained span.
            result[v][1]=min(hi,max(result[v][1],result[v][0]+12))
        if result[v][1]-result[v][0]<12:
            error = ValueError('NO_FEASIBLE_DOMAIN:development_role_register')
            import json
            error.add_note(json.dumps(dict(voice_id=v, role=role, original_domain=domains[v],
                sounding_offset=shift, proposed_domain=result[v], bass_pitches=bass,
                melody_sounding_floors=floors, minimum_window_width=12),
                sort_keys=True,separators=(',',':')))
            raise error
    return result


def rhythm_packet(selection,row,span,group,*,role,force_attacks,min_atoms,base_packet):
    """Transform a shared finite Cell material, exactly filling the metric group."""
    d=row['development'];reference={**row,'voice_id':d['material_voice'],
        'reference_section':d['material_section'],'measure_index':d['material_measure'],
        'activity':d['material_activity']}
    reference.pop('development')
    grade=int(selection['difficulty'][1]);limit=(8,16,16,32,32)[grade-1]
    from .role_motion import selected as role_selected, transform_packet
    if role_selected(selection):
        from .rule_music import roll_measure
        if group == 0 and row['measure_index'] == roll_measure(selection):
            # A structural roll carrier belongs to the actual bar, not the
            # referenced motive bar. Reserve it before either version's transform.
            return base_packet(selection,row,span,group,role=role,force_attacks=True,min_atoms=1)
    if sentence_selected(selection):
        factor={'identity':Fraction(1),'augment':Fraction(2),'diminish':Fraction(1,2)}[d['rhythm_transform']]
        reference['phrase_id']=d['material_phrase_id']
        material,indices,_=base_packet(selection,reference,span/factor,group,role=role,
            force_attacks=force_attacks,min_atoms=min_atoms,material_scale=factor,reserve_carrier=False)
        values=tuple((int(Fraction(base)/factor),dots,ratio) for base,dots,ratio in material)
        if any(Fraction(base)/factor!=out[0] or out[0]>limit for (base,_,_),out in zip(material,values,strict=True)):
            raise ValueError('DEVELOPMENT_LITERAL_RHYTHM_SCALE')
        if d.get('rhythm_relation')=='complementary' and len(values)>1:
            values=values[1:]+values[:1]
            indices=tuple(sorted((i-1)%len(values) for i in indices))
        if not force_attacks and row['activity']=='silence':indices=tuple(range(len(values)))
        if sum((Fraction(2**(dots+1)-1,base*2**dots) for base,dots,_ in values),Fraction(0))!=span:
            raise ValueError('DEVELOPMENT_LITERAL_RHYTHM_CLOSURE')
        return values,indices,len(values)>1 and all(base>=8 for base,_,_ in values) and not indices
    if selection.get('policy_id') == 'rule-sampled-varied-tonal-music-v4':
        # Sample the full metric group. The transformation changes its finite
        # atom domain, not the number of copies of one sampled half-group.
        transform = d['rhythm_transform']
        maximum = max(4, limit//2) if transform == 'augment' else limit
        moving = row.get('phrase_role') in ('lead', 'counterline', 'moving_inner')
        minimum = max(min_atoms, 2 if moving and row['activity'] not in ('silence', 'release')
            and span >= Fraction(1, 4) else 1)
        values, indices, beam = base_packet(selection, reference, span, group, role=role,
            force_attacks=force_attacks, min_atoms=minimum, max_base_override=maximum)
        if d.get('rhythm_relation') == 'complementary' and len(values) > 1:
            values = values[1:] + values[:1]
            indices = tuple(sorted((i-1) % len(values) for i in indices))
        if not force_attacks and row['activity'] == 'silence':
            indices = tuple(range(len(values)))
        return values, indices, beam and not indices
    if role_selected(selection):
        material,rests,_=base_packet(selection,reference,span/2,group,role=role,
            force_attacks=force_attacks,min_atoms=1,max_base_override=limit//2,reserve_carrier=False)
        values,indices=transform_packet(material,rests,d['rhythm_transform'],span,limit=limit)
        if d.get('rhythm_relation')=='complementary' and len(values)>1:
            # Rotate real atoms, including rests, without changing metrical sum.
            values=values[1:]+values[:1]
            indices=tuple(sorted((i-1)%len(values) for i in indices))
        if not force_attacks and row['activity']=='silence':indices=tuple(range(len(values)))
        return values,indices,len(values)>1 and all(a[0]>=8 for a in values) and not indices
    from .musical_variety import selected as varied
    if varied(selection):
        # Construct the whole group with exact remainder feasibility. The
        # transform changes the eligible atom palette; it does not repeat a
        # sampled half-group two/four times or copy a finished measure bank.
        maximum=max(4,limit//2) if d['rhythm_transform']=='augment' else limit
        return base_packet(selection,reference,span,group,role=role,
            force_attacks=force_attacks,min_atoms=min_atoms,max_base_override=maximum)
    material,rests,_=base_packet(selection,reference,span/2,group,role=role,
        force_attacks=force_attacks,min_atoms=min_atoms,max_base_override=limit//2)
    factor={'identity':Fraction(1),'augment':Fraction(2),'diminish':Fraction(1,2)}[d['rhythm_transform']]
    transformed=tuple((int(Fraction(base)/factor),dots,ratio) for base,dots,ratio in material)
    if any(a[0]>limit for a in transformed):raise ValueError('DEVELOPMENT_RHYTHM_GRADE_BOUND')
    repeats=int(2/factor);values=transformed*repeats
    indices=tuple(j*len(material)+i for j in range(repeats) for i in rests)
    if not force_attacks and row['activity']=='silence':indices=tuple(range(len(values)))
    if len(values)>64:raise ValueError('SEARCH_BUDGET_EXHAUSTED:rhythm_atoms')
    assert sum((Fraction(2**(dots+1)-1,base*2**dots) for base,dots,_ in values),Fraction(0))==span
    return values,indices,len(values)>1 and all(a[0]>=8 for a in values) and not indices
