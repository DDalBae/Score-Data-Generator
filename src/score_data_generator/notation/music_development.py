"""Whole-piece purposes compiled into the existing form/Cell/expression owners.

This is a component planner, never an event builder. Its tension values are
design controls, not measurements of human listening. Historical samplers do
not enter this explicitly selected policy.
"""
from copy import deepcopy
from fractions import Fraction

POLICY = 'purpose-driven-development-v1'
SENTENCE_ALGORITHM = 'bounded-phrase-material-rhythm-v1'
# One moving melody still admits variable phrase lengths and destinations.
# Only profiles with an additional, fixed part clock are outside this set.
FLEXIBLE_FAMILIES = frozenset({'grouped_piano', 'fretted_guitar', 'wind_string_trio',
                               'string_quartet', 'solo_pitched_wind_brass', 'pitched_marimba'})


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


def _movable_harmony(sampling):
    """Spelling changes with a local target need no fixed measure window.

    Pivot and local chromatic edges share the placement owner. Pedals,
    retardations and strict templates still require their fixed windows.
    """
    advanced = sampling.get('advanced_harmony')
    if advanced is None:
        return True
    from .advanced_tonality import VOCABULARY, MOVABLE_PIVOTS, MOVABLE_PRODUCTIONS
    return (sampling['logical_family'] in ('grouped_piano','string_quartet','wind_string_trio')
            and sampling['music_style'] == 'chromatic-instrumental-v1'
            and advanced.get('policy_id') == VOCABULARY
            and advanced['development'] and advanced['modulation'] in ('none', *MOVABLE_PIVOTS)
            and not advanced['nonchords'] and advanced['modal_collection'] == 'none'
            and set(advanced['productions']) <= MOVABLE_PRODUCTIONS)


def compatible_flexible_harmony(sampling):
    return (sampling.get('advanced_harmony') is None
            or sampling['variety']['phrase_form'] == 'evolving' and _movable_harmony(sampling))


def allows_form_draw(sampling):
    """When the open-ended grammar may compete with named forms."""
    variety = sampling['variety']
    return (sampling['logical_family'] in FLEXIBLE_FAMILIES
            and sampling.get('body_measures', 0) >= 8 and sampling.get('harmony_mode') == 'auto'
            and 'selection_mode' in variety and not variety.get('repetition_windows')
            and variety.get('phrase_interaction') != 'ostinato' and _movable_harmony(sampling))


def allows_outline(sampling):
    """A local ostinato or a colour chord does not set the final cadence.

    They can constrain the layout of a phrase independently. Do not move
    explicit windows, fixed key transitions or held-surface obligations.
    """
    variety = sampling['variety']
    advanced = sampling.get('advanced_harmony') or {}
    return (sampling['logical_family'] in FLEXIBLE_FAMILIES
            and sampling.get('body_measures', 0) >= 8 and sampling.get('harmony_mode') == 'auto'
            and 'selection_mode' in variety and not variety.get('repetition_windows')
            and sampling.get('music_style') != 'strict-four-part-v1'
            and not advanced.get('nonchords') and advanced.get('modulation','none') == 'none'
            and advanced.get('modal_collection','none') == 'none')


def flexible_boundaries(selection):
    """Only move boundaries for automatic tonal plans without fixed windows."""
    if not sentence_selected(selection):
        return False
    sampling = selection.get('policy', selection)['sampling']
    variety = sampling['variety']
    return (sampling['logical_family'] in FLEXIBLE_FAMILIES
            and (sampling['logical_family'] not in ('solo_pitched_wind_brass', 'pitched_marimba')
                 or variety.get('phrase_form') == 'evolving')
            and sampling.get('harmony_mode') == 'auto'
            and compatible_flexible_harmony(sampling)
            and not variety.get('repetition_windows')
            and variety.get('phrase_interaction') != 'ostinato')


def movable_phrases(selection):
    return (flexible_boundaries(selection)
            and selection.get('policy', selection)['sampling']['logical_family'] == 'grouped_piano')


def evolving(selection):
    return (flexible_boundaries(selection)
            and selection.get('policy', selection)['sampling']['variety']['phrase_form'] == 'evolving')


def interlocking(selection):
    """Separate the identity of a form from who states and answers it."""
    if not sentence_selected(selection):
        return False
    if evolving(selection):
        return True
    sampling = selection.get('policy', selection).get('sampling', {})
    return (sampling.get('logical_family') in ('wind_string_trio', 'string_quartet')
            and (sampling.get('variety') or {}).get('form_scope') == 'outline'
            and allows_outline(sampling))


