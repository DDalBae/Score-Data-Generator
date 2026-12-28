"""Deterministic component planning for an explicitly selected score variation.

Streams consume the immutable skeleton and their own seed, never a rendered
view, compiled component, process hash, or another axis's random state.
"""
from copy import deepcopy
from hashlib import sha256
import json
from .variation_context import form_graph

POLICY = 'controlled-score-variation-v1'
V2_POLICY = 'controlled-score-variation-v2'
TEXTURE_POLICY = 'planned-piano-textures-v1'
AXES = ('structure', 'motive', 'rhythm', 'activity', 'register', 'texture', 'expression')


def normalize(value, *, root_seed=None, canonical=True):
    from .rule_sampling import selected as rule_selected
    if rule_selected(value):
        from .rule_music import normalize as rule_normalize
        return rule_normalize(value, root_seed=root_seed, canonical=canonical)
    from .difficulty import selected, normalize as difficulty_normalize
    if selected(value):
        return difficulty_normalize(value, root_seed=root_seed, canonical=canonical)
    fields = {'policy_id', 'level', 'variation_seed', 'register_seed'}
    v2 = type(value) is dict and value.get('policy_id') == V2_POLICY
    if v2:
        fields |= {'form', 'register_style', 'bass_style'}
    if canonical:
        fields.add('root_seed')
    if (type(value) is not dict or set(value) != fields or value['policy_id'] not in {POLICY, V2_POLICY}
            or type(value['level']) is not str or value['level'] not in {'balanced', 'detailed'}
            or any(type(value[k]) is not int or not 0 <= value[k] <= 65535
                for k in ('variation_seed', 'register_seed'))):
        raise ValueError('SCORE_VARIATION_SELECTION')
    if v2:
        from .form_variation import normalize_form
        normalize_form(value['form'])
        if (value['register_style'] not in ('balanced', 'wide_contrast')
                or value['bass_style'] not in ('preserve', 'developed')):
            raise ValueError('SCORE_VARIATION_STYLE')
    seed = value['root_seed'] if canonical else root_seed
    if type(seed) is not int or not 0 <= seed < 2**63 or root_seed is not None and seed != root_seed:
        raise ValueError('SCORE_VARIATION_ROOT_SEED_BINDING')
    return {**value, 'root_seed': seed}


def stream(selection, kind, count, axis, *address):
    s = normalize(selection)
    from .rule_sampling import selected as rule_selected
    if rule_selected(s):
        from .rule_music import stream as rule_stream
        return rule_stream(s, kind, count, axis, *address)
    if axis not in AXES:
        raise ValueError('SCORE_VARIATION_AXIS')
    if 'batch' in s:
        from .variation_streams import stream as addressed
        grade = s['difficulty'] if axis not in ('structure', 'motive') else 'shared-family'
        return addressed(s['batch'], axis, kind, count, grade, *address)
    seed = s['register_seed'] if axis == 'register' else s['variation_seed']
    data = [s['policy_id'], s['root_seed'], kind, count, s['level'], axis, seed, *address]
    from .difficulty import selected
    if selected(s):
        # A matched family keeps its form and motive across grades. Other
        # streams are addressed, never consumed by presentation or each other.
        data = [s['policy_id'], s['root_seed'], kind, count, axis, seed,
            s['difficulty'] if axis not in ('structure', 'motive') else 'shared-family', *address]
    return int.from_bytes(sha256(json.dumps(data, separators=(',', ':')).encode()).digest()[:8], 'big')


def kind_for(family, polyphony=None):
    if family == 'drumset':
        return 'kit'
    if family == 'ensemble_score_bounded':
        return 'wind'
    if family == 'piano_grand_staff':
        return 'sustained' if (polyphony or {}).get('policy_id') == 'sustained-piano-polyphony-v3' else 'grouped'
    raise ValueError('SCORE_VARIATION_FAMILY')


