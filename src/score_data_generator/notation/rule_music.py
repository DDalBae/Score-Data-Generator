"""Compile rule choices into existing form, harmony, Cell and notation owners.

This module plans components before events. It does not construct a Score,
perform rendering or read task paths. Legacy variation policies do not enter it.
"""
from copy import deepcopy
from fractions import Fraction
from .rule_sampling import POLICY, LONG_POLICY, POLICIES, AXES, selected, long_selected, validate_length, address, integer, choose


def instrumental_route(music, family):
    """Validate the selected logical route against actual declared instruments."""
    from .capability_routing import resolve, policy_for
    s = music.get('score_variation')
    if not selected(s) or family != 'ensemble_score_bounded':
        return None
    s = s.get('policy', s)
    return resolve({'policy_id': policy_for(s['sampling']['logical_family']), 'logical_family': s['sampling']['logical_family'],
        'parts': [{k: p[k] for k in ('part_id', 'instrument_id', 'role')}
            for p in music['instrumentation']['parts']]})


def normalize(value, *, root_seed=None, canonical=True):
    from .capability_routing import resolve, validate_skeleton, policy_for
    raw_fields = {'policy_id', 'logical_family', 'difficulty', 'seed_index',
        'candidate_index', 'harmony_mode'}
    if type(value) is not dict or value.get('policy_id') not in POLICIES:
        raise ValueError('RULE_MUSIC_SELECTION')
    if long_selected(value):
        raw_fields |= {'body_measures', 'primary_pages'}
    from .tonal_grammar import selected as tonal_selected, STYLES
    from .advanced_tonality import selected as advanced_selected, normalize as advanced_normalize, STYLES as ADVANCED_STYLES
    if tonal_selected(value):
        raw_fields.add('music_style')
    if advanced_selected(value):raw_fields.add('advanced_harmony')
    from .musical_variety import selected as varied_selected, normalize as variety_normalize
    if varied_selected(value):raw_fields.add('variety')
    sampling_context = value.get('sampling') if canonical else value
    prepared = sampling_context.get('prepared_suspension_policy') if type(sampling_context) is dict else None
    if prepared is not None:
        from .prepared_suspension import POLICY as PREPARED_POLICY
        selected_sampling = sampling_context
        if (prepared != PREPARED_POLICY or value['policy_id'] != 'rule-sampled-varied-tonal-music-v4'
                or selected_sampling.get('logical_family') != 'solo_pitched_wind_brass'
                or selected_sampling.get('music_style') != 'tonal-instrumental-v1'
                or selected_sampling.get('advanced_harmony') is not None
                or selected_sampling.get('variety', {}).get('development') is not True):
            raise ValueError('PREPARED_SUSPENSION_POLICY_CONTEXT')
        raw_fields.add('prepared_suspension_policy')
    elif ('prepared_suspension_policy' in value
            or canonical and type(sampling_context) is dict and 'prepared_suspension_policy' in sampling_context):
        raise ValueError('PREPARED_SUSPENSION_POLICY_CONTEXT')
    profile = value.get('voicing_search_profile') if not canonical else (
        value['sampling'].get('voicing_search_profile') if type(value.get('sampling')) is dict else None)
    if profile is not None:
        from .graph_profiles import profile_limits
        from .role_motion import selected as role_selected
        profile_limits(profile)
        if not role_selected(value):
            raise ValueError('CONSTRAINED_SEARCH_PROFILE_ROLE_CONTEXT')
        raw_fields.add('voicing_search_profile')
    elif 'voicing_search_profile' in value or (canonical and type(value.get('sampling')) is dict
            and 'voicing_search_profile' in value['sampling']):
        raise ValueError('CANDIDATE_GRAPH_UNKNOWN_LIMIT_PROFILE')
    if canonical:
        fields = {'policy_id', 'level', 'variation_seed', 'register_seed', 'root_seed',
            'difficulty', 'sampling', 'form', 'register_style', 'bass_style'}
        if set(value) != fields or type(value['sampling']) is not dict:
            raise ValueError('RULE_MUSIC_CANONICAL_FIELDS')
        raw = {'policy_id': value['policy_id'], 'difficulty': value['difficulty'], **value['sampling']}
        result = normalize(raw, root_seed=value['root_seed'], canonical=False)
        if result != value or root_seed is not None and root_seed != value['root_seed']:
            raise ValueError('RULE_MUSIC_CANONICAL_BINDING')
        return result
    if 'selection_mode' in value:
        from .selection_law import normalize_mode
        if value['policy_id'] != POLICY or value.get('logical_family') not in (
                'sustained_piano', 'two_voice_drum_kit'):
            raise ValueError('RULE_MUSIC_RHYTHMIC_MODE_AUTHORITY')
        raw_fields.add('selection_mode')
        normalize_mode(value['selection_mode'])
    if set(value) not in (raw_fields, raw_fields | {'stream_offsets'}):
        raise ValueError('RULE_MUSIC_FIELDS')
    validate_length(value, value.get('body_measures', 8))
    if type(root_seed) is not int or not 0 <= root_seed < 2**63:
        raise ValueError('RULE_MUSIC_ROOT_SEED')
    route = resolve({'policy_id': policy_for(value['logical_family']), 'logical_family': value['logical_family']})
    validate_skeleton(route, grade=value['difficulty'])
    if (any(type(value[k]) is not int or not 0 <= value[k] < limit
            for k, limit in (('seed_index', 2**31), ('candidate_index', 4)))
            or value['harmony_mode'] not in ('auto', 'explicit')):
        raise ValueError('RULE_MUSIC_ADDRESS_SCOPE')
    offsets = value.get('stream_offsets', dict.fromkeys(AXES, 0))
    if (type(offsets) is not dict or set(offsets) != set(AXES)
            or any(type(v) is not int or not 0 <= v < 2**31 for v in offsets.values())):
        raise ValueError('RULE_MUSIC_STREAM_OFFSETS')
    result = {'policy_id': value['policy_id'], 'root_seed': root_seed, 'difficulty': value['difficulty'],
        'level': 'balanced' if value['difficulty'] in ('D1', 'D2') else 'detailed',
        'variation_seed': 0, 'register_seed': 0,
        'sampling': {k: deepcopy(value[k]) for k in ('logical_family', 'seed_index', 'candidate_index', 'harmony_mode')}}
    result['sampling']['stream_offsets'] = deepcopy(offsets)
    if 'selection_mode' in value:
        result['sampling']['selection_mode'] = value['selection_mode']
    if prepared is not None:
        result['sampling']['prepared_suspension_policy'] = prepared
    if profile is not None:
        result['sampling']['voicing_search_profile'] = profile
    if long_selected(value):
        result['sampling'].update(body_measures=value['body_measures'], primary_pages=value['primary_pages'])
    if tonal_selected(value):
        if value['music_style'] not in (ADVANCED_STYLES if advanced_selected(value) else STYLES) or value['logical_family'] in ('sustained_piano', 'two_voice_drum_kit'):
            raise ValueError('TONAL_GRAMMAR_STYLE_OR_ROUTE')
        result['sampling']['music_style'] = value['music_style']
    if advanced_selected(value):
        result['sampling']['advanced_harmony']=advanced_normalize(value['advanced_harmony'],value['music_style'])
    if varied_selected(value):
        result['sampling']['variety']=variety_normalize(value['variety'],policy=value['policy_id'])
        if 'form_scope' in result['sampling']['variety']:
            from .music_development import allows_outline
            from .musical_variety import FUNCTIONAL_POLICY
            if (value['policy_id'] != FUNCTIONAL_POLICY or value['music_style'] == 'strict-four-part-v1'
                    or not allows_outline(result['sampling'])):
                raise ValueError('ROLE_FORM_OUTLINE_CONTEXT')
        if advanced_selected(value) and result['sampling']['variety']['development'] != value['advanced_harmony']['development']:
            raise ValueError('MUSICAL_VARIETY_DEVELOPMENT_AUTHORITY')
    result['register_seed'] = integer(address(result, 'register', 'register_owner_seed'), 65536)
    from .form_variation import FORMS, FUNCTIONS
    from .music_development import selected as development_selected
    forms = tuple(f for f in FORMS if len(FUNCTIONS[f]) + 1 <= value['body_measures'] <= 32 * len(FUNCTIONS[f])) if long_selected(value) else FORMS
    result.update(form={'kind': choose(address(result, 'structure', 'form'), forms), 'body_lengths': None},
        register_style='balanced', bass_style='preserve')
    if development_selected(result):result['form']={'kind':'purpose_development','body_lengths':None}
    if ('selection_mode' in result['sampling'] and value['logical_family'] in
            ('sustained_piano','two_voice_drum_kit')):
        from .selection_law import episode, draw
        if draw(episode(result, 'structure', 'clock'), address(result, 'structure', 'clock'),
                (False, True), weights=(1, 4)):
            result['form']['kind'] = 'pulse_phrases'
    from .role_motion import selected as role_selected
    if role_selected(result) and result['sampling']['harmony_mode']=='auto':
        result['bass_style']='developed'
    return result