def _phrase_lengths(selection, purposes, count):
    """A short close still has two functional intervals in its final bar."""
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    law, = laws_for(mode_for(selection), selection['root_seed'], 'form', ('span',))
    sampling = selection['sampling']
    named = sampling['variety']['phrase_form'] != 'evolving'
    if named and 'contrast' in purposes and 'return' not in purposes and count >= 8:
        purposes.insert(-1, 'return')
    # Optional elaboration always precedes a structural goal. A fragment
    # needs a complete bar to speak and another for its cadence.
    short_close = movable_phrases(selection) and purposes[-1] == 'closure'
    if named and len(purposes) < 16 and 2 * (len(purposes)+1) - int(short_close) <= count:
        at = next((i for i, p in enumerate(purposes) if p in ('return','climax')), len(purposes)-1)
        kind = draw(law, address(selection, 'structure', 'elaboration'),
                    (None, 'development', 'transition'), costs=(0, 1, 1))
        if kind:
            purposes.insert(at, kind)
    lengths = [2] * len(purposes)
    if short_close:
        lengths[-1] = 1
    # A two-measure minimum leaves a separate cadential approach on
    # instrumental paths. The single-bar piano close has two metric groups.
    if not sum(lengths) <= count <= len(purposes)*32:
        raise ValueError('DEVELOPMENT_SECTION_CAPACITY')
    if not named and law == 'free':
        # Conditional on the chosen route, sample complete length vectors
        # uniformly, respecting the one-bar piano close and 32-bar maximum.
        from .development_arc import suffix_count
        from .rule_sampling import choose
        minima = tuple(lengths)
        left = count
        for i, minimum in enumerate(minima):
            domain = tuple(range(minimum, min(32, left)+1))
            lengths[i] = choose(address(selection,'structure','complete_partition',i), domain,
                                weights=[suffix_count(left-n,minima[i+1:]) for n in domain])
            left -= lengths[i]
        return lengths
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
               if flexible_boundaries(selection) and count >= 8 else [2] * len(purposes))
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


def _develop_idea(selection, spans, parents, exposition, purpose):
    """Choose material ancestry and an ordered variation before realization.

    An in-motion start and the following exposition share a latent theme.
    A performed piano dialogue has one pending contour, so paired calls
    retain that theme as donor. Other developments may quote older answers.
    """
    from .development_arc import earlier_source
    from .functional_dialogue import requested
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    i = len(parents)
    token = spans[i]['section_id']
    law, = laws_for(mode_for(selection), selection['root_seed'], 'material', (token,))
    if purpose == 'exposition':
        return None, 'm1', []
    if purpose == 'introduction':
        return None, 'm2', []
    if purpose == 'contrast':
        # A recurring countertheme develops from its last appearance,
        # independently from the statement/answer chain.
        parent = next((j for j in reversed(range(i))
                       if spans[j]['function'] in ('contrast','introduction')), None)
        if parent is None:
            return None, 'm2', []
    elif i == 0:
        # The literal theme will appear later, without the opening variation.
        parent = None
    elif purpose == 'return' or (purpose == 'response' and movable_phrases(selection)
                                and requested(selection) is not None):
        parent = exposition
    else:
        parent = earlier_source(law, address(selection,'motive','origin',token),
            tuple(s['measure_count'] for s in spans), parents,
            can_start=False, home=exposition if exposition < i else 0, prefer_return=purpose=='closure')
    material = 'm1' if parent is None else 'develop_'+spans[parent]['section_id']
    if purpose == 'return':
        return parent, material, []
    if purpose == 'closure':
        return parent, material, [dict(kind='fragment', value=2)]
    # Non-final motifs always have at least three degrees. A sequence grows
    # the same cell into a second leg in a different diatonic position.
    shapes = ('inversion','retrograde','rotate','sequence','inverted_sequence')
    costs = {'transition': (4,4,2,0,2), 'development': (1,4,3,0,0),
             'climax': (3,4,5,1,0), 'response': (0,0,4,3,3), 'contrast': (0,3,1,1,2)}
    shape = draw(law, address(selection,'motive','shape',token), shapes, costs=costs[purpose])
    sequence = shape in ('sequence','inverted_sequence')
    operations = []
    if shape in ('inversion','inverted_sequence'):
        operations.append(dict(kind='inversion',value=0))
    elif shape == 'retrograde':
        operations.append(dict(kind=shape))
    elif shape == 'rotate':
        operations.append(dict(kind=shape,value=1))
    if sequence:
        step = draw(law, address(selection,'motive','sequence_step',token),
                    (-2,-1,1,2), costs=(4,2,0,1) if purpose=='climax' else (2,0,0,2))
        operations.extend((dict(kind='fragment',value=3), dict(kind='sequence',value=step)))
    return parent, material, operations


def _leader_path(selection, spans, purposes, voices):
    """Sample the complete sequence of pitched principals, not a rotation.

    In an evolving conversation with enough sections, each participating
    melody/inner player has a turn. With fewer sections than players the
    material may pass to any two. The bass keeps its independent anchor.
    Consecutive statements by the same player remain legal.
    """
    if (not interlocking(selection) or selection['sampling']['logical_family']
            not in ('wind_string_trio','string_quartet') or len(spans)<2):
        return None
    from .path_sampling import sample_paths
    from .rule_sampling import address
    from .selection_law import mode_for,laws_for
    players=tuple(v for v,r in voices if r in ('melody','support'))
    if len(players)<2:
        return None
    bits={v:1<<i for i,v in enumerate(players)}
    required=min(len(players),len(spans))
    # Only references to an already stated subject can favour the same
    # principal when it comes back. The form can also defer its exposition.
    def advance(state,v,j):
        last,heard,subject=state
        cost=6*int(last==v)+3*int(purposes[j]=='return' and bool(subject) and v!=subject)
        if purposes[j]=='exposition' and not subject:
            subject=v
        return (v,heard|bits[v],subject),cost
    laws=laws_for(mode_for(selection),selection['root_seed'],'leadership',
                  tuple(s['section_id'] for s in spans))
    chosen=sample_paths((players,)*len(spans),(None,0,''),advance,
        law=laws[0], layer_laws=laws, terminal=lambda state:state[1].bit_count()>=required,
        address=address(selection,'activity','speaker_path',tuple(purposes),players))
    return tuple(players[i] for i in chosen.path)