def sections(selection, kind, count):
    from .rule_sampling import selected as rule_selected
    if rule_selected(selection):
        from .rule_music import sections as rule_sections
        return rule_sections(selection, kind, count)
    if form_graph(selection):
        from .form_variation import sections as form_sections
        return form_sections(selection, kind, count)
    if 'batch' in selection:
        from .variation_streams import normalize as batch_address
        b = batch_address(selection['batch'])
        if b['kind'] != kind: raise ValueError('VARIATION_BATCH_KIND')
        if b['form'] == 'build_release':
            middle = max(2, count // 4); first = (count - middle + 1) // 2
            lengths = (first, middle, count - first - middle)
            functions = ('statement','development','return')
        else:
            unit, extra = divmod(count, 4)
            lengths = tuple(unit + int(i < extra) for i in range(4))
            functions = ('statement','response','contrast','return')
        result = []; start = 1
        for i, (length, function) in enumerate(zip(lengths, functions, strict=True)):
            result.append({'section_id': 's'+str(i+1), 'start_measure': start, 'measure_count': length, 'function': function})
            start += length
        return result
    if kind in {'sustained', 'kit'}:
        if count != 8:
            raise ValueError('SCORE_VARIATION_EXISTING_EIGHT_BAR_OWNER')
        choices = ((2, 2, 2, 2), (3, 2, 3))
    else:
        if type(count) is not int or not 8 <= count <= 32:
            raise ValueError('SCORE_VARIATION_GROUPED_LENGTH')
        if count % 8 == 0:
            unit = count // 8
            choices = ((unit, 3*unit, unit, 3*unit), (2*unit, 2*unit, 2*unit, 2*unit))
            if count == 24:
                choices = ((4, 8, 4, 8), (6, 6, 8, 4), (8, 4, 6, 6))
            elif count == 16:
                choices = ((4, 4, 4, 4), (3, 5, 4, 4), (5, 3, 4, 4))
        else:
            q, r = divmod(count, 4)
            choices = (tuple(q + int(i < r) for i in range(4)),)
    lengths = choices[stream(selection, kind, count, 'structure') % len(choices)]
    functions = ('statement', 'response', 'contrast', 'return') if len(lengths) == 4 else ('statement', 'development', 'return')
    result = []; start = 1
    for i, (length, function) in enumerate(zip(lengths, functions, strict=True)):
        result.append({'section_id': 's'+str(i+1), 'start_measure': start,
            'measure_count': length, 'function': function})
        start += length
    return result


def plan(selection, kind, count, meter, voices, *, pickup=False, music_context=None):
    from .rule_sampling import selected as rule_selected
    if rule_selected(selection):
        if pickup:
            raise ValueError('RULE_MUSIC_PICKUP_NOT_SELECTED')
        from .rule_music import plan as rule_plan
        return rule_plan(selection, kind, count, meter, voices, music_context=music_context)
    if pickup:
        from .metric_rhythm import body_measure_count, body_source_index
        if not form_graph(selection):
            raise ValueError('SCORE_VARIATION_PICKUP_V2_REQUIRED')
        body = plan(selection, kind, body_measure_count(count, pickup=True), meter, voices)
        spans = [{**s, 'start_measure': body_source_index(s['start_measure'], pickup=True)}
            for s in body['sections']]
        rows = [{**b, 'measure_index': body_source_index(b['measure_index'], pickup=True)}
            for b in body['bars']]
        introduction = {'section_id': 'pickup_intro', 'start_measure': 1,
            'measure_count': 1, 'function': 'introduction'}
        intro = []
        for voice, role in voices:
            first = next(b for b in body['bars'] if b['voice_id'] == voice)
            intro.append({**first, **({'part_development': False, 'motion_window': False}
                if 'part_development' in first else {}), 'measure_index': 1, 'section_id': 'pickup_intro',
                'reference_section': 'pickup_intro',
                'activity': 'silence' if kind == 'wind' and role != 'melody' else 'response',
                'bass_pattern': 'held' if role == 'bass' and selection['bass_style'] == 'developed' else 'preserve',
                'texture': 'sustained_chords' if role == 'broken_chord' else 'NOT_APPLICABLE'})
        order = {v: i for i, (v, _) in enumerate(voices)}
        return {**body, 'measure_count': count, 'sections': [introduction, *spans],
            'bars': sorted([*intro, *rows], key=lambda b: (order[b['voice_id']], b['measure_index']))}
    s = normalize(selection); spans = sections(s, kind, count)
    if form_graph(s):
        from .form_variation import bars
        from .difficulty import selected, condition_rows
        rows = bars(s, kind, count, meter, voices, spans)
        if selected(s):
            rows = condition_rows(s, kind, count, meter, rows)
        return {'policy': s, 'kind': kind, 'measure_count': count, 'meter': list(meter),
            'sections': spans, 'bars': rows}
    if tuple(meter) not in {(4, 4), (6, 8)}:
        raise ValueError('SCORE_VARIATION_METRIC_SCOPE')
    rows = []
    for voice, role in voices:
        for section in spans:
            number = section['start_measure']; length = section['measure_count']
            # Return refers to the first section's stream. The last bar remains
            # a cadence; intentional reprises are identified in the plan.
            ref = spans[0]['section_id'] if section['function'] == 'return' else section['section_id']
            for local in range(length):
                bar = number + local
                rank = stream(s, kind, count, 'rhythm', voice, ref, local)
                activity = ('sparse', 'dense', 'response', 'release')[stream(s, kind, count, 'activity', voice, ref, local) % 4]
                if s['level'] == 'balanced' and activity == 'dense':
                    activity = 'response'
                if bar == count:
                    activity = 'release'
                textures = ('offbeat_chords', 'voiced_arpeggio', 'sustained_chords')
                texture = textures[stream(s, kind, count, 'texture', voice, section['section_id']) % 3] if kind == 'grouped' and role == 'broken_chord' else 'NOT_APPLICABLE'
                # Every selected grouped piece contains a genuine voiced run
                # and a chord attack, decided before any event exists.
                if kind == 'grouped' and role == 'broken_chord':
                    if section is spans[0]: texture = 'voiced_arpeggio'
                    if section is spans[-1]: texture = 'sustained_chords'
                band = ('lower', 'middle', 'upper')[(stream(s, kind, count, 'register', voice) + spans.index(section)) % 3]
                rows.append({'voice_id': voice, 'measure_index': bar, 'section_id': section['section_id'],
                    'reference_section': ref, 'activity': activity, 'rhythm_variant': rank % 12,
                    'texture': texture, 'register_band': band})
    from .difficulty import selected, condition_rows
    if selected(s):
        rows = condition_rows(s, kind, count, meter, rows)
    return {'policy': s, 'kind': kind, 'measure_count': count, 'meter': list(meter), 'sections': spans, 'bars': rows}


def voice_rows(family, music):
    if family == 'drumset':
        return [('voice_1_1', 'cymbal_snare'), ('voice_1_2', 'kick_rhythm')]
    if family == 'piano_grand_staff':
        rows = [('voice_1_melody', 'melody'), ('voice_1_arpeggio', 'broken_chord'), ('voice_1_bass', 'bass')]
        sustained=music.get('polyphony', {}).get('policy_id')=='sustained-piano-polyphony-v3'
        if (sustained and 'score_variation' in music and not stream(music['score_variation'],'sustained',8,'texture')%2
                or not sustained and music.get('polyphony', {}).get('piano_voice_count') == 4):
            rows.append(('voice_1_inner', 'support'))
        return rows
    declarations = music.get('instrumentation', {}).get('parts', [])
    from .guitar_realization import selected as guitar_events
    if guitar_events(music.get('tablature', {}).get('harmony_chart')):
        if (len(declarations)!=1 or declarations[0]['instrument_id']!='guitar'
                or music['instrumentation']['policy_id']!='declarative-string-voices-v1'
                or declarations[0].get('voice_count',1) not in (1,2)):
            raise ValueError('GUITAR_REALIZATION_DECLARATIVE_VOICES')
        return [('voice_1_1',declarations[0]['role'])]+(
            [('voice_1_2','bass')] if declarations[0].get('voice_count',1)==2 else [])
    return [(f'voice_{i}_1', p['role']) for i, p in enumerate(declarations, 1)]


def resolve_music(music, family):
    count, meter = music['measure_counts'][0], music['meters'][0]
    if len(music['measure_counts']) != 1 or len(music['meters']) != 1:
        raise ValueError('SCORE_VARIATION_SINGLE_SKELETON')
    from .metric_rhythm import pickup_selected
    return plan(music['score_variation'], kind_for(family, music.get('polyphony')), count, meter,
        voice_rows(family, music), pickup=pickup_selected(music), music_context=music)


def _form(resolved, voices):
    s, kind, count = resolved['policy'], resolved['kind'], resolved['measure_count']
    rank = stream(s, kind, count, 'motive')
    motive = ((0, 1, 2, 1), (0, 2, 1, -1), (0, -1, 1, 2), (0, 1, -1, 0))[rank % 4]
    if 'batch' in s:
        # Existing sectional motive owner realizes these bounded degree shapes.
        # Only the new addressed selection uses the expanded phrase palette.
        palette = ((0,1,2,1,0), (0,2,3,1,2,0), (0,-1,1,3,2,0),
            (0,1,3,2,4,2,0), (0,2,1,-1,0,2), (0,-2,-1,1,0),
            (0,1,0,2,1,3,2,0), (0,3,2,1,2,0), (0,-1,-2,0,1,0),
            (0,2,4,3,1,0), (0,1,-1,2,0), (0,-2,0,2,1,0))
        motive = palette[rank % len(palette)]
    sections_ = []
    for index, section in enumerate(resolved['sections']):
        vrows = []
        for voice, role in voices:
            melodic = role == 'melody'
            reference = {'kind': 'section', 'ref': 's1'} if section['function'] == 'return' else {'kind': 'motive', 'ref': 'theme'}
            ops = [{'kind': 'identity'}]
            if section['function'] in {'response', 'contrast', 'development'}:
                ops = [{'kind': 'retrograde'}] if rank % 2 else [{'kind': 'rotate', 'index': 1}]
            silence = []
            if index == 1 and role != 'melody' and section['measure_count'] > 2 and not (kind=='grouped' and role=='broken_chord'):
                silence = [section['start_measure'] + 1]
            vrows.append({'voice_id': voice, 'motive_ref': reference if melodic else None,
                'operations': ops if melodic else [], 'repeat_policy': 'repeat-and-cut' if melodic else None, 'silent_measures': silence})
        sections_.append({**section, 'voices': vrows, 'cadence': {'kind': 'open', 'harmony_refs': []}})
    return {'policy_id': 'sectional-form-plan-v2', 'variation_seed': s['variation_seed'] % 16,
        'motives': {'theme': list(motive)}, 'sections': sections_}


def compiled(music, family):
    """The owned component delta. Existing component owners validate it next."""
    r = resolve_music(music, family); s, kind, n = r['policy'], r['kind'], r['measure_count']
    from .rule_sampling import selected as rule_selected
    if rule_selected(s):
        from .rule_music import components
        return components(music, family, r)
    if form_graph(s):
        from .form_variation import components
        from .difficulty import selected, condition_components
        result = components(music, family, r)
        return condition_components(music, family, r, result) if selected(s) else result
    meter = tuple(r['meter']); voices = voice_rows(family, music); result = {}
    if kind in {'grouped', 'wind'}:
        form = _form(r, voices)
        if music.get('harmony',{}).get('policy_id')=='structured-harmony-timeline-v1':
            endings=[e['event_id'] for e in music['harmony']['events'] if e['measure_index'] in {n-1,n}]
            if len(endings)==2:
                form['sections'][-1]['cadence']={'kind':'authentic','harmony_refs':endings}
        windows = []
        for voice, role in voices:
            if kind == 'grouped' and role != 'melody': continue
            for section in r['sections'][:-1]:
                bar = section['start_measure'] + min(1, section['measure_count']-1)
                if bar in next(v['silent_measures'] for v in form['sections'][r['sections'].index(section)]['voices'] if v['voice_id'] == voice):
                    bar = section['start_measure']
                rank = stream(s, kind, n, 'rhythm', voice, bar)
                windows.append({'voice_id': voice, 'measure_index': bar, 'onset': [0, 1], 'kind': 'flat',
                    'ratio': [3, 2] if rank % 2 else [2, 3], 'span': [1, 4] if rank % 2 else [3, 8],
                    'pattern': 'notes'})
        result['grammar.section_form'] = form
        result['grammar.metric_rhythm'] = {'policy_id': 'composable-metric-rhythm-v1',
            'variation_seed': (stream(s,kind,n,'rhythm') if 'batch' in s else s['variation_seed']) % 16,
            'windows': sorted(windows, key=lambda x: (x['voice_id'], x['measure_index']))}
        if kind=='wind':
            result['grammar.metric_rhythm']['slurs']=[{'voice_id':voices[0][0],'measure_index':n}]
        if kind == 'grouped':
            patterns = [b['texture'] for b in r['bars'] if b['voice_id'] == 'voice_1_arpeggio']
            result['polyphony'] = {'policy_id': TEXTURE_POLICY, 'piano_voice_count': 3,
                'chord_size': 4, 'patterns': patterns}
        expression_voice, role = voices[0]
        bar = r['sections'][1]['start_measure']
        def anchor(number, position):
            return {**({'part_id':'part_1'} if kind=='wind' else {}),
                'voice_role':role,'measure_index':number,'event_selector':position}
        result['notation']={'policy':'common-pitched-notation-v1',
            'targets':['articulation:tenuto','dynamic:f','dynamic:p','hairpin:cres'], 'joints':[],
            'expression_plan':{'policy_id':'anchored-expression-plan-v2' if kind=='wind' else 'anchored-expression-plan-v1',
                'points':[{'id':'opening_p','target':'dynamic:p','anchor':anchor(1,'first_pitched')},
                    {'id':'answer_f','target':'dynamic:f','anchor':anchor(bar+1,'last_pitched')},
                    {'id':'return_tenuto','target':'articulation:tenuto','anchor':anchor(n,'first_pitched' if stream(s,kind,n,'expression')%2 else 'last_pitched')}],
                'hairpins':[{'id':'answer_cres','target':'hairpin:cres','start':anchor(bar,'first_pitched'),
                    'end':anchor(bar+1,'last_pitched')}]}}
        from .expression_plan import normalize_plan
        result['notation']['expression_plan']=normalize_plan(result['notation']['expression_plan'], measure_count=n)
        result['notation'].update(spans=[], fingering=None, attachments={})
    elif kind == 'sustained':
        result['grammar.phrase_variation'] = {'policy_id': 'phrase-variation-v1',
            'form': 'statement_contrast_return' if len(r['sections']) == 4 else 'build_release',
            'variation_seed': stream(s, kind, n, 'rhythm') % 2**32}
        cross = bool(stream(s, kind, n, 'texture') % 2)
        result['polyphony']={'policy_id':'sustained-piano-polyphony-v3','texture':'cross_staff_run' if cross else 'chordal_melody',
            'piano_voice_count':3 if cross else 4,'fast_base':32,'climax_64':False,'partial_ties':not cross,
            'chord_size':3,'min_fast_per_mille':750,'min_overlap_per_mille':750}
        result['grammar.rhythm_targets']=['rhythm:tuplet_3_2'] if cross else []
    if kind == 'kit':
        from .difficulty import selected as difficulty_selected
        result['percussion.phrase_distribution']={'policy_id':'role-aware-phrase-distribution-v1',
            'level':s['level'],'variation_seed':stream(s,kind,n,'rhythm') % 16 if 'batch' in s else s['variation_seed'] % 16 if difficulty_selected(s) else s['variation_seed']}
    if kind != 'kit':
        ranges = ({'melody': [72,108], 'broken_chord': [48,71], 'bass': [28,52], 'support': [45,69]}
            if kind == 'grouped' else {'melody': [72,100], 'broken_chord': [50,78], 'bass': [28,48], 'support': [44,68]}
            if kind == 'sustained' else {'melody': [60,96], 'support': [52,96], 'bass': [36,81]})
        selected = []
        for i,(voice,role) in enumerate(voices):
            part = 'part_1' if kind != 'wind' else 'part_'+str(i+1)
            width = (12 if role == 'bass' else 18) if kind == 'sustained' else 18 if kind == 'grouped' and role == 'broken_chord' else 24
            regions = [{'start_measure': sec['start_measure'], 'end_measure': sec['start_measure']+sec['measure_count']-1,
                'width': width, 'band': next(b['register_band'] for b in r['bars'] if b['voice_id']==voice and b['measure_index']==sec['start_measure'])}
                for sec in r['sections']]
            selected.append({'part_id':part,'voice_id':voice,'written_range':ranges[role], 'regions':regions})
        result['register_plan'] = {'policy_id':'role-aware-register-plan-v1','range_profile':'existing-core-bounded-v1',
            'register_seed':s['register_seed'],'voices':selected}
    from .difficulty import selected, condition_components
    if selected(s):
        result = condition_components(music, family, r, result)
    return result


def _suspension_exit(resolved, number):
    """Does a 4–3 resolution have to leave V before the next arrival?

    On a single metric group the third of V would be the last sounded
    attack. It must rise to the tonic, which an IAC deliberately excludes.
    Reserve one departing attack while the dominant is still active.
    """
    from .tonal_grammar import needs_departure
    theory = resolved['theory']
    return any(h['measure_index'] == number and needs_departure(h, theory['cadences'], resolved['meter'])
               for h in theory['intervals'])


def rhythm_descriptor(base, resolved, voice, number):
    """Feed an owned stream into the existing sectional binary packet owner."""
    if resolved is None:
        return base
    row=next(b for b in resolved['bars'] if b['voice_id']==voice and b['measure_index']==number)
    from .rule_sampling import selected as rule_selected
    if rule_selected(resolved):
        from .tonal_grammar import selected as tonal_selected
        from .music_development import interlocking, cadence_approaches, is_arrival_bar
        cadence = tonal_selected(resolved) and is_arrival_bar(resolved,number)
        approach = not cadence and interlocking(resolved) and number in cadence_approaches(resolved['theory'])
        suspension = tonal_selected(resolved) and any(d['voice_id']==voice and d['from_measure']+1==number
            for d in resolved['theory']['suspensions'])
        from .music_development import sentence_selected
        departure = suspension and sentence_selected(resolved) and _suspension_exit(resolved, number)
        from .advanced_tonality import held_measure
        held=held_measure(resolved.get('theory'),voice,number)
        duties = ()
        if (sentence_selected(resolved) and resolved['policy']['sampling']['logical_family']=='wind_string_trio'
                and not held and row['activity']!='silence'):
            from .music_development import single_group_duties
            duties = tuple(sorted(single_group_duties(resolved['theory']).get(number, ())))
        elif interlocking(resolved) and not held:
            duties = tuple(j for j,entry in enumerate(row['development'].get('entry_plan', ()))
                           if entry == 'cover')
        pre_arrival = {}
        if cadence and interlocking(resolved) and not held and not suspension:
            from .phrase_flow import opening_before_goal, PAIR_ENTRIES
            if (row['development'].get('entry_plan') or ['material'])[0] in PAIR_ENTRIES:
                from .tonal_grammar import metric_groups
                theory = resolved['theory']
                span = metric_groups(resolved['meter'])[0]
                hs = [h for h in theory['intervals'] if h['measure_index'] == number]
                if opening_before_goal(theory, hs, span):
                    pre_arrival['pre_arrival_span'] = span
        return {**base, **pre_arrival, 'rule_sampling': resolved['policy'], 'rule_row': row,
            **({'suspension_departure':True} if departure else {}),
            **({'support_duties':duties} if duties else {}),
            **({'melodic_approach':True} if approach else {}),
            **({'tonal_held_measure':True} if held else {}),
            **({'tonal_cadence': True} if cadence else {}), **({'tonal_suspension':True} if suspension else {})}
    result = {**base,'rhythm_variant':row['rhythm_variant'],
        'quiet':row['activity'] in {'sparse','release'},'developed':row['activity']=='dense',
        'controlled_roles':True}
    if 'part_development' in row:
        result['part_development'] = row['part_development']
    from .difficulty import selected, rhythm_descriptor as difficulty_descriptor
    return difficulty_descriptor(resolved['policy'], result) if selected(resolved['policy']) else result


def expand_music(music, family, *, canonical=False):
    result = deepcopy(music)
    normalize(result['score_variation'])
    for path, value in compiled(result, family).items():
        fields = path.split('.'); owner = result
        for key in fields[:-1]: owner = owner.setdefault(key, {})
        key = fields[-1]
        from .advanced_tonality import selected as advanced_selected
        if advanced_selected(result['score_variation']) and path in ('grammar.key_changes','grammar.tonal_context'):
            old=owner.get(key)
            empty=[] if path=='grammar.key_changes' else {'policy_id':'tonal-sections-v3','modulations':[]}
            if old is not None and old!=value and (canonical or old!=empty):
                raise ValueError('ADVANCED_TONAL_DUPLICATE_AUTHORITY:'+path)
            owner[key]=value
            continue
        from .tonal_grammar import selected as tonal_selected
        if path == 'grammar.state_context' and tonal_selected(result['score_variation']):
            old=owner.get(key)
            if old is not None and old != value and old != {**value,'ties':[]}:
                raise ValueError('TONAL_SUSPENSION_DUPLICATE_TIE_AUTHORITY')
            owner[key]=value
            continue
        from .rule_sampling import selected as rule_selected
        if (path == 'harmony' and rule_selected(result['score_variation'])
                and result['score_variation']['sampling']['harmony_mode'] == 'auto'):
            if (not canonical and set(owner[key]) - {'display'}
                    or canonical and owner[key] != value):
                raise ValueError('RULE_MUSIC_AUTO_HARMONY_AUTHORITY')
            owner[key] = value
            continue
        if path == 'notation' and key in owner and form_graph(result['score_variation']):
            from .planned_ottava import annotation
            if not canonical and owner[key] != annotation(owner[key]):
                raise ValueError('SCORE_VARIATION_DUPLICATE_AUTHORITY:notation')
            if canonical and owner[key] != value:
                raise ValueError('SCORE_VARIATION_COMPILED_NOTATION')
            owner[key] = value
            continue
        if key in owner and (not canonical or owner[key] != value):
            from .phrase_texture import selected as phrase_selected, PIANO_POLICY
            phrase_declaration=(path == 'polyphony' and phrase_selected(result['score_variation'])
                and owner[key] == {'policy_id':PIANO_POLICY,'piano_voice_count':
                    4 if result['score_variation']['sampling']['variety']['piano_inner_voice'] else 3})
            # A policy-only texture selector declares an owner, not a second
            # pattern schedule. All actual choices come from this compiler.
            if not (phrase_declaration or path == 'polyphony' and (owner[key] in ({'policy_id': TEXTURE_POLICY}, {'policy_id':'sustained-piano-polyphony-v3'})
                    or form_graph(result['score_variation']) and owner[key] == {'policy_id':'planned-piano-textures-v2'}
                    or rule_selected(result['score_variation']) and owner[key] == {'policy_id': 'rule-planned-piano-textures-v1'})
                    or form_graph(result['score_variation']) and path == 'grammar.metric_rhythm'
                    and owner[key] == {'policy_id': value['policy_id']}):
                raise ValueError('SCORE_VARIATION_DUPLICATE_AUTHORITY:'+path)
        owner[key] = value
    return result