def stream(selection, kind, count, axis, *parts):
    return integer(address(selection, axis, kind, count, *parts), 2**64)


def roll_measure(selection, theory=None):
    """Choose a fresh roll carrier after reserving any held arrivals.

    The first draw is a preference until the suspension clock is known.
    Keep both obligations even when the only prepared tie arrives on that
    beat. The producer and portable reconstruction use the same exact bars.
    """
    if (selection['sampling']['logical_family'] != 'pitched_marimba'
            or int(selection['difficulty'][1]) < 3):
        return None
    domain = tuple(range(2, selection['sampling'].get('body_measures', 8)))
    key = address(selection, 'rhythm', 'roll_intent')
    preferred = choose(key, domain)
    tied = {h['from_measure'] + 1 for h in (theory or {}).get('suspensions', ())}
    if preferred not in tied:
        return preferred
    legal = tuple(m for m in domain if m not in tied)
    if not legal:
        raise ValueError('NO_FEASIBLE_DOMAIN:prepared_suspension_roll_attack')
    return choose([*key, 'fresh'], legal)


def roll_attack(selection, row):
    if 'reserved_roll' in row:
        return row['reserved_roll']
    return row['measure_index'] == roll_measure(selection)


def fretted_harmonic_measure(selection):
    """Reserve a conventional octave-harmonic intent before register/pitches."""
    if (selection['sampling']['logical_family'] == 'fretted_guitar'
            and int(selection['difficulty'][1]) >= 3):
        return choose(address(selection, 'expression', 'technique', 'harmonic'), tuple(range(2, selection['sampling'].get('body_measures', 8))))
    return None


def sections(s, kind, count):
    from .music_development import selected as development_selected, sections as development_sections
    if development_selected(s):return development_sections(s,count)[0]
    from .form_variation import FUNCTIONS
    validate_length(s, count)
    if s['form']['kind'] == 'pulse_phrases':
        from .development_arc import short_phrases
        return short_phrases(s, count)
    functions = FUNCTIONS[s['form']['kind']]
    lengths = [1] * len(functions)
    lengths[-1] = 2  # Two actual harmony intervals for the final V-I cadence.
    # Every section has a real interval. Distribution is a finite constructive
    # choice, not concatenation of stored music or a completed-bar bank.
    for i in range(count - sum(lengths)):
        legal = [j for j, n in enumerate(lengths) if n < 32]
        index = choose(address(s, 'structure', 'length', i), legal,
            weights=[4 if lengths[j] == 1 else 1 for j in legal])
        lengths[index] += 1
    result, start = [], 1
    for i, (function, length) in enumerate(zip(functions, lengths, strict=True)):
        result.append(dict(section_id='s'+str(i+1), start_measure=start,
            measure_count=length, function=function))
        start += length
    return result


