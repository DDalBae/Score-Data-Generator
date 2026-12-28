"""Versioned phrase roles and texture intent on the shared component plan.

No events, producer state or I/O. Existing form, harmony, metric cells and
voicing owners consume these rows; the portable reader reconstructs them.
"""
from copy import deepcopy
from fractions import Fraction

PIANO_POLICY = 'planned-piano-textures-v3'
PALETTE = ('offbeat_chords', 'voiced_arpeggio', 'sustained_chords')
ORDERS = ('ascending', 'descending', 'pendulum', 'alberti')
MOTIVE_TRANSFORMS = ('identity', 'retrograde', 'inversion', 'rotate')


def has_inner_staff_pair(policy):
    """Only the four-voice texture has lower support above a separate bass."""
    return (isinstance(policy, dict) and policy.get('policy_id') == PIANO_POLICY
            and policy.get('piano_voice_count') == 4)


def selected(value):
    from .musical_variety import phrase_selected
    return phrase_selected(value)


def normalize(value, *, role_policy=False):
    from .musical_variety import normalize as legacy, POLICY
    fields = {'development', 'expression', 'accompaniment', 'repetition_windows',
              'texture_palette', 'piano_inner_voice'}
    if type(value) is dict and 'selection_mode' in value:
        from .selection_law import normalize_mode
        normalize_mode(value['selection_mode'])
        fields.add('selection_mode')
    if type(value) is dict and 'phrase_interaction' in value:
        from .functional_dialogue import MODES
        if (not role_policy or not value['development'] or value.get('selection_mode') is None
                or value['phrase_interaction'] not in MODES or value['accompaniment'] != 'auto'
                or value['repetition_windows']):
            raise ValueError('FUNCTIONAL_DIALOGUE_SELECTION')
        fields.add('phrase_interaction')
    if role_policy:
        from .role_motion import FORMS, NAMED_FORMS
        fields.add('phrase_form')
        if value.get('phrase_form') not in (*FORMS,'unselected') or (value.get('phrase_form')=='unselected') == bool(value.get('development')):
            raise ValueError('ROLE_FORM_DEVELOPMENT_AUTHORITY')
        if 'form_scope' in value:
            if (value['form_scope'] != 'outline' or value.get('phrase_form') not in NAMED_FORMS
                    or 'selection_mode' not in value
                    or value.get('repetition_windows')):
                raise ValueError('ROLE_FORM_OUTLINE_AUTHORITY')
            fields.add('form_scope')
    if type(value) is not dict or set(value) != fields:
        raise ValueError('PHRASE_TEXTURE_SELECTION_FIELDS')
    old = {k: deepcopy(value[k]) for k in fields - {'texture_palette', 'piano_inner_voice', 'phrase_form',
                                                  'selection_mode', 'phrase_interaction', 'form_scope'}}
    # Retain the established target/range/overlap validation. New declarations
    # must also name a material section and a distinct contextual voice.
    windows = old['repetition_windows']
    if type(windows) is not list:raise ValueError('PHRASE_REPETITION_WINDOWS')
    for w in windows:
        if (type(w) is not dict or set(w) != {'voice_id','start_measure','end_measure','intent',
                'material_section','context_voice_id'}
                or type(w['material_section']) is not str or not w['material_section'].startswith('s')
                or type(w['context_voice_id']) is not str or not w['context_voice_id']
                or w['context_voice_id'] == w['voice_id']):
            raise ValueError('PHRASE_REPETITION_CONTEXT_REQUIRED')
    old['repetition_windows']=[{k:v for k,v in w.items() if k not in {'material_section','context_voice_id'}} for w in windows]
    legacy(old, policy=POLICY)
    palette=value['texture_palette']
    if (type(palette) is not list or not 1 <= len(palette) <= 3 or len(set(palette)) != len(palette)
            or any(type(p) is not str or p not in PALETTE for p in palette)
            or type(value['piano_inner_voice']) is not bool):
        raise ValueError('PHRASE_TEXTURE_PALETTE_OR_TOPOLOGY')
    fixed=value['accompaniment']
    if fixed != 'auto' and (fixed if fixed in PALETTE else 'voiced_arpeggio') not in palette:
        raise ValueError('PHRASE_TEXTURE_EXPLICIT_PALETTE_CONFLICT')
    return deepcopy(value)