def intent(selection, spans, voices, *, partition=None):
    from .rule_sampling import address, choose
    from .selection_law import draw, laws_for, mode_for
    actual,purposes=partition or sections(selection,sum(s['measure_count'] for s in spans))
    if actual != spans: raise ValueError('DEVELOPMENT_SECTION_BINDING')
    moving=[v for v,role in voices if role not in ('bass','rhythm','broken_chord')]
    if not moving: raise ValueError('DEVELOPMENT_MELODIC_TOPOLOGY')
    # A process-only form develops its opening material directly. Never
    # attach a response to a future exposition in a delayed-reveal form.
    exposition=purposes.index('exposition') if 'exposition' in purposes else 0
    first=spans[exposition]['section_id']
    values=[]; previous=None
    parents = []
    variable = evolving(selection)
    leaders = _leader_path(selection,spans,purposes,voices)
    for i,(sec,purpose) in enumerate(zip(spans,purposes,strict=True)):
        independent=purpose in ('introduction','exposition','contrast')
        reference=None if independent else first
        if not variable and flexible_boundaries(selection) and purpose in ('transition','development','climax','closure'):
            law, = laws_for(mode_for(selection), selection['root_seed'], 'form', ('span',))
            sources = [s['section_id'] for s in spans[exposition:i]]
            reference = draw(law, address(selection, 'motive', 'earlier_phrase', sec['section_id']),
                             sources, costs=[int(j not in (0,len(sources)-1)) for j in range(len(sources))])
        operations=[]
        if variable:
            parent, material, operations = _develop_idea(selection, spans, parents, exposition, purpose)
            reference = spans[parent]['section_id'] if parent is not None else None
            parents.append(parent)
        elif purpose=='response': operations=[dict(kind='retrograde')]
        elif purpose=='development': operations=[dict(kind='inversion',value=0),dict(kind='fragment',value=3)]
        elif purpose=='climax': operations=[dict(kind='rotate',value=1),dict(kind='diatonic_shift',value=1)]
        elif purpose=='closure': operations=[dict(kind='fragment',value=2)]
        elif purpose=='transition': operations=[dict(kind='retrograde'),dict(kind='rotate',value=1)]
        from .musical_variety import selected as varied
        if not variable and varied(selection) and purpose in ('development','climax','transition'):
            operations=choose(address(selection,'motive','development_operation',sec['section_id']),(
                [dict(kind='inversion',value=0)], [dict(kind='retrograde')],
                [dict(kind='rotate',value=1)], [dict(kind='diatonic_shift',value=1)],
                [dict(kind='fragment',value=3)]))
        if leaders is not None:
            lead=leaders[i]
        elif flexible_boundaries(selection):
            variety = selection['sampling']['variety']
            law, = laws_for(mode_for(selection), selection['root_seed'], 'leadership', (sec['section_id'],))
            # Inner players may carry the next statement or retain it.
            # A piano answer can have a chordal foreground even without
            # an extra right-hand voice. The low anchor keeps its own duty.
            candidates = list(moving)
            if (movable_phrases(selection) and variety.get('accompaniment','auto') == 'auto'
                    and purpose in ('response','contrast','development','transition','climax')):
                candidates.extend(v for v,r in voices if r=='broken_chord')
            if (variable and selection['sampling']['logical_family']=='fretted_guitar'
                    and len(voices)==2 and purpose!='closure'):
                candidates.extend(v for v,r in voices if r=='bass')
            lead=draw(law,address(selection,'activity','foreground',purpose,sec['section_id']),
                candidates, costs=[6*int(v==previous) + 3*int(purpose=='return' and v!=values[exposition]['lead_voice'])
                                   for v in candidates])
        else:
            lead=choose(address(selection,'activity','development_lead',sec['section_id']),
                [v for v in moving if v!=previous] or moving)
        previous=lead
        tension={'introduction':1,'exposition':2,'response':3,'development':4,
            'contrast':2,'climax':5,'transition':3,'return':2,'closure':1}[purpose]
        rhythm=('augment' if purpose in ('introduction','closure') else 'diminish'
            if purpose in ('development','climax') else 'identity')
        if variable and purpose not in ('closure','introduction'):
            # A reprise can retain a motif while its rate changes. Each
            # section owns one transform, shared by its performed lead.
            rate_law, = laws_for(mode_for(selection), selection['root_seed'], 'motif_rate',
                                 (sec['section_id'],))
            transforms=('identity','augment','diminish')
            preferred=('identity' if purpose in ('exposition','return') else rhythm)
            rhythm=draw(rate_law, address(selection,'rhythm','development_transform',sec['section_id']),
                        transforms, costs=[4*int(t!=preferred)
                            + 2*int(bool(values) and t==values[-1]['rhythm_transform']) for t in transforms])
        elif varied(selection) and purpose in ('development','climax','response','contrast'):
            rhythm=choose(address(selection,'rhythm','development_transform',sec['section_id']),
                ('identity','augment','diminish'),weights=(3,1,2))
        dynamic = 'f' if tension>=4 else 'mf' if tension==3 else 'p'
        if flexible_boundaries(selection):
            laws = laws_for(mode_for(selection), selection['root_seed'], 'phrase_expression', (sec['section_id'],))
            from .phrase_expression import phrase_level
            dynamic = phrase_level(laws[0],
                address(selection,'expression','phrase_dynamic',sec['section_id'],purpose),
                dynamic, values[-1]['dynamic'] if values else None)
        values.append(dict(section_id=sec['section_id'],purpose=purpose,reference=reference,
            material_ref=material if variable else ('m'+str(1+i%2) if independent else 'develop_'+reference),
            operations=operations,rhythm_transform=rhythm,lead_voice=lead,
            harmonic_activity=tension,tension_proxy=tension*200,
            dynamic=dynamic))
    return dict(policy_id=POLICY,sections=values)