def plan(selection, kind, count, meter, voices, *, music_context=None):
    from .capability_routing import resolve, policy_for, validate_skeleton, MIXED_POLICY
    from .form_variation import reference
    s = normalize(selection)
    route = resolve({'policy_id': policy_for(s['sampling']['logical_family']), 'logical_family': s['sampling']['logical_family']})
    validate_skeleton(route, grade=s['difficulty'], measures=count, meter=meter, rule_selection=s)
    from .musical_variety import selected as varied_selected, options as variety_options
    if varied_selected(s):
        for declaration in variety_options(s)['repetition_windows']:
            if declaration['voice_id'] not in {v for v, _ in voices} or declaration['end_measure'] > count:
                raise ValueError('MUSICAL_VARIETY_REPETITION_TARGET')
    from .music_development import selected as development_selected, intent, condition_bars, sections as partition
    if development_selected(s):
        split = partition(s, count)
        spans = split[0]
        development = intent(s, spans, voices, partition=split)
    else:
        spans = sections(s, kind, count)
        development = None
    from .tonal_grammar import selected as tonal_selected, functional_plan
    theory = functional_plan(s,spans,count,meter,voices,development=development,
                             grammar=(music_context or {}).get('grammar')) if tonal_selected(s) else None
    strict=theory is not None and theory['style']=='strict-four-part-v1'
    if strict and kind!='grouped':raise ValueError('STRICT_FOUR_PART_PIANO_REDUCTION_SCOPE')
    phrase_roles = {}
    if route.logical_family == 'string_quartet' or route.policy_id == MIXED_POLICY:
        moving = [v for v, role in voices if role not in ('bass', 'rhythm')]
        previous = None
        for sec in spans:
            lead = choose(address(s, 'activity', 'quartet_lead', sec['section_id']),
                [v for v in moving if v != previous])
            previous = lead
            for v, role in voices:
                phrase_roles[v, sec['section_id']] = (role if role in ('bass', 'rhythm') else
                    'lead' if v == lead else 'counterline' if v == moving[(moving.index(lead)+1)%len(moving)] else 'inner')
    rows = []
    for voice, role in voices:
        previous_texture = None
        prior_activity = None
        by_bar = {}
        for i, sec in enumerate(spans):
            ref = sec.get('origin_index', reference(s['form']['kind'], i))
            root = spans[ref]['section_id'] if ref is not None else sec['section_id']
            band = choose(address(s, 'register', voice, sec['section_id']), ('lower', 'middle', 'upper'), weights=(1, 4, 1))
            textures = ('offbeat_chords', 'voiced_arpeggio', 'sustained_chords')
            from .accompaniment_patterns import local_texture_selected
            if theory is not None and role == 'broken_chord' and not local_texture_selected(s):
                from .accompaniment_patterns import grouped_cells
                groups = (3,3) if tuple(meter)==(6,8) else (1,)*meter[0]
                intervals=[h for h in theory['intervals'] if h['section_ref']==sec['section_id']]
                if any(sum(len(c.durations) for c in grouped_cells(tuple(meter),groups,role='accompaniment',
                        measure=h['measure_index'],start=Fraction(*h['onset']),duration=Fraction(*h['duration']),
                        pattern='voiced_arpeggio',texture_selected=True))<3 for h in intervals):
                    textures=tuple(p for p in textures if p!='voiced_arpeggio')
            texture = choose(address(s, 'texture', voice, sec['section_id']),textures) if role == 'broken_chord' else 'NOT_APPLICABLE'
            from .musical_variety import selected as varied_selected, options as variety_options
            from .phrase_texture import selected as phrase_selected, choose_texture
            if phrase_selected(s) and role == 'broken_chord':
                texture=choose_texture(s,voice,sec,textures,previous_texture)
                previous_texture=texture
            elif varied_selected(s) and role == 'broken_chord':
                requested=variety_options(s)['accompaniment']
                if requested != 'auto':
                    texture=requested if requested in ('offbeat_chords','sustained_chords') else 'voiced_arpeggio'
                    if texture not in textures:raise ValueError('NO_FEASIBLE_DOMAIN:variety_texture_interval')
            if strict:
                band='middle'
                if role=='broken_chord':texture='sustained_chords'
            for local in range(sec['measure_count']):
                bar = sec['start_measure'] + local
                grade = int(s['difficulty'][1])
                if s['form']['kind'] == 'pulse_phrases':
                    from .development_arc import pulse_activity
                    if sec['function'] == 'return' and local < spans[ref]['measure_count']:
                        source = by_bar[spans[ref]['start_measure']+local]
                        activity = source['activity']
                        variant = source['rhythm_variant']
                    else:
                        activity = pulse_activity(s, voice, role, sec, local, root, prior_activity)
                        variant = stream(s, kind, count, 'rhythm', voice, root, local, sec['function'])
                    prior_activity = activity
                else:
                    activity = choose(address(s, 'activity', voice, root, local),
                        ('sparse', 'dense', 'response', 'release'), weights=(6-grade, grade, 4, 2))
                    variant = stream(s, kind, count, 'rhythm', voice, root, local)
                if strict:activity='sparse'
                phrase_role = phrase_roles.get((voice, sec['section_id']))
                if phrase_role is not None:
                    weights = {'lead': (1, 8, 2, 1), 'counterline': (2, 3, 8, 1),
                        'inner': (8, 1, 2, 4), 'bass': (4, 2, 3, 3), 'rhythm': (5, 2, 5, 3)}[phrase_role]
                    activity = choose(address(s, 'activity', voice, root, local),
                        ('sparse', 'dense', 'response', 'release'), weights=weights)
                    if route.policy_id == MIXED_POLICY and i > 0 and local == 0 and phrase_role in ('inner', 'rhythm'):
                        activity = 'silence'
                rows.append(dict(voice_id=voice, measure_index=bar, section_id=sec['section_id'],
                    reference_section=root, activity=activity,
                    rhythm_variant=variant,
                    texture=texture, register_band=band, bass_pattern='preserve',
                    **({'phrase_role': phrase_role} if phrase_role else {})))
                by_bar[bar] = rows[-1]
    unconditioned_rows = deepcopy(rows) if 'prepared_suspension_policy' in s['sampling'] else None
    result = dict(policy=s, kind=kind, measure_count=count, meter=list(meter), sections=spans, bars=rows)
    if development is not None:
        result['development']=development
        result['bars']=condition_bars(s,spans,voices,rows,result['development'],theory)
    from .phrase_texture import selected as phrase_selected, condition_rows
    if phrase_selected(s):
        result['bars']=condition_rows(s,result['bars'],spans,voices,theory,result.get('development'))
    if theory is not None:
        result['theory'] = theory
    if unconditioned_rows is not None:
        from .prepared_suspension import condition_theory
        conditioned = condition_theory(result, music_context)
        if conditioned != theory:
            # The location is selected before the public tie/tuplet/Cell owner.
            # Reapply to original rows, never cumulatively to transformed rows.
            result['theory'] = conditioned
            result['bars'] = condition_bars(s,spans,voices,unconditioned_rows,result['development'],conditioned)
            if phrase_selected(s):
                result['bars'] = condition_rows(s,result['bars'],spans,voices,conditioned,result.get('development'))
    roll = roll_measure(s, result.get('theory'))
    if roll is not None:
        for row in result['bars']:
            row['reserved_roll'] = row['measure_index'] == roll
    from .functional_dialogue import bind as bind_dialogue
    bind_dialogue(result, voices)
    from .phrase_texture import bind_register_contact
    bind_register_contact(result, voices)
    from .phrase_flow import bind_entries
    bind_entries(result, voices)
    from .pulse_plan import bind_contours
    bind_contours(result, voices)
    return result