def choose_texture(selection, voice, section, legal, previous):
    from .rule_sampling import address, choose
    from .musical_variety import options
    opts=options(selection);fixed=opts['accompaniment']
    domain=tuple(p for p in opts['texture_palette'] if p in legal)
    if fixed != 'auto':
        desired=fixed if fixed in PALETTE else 'voiced_arpeggio'
        if desired not in domain:raise ValueError('NO_FEASIBLE_DOMAIN:phrase_explicit_texture')
        return desired
    # Contrast is a phrase decision, never a replacement of completed notes.
    from .selection_law import mode_for, laws_for, draw
    mode = mode_for(selection)
    if mode is not None:
        law = laws_for(mode, selection.get('policy', selection)['root_seed'],
            ['texture', voice], [section['section_id']])[0]
        return draw(law, address(selection,'texture',voice,section['section_id'],'phrase_pattern'),
            domain, costs=[2 if p == previous else 0 for p in domain])
    contrasting=tuple(p for p in domain if p != previous)
    return choose(address(selection,'texture',voice,section['section_id'],'phrase_pattern'),contrasting or domain)


def mobile_register(selection):
    """Flexible pitched lines only. Fretted positions have a joint shape owner."""
    from .music_development import evolving
    return (evolving(selection)
            and selection.get('policy', selection)['sampling']['logical_family'] != 'fretted_guitar')


def _melody_bands(selection, plans, roles):
    """Draw one register per phrase, independently of texture and page breaks."""
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    result = {}
    if not mobile_register(selection):
        return result
    bands = ('lower', 'middle', 'upper')
    for voice, role in roles.items():
        if role != 'melody':
            continue
        previous = None
        for sid, plan in plans.items():
            high = plan['lead_voice'] == voice and plan['tension_proxy'] >= 800
            low = plan['lead_voice'] != voice or plan['purpose'] in ('response', 'closure')
            target = 'upper' if high else 'lower' if low else 'middle'
            law, = laws_for(mode_for(selection), selection['root_seed'], 'phrase_register', (sid,))
            previous = draw(law, address(selection,'register',voice,sid,'phrase'), bands,
                costs=[5*int(b != target) + 3*int(b == previous) for b in bands])
            result[voice, sid] = previous
    return result


PIANO_RANGES = {'melody': (62,92), 'broken_chord': (48,74), 'bass': (28,52)}


def automatic_sustained_register(selection):
    from .phrase_variation import sustained_clock
    return (selection.get('register_style') == 'balanced' and sustained_clock(selection)
            and selection['sampling'].get('selection_mode') is not None)


def sustained_ranges(selection):
    """Distinguish a requested register from an automatic two-line texture."""
    near = automatic_sustained_register(selection)
    return {'melody': (65,91) if near else (72,100),
            'broken_chord': (50,76) if near else (50,70),
            'bass': (28,48), 'support': (44,64)}


def _centers(ranges, selection, start, role, voice):
    from .register_plan import choose_center
    lo, hi = ranges[role]
    return {band: choose_center(range(lo+9, hi-8), lo, hi, band, selection['register_seed'],
                                'part_1', voice, start)
            for band in ('lower', 'middle', 'upper')}


def _lane_pairs(upper, lower):
    """One vote per distinct pair, with room for at least one triad below.

    At the very bottom of the upper window a three-semitone clearance
    still leaves twelve pitches below it. The windows may overlap. Only
    the actually occupied time intervals will constrain the moving notes.
    """
    distinct = {}
    for a, top in upper.items():
        for b, moving in lower.items():
            if top - moving >= 14:
                distinct.setdefault((top, moving), (a, b))
    if not distinct:
        raise ValueError('SUSTAINED_REGISTER_ORDER')
    return distinct


def _bind_sustained(plan, voices):
    from .rule_sampling import address
    from .selection_law import draw, episode
    selection = plan['policy']
    if not automatic_sustained_register(selection):
        return
    roles = {role: voice for voice, role in voices}
    if not {'melody', 'broken_chord'} <= roles.keys():
        # A per-lane pulse lookup needs no register selection.
        return
    ranges = sustained_ranges(selection)
    fixed = {}
    prior = None
    for section in plan['sections']:
        sid, start = section['section_id'], section['start_measure']
        upper = _centers(ranges, selection, start, 'melody', roles['melody'])
        lower = _centers(ranges, selection, start, 'broken_chord', roles['broken_chord'])
        pairs = _lane_pairs(upper, lower)

        def price(pair):
            top, moving = pair
            gap = top - moving
            return (5*max(0, gap - 16) + 3*max(0, top - 79)
                    + 4*int(prior == pair) + 2*max(0, 61 - moving))

        selected = draw(episode(selection, 'phrase_register', sid),
                        address(selection, 'register', sid, 'phrase_lanes'),
                        tuple(pairs), costs=[price(pair) for pair in pairs])
        fixed[roles['melody'], sid], fixed[roles['broken_chord'], sid] = pairs[selected]
        prior = selected
    for row in plan['bars']:
        key = row['voice_id'], row['section_id']
        if key in fixed:
            row['register_band'] = fixed[key]