def _activity_phrase_lengths(remaining, longer):
    """Admit a final single bar only if the whole section has length one."""
    candidates = tuple(n for n in range(2, min(6 if longer else 4, remaining) + 1)
                       if remaining - n != 1)
    return candidates or (remaining,)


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
    A variable phrase can sustain an idea for up to six bars. A short
    section keeps its own complete span.
    Tied preparations, harmonic cadences and structural bass entry remain hard.
    """
    from .rule_sampling import address
    from .selection_law import mode_for,laws_for,draw
    from .path_sampling import sample_paths
    from .advanced_tonality import held_measure
    mode=mode_for(selection);policy=selection.get('policy',selection);seed=policy['root_seed']
    plans={p['section_id']:p for p in development['sections']}
    by_key={(r['voice_id'],r['measure_index']):r for r in rows}
    from .rule_music import roll_measure
    # A pitched roll consumes a fresh carrier, so a completely silent bar
    # cannot also be chosen for the same player.
    roll = roll_measure(policy, theory)
    pedal_endpoints={(d['voice_id'],m) for d in theory.get('pedals',())
        for m in range(d['start_measure'],d['start_measure']+3)}
    variable = interlocking(selection)
    approaches = cadence_approaches(theory) if variable else set()
    destinations = {c['to_harmony'] for c in theory.get('cadences', ())}
    arrival_bars = {h['measure_index'] for h in theory.get('intervals', ())
                    if h['harmony_ref'] in destinations}
    # At a short change the bass entry is the root and the melody may
    # double it. One remaining bass attack cannot supply both missing
    # members. Reserve one supporting voice before drawing whole-bar rests.
    support = next((v for v,role in voices if role == 'support'), None)
    brief = {h['measure_index'] for h in theory.get('intervals', ())
             if Fraction(*h['duration']) <= Fraction(1,4)} if variable else set()
    if policy['sampling']['logical_family'] == 'wind_string_trio':
        brief.update(single_group_duties(theory))
    inner = [v for v,role in voices if role == 'support']
    quartet_duties = (single_group_duties(theory) if variable and
                      policy['sampling']['logical_family'] == 'string_quartet' else {})
    # A chromatic turn must be audible with its arrival. Keep the principal
    # melodic and support lanes present throughout those harmonic edges.
    resolutions = {h['advanced']['target_harmony'] for h in theory.get('intervals', ())
                   if h.get('advanced')} if variable else set()
    chromatic = {h['measure_index'] for h in theory.get('intervals', ())
                 if h.get('advanced') or h['harmony_ref'] in resolutions
                 or h.get('production','').startswith('modulation_')} if variable else set()
    phrases=[];by_section={}
    for voice,role in voices:
        for sec in spans:
            start=sec['start_measure'];end=start+sec['measure_count']-1;cursor=start
            section_phrases=[]
            while cursor<=end:
                remaining=end-cursor+1
                longer = variable and policy['sampling']['music_style'] != 'strict-four-part-v1'
                lengths=_activity_phrase_lengths(remaining, longer)
                identity=f'phrase_{voice}_{sec["section_id"]}_{cursor}'
                law=laws_for(mode,seed,'phrase_activity',(identity,))[0]
                purpose = plans[sec['section_id']]['purpose']
                target = (5 if purpose in ('development','exposition','return') else
                          2 if purpose in ('transition','climax') else 3) if variable else 3
                length=draw(law,address(selection,'activity','phrase_length',voice,sec['section_id'],cursor),
                    lengths,costs=[abs(n-target)*(3 if variable else 1) for n in lengths])
                bars=tuple(range(cursor,cursor+length));lead=plans[sec['section_id']]['lead_voice']==voice
                held={m for m in bars if held_measure(theory,voice,m) or any(
                    d['voice_id']==voice and m in (d['from_measure'],d['from_measure']+1)
                    for d in theory.get('suspensions',()))}
                moving=role in ('melody','support','vocal_melody')
                minimum=min(2,sum(m not in held for m in bars)) if moving else 0
                domains=[]
                for m in bars:
                    if m in held:domain=(by_key[voice,m]['activity'],)
                    elif (m==end and (not variable or m in arrival_bars)
                          or role=='melody' and m in approaches):domain=('response',)
                    elif m in chromatic:
                        # Resolution requires a sounding part, not identical activity
                        # in every part. Do not introduce rests across this edge.
                        domain=('response','dense','sparse') if moving else ('response',)
                    else:domain=('sparse','dense','response','release')+(
                        ('silence',) if moving and m!=1 and m!=roll and not (lead and m==start)
                        and not (voice == support and m in brief)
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
                def phrase_path(*suffix):
                    return sample_paths(tuple(domains),(None,0,0),advance,law=law,
                        address=[SENTENCE_ALGORITHM,address(selection,'activity',identity,*suffix)],
                        terminal=lambda state:state[2]>=minimum)
                result = phrase_path()
                # The first support can rest. Condition the last support's
                # complete phrase on covering all such short chords. Preserve
                # an already legal draw. A conditional draw uses a separate
                # address and the same transition costs, never a new seed.
                if quartet_duties and inner and voice == inner[-1]:
                    required = {j for j,m in enumerate(bars) if m in quartet_duties and
                                all(by_key[v,m]['activity']=='silence' for v in inner[:-1])}
                    if any(domains[j][result.path[j]] == 'silence' for j in required):
                        domains = [tuple(a for a in d if a!='silence') if j in required else d
                                   for j,d in enumerate(domains)]
                        result = phrase_path('support')
                for m,domain,index in zip(bars,domains,result.path,strict=True):
                    row=by_key[voice,m];row['activity']=domain[index]
                    row['development']['phrase_id']=identity
                phrase=dict(phrase_id=identity,voice_id=voice,section_id=sec['section_id'],
                    start_measure=cursor,end_measure=cursor+length-1,minimum_attack_bars=minimum)
                phrases.append(phrase);section_phrases.append(phrase);cursor+=length
            by_section[voice,sec['section_id']]=section_phrases
    development['phrases']=phrases
    development['phrase_algorithm']=SENTENCE_ALGORITHM
    bind_phrase_materials(rows,development,selection)


def single_group_duties(theory):
    """Metric groups whose entire duration belongs to a single short harmony.

    The current tonal grammar uses equal quarter or dotted-quarter groups.
    Both the bass and the melody can sound the root. Reserve room for the
    other two defining degrees before choosing the sole support's rhythm.
    """
    result = {}
    for h in theory['intervals']:
        length = Fraction(*h['duration'])
        if length in (Fraction(1,4), Fraction(3,8)):
            group = Fraction(*h['onset']) / length
            if group.denominator == 1:
                result.setdefault(h['measure_index'], set()).add(int(group))
    return result


def cadence_approaches(theory):
    """A full-bar landing needs an attack in the previous bar as well."""
    starts = {c['from_harmony'] for c in theory.get('cadences', ())}
    return {h['measure_index'] for h in theory.get('intervals', ()) if h['harmony_ref'] in starts}


def is_arrival_bar(plan, measure):
    # Named forms still articulate their ends, but a real harmonic goal
    # can fall inside a section. Its resolution requires its own onset.
    if not evolving(plan) and any(measure == s['start_measure']+s['measure_count']-1
                                  for s in plan['sections']):
        return True
    theory = plan.get('theory')
    if not theory:
        return False
    refs = {c['to_harmony'] for c in theory['cadences']}
    return any(h['measure_index']==measure and h['harmony_ref'] in refs for h in theory['intervals'])


def _material_path(selection, phrase, sources, by_key):
    """Condition a real phrase reference on audible bars and target length.

    The unfurled source may be shorter or longer. Traverse it in one
    direction with a bounded variable stride. Once its end is reached an
    extension can hold, turn back or restart at a different fragment.
    """
    from .selection_law import laws_for, mode_for, draw
    from .rule_sampling import address
    identity = phrase['phrase_id']
    v = sources[0]['voice_id']
    bins = [(p,n) for p in sources for n in range(p['start_measure'],p['end_measure']+1)
            if by_key[v,n]['activity']!='silence']
    if not bins:
        raise ValueError('DEVELOPMENT_PHRASE_NO_SOUNDING_MATERIAL')
    size = phrase['end_measure']-phrase['start_measure']+1
    law, = laws_for(mode_for(selection),selection['root_seed'],'material_reentry', (identity,))
    def pick(tag, candidates, costs):
        return draw(law,address(selection,'motive',identity,v,tag),candidates,costs=costs)

    if sources[0]['section_id'] == phrase['section_id']:
        # Never cite a future bar as a performed answer. Current material
        # uses the concurrent row, or an earlier sounding fragment.
        def local(m):
            available = [(p,n) for p,n in bins if n<=m]
            if not available:
                return bins[0]   # a latent cell, no performed source yet
            return available[-1]
        earlier = [(p,m) for p,m in bins if m<phrase['start_measure']]
        if not earlier or pick('recur',(False,True),(0,5)) is False:
            return tuple(local(m) for m in range(phrase['start_measure'],phrase['end_measure']+1))
        bins = earlier
    # Longer source phrases can supply overlapping material across
    # separate target phrases without resetting at their bar boundaries.
    origins = range(len(bins))
    start = pick('start',tuple(origins),
                 [min(9,3*max(0,k+size-len(bins))) for k in origins])
    direction = 1 if start == 0 else pick('direction',(1,-1),(0,2))
    result = [bins[start]]
    for j in range(1,size):
        continuation = start+direction
        if continuation not in origins:
            direction = -direction
            continuation = start+direction
        options = tuple(dict.fromkeys(k for k in (
            continuation, start+2*direction, start, start-direction) if k in origins))
        at = pick(('next',j),options,[0 if k==continuation else
            10 if k==start else 5 for k in options])
        if at != start:
            direction = 1 if at>start else -1
        start = at
        result.append(bins[at])
    return tuple(result)


def bind_phrase_materials(rows,development,selection=None):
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
        reentries = {}
        for offset,m in enumerate(range(phrase['start_measure'],phrase['end_measure']+1)):
            d=by_key[phrase['voice_id'],m]['development']
            # A held inner bar borrows the lead; a moving bar may own its
            # material. The role owner can change that relation inside a
            # phrase, so bind every bar to its actual declared material owner.
            sources=by_section[d['material_voice'],d['material_section']]
            if interlocking(selection):
                key = d['material_voice'],d['material_section']
                if key not in reentries:
                    reentries[key] = _material_path(selection,phrase,sources,by_key)
                source,material = reentries[key][offset]
            else:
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


def answering_dynamics(development):
    """Keep statement, reprise and close on the leader while developing replies."""
    replies = {row['section_id']: row for row in development.get('interactions', ())
               if row['mode'] in ('held_answer', 'handoff')}
    eligible = [s for s in development['sections']
                if s['purpose'] != 'closure' and s['section_id'] in replies]
    exchanges = [s for s in eligible if s['purpose'] in
                 ('response', 'development', 'contrast', 'transition', 'climax')]
    return {s['section_id']: replies[s['section_id']] for s in exchanges or eligible[:1]}


def section_arrival(theory, token):
    """A pivot can also resolve inside a section, before its final gesture."""
    final = next(h['harmony_ref'] for h in reversed(theory['intervals'])
                 if h['section_ref'] == token)
    return next((c['kind'] for c in theory['cadences'] if c['to_harmony'] == final), None)


def _cadence_gesture(resolved, sec, intent):
    """Shape a phrase using its actual chord clock and destination.

    The cadence is a structural obligation. Shape/attack are optional
    notational choices. A change of pace is counted in whole bars, not at
    whichever notes the renderer happens to put at the end of a system.
    """
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    policy = resolved['policy']
    token = sec['section_id']
    theory = resolved['theory']
    harmonies = [h for h in theory['intervals'] if h['section_ref'] == token]
    goal = section_arrival(theory, token)
    first, last = harmonies[0]['measure_index'], harmonies[-1]['measure_index']
    change = sum((h['measure_index']==last) - (h['measure_index']==first) for h in harmonies)
    unresolved = goal in ('HC','deceptive',None)
    high = any(h['seventh'] for h in harmonies[-3:]) or intent['harmonic_activity'] >= 4
    law, = laws_for(mode_for(policy), policy['root_seed'], 'phrase_gesture', (token,))
    # Keep a quiet half close and a more emphatic resolution reachable.
    pressure = (2 if unresolved else -2) + change + int(high)
    local = [row for row in resolved['bars'] if row['voice_id'] == intent['lead_voice']
             and first <= row['measure_index'] <= last]
    # Compare the real scheduled pulse density where a reply cedes the
    # foreground. Neither a printed system nor a page turn is a boundary.
    def pulse_average(bar):
        contour = bar.get('development',{}).get('pulse_contour') or (0,)
        return Fraction(sum(contour),len(contour)) if bar['activity'] != 'silence' else 0
    if len(local) >= 2:
        change_in_pace = pulse_average(local[-1])-pulse_average(local[0])
        pressure += int(change_in_pace>0)-int(change_in_pace<0)
    direction = draw(law, address(policy, 'expression', 'arc', token),
        ('cres','dim',None), costs=[-3*pressure, 3*pressure, 3*int(high)])
    # A continuing phrase can swell but has no cadential attack to mark.
    from .phrase_expression import choose_touch
    point = None if goal is None else choose_touch(
        law, address(policy, 'expression', 'arrival', token),
        Fraction(*harmonies[-1]['duration']) if unresolved else None,
        pressure, lifted=change>0)
    return direction, point


def expression_occurrences(resolved, voices, parts):
    """Bind section dynamics and bounded propulsion spans before allocation."""
    points=[];hairpins=[];part_by={v:parts[i]['part_id'] for i,(v,_) in enumerate(voices)} if parts else {}
    role_by=dict(voices)
    replies=answering_dynamics(resolved['development'])
    shaped = interlocking(resolved)
    remaining = 16-len(resolved['sections'])
    silent={(b['voice_id'],b['measure_index']) for b in resolved['bars'] if b['activity']=='silence'}
    for i,(sec,intent) in enumerate(zip(resolved['sections'],resolved['development']['sections'],strict=True)):
        voice=intent['lead_voice'];start=sec['start_measure'];end=start+sec['measure_count']-1
        def anchor(bar,position,target_voice=voice):
            return dict(**({'part_id':part_by[target_voice]} if parts else {}),voice_role=role_by[target_voice],
                measure_index=bar,event_selector=position)
        reply = replies.get(sec['section_id'])
        dynamic_anchor = (anchor(reply['measure_index'], 'response_attack', reply['responder'])
            if reply else anchor(start,'first_pitched'))
        points.append(dict(id='dev_dynamic_'+str(i),target='dynamic:'+intent['dynamic'],anchor=dynamic_anchor))
        if shaped:
            direction, point = _cadence_gesture(resolved, sec, intent)
            if reply and remaining > 1:
                from .functional_dialogue import answer_atoms
                from .phrase_expression import choose_touch
                from .selection_law import laws_for, mode_for
                policy = resolved['policy']
                token = sec['section_id']
                law, = laws_for(mode_for(policy), policy['root_seed'], 'reply_touch',(token,))
                onset = Fraction(*reply['response_onset'])
                release = Fraction(*reply['release'])
                touch = choose_touch(law, ['reply_touch',policy['root_seed'],token],
                    answer_atoms(reply)[0], -1 if reply.get('arrival_function') == 'common_tone' else 1,
                    lifted=onset > release)
                if touch:
                    points.append(dict(id='dev_response_'+str(i), target='articulation:'+touch,
                                       anchor=dynamic_anchor))
                    remaining -= 1
            # A releasing voice can rest at the end. Never mark an earlier
            # attack as the cadential destination when its owner has left.
            if (voice,end) not in silent and remaining and point:
                points.append(dict(id='dev_arrival_'+str(i),target='articulation:'+point,
                                   anchor=anchor(end,'last_pitched')))
                remaining -= 1
            if direction:
                stop = next((m for m in range(min(end,start+3),start,-1)
                             if (voice,m) not in silent), None)
                if stop is not None and (voice,start) not in silent:
                    hairpins.append(dict(id='dev_span_'+str(i),target='hairpin:'+direction,
                        start=anchor(start,'first_pitched'),end=anchor(stop,'last_pitched')))
            continue
        if len(hairpins)<4 and intent['purpose'] in ('development','climax','closure','transition'):
            endpoint=next(m for m in range(min(end,start+3),start-1,-1) if (voice,m) not in silent)
            hairpins.append(dict(id='dev_span_'+str(i),target='hairpin:'+('dim' if intent['purpose']=='closure' else 'cres'),
                start=anchor(start,'first_pitched'),end=anchor(endpoint,'last_pitched')))
    if (shaped and not hairpins and len(voices) == 1
            and resolved['policy']['difficulty']=='D5'
            and resolved['policy']['sampling']['variety']['expression']):
        # This grade requires an audible phrasing span. When all local
        # optional arcs declined, choose a real moving two-bar landmark.
        from .selection_law import draw, episode
        from .rule_sampling import address
        voice, _ = voices[0]
        rows = [r for r in resolved['bars'] if r['voice_id']==voice]
        sites = [(a,b) for a,b in zip(rows,rows[1:])
                 if a['activity']!='silence' and b['activity']!='silence']
        if not sites:
            raise ValueError('NO_FEASIBLE_DOMAIN:solo_expression_span')
        policy = resolved['policy']
        law = episode(policy,'expression','solo_landmark')
        def pace(row):
            return sum(row['development']['pulse_contour'])
        j = draw(law, address(policy,'expression','solo_landmark'), tuple(range(len(sites))),
                 costs=[4*int(a['section_id']!=b['section_id'])-abs(pace(b)-pace(a)) for a,b in sites])
        a,b=sites[j]
        direction = draw(law, address(policy,'expression','solo_direction'), ('cres','dim'),
                         costs=[pace(a)-pace(b),pace(b)-pace(a)])
        hairpins.append(dict(id='dev_span_solo',target='hairpin:'+direction,
            start=anchor(a['measure_index'],'first_pitched', voice),
            end=anchor(b['measure_index'],'last_pitched', voice)))
    if shaped and len(hairpins)>4:
        # Allocate across the whole arc. Within each chronological band
        # favour a change in activity and a higher contrast in tension.
        def interest(span):
            k=int(span['id'].rsplit('_',1)[1])
            intent=resolved['development']['sections'][k]
            levels=[b['activity'] for b in resolved['bars'] if b['voice_id']==intent['lead_voice']
                    and b['section_id']==intent['section_id']]
            previous=resolved['development']['sections'][max(0,k-1)]
            return abs(intent['tension_proxy']-previous['tension_proxy'])+sum(
                a!=b for a,b in zip(levels,levels[1:]))
        hairpins=[max(hairpins[k*len(hairpins)//4:(k+1)*len(hairpins)//4],key=interest)
                  for k in range(4)]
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
            elif kind=='sequence':
                step=op['value']
                if type(step) is not int or step not in (-2,-1,1,2) or len(motive)!=3:
                    raise ValueError('DEVELOPMENT_SEQUENCE_SCOPE')
                motive=(*motive, *(degree+step for degree in motive))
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


def role_register_domains(music,harmony,voices,domains,offsets, *, allow_overlap=False):
    """Reserve role ranges before any notes are selected.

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
        if allow_overlap and hi-lo>=24:
            # A wide lead can share the middle of a support's *domain*.
            # Timed sounding order still applies to every real sustain.
            # A two-octave instrument gets several one-octave choices
            # instead of a single window in the upper half.
            floor = lo + (hi-lo)//4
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