def automatic_harmony(s, count, meter, *, display=True):
    """Tonal-role transitions plus an explicit final dominant/tonic obligation."""
    from .harmony_timeline import normalize as normalize_harmony
    transitions = {1: (1, 2, 3, 4, 5, 6), 2: (5, 7), 3: (4, 6),
        4: (1, 2, 5), 5: (1, 6), 6: (2, 4, 5), 7: (1, 3)}
    # Recipe values are diatonic major-context vocabulary, not progressions.
    qualities = ('major', 'minor', 'diminished')
    recipe = {1: 0, 2: 1, 3: 1, 4: 0, 5: 0, 6: 1, 7: 2}
    events, previous = [], 1
    duration = Fraction(*meter)
    for bar in range(1, count+1):
        degree = 5 if bar == count-1 else 1 if bar in (1, count) else choose(
            address(s, 'harmony', 'degree', bar), transitions[previous],
            costs=[8 if x == previous else abs(x-previous) for x in transitions[previous]])
        bass = ({'degree': 1, 'octave': 2} if s['sampling']['logical_family'] in
            ('grouped_piano', 'wind_string_trio') else
            {'degree': 1, 'octave_policy': 'phrase-register-bass-v1'})
        events.append(dict(event_id='h'+str(bar), measure_index=bar, onset=[0, 1],
            duration=[duration.numerator, duration.denominator], root_degree=degree, root_alter=0,
            recipe_ref=recipe[degree], bass=bass))
        previous = degree
    return normalize_harmony({'policy_id': 'structured-harmony-timeline-v1',
        'symbols': [{'kind': 'chord', 'quality': q, 'degrees': []} for q in qualities],
        'events': events, 'display': display, 'suffix_convention': 'letters', 'slash_bass': False})