def _contact_pairs(pairs, upper, lower, width, *, shared_span=7):
    def overlap(pair):
        return width - abs(upper[pair[0]] - lower[pair[1]])
    shared = min(shared_span, max(map(overlap, pairs)))
    return tuple(pair for pair in pairs if overlap(pair) >= shared)


def _joint_bands(domain, top, middle, *, exchange, exposed):
    """Keep the fifth for literal handoffs; allow closer position variants.

    The old max-overlap filter routinely left just one lower/upper pair.
    For other phrases a third of actual shared room (a fourth for moving
    figures) is enough for the timed feasibility pass to consider it. Exclude
    disjoint regions and never enlarge the compass or simultaneous width.
    """
    target = 9 if exposed or exchange else 7
    tight = _contact_pairs(domain, top, middle, 18, shared_span=target)
    if exchange:
        return tight
    candidates = _contact_pairs(domain, top, middle, 18, shared_span=5 if exposed else 4)
    return tuple(pair for pair in candidates if
                 pair in tight or top[pair[0]] - middle[pair[1]] <= 14)


def bind_register_contact(plan, voices):
    """Couple balanced piano windows to the actual reserved responder.

    Run after the dialogue owner has chosen both the addressee and the
    measure. An intent to hand off may have gone to the bass instead.
    """
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    selection = plan['policy']
    if plan.get('kind') == 'sustained':
        _bind_sustained(plan, voices)
        return
    if not mobile_register(selection) or selection['sampling']['logical_family']!='grouped_piano':
        return
    opts = selection['sampling']['variety']
    roles = dict(voices)
    rows = plan['bars']
    development = plan['development']
    if (opts['accompaniment']!='auto' or 'broken_chord' not in roles.values()
            or opts.get('repetition_windows') or plan['theory']['style']=='strict-four-part-v1'):
        return
    bands = {(b['voice_id'],b['section_id']): b['register_band']
             for b in rows if roles[b['voice_id']]=='melody'}
    chord = next(v for v, role in roles.items() if role=='broken_chord')
    names = ('lower','middle','upper')
    domain = tuple((a,b) for a in names for b in names)
    exchange = {d['section_id'] for d in development.get('interactions', ())
                if d['responder_role']=='broken_chord'}
    prior_pair = None
    for (v,sid), target in tuple(bands.items()):
        if roles[v]!='melody':
            continue
        phrase = [b for b in rows if b['voice_id']==chord and b['section_id']==sid]
        motion = sum(b['texture']=='voiced_arpeggio' for b in phrase)
        law, = laws_for(mode_for(selection), selection['root_seed'],'phrase_register',(sid,))
        # Reconstruct the ordinary register owner's finite candidates, not
        # a second seeded pitch decision. Only the exact timed graph below
        # can authorize the final chord and moving order.
        start = min(r['measure_index'] for r in phrase)
        top = _centers(PIANO_RANGES, selection, start, 'melody', v)
        middle = _centers(PIANO_RANGES, selection, start, 'broken_chord', chord)
        pairs = domain
        if selection.get('register_style')=='balanced':
            pairs = _joint_bands(domain, top, middle, exchange=sid in exchange, exposed=bool(motion))
        def cost(pair):
            a,b = map(names.index, pair)
            spread = top[pair[0]] - middle[pair[1]]
            pressure = max(0,spread-10) * (2 + 4*motion//len(phrase))
            if selection.get('register_style')=='balanced' and prior_pair==(a,b):
                pressure += 5
            return 4*abs(a-names.index(target)) + pressure + 5*max(0,7-spread)
        bands[v,sid], bands[chord,sid] = draw(law,
            address(selection,'register',v,chord,sid,'voicing_pair'), pairs,
            costs=[cost(pair) for pair in pairs])
        prior_pair = (names.index(bands[v,sid]), names.index(bands[chord,sid]))
        # Keep the same legal compass. Choose an octave region for the
        # unpinned bass at the same time as the line it will support.
        for low in (key for key,role in roles.items() if role=='bass'):
            anchor = middle[bands[chord,sid]]
            goals = _centers(PIANO_RANGES, selection, start, 'bass', low)
            ordered = tuple(name for name in names if goals[name]<anchor)
            if not ordered:
                raise ValueError('DEVELOPMENT_BASS_REGION_ORDER')
            bands[low,sid] = draw(law,address(selection,'register',low,sid,'bass_contact'),
                ordered,costs=[5*max(0,anchor-goals[name]-17) for name in ordered])
    for row in rows:
        key = row['voice_id'],row['section_id']
        if key in bands:
            row['register_band'] = bands[key]


def _accompaniment_paths(selection, rows, roles, development, theory):
    """Pick the gesture over a whole phrase before resolving local intervals.

    A gesture can continue, break into a moving figure or settle into a
    different texture. Its change point belongs to this voice, not the lead.
    All feasible re-entries participate, including A-B-A within a phrase.
    """
    from .rule_sampling import address
    from .selection_law import draw, laws_for, mode_for
    opts = selection['sampling']['variety']
    if (opts['accompaniment'] != 'auto' or 'broken_chord' not in roles.values()
            or theory['style'] == 'strict-four-part-v1'):
        return {}
    palette = opts['texture_palette']
    bars = {(b['voice_id'],b['measure_index']):b for b in rows}
    plans = {p['section_id']:p for p in development['sections']}
    spacious = {h['measure_index'] for h in theory['intervals']
                if Fraction(*h['duration']) >= Fraction(3,8)}
    prior = {}
    orders = {}
    realized = {}
    for phrase in development['phrases']:
        v = phrase['voice_id']
        if roles[v] != 'broken_chord':
            continue
        context = plans[phrase['section_id']]
        measures = range(phrase['start_measure'],phrase['end_measure']+1)
        identity = phrase['phrase_id']
        law, = laws_for(mode_for(selection),selection['root_seed'],'texture_phrase',(identity,))
        # Condition the whole path, without preselecting either one gesture
        # or one change point. An interrupted arpeggio can recur after an
        # answering chord. A single-pattern palette remains a hard lock.
        from .path_sampling import sample_paths
        active = set()
        layers = []
        cadential = {h['measure_index'] for h in theory['intervals']
                     if h.get('production')=='cadential' and Fraction(*h['onset'])==0
                     and Fraction(*h['duration'])>=Fraction(3,4)}
        foreground = context['lead_voice']==v
        for m in measures:
            feasible = tuple(p for p in palette if p != 'voiced_arpeggio'
                             or m in spacious or len(palette)==1)
            if foreground and m in cadential:
                feasible = tuple(p for p in feasible if p!='offbeat_chords') or feasible
            if not feasible:
                raise ValueError('PHRASE_NO_TEXTURE')
            if foreground and bars[v,m]['activity']=='dense' and any(p!='sustained_chords' for p in feasible):
                active.add(m)
            layers.append(feasible)

        # Read the earlier *part's* trajectory for this subject. Its
        # original lead may have been a different player. Only already
        # realized bars can influence the new run, never a future draw.
        memory = {m: realized.get((v,bars[v,m]['development'].get('material_measure')))
                  for m in measures}
        first = bars[v,measures[0]]['texture']
        def advance(state, candidate, j):
            last, moving, run = state
            m = measures[j]
            quiet = bars[v,m]['activity'] in ('silence','release','sparse')
            subject = bars[context['lead_voice'],m]['activity']
            penalty = 3*int(j==0 and candidate!=first)
            if quiet or context['purpose']=='closure' and j==len(measures)-1:
                penalty += 9 * int(candidate != 'sustained_chords')
            elif foreground or subject in ('silence','release','sparse'):
                penalty += 6 * int(candidate=='sustained_chords') + 2 * int(candidate=='offbeat_chords')
            elif subject=='dense':
                penalty += 5 * int(candidate=='voiced_arpeggio')
            previous = memory[m]
            if previous is not None:
                reprise = context['purpose'] == 'return'
                penalty += 7*int((previous[0] == candidate) != reprise)
            if last == candidate:
                penalty += 6*int(run>=2) + 5*int(run>=3)
            elif run==1:
                penalty += 3
            return (candidate, moving or (m in active and candidate!='sustained_chords'),
                    min(3,run+1) if last==candidate else 1),penalty

        old, length = prior.get(v,(None,0))
        result = sample_paths(tuple(layers),(old,False,length),advance,
            law=law, address=address(selection,'texture','phrase_path',v,identity),
            terminal=lambda state: not active or state[1])
        path = [layers[j][index] for j,index in enumerate(result.path)]
        for m,p in zip(measures,path,strict=True):
            bars[v,m]['texture'] = p
            if m == measures[0] or old != p:
                previous = memory[m]
                source = previous[1] if previous is not None else None
                if source is not None and context['purpose'] != 'return':
                    source = {'ascending':'descending', 'descending':'ascending',
                              'pendulum':'alberti', 'alberti':'pendulum'}[source]
                order = draw(law,address(selection,'texture','phrase_order',v,identity,m),ORDERS,
                    costs=[8*int(source is not None and source != o)
                           + 4*int(source is None and o==orders.get((v,m-1))) for o in ORDERS])
            orders[v,m] = order
            realized[v,m] = (p,order)
            old,length = p, min(3,length+1) if old==p else 1
        prior[v] = old,length
    return orders


def _voice_materials(selection, rows, roles, development):
    """Each moving secondary phrase has its own scale and contour choice."""
    from .selection_law import draw, laws_for, mode_for
    from .rule_sampling import address
    bars = {(b['voice_id'],b['measure_index']):b for b in rows}
    plans = {p['section_id']:p for p in development['sections']}
    for phrase in development['phrases']:
        v, identity = phrase['voice_id'], phrase['phrase_id']
        plan = plans[phrase['section_id']]
        if roles[v] not in ('support','melody','bass'):
            continue
        law, = laws_for(mode_for(selection),selection['root_seed'],'phrase_line',(identity,))
        if roles[v] == 'support':
            phrase['motive_transform'] = draw(law,address(selection,'motive','voice',v,identity),
                MOTIVE_TRANSFORMS,costs=[4 * int((v == plan['lead_voice']) != (op == 'identity'))
                                        for op in MOTIVE_TRANSFORMS])
        if v == plan['lead_voice']:
            continue
        transforms = ('identity','augment','diminish')
        transform = draw(law,address(selection,'rhythm','phrase_motion',v,identity),transforms,
            costs=[5 * int(op == plan['rhythm_transform']) + 3 * int(op == 'diminish' and roles[v]=='bass')
                   for op in transforms])
        for m in range(phrase['start_measure'],phrase['end_measure']+1):
            d = bars[v,m]['development']
            if d['rhythm_relation'] in ('independent','complementary'):
                d['rhythm_transform'] = transform


def support_motives(development, form):
    """Index ordered phrase targets without changing the admissible pitches."""
    from .sectional_form import transform_motive
    result = {}
    for phrase in development.get('phrases',()):
        op = phrase.get('motive_transform')
        if op is None:
            continue
        motive = form['motives']['develop_'+phrase['section_id']]
        params = {'inversion':dict(axis=motive[0]),'rotate':dict(index=1)}.get(op,{})
        figure = transform_motive(motive,[dict(kind=op,**params)])
        for m in range(phrase['start_measure'],phrase['end_measure']+1):
            result[phrase['voice_id'],m] = phrase['phrase_id'],figure
    return result


def condition_rows(selection, rows, sections, voices, theory, development):
    from .rule_sampling import address, choose
    from .musical_variety import options
    roles=dict(voices);by_sec={s['section_id']:s for s in sections}
    plans={s['section_id']:s for s in (development or {}).get('sections',[])}
    protected={(d['voice_id'],m) for d in (theory or {}).get('suspensions',[])
        for m in (d['from_measure'],d['from_measure']+1)}
    from .advanced_tonality import held_measure
    from .music_development import interlocking
    variable = interlocking(selection)
    orders = _accompaniment_paths(selection,rows,roles,development,theory) if variable else {}
    bands = _melody_bands(selection, plans, roles) if variable else {}
    for row in rows:
        voice=row['voice_id'];role=roles[voice];sec=by_sec[row['section_id']]
        local=row['measure_index']-sec['start_measure'];purpose=plans.get(sec['section_id'],{})
        if (voice, row['section_id']) in bands:
            row['register_band'] = bands[voice, row['section_id']]
        row['tone_order']=orders.get((voice,row['measure_index'])) or choose(
            address(selection,'texture',voice,sec['section_id'],'event_order'),ORDERS)
        row['phrase_role']=('lead' if purpose.get('lead_voice')==voice or role=='melody' else
            'broken_chord' if role=='broken_chord' and row['texture']=='voiced_arpeggio' else
            'chordal_rhythm' if role=='broken_chord' else 'bass' if role=='bass' else
            'held_inner' if row['activity'] in ('sparse','release','silence') else 'moving_inner')
        if (role in ('support','bass') and purpose.get('lead_voice') != voice
                and not held_measure(theory,voice,row['measure_index'])
                and not row.get('development',{}).get('phrase_id')):
            # Independent role clocks: not all voices change at a shared
            # periodic bar boundary. Cadence and existing held duties win.
            offset=choose(address(selection,'activity',voice,sec['section_id'],'role_entry'),tuple(range(min(3,sec['measure_count']))))
            last=local==sec['measure_count']-1
            if not last and (voice,row['measure_index']) not in protected:
                if local==offset and sec['start_measure']>1 and role=='support':row['activity']='silence'
                elif local>offset:row['activity']='response'
            row['phrase_role']=('bass' if role=='bass' else 'held_inner'
                if row['activity'] in ('sparse','release','silence') else 'moving_inner')
        if 'development' in row and not row['development'].get('phrase_id'):
            # Preserve the material/reference owner; apply actual role activity
            # when the common exact group sampler realizes that material.
            row['development']['material_activity']=row['activity']
    from .role_motion import selected as role_selected, condition_roles
    if role_selected(selection):
        condition_roles(selection, rows, sections, voices, theory, development)
    if variable:
        _voice_materials(selection,rows,roles,development)
    from .music_development import bind_phrase_materials
    bind_phrase_materials(rows,development,selection)
    for w in options(selection)['repetition_windows']:
        if (w['voice_id'] not in roles or w['context_voice_id'] not in roles
                or w['material_section'] not in by_sec
                or w['end_measure']>sum(s['measure_count'] for s in sections)):
            raise ValueError('PHRASE_REPETITION_CONTEXT_BINDING')
    return rows


def inner_cells(resolved, voice, measure, duration, *, start=Fraction(0)):
    """Held versus moving inner line; exact existing binary cells, no pitches."""
    from .binary_rhythm import split_binary
    row=next(b for b in resolved['bars'] if b['voice_id']==voice and b['measure_index']==measure)
    entries = row.get('development', {}).get('entry_plan')
    if entries and entries[0]=='sustain':
        if start or duration!=Fraction(*resolved['meter']):
            raise ValueError('PHRASE_INNER_SUSTAIN_BOUNDARY')
        return tuple((b,d,False) for b,d,_ in split_binary(duration))
    if (resolved['policy']['policy_id'] == 'rule-sampled-varied-tonal-music-v4'
            and (row['phrase_role'] == 'moving_inner' or entries)):
        from .rule_sampling import packet
        from .tonal_grammar import metric_groups
        result = []
        at = Fraction(0)
        for index, span in enumerate(metric_groups(resolved['meter'])):
            begin, at = at, at + span
            if at <= start or begin >= start+duration:
                continue
            if begin < start or at > start+duration:
                raise ValueError('PHRASE_INNER_CHANGE_CUTS_GROUP')
            if entries and entries[index].startswith('wait_'):
                from .phrase_flow import entry_packet
                values,rests,_ = entry_packet(entries,index,span)
                result.extend((b,d,i in rests) for i,(b,d,_) in enumerate(values))
                continue
            from .music_development import sentence_selected
            phrase=sentence_selected(resolved)
            values, rests, _ = packet(resolved['policy'], row, span, index,
                role='support', force_attacks=not phrase and row['activity'] != 'silence',
                min_atoms=1 if phrase else 2)
            result.extend((base, dots, i in rests) for i, (base, dots, _) in enumerate(values))
        return tuple(result)
    unit=(duration if row['activity'] in ('sparse','release','silence') else
          min(duration,Fraction(1,4) if tuple(resolved['meter'])!=(6,8) else Fraction(3,8)))
    spans=[];left=duration
    while left:
        part=min(left,unit);spans.extend(split_binary(part));left-=part
    return tuple((b,d,row['activity']=='silence') for b,d,_ in spans)