def _spell_silences(values, indices, *, limit=32):
    """Spell each silent run once inside its existing metric group.

    Retain independent attacks and avoid moving a rest edge off its
    original subdivision. Tuplets, ties and reserved carriers have other
    owners and never enter this binary latent-material path.
    """
    from .binary_rhythm import split_binary
    rests=set(indices)
    out=[]; silent=[]; offset=Fraction()
    i=0
    while i < len(values):
        base,dots,_=values[i]
        if i not in rests:
            out.append(values[i])
            offset+=Fraction(2**(dots+1)-1,base*2**dots)
            i+=1
            continue
        start=i
        length=Fraction()
        while i in rests:
            base,dots,_=values[i]
            length+=Fraction(2**(dots+1)-1,base*2**dots)
            i+=1
        packed=split_binary(length,max_dots=1)
        # A rest beginning on a weak subdivision must not swallow a
        # stronger beat. Keep its split unless its new base aligns.
        if (len(packed)>=i-start or (offset*packed[0][0]).denominator!=1
                or any(base>limit for base,_,_ in packed)):
            packed=values[start:i]
        silent.extend(range(len(out),len(out)+len(packed)))
        out.extend(packed)
        offset+=length
    return tuple(out),tuple(silent)


def rhythm_packet(selection,row,span,group,*,role,force_attacks,min_atoms,base_packet):
    """Transform a shared finite Cell material, exactly filling the metric group."""
    d=row['development'];reference={**row,'voice_id':d['material_voice'],
        'reference_section':d['material_section'],'measure_index':d['material_measure'],
        'activity':d['material_activity']}
    reference.pop('development')
    grade=int(selection['difficulty'][1]);limit=(8,16,16,32,32)[grade-1]
    from .role_motion import selected as role_selected, transform_packet
    if role_selected(selection):
        from .rule_music import roll_attack
        if group == 0 and roll_attack(selection, row):
            # A structural roll carrier belongs to the actual bar, not the
            # referenced motive bar. Reserve it before either version's transform.
            return base_packet(selection,row,span,group,role=role,force_attacks=True,min_atoms=1)
    if sentence_selected(selection):
        if ('pulse_join' in d and d['entry_plan'][group]=='span_head'):
            from .pulse_plan import linked_packet
            if min_atoms!=1:
                raise ValueError('PULSE_JOIN_RESERVED_ATTACK')
            return linked_packet(d,span)
        if d.get('entry_plan') and not force_attacks and min_atoms == 1:
            from .phrase_flow import entry_packet
            entry = entry_packet(d['entry_plan'], group, span)
            if entry is not None:
                return entry
        factor={'identity':Fraction(1),'augment':Fraction(2),'diminish':Fraction(1,2)}[d['rhythm_transform']]
        reference['phrase_id']=d['material_phrase_id']
        if 'pulse_contour' in d:
            reference['pulse_count'] = d['pulse_contour'][group]
        material,indices,_=base_packet(selection,reference,span/factor,group,role=role,
            force_attacks=force_attacks,min_atoms=min_atoms,material_scale=factor,reserve_carrier=False)
        values=tuple((int(Fraction(base)/factor),dots,ratio) for base,dots,ratio in material)
        if any(Fraction(base)/factor!=out[0] or out[0]>limit for (base,_,_),out in zip(material,values,strict=True)):
            raise ValueError('DEVELOPMENT_LITERAL_RHYTHM_SCALE')
        if 'pulse_contour' not in d and d.get('rhythm_relation')=='complementary' and len(values)>1:
            values=values[1:]+values[:1]
            indices=tuple(sorted((i-1)%len(values) for i in indices))
        if not force_attacks and row['activity']=='silence':indices=tuple(range(len(values)))
        if len(indices)>1 and evolving(selection) and min_atoms==1 and not force_attacks:
            values,indices=_spell_silences(values,indices,limit=limit)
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