def components(music, family, r):
    from .score_variation import voice_rows
    from .form_variation import form_plan
    from .expression_plan import normalize_plan
    s, kind, n = r['policy'], r['kind'], r['measure_count']
    logical = s['sampling']['logical_family']
    if logical in ('sustained_piano', 'two_voice_drum_kit'):
        return rhythmic_components(music, family, r)
    route = instrumental_route(music, family)
    voices = voice_rows(family, music)
    from .guitar_realization import part_indices
    part_index=part_indices(music,voices)
    from .capability_routing import MIXED_POLICY
    mixed = route is not None and route.policy_id == MIXED_POLICY
    unpitched = {voices[i][0] for i, p in enumerate(route.parts) if p.pitch_kind == 'unpitched'} if mixed else set()
    def eligible(voice, bar):
        from .functional_dialogue import binding
        if binding(r, voice, bar) is not None:
            return False
        from .phrase_flow import sustained
        if sustained(r, voice, bar):
            return False
        return not (mixed or 'development' in r) or next(b['activity'] for b in r['bars']
            if b['voice_id'] == voice and b['measure_index'] == bar) != 'silence'
    form = form_plan(r, voices)
    # Form owns lengths and transformations. Draw a single law per original
    # idea, so its later appearances share one source even in mixed mode.
    from .music_development import evolving
    from .selection_law import draw, laws_for, mode_for
    variable=evolving(s)
    for identity, values in form['motives'].items():
        law = (laws_for(mode_for(s), s['root_seed'], 'motif_degrees', (identity,))[0]
               if variable else 'context_weighted')
        walk = [0]
        for i in range(1, len(values)):
            domain = tuple(range(-1, 4))
            walk.append(draw(law, address(s, 'motive', identity, i), domain,
                costs=[2*abs(d-walk[-1])+5*int(d == walk[-1]) for d in domain]))
        form['motives'][identity] = walk
    if 'development' in r:
        from .music_development import develop_form
        form=develop_form(form,r['development'])
    result = {'grammar.section_form': form}
    harmony = music.get('harmony', {})
    from .tonal_grammar import selected as tonal_selected, harmony_policy
    tonal = tonal_selected(s)
    if tonal and (r['theory']['suspensions'] or r['theory'].get('pedals')):
        context=music.get('grammar',{}).get('state_context',{'policy_id':'pitched-state-context-v1','clef_changes':[],'ties':[]})
        from .guitar_surface import selected as surface_selected, LEAF_POLICY
        surface = surface_selected(music.get('tablature', {}).get('harmony_chart'))
        ties=[dict(voice_id=d['voice_id'],from_measure=d['from_measure'],
            **({'leaf_selection': LEAF_POLICY} if surface else {'leaf_index': 0}))
            for d in r['theory']['suspensions']]
        ties += [dict(voice_id=d['voice_id'],from_measure=m,leaf_index=0)
            for d in r['theory'].get('pedals',()) for m in (d['start_measure'],d['start_measure']+1)]
        ties.sort(key=lambda t:(t['voice_id'],t['from_measure']))
        if context.get('ties') and context['ties']!=ties:
            raise ValueError('TONAL_SUSPENSION_DUPLICATE_TIE_AUTHORITY')
        result['grammar.state_context']={**context,'ties':ties}
    if s['sampling']['harmony_mode'] == 'auto':
        if not tonal and (music.get('concert_fifths', [0]) != [0]
                or music.get('grammar', {}).get('mode', 'major') != 'major'
                or music.get('grammar', {}).get('key_changes', [])):
            raise ValueError('RULE_MUSIC_AUTO_HARMONY_INITIAL_MAJOR_CONTEXT')
        if harmony.get('policy_id') and harmony.get('policy_id') != 'structured-harmony-timeline-v1':
            raise ValueError('RULE_MUSIC_AUTO_HARMONY_AUTHORITY')
        harmony = (harmony_policy(r['theory'], music, display=harmony.get('display', True), development='development' in r) if tonal else
            automatic_harmony(s, n, r['meter'], display=harmony.get('display', True)))
        result['harmony'] = harmony
    elif tonal:
        # Explicit music is never replaced with the automatic progression. This
        # bounded grammar accepts an explicit binding only when its actual
        # intervals, spellings and bass authority meet the selected phrase plan.
        expected=harmony_policy(r['theory'], music, display=harmony.get('display', True), development='development' in r)
        if harmony != expected:
            raise ValueError('TONAL_EXPLICIT_HARMONY_INCOMPATIBLE_WITH_PHRASE_PLAN')
    from .advanced_tonality import selected as advanced_selected
    if advanced_selected(s):
        from .advanced_tonality import modulation_policy
        changes,context=modulation_policy(r['theory'],harmony,music)
        result['grammar.key_changes']=changes
        result['grammar.tonal_context']=context
    if harmony.get('policy_id') == 'structured-harmony-timeline-v1':
        endings = [e['event_id'] for e in harmony['events'] if e['measure_index'] in (n-1, n)]
        if s['sampling']['harmony_mode'] == 'auto' and not tonal:
            form['sections'][-1]['cadence'] = {'kind': 'authentic', 'harmony_refs': endings}
    windows, slurs = [], []
    grade = int(s['difficulty'][1])
    from .pulse_plan import selected as pulse_selected, metric_intents
    phrase_pulses = pulse_selected(r)
    roll = roll_measure(s, r.get('theory'))
    for voice, role in voices:
        if voice in unpitched:
            continue  # Typed hit rhythm uses the shared metric cells, not pitched spans.
        if kind == 'grouped' and role != 'melody':
            continue
        if phrase_pulses:
            tuplets, links = metric_intents(r, voice, role, eligible, 16-len(slurs))
            windows.extend(tuplets)
            slurs.extend(links)
            continue
        from .advanced_tonality import held_measure
        held={bar for bar in range(1,n+1) if held_measure(r.get('theory'),voice,bar)}
        if grade >= 3:
            suspended={d['from_measure']+1 for d in r.get('theory',{}).get('suspensions',[]) if d['voice_id']==voice}
            legal_bars = tuple(b for b in range(2, n) if b != roll and b not in suspended|held and eligible(voice, b))
            if variable and role == 'support' and legal_bars:
                from .phrase_flow import PAIR_ENTRIES
                # A delayed harmonic answer owns its complete first group.
                # A flat triplet cannot replace its rest or either degree.
                answers = {b['measure_index'] for b in r['bars'] if b['voice_id'] == voice
                           and b['development'].get('entry_plan', ['material'])[0] in PAIR_ENTRIES}
                legal_bars = tuple(m for m in legal_bars if m not in answers)
            if not legal_bars:
                continue
            bar = choose(address(s, 'rhythm', voice, 'tuplet_intent'), legal_bars)
            windows.append(dict(voice_id=voice, measure_index=bar, onset=[0, 1],
                kind='flat', ratio=[3, 2], span=[1, 4], pattern='notes'))
        if grade >= 2:
            # A slur reserves a continuous attack group in the existing metric
            # owner. It is structural intent, independent of point/hairpin display.
            legal_bars = tuple(b for b in range(2, n) if b != roll and b not in held and eligible(voice, b))
            if variable and legal_bars:
                waits = {b['measure_index'] for b in r['bars'] if b['voice_id']==voice
                         and any(e.startswith('wait_') for e in b['development'].get('entry_plan', ()))}
                legal_bars = tuple(m for m in legal_bars if m not in waits) or legal_bars
            if legal_bars:
                bar = choose(address(s, 'rhythm', voice, 'slur_intent'), legal_bars)
                slurs.append({'voice_id': voice, 'measure_index': bar})
    metric = {'policy_id': 'composable-metric-rhythm-v1', 'context': LONG_POLICY if long_selected(s) else 'controlled-form-v2',
        'variation_seed': 0, 'windows': sorted(windows, key=lambda w: (w['voice_id'], w['measure_index']))}
    if slurs:
        metric['slurs'] = slurs
    result['grammar.metric_rhythm'] = metric
    if kind == 'grouped':
        result['polyphony'] = {'policy_id': 'planned-piano-textures-v2' if 'voicing' in music or tonal else 'rule-planned-piano-textures-v1',
            'piano_voice_count': 3, 'chord_size': 4 if 'voicing' in music or tonal else 3,
            'patterns': [b['texture'] for b in r['bars'] if b['voice_id'] == 'voice_1_arpeggio']}
        from .phrase_texture import selected as phrase_selected, PIANO_POLICY
        if phrase_selected(s):
            result['polyphony'].update(policy_id=PIANO_POLICY,
                piano_voice_count=4 if s['sampling']['variety']['piano_inner_voice'] else 3)
    points, hairpins = [], []
    point_bars = ({1 + j * max(1, n // 4) for j in range(4)} if long_selected(s) else
        set(range(1, n + 1, 2)))
    for i, (voice, role) in enumerate(voices):
        if 'development' in r:
            continue  # Section purposes own the explicitly selected occurrences.
        if voice in unpitched:
            continue
        if kind == 'grouped' and role != 'melody':
            continue
        part = music.get('instrumentation', {}).get('parts', [])[part_index[i]]['part_id'] if kind == 'wind' else None
        def anchor(bar, position):
            return {**({'part_id': part} if part else {}), 'voice_role': role,
                'measure_index': bar, 'event_selector': position}
        used = set()
        for sec in r['sections']:
            # Choose none or an eligible group boundary. A second distinct
            # stream selects the symbol; exact event allocation stays owned by
            # the existing anchored expression allocator.
            for bar in range(sec['start_measure'], sec['start_measure']+sec['measure_count']):
                # Four spaced locations per voice fit the existing common
                # occurrence cap even for a four-part route. No dropped tail.
                if (bar in used or bar not in point_bars or not eligible(voice, bar)
                        or mixed and bar not in sorted(point_bars)[:2]):
                    continue
                target = choose(address(s, 'expression', voice, bar, 'point'),
                    (None, 'dynamic:p', 'dynamic:mf', 'dynamic:f', 'articulation:tenuto', 'articulation:staccato'),
                    weights=(8-grade, 2, 2, 2, grade, grade))
                if target is not None:
                    points.append(dict(id=f'p{i}_{bar}', target=target, anchor=anchor(bar, 'first_pitched')))
                    used.add(bar)
        if grade >= 3:
            starts = tuple(b for b in range(2, n-1) if eligible(voice, b) and eligible(voice, b+1))
            if not starts:
                continue
            start = choose(address(s, 'expression', voice, 'hairpin_start'), starts)
            hairpins.append(dict(id='hp'+str(i), target=choose(address(s, 'expression', voice, 'hairpin_kind'),
                ('hairpin:cres', 'hairpin:dim')), start=anchor(start, 'first_pitched'), end=anchor(start+1, 'last_pitched')))
    if 'development' in r:
        from .music_development import expression_occurrences
        points,hairpins=expression_occurrences(r,voices,[music['instrumentation']['parts'][i] for i in part_index] if kind=='wind' else [])
    from .musical_variety import selected as varied_selected, options as variety_options
    if varied_selected(s) and not variety_options(s)['expression']:
        points,hairpins=[],[]
    # An actual all-none selection has no notation component or expression
    # stage. An explicit empty legacy component remains invalid.
    if points or hairpins:
        targets = sorted({p['target'] for p in [*points, *hairpins]})
        result['notation'] = {'policy': 'common-pitched-notation-v1', 'targets': targets, 'joints': [],
            'expression_plan': normalize_plan({'policy_id': 'anchored-expression-plan-v2' if kind == 'wind' else
                'anchored-piano-expression-plan-v1' if kind == 'grouped' and phrase_selected(s) else 'anchored-expression-plan-v1',
                'points': points, 'hairpins': hairpins}, measure_count=n),
            'spans': [], 'fingering': None, 'attachments': {}}
    if roll is not None:
        # The first metric group was reserved as one ungrouped held attack.
        # Reuse the common occurrence owner for both expression and the roll.
        occurrences = []
        def at(anchor):
            return {k: anchor[k] for k in ('part_id', 'voice_role', 'measure_index')} | {
                'event_selector': 'pitched_attack', 'index': 0}
        for point in points:
            occurrences.append(dict(id=point['id'], target=point['target'], anchors=[at(point['anchor'])]))
        for span in hairpins:
            occurrences.append(dict(id=span['id'], target=span['target'], attachment='span',
                anchors=[at(span['start']), at(span['end'])]))
        occurrences.append(dict(id='mallet_roll', target='tremolo_single:unmeasured', strokes=3,
            anchors=[dict(part_id=route.parts[0].part_id, voice_role=route.parts[0].role,
                measure_index=roll, event_selector='pitched_attack', index=0)]))
        from .occurrences import normalize as occurrence_plan
        targets = sorted({r['target'] for r in occurrences})
        result['notation'] = dict(policy='common-pitched-notation-v1', targets=targets, joints=[],
            spans=[], fingering=None, attachments={}, occurrence_plan=occurrence_plan(
                dict(policy_id='notation-occurrences-v1', occurrences=occurrences), targets, measure_count=n))
    result['register_plan'], ranges, registered = register_components(music, family, r, harmony)
    if tonal and any(role in ('broken_chord','support') for _,role in voices):
        from .tonal_grammar import voicing_policy
        from .selection_law import mode_for
        from .constrained_voicing import DEVELOPMENT_ALGORITHM
        voice_ranges={}
        if 'development' in r and route is not None:
            from .instrument_registry import INSTRUMENTS
            for declaration in registered:
                instrument=next(p.instrument_id for p in route.parts if p.part_id==declaration['part_id'])
                shift=INSTRUMENTS[instrument][4]
                voice_ranges[declaration['voice_id']]=[v+shift for v in declaration['written_range']]
        result['voicing'] = voicing_policy(harmony, voices, ranges,
            joint=mode_for(s) is not None,
            auto_context=music if s['sampling']['harmony_mode']=='auto' else None,
            **({'role_plan':r} if s['policy_id'] in ('rule-sampled-varied-tonal-music-v3','rule-sampled-varied-tonal-music-v4') else {}),
            **({'theory':r['theory']} if advanced_selected(s) else {}),
            **({'algorithm':DEVELOPMENT_ALGORITHM,'voice_ranges':voice_ranges,
                'development':r['development'],'form':form} if 'development' in r else {}))
        if advanced_selected(s):
            from .constrained_voicing import ADVANCED_ALGORITHM, STRICT_ALGORITHM
            result['voicing']['algorithm']=(STRICT_ALGORITHM if r['theory']['style']=='strict-four-part-v1' else ADVANCED_ALGORITHM)
        from .role_motion import selected as role_selected, ALGORITHM as ROLE_ALGORITHM
        if role_selected(s):
            if r['theory']['style']=='strict-four-part-v1':
                raise ValueError('ROLE_MOTION_STRICT_COUNTERPOINT_UNSELECTED')
            result['voicing']['algorithm']=ROLE_ALGORITHM
            from .constrained_voicing import plan_inner_turns
            plan_inner_turns(result['voicing']['slots'], s, r, harmony, voices)
        from .constrained_voicing import instrumental_arrangement
        if instrumental_arrangement(family, music.get('instrumentation'), s):
            result['voicing']['arrangement_order'] = 'instrumental_roles'
    if 'voicing_search_profile' in s['sampling']:
        if result.get('voicing', {}).get('algorithm') != 'global-phrase-role-voice-leading-v1':
            raise ValueError('CONSTRAINED_SEARCH_PROFILE_ROLE_CONTEXT')
        result['voicing']['search_profile'] = s['sampling']['voicing_search_profile']
    from .role_motion import selected as role_selected
    if role_selected(s) and s['sampling']['harmony_mode']=='auto':
        # The generated octave remains available for register planning above.
        # Only automatic degree-one interiors leave that octave unselected.
        for declaration in harmony['events']:
            if declaration['bass'] is not None and declaration['bass']['degree']==1:
                declaration['bass']={'degree':1,'octave_policy':'phrase-register-bass-v1'}
    return result


def register_components(music, family, r, harmony):
    """Existing register policy owner, also used before a selected surface intent."""
    from .score_variation import voice_rows
    from .capability_routing import MIXED_POLICY
    from .tonal_grammar import selected as tonal_selected
    s, kind = r['policy'], r['kind']
    logical = s['sampling']['logical_family']
    route = instrumental_route(music, family)
    voices = voice_rows(family, music)
    from .guitar_realization import part_indices
    part_index=part_indices(music,voices)
    mixed = route is not None and route.policy_id == MIXED_POLICY
    unpitched = {voices[i][0] for i,p in enumerate(route.parts) if p.pitch_kind == 'unpitched'} if mixed else set()
    tonal = tonal_selected(s)
    from .guitar_chart import register_selected, realization_selected as rhythm_selected
    chart=music.get('tablature',{}).get('harmony_chart')
    feasible_chart=register_selected(chart) and rhythm_selected(chart)
    from .guitar_realization import selected as guitar_events
    joint_guitar=guitar_events(chart) and len(voices)==2
    harmonic_reserve=12 if fretted_harmonic_measure(s) is not None else 0
    if feasible_chart:
        if route is None or len(route.parts)!=1 or route.parts[0].instrument_id!='guitar':
            raise ValueError('GUITAR_CHART_REGISTER_SINGLE_GUITAR')
        from .harmonics import KINDS
        # This opt-in chord role reserves only actually selected harmonics.
        # Legacy automatic melody windows, including omission, are unchanged.
        harmonic_reserve=max((KINDS[h['kind']][2] for h in
            music.get('techniques',{}).get('harmonics',[])
            if h['part_id']==route.parts[0].part_id),default=0)
    def capability_domain(index):
        if resource_profile:
            return list(resource_declaration['parts'][index]['written_range'])
        original=list(INSTRUMENTS[route.parts[index].instrument_id][3])
        if not feasible_chart:return original
        declared=music['instrumentation']['parts'][index].get('written_range',original)
        return [max(original[0],declared[0]),min(original[1],declared[1])]
    ranges = ({'melody': [72, 96], 'broken_chord': [48, 71], 'bass': [28, 52]}
        if kind == 'grouped' else {'melody': [60, 96], 'support': [52, 96], 'bass': [36, 69]})
    from .phrase_texture import selected as phrase_selected, mobile_register
    mobile = 'development' in r and mobile_register(s)
    if mobile and kind == 'grouped':
        # Let the two upper lines share a register. The actual timed
        # ceiling belongs to the voicing graph, not to these outer bounds.
        from .phrase_texture import PIANO_RANGES
        ranges.update({role:list(domain) for role, domain in PIANO_RANGES.items()})
    if phrase_selected(s) and kind=='grouped':
        ranges['support']=[48,60]
    if tonal and r['theory']['style']=='strict-four-part-v1':
        ranges={'melody':[60,84],'broken_chord':[48,72],'bass':[36,60]}
    registered = []
    profile = 'existing-core-bounded-v1'
    from .instrument_profiles import selected_resource_profile, RESOURCE_PROFILE
    resource_profile = selected_resource_profile(music.get('instrumentation', {}))
    if resource_profile:
        from .instrumentation import normalize_declaration
        resource_declaration = normalize_declaration(music['instrumentation'])
        profile = RESOURCE_PROFILE
    if route is not None and logical != 'wind_string_trio':
        if not resource_profile:
            profile = 'declared-instrument-capabilities-v1'
        from .instrument_registry import INSTRUMENTS
    separated={}
    def role_domain(index, role):
        if profile in ('declared-instrument-capabilities-v1', RESOURCE_PROFILE):
            return capability_domain(index)
        from .register_plan import bounds
        a, b = bounds(route.parts[index].instrument_id, profile)[:2]
        lo, hi = ranges[role]
        return [max(a, lo), min(b, hi)]

    if 'development' in r and route is not None:
        from .instrument_registry import INSTRUMENTS
        from .music_development import role_register_domains
        domains={voice: role_domain(part_index[i],role)
            for i,(voice,role) in enumerate(voices) if voice not in unpitched}
        from .role_motion import selected as role_selected
        if role_selected(s) and harmonic_reserve:
            # Reserve the sounding partial before the common role-band owner.
            # Intersecting an already high melody band afterwards can leave
            # less than the existing minimum 12-semitone register window.
            domains={v:[a,b-harmonic_reserve] for v,(a,b) in domains.items()}
        offsets={voice:INSTRUMENTS[route.parts[part_index[i]].instrument_id][4]
            for i,(voice,_) in enumerate(voices) if voice not in unpitched}
        separated=domains if feasible_chart else role_register_domains(
            music,harmony,voices,domains,offsets,allow_overlap=mobile)
    for i, (voice, role) in enumerate(voices):
        if voice in unpitched:
            continue  # Unpitched voices have no register domain or fictitious MIDI pitch.
        part = 'part_1' if kind == 'grouped' else music['instrumentation']['parts'][part_index[i]]['part_id']
        domain = ranges[role] if route is None else role_domain(part_index[i], role)
        if profile in ('declared-instrument-capabilities-v1', RESOURCE_PROFILE):
            if harmonic_reserve:
                # The declared instrument range is unchanged. This selected
                # phrase register reserves room for the actual +12 partial.
                domain[1] -= harmonic_reserve
        from .role_motion import selected as role_selected
        if role_selected(s) and harmonic_reserve:
            # Intersect the role band with the already reserved +12 harmonic
            # base range. Selecting a role band must not discard that duty.
            separated_domain=separated.get(voice,domain)
            domain=[max(domain[0],separated_domain[0]),min(domain[1],separated_domain[1])]
        else:
            domain=separated.get(voice,domain)
        if feasible_chart and domain[1]-domain[0]<12:
            raise ValueError('GUITAR_CHART_HARMONIC_REGISTER_EMPTY')
        width = max(w for w in (12, 18, 24) if w <= domain[1] - domain[0])
        if mobile and role == 'melody':
            # Keep the old simultaneous width on a two-octave instrument.
            # Re-expanding a [66,84] domain to width 18 would once again
            # eliminate all choices before the phrase-band draw.
            narrow = route is not None and domains[voice][1] - domains[voice][0] <= 24
            width = min(12 if narrow else 18, width)
        if mobile and role in ('bass','broken_chord') and kind == 'grouped':
            # Move the window, not its simultaneous width. Otherwise a
            # wider compass multiplies octave choices at every attack.
            width = min(18, width)
        if 'development' in r and role=='support' and sum(role_=='support' for _,role_ in voices)>1:
            width=12  # A source-selected phrase register, inside the unchanged instrument range.
        regions = [{'start_measure': sec['start_measure'], 'end_measure': sec['start_measure']+sec['measure_count']-1,
            'width': width, 'band': next(b['register_band'] for b in r['bars']
                if b['voice_id'] == (voices[0][0] if joint_guitar else voice) and b['measure_index'] == sec['start_measure'])} for sec in r['sections']]
        registered.append(dict(part_id=part, voice_id=voice, written_range=domain, regions=regions))
    policy = {'policy_id': 'role-aware-register-plan-v1',
        'range_profile': profile, 'register_seed': s['register_seed'], 'voices': registered}
    return policy, ranges, registered


def cross_staff_run(selection):
    """Decide which voice owns the inter-staff corridor before placing marks."""
    return bool(stream(selection, 'sustained', 8, 'texture') % 2)


def rhythmic_components(music, family, resolved):
    """Connect the existing sustained and two-voice percussion allocators."""
    from .score_variation import voice_rows
    s, kind = resolved['policy'], resolved['kind']
    if kind == 'kit':
        return {'percussion.phrase_distribution': {
            'policy_id': 'role-aware-phrase-distribution-v1', 'level': s['level'],
            'variation_seed': stream(s, kind, 8, 'rhythm') % 16}}
    cross = cross_staff_run(s)
    from .phrase_variation import gesture_form
    form = gesture_form(s)
    result = {
        'grammar.phrase_variation': {'policy_id': 'phrase-variation-v1',
            'form': form,
            'variation_seed': stream(s, kind, 8, 'rhythm') % 2**32},
        'grammar.rhythm_targets': ['rhythm:tuplet_3_2'] if cross else [],
        'polyphony': {'policy_id': 'sustained-piano-polyphony-v3',
            'texture': 'cross_staff_run' if cross else 'chordal_melody',
            'piano_voice_count': 3 if cross else 4, 'fast_base': 32,
            # Sampled D4 and D5 both cap the written base at 32.
            'climax_64': False, 'partial_ties': not cross, 'chord_size': 3,
            'min_fast_per_mille': 750, 'min_overlap_per_mille': 750}}
    from .phrase_texture import sustained_ranges
    domains = sustained_ranges(s)
    rows = []
    for voice, role in voice_rows(family, music):
        rows.append({'part_id': 'part_1', 'voice_id': voice, 'written_range': list(domains[role]),
            'regions': [{'start_measure': sec['start_measure'],
                'end_measure': sec['start_measure'] + sec['measure_count'] - 1,
                'width': 12 if role == 'bass' else 18,
                'band': next(b['register_band'] for b in resolved['bars']
                    if b['voice_id'] == voice and b['measure_index'] == sec['start_measure'])}
                for sec in resolved['sections']]})
    result['register_plan'] = {'policy_id': 'role-aware-register-plan-v1',
        'range_profile': 'existing-core-bounded-v1', 'register_seed': s['register_seed'], 'voices': rows}
    return result
