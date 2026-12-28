"""Public explicit automatic selection over the common generation owners.

The resolver returns concrete replayable inputs and a selection receipt. Only
an omitted root seed calls the operating-system entropy source, exactly once.
Presentation selection runs on the resulting Score and never consumes music
streams. The ordinary factory plan remains the production/reader authority.
"""
from copy import deepcopy
from dataclasses import dataclass

from score_data_generator.notation.musical_variety import ACCOMPANIMENT
from score_data_generator.notation.rule_sampling import choose, integer

CURRENT_POLICY = 'shared-music-request'
FAMILIES = ('grouped_piano', 'solo_pitched_wind_brass', 'wind_string_trio',
            'string_quartet', 'fretted_guitar', 'pitched_marimba', 'mixed_chamber_six')
ABSENT = object()


@dataclass(frozen=True)
class ResolvedMusicRequest:
    request: dict
    choices: tuple[dict, ...]
    presentation: object
    presentation_seed: int
    primary_pages: int
    policy_id: str = CURRENT_POLICY

    def as_mapping(self):
        return dict(policy_id=self.policy_id, request=deepcopy(self.request), choices=deepcopy(self.choices),
            presentation=deepcopy(self.presentation), presentation_seed=self.presentation_seed,
            primary_pages=self.primary_pages)






@dataclass(frozen=True)
class FunctionalIntent:
    """Selected topology and locked conditions before harmonic realization."""
    root_seed: int
    logical_family: str
    parts: tuple
    conditions: dict
    independent: bool = False

    def selection(self):
        if type(self.root_seed) is not int or not 0 <= self.root_seed < 2**63:
            raise ValueError('FUNCTIONAL_INTENT_SEED')
        if self.logical_family not in FAMILIES:
            raise ValueError('FUNCTIONAL_INTENT_FAMILY')
        value=deepcopy(self.conditions)
        value.update(root_seed=self.root_seed, family=self.logical_family)
        if self.parts:
            value['parts']=[dict(part_id=p.part_id,instrument_id=p.instrument_id,role=p.role) for p in self.parts]
        return value


def resolve_request(value):
    """Only the current public contract is executable; no silent upgrade."""
    if type(value) is not dict:
        raise ValueError('CURRENT_MUSIC_REQUEST_OBJECT')
    policy=value.get('policy_id', CURRENT_POLICY)
    if policy != CURRENT_POLICY:
        raise ValueError('CURRENT_MUSIC_POLICY_REQUIRED')
    from .strategy_request import resolve_request as resolve_current
    resolved=resolve_current(dict(value, policy_id=CURRENT_POLICY))
    if 'policy_id' not in value:
        from dataclasses import replace
        resolved=replace(resolved,choices=(dict(field='policy_id',origin='public_default',
            selected=CURRENT_POLICY,original='OMITTED'),)+resolved.choices)
    return resolved


def resolve_functional_strategy(intent):
    if type(intent) is not FunctionalIntent:
        raise TypeError('FUNCTIONAL_INTENT_REQUIRED')
    value=intent.selection()
    from .rule_request import build_request
    selected_policy=CURRENT_POLICY
    fields = {'root_seed', 'family', 'instrument', 'primary_pages', 'body_measures',
        'difficulty', 'meter', 'concert_fifths', 'mode', 'minor_policy', 'music_style',
        'development', 'expression', 'accompaniment', 'advanced_harmony', 'harmony',
        'harmony_display', 'time_controls', 'parts', 'all_parts', 'presentation',
        'presentation_seed', 'stream_offsets', 'capture', 'budgets', 'repetition_windows',
        'quarter_bpm', 'tempo_word', 'tempo_change'}
    fields |= {'texture_palette', 'piano_inner_voice', 'piano_hand_plan', 'fingering_plan'}
    fields.add('phrase_form')
    fields.add('selection_mode')
    fields.add('phrase_interaction')
    if set(value) - fields:raise ValueError('AUTOMATIC_MUSIC_UNKNOWN_SELECTION')
    value=deepcopy(value); receipts=[]
    seed=value.get('root_seed',ABSENT)
    if seed is ABSENT or seed=='auto':
        import secrets
        seed=secrets.randbits(63)
        receipts.append(dict(field='root_seed',origin='generated_once',selected=seed,domain='integer:0..2^63-1'))
    elif type(seed) is not int or not 0<=seed<2**63:raise ValueError('AUTOMATIC_MUSIC_ROOT_SEED')
    else:receipts.append(dict(field='root_seed',origin='explicit',selected=seed,domain='integer:0..2^63-1'))
    def pick(field,domain,axis,*,weights=None):
        raw=value.get(field,ABSENT);domain=tuple(domain)
        address=[selected_policy,seed,axis,field]
        if intent.independent and field in ('concert_fifths','mode','minor_policy',
                                             'expression','advanced_harmony','phrase_form'):
            address += [intent.logical_family, [[p.instrument_id,p.role] for p in intent.parts]]
        auto=raw is ABSENT or raw=='auto'
        if auto:resolved=choose(address,domain,weights=weights)
        else:
            # Equality alone would admit False as zero and True as one.
            if not any(type(raw) is type(x) and raw==x for x in domain):
                raise ValueError('AUTOMATIC_MUSIC_INCOMPATIBLE_EXPLICIT:'+field)
            resolved=raw
        receipts.append(dict(field=field,origin='auto' if auto else 'explicit',selected=deepcopy(resolved),
            domain=deepcopy(domain),address=address if auto else None))
        return resolved
    instrument=value.get('instrument',ABSENT)
    if instrument=='auto':instrument=ABSENT
    family_domain=FAMILIES
    if instrument is not ABSENT:
        if instrument=='piano':family_domain=('grouped_piano',)
        elif instrument in ('flute','clarinet_bb','oboe','trumpet_bb','trombone'):
            family_domain=('solo_pitched_wind_brass',)
        elif instrument=='guitar':family_domain=('fretted_guitar',)
        elif instrument=='marimba':family_domain=('pitched_marimba',)
        else:raise ValueError('AUTOMATIC_MUSIC_INSTRUMENT_SCOPE')
    from score_data_generator.notation.capability_routing import resolve as route, policy_for
    if 'parts' in value and value['parts'] is not None:
        candidates=[]
        for name in family_domain:
            try:route(dict(policy_id=policy_for(name),logical_family=name,parts=value['parts']))
            except ValueError:continue
            candidates.append(name)
        family_domain=tuple(candidates)
    if value.get('all_parts') is True:
        family_domain=tuple(f for f in family_domain if len(route(dict(policy_id=policy_for(f),logical_family=f)).parts)>1)
    if not family_domain:raise ValueError('AUTOMATIC_MUSIC_CAPABILITY_INTERSECTION_EMPTY')
    family=pick('family',family_domain,'structure')
    pages=pick('primary_pages',(1,2,3,4),'structure')
    count=pick('body_measures',tuple(range(8,min(64,16*pages)+1,4)),'structure')
    grade=pick('difficulty',('D1','D2','D3','D4','D5'),'structure',weights=(1,4,3,1,1))
    meter_domain=([3,4],[4,4],[6,8])
    if value.get('meter', 'auto') == 'auto' and family not in ('grouped_piano', 'wind_string_trio'):
        # The existing common document owner admits 4/4 and 6/8 for these
        # routes. Filter before auto choice; explicit inputs stay locked.
        meter_domain=([4,4],[6,8])
    meter=pick('meter',meter_domain,'rhythm')
    advanced=value.get('advanced_harmony')
    evolving=value.get('phrase_form')=='evolving'
    joint_auto_advanced = ('selection_mode' in value and ('advanced_harmony' not in value or advanced == 'auto'))
    if joint_auto_advanced:
        # Mode is not filtered by a vocabulary that has not yet been selected.
        # Explicit vocabulary continues to constrain tonal admissibility below.
        advanced = None
    elif 'advanced_harmony' not in value or advanced == 'auto':
        # Only a proven compatible vocabulary enters this auto domain. An
        # explicit style/selection remains locked; no post-failure fallback.
        advanced_domain=[None]
        if not evolving and family in ('grouped_piano','wind_string_trio','string_quartet') and value.get('music_style','auto') in ('auto','chromatic-instrumental-v1'):
            advanced_domain.append(dict(policy_id='advanced-functional-vocabulary-v1', productions=['applied_V7'] if value.get('mode') == 'minor' else ['applied_V7', 'borrowed_iv'], nonchords=[], modulation='none', development=value.get('development', True) if type(value.get('development')) is bool else True, modal_collection='none'))
        advanced=pick('advanced_harmony',advanced_domain,'harmony')
    if advanced is not None and type(advanced) is not dict:
        raise ValueError('AUTOMATIC_MUSIC_ADVANCED_OBJECT')
    tonal=[(f,m,p) for f in range(-3,4) for m in ('major','minor')
        for p in (('natural',) if m=='major' else ('natural','harmonic','melodic'))]
    if advanced is not None and set(advanced.get('productions', ())) & {'borrowed_iv', 'borrowed_bVI'}:
        # Dependency filtering precedes the addressed choice. Explicit minor
        # plus an incompatible explicit production rejects, never falls back.
        tonal=[row for row in tonal if row[1]=='major']
    if advanced is not None and advanced.get('modulation','none')!='none':
        from score_data_generator.notation.advanced_tonality import key_context
        compatible=[]
        for f,m,p in tonal:
            try:key_context({'modulation':{'kind':advanced['modulation'],'key_change_measure':count//2+1}},
                {'concert_fifths':[f],'grammar':{'mode':m,'minor_policy':p}})
            except ValueError:continue
            compatible.append((f,m,p))
        tonal=compatible
    for i,field in enumerate(('concert_fifths','mode','minor_policy')):
        lock=value.get(field,ABSENT)
        if lock is not ABSENT and lock!='auto':
            tonal=[r for r in tonal if type(r[i]) is type(lock) and r[i]==lock]
    if not tonal:raise ValueError('AUTOMATIC_MUSIC_TONAL_INTERSECTION_EMPTY')
    fifths=pick('concert_fifths',tuple(dict.fromkeys(r[0] for r in tonal)),'harmony')
    modes=tuple(dict.fromkeys(r[1] for r in tonal if r[0]==fifths))
    mode=pick('mode',modes,'harmony',weights=tuple(3 if m=='major' else 1 for m in modes))
    minor=pick('minor_policy',tuple(r[2] for r in tonal if r[:2]==(fifths,mode)),'harmony')
    if joint_auto_advanced:
        domain=[None]
        if (family in ('grouped_piano','wind_string_trio','string_quartet')
                and value.get('music_style','auto') in ('auto','chromatic-instrumental-v1')
                and value.get('harmony','auto') == 'auto'
                and (not evolving or value.get('development') is not False)):
            productions=[['applied_V'],['applied_V7']]
            if mode=='major':productions += [['borrowed_iv'],['borrowed_bVI']]
            domain += [dict(policy_id='advanced-functional-vocabulary-v1',productions=ps,
                nonchords=[],modulation='none',development=value.get('development',True)
                    if type(value.get('development')) is bool else True,modal_collection='none') for ps in productions]
        # Count the two musical decisions (standard or expanded vocabulary)
        # separately from the number of expansion recipes. Enumerating more
        # recipes must not crowd out the flexible form path in auto requests.
        # First reserve the probability of a vocabulary. Split a recipe's
        # mass between remaining in key and a feasible key change. Adding a
        # second possible pivot must not make tonicization more probable.
        weights=[max(1,len(domain)-1)*4] + [4]*(len(domain)-1)
        if (count >= 12 and value.get('phrase_form','auto') in ('auto','evolving')
                and not value.get('repetition_windows') and value.get('development') is not False
                and value.get('phrase_interaction') != 'ostinato'):
            from score_data_generator.notation.advanced_tonality import eligible_pivots
            for index, recipe in enumerate(domain[1:], 1):
                pivots=eligible_pivots(family=family,fifths=fifths,mode=mode,
                    productions=recipe['productions'],parts=value.get('parts'))
                if pivots:
                    weights[index]=2
                    domain.extend(dict(recipe, modulation=kind) for kind in pivots)
                    weights.extend([2//len(pivots)]*len(pivots))
        advanced=pick('advanced_harmony',domain,'harmony',weights=weights)
    from score_data_generator.notation.advanced_tonality import STYLES as ADVANCED_STYLES
    styles=(ADVANCED_STYLES if advanced is not None else
        ('tonal-instrumental-v1','guitar-pop-v1') if family=='fretted_guitar' else ('tonal-instrumental-v1',))
    if advanced is not None and (evolving or joint_auto_advanced and advanced['modulation']!='none'):
        styles=('chromatic-instrumental-v1',)
    if family!='grouped_piano' or 'phrase_interaction' in value:
        styles=tuple(s for s in styles if s!='strict-four-part-v1')
    if advanced is not None:
        from score_data_generator.notation.advanced_tonality import normalize as normalize_advanced
        compatible=[]
        for candidate in styles:
            try:normalize_advanced(advanced,candidate)
            except ValueError:continue
            compatible.append(candidate)
        if not compatible:raise ValueError('AUTOMATIC_MUSIC_ADVANCED_STYLE_INTERSECTION_EMPTY')
        styles=tuple(compatible)
    style=pick('music_style',styles,'harmony')
    development=pick('development', (advanced['development'],) if advanced is not None else (False,) if style == 'strict-four-part-v1' else (True,) if value.get('development', 'auto') == 'auto' else (False, True), 'structure')
    if value.get('expression',ABSENT) is None:
        expression=False
        receipts.append(dict(field='expression',origin='explicit_off',selected=False,domain=[False,True]))
    elif (grade == 'D5' and value.get('expression', 'auto') == 'auto'
          and len(intent.parts) == 1 and intent.parts[0].role == 'melody'
          and {'pitched_mallet', 'wind_state'}.intersection(intent.parts[0].capabilities)):
        # A single melodic lane lacks the polyphonic axes. Reserve phrasing
        # before notation is allocated. Only the independent observation of
        # both a slur and a hairpin can count it towards the D5 minimum.
        expression = pick('expression', (True,), 'expression')
    else:expression=pick('expression',(False,True),'expression',weights=(1,4))
    accompaniment_domain=(ACCOMPANIMENT if family=='grouped_piano' and style!='strict-four-part-v1'
        else ('auto',) if family!='grouped_piano' else ('sustained_chords',))
    accompaniment=pick('accompaniment', ('auto',) if value.get('accompaniment', 'auto') == 'auto' and style != 'strict-four-part-v1' else accompaniment_domain, 'texture')
    # 'auto' is a valid music-plan choice: its phrase choices are reconstructed
    # from addressed texture streams, never drawn during native rendering.
    parts=value.get('parts')
    if instrument is ABSENT and parts is None and family=='solo_pitched_wind_brass':
        instrument=choose([selected_policy,seed,'structure','solo_instrument'],('flute','clarinet_bb','oboe','trumpet_bb','trombone'))
        receipts.append(dict(field='instrument',origin='auto',selected=instrument,
            domain=['flute','clarinet_bb','oboe','trumpet_bb','trombone'],address=[selected_policy,seed,'structure','solo_instrument']))
    if instrument is not ABSENT and family=='solo_pitched_wind_brass':
        selected=[dict(part_id='part_001',instrument_id=instrument,role='melody')]
        if parts is not None and parts!=selected:raise ValueError('AUTOMATIC_MUSIC_INSTRUMENT_PARTS_AUTHORITY')
        parts=selected
    all_parts=value.get('all_parts',False)
    if type(all_parts) is not bool:raise ValueError('AUTOMATIC_MUSIC_ALL_PARTS_BOOL')
    for name in ('capture','budgets'):
        if name in value and type(value[name]) is not dict:
            raise ValueError('AUTOMATIC_MUSIC_OPERATIONAL_OBJECT:'+name)
    variety=dict(development=development,expression=expression,accompaniment=accompaniment,
        repetition_windows=value.get('repetition_windows',[]))
    if 'selection_mode' in value:
        from score_data_generator.notation.selection_law import normalize_mode
        variety['selection_mode'] = normalize_mode(value['selection_mode'])
    from score_data_generator.notation.phrase_texture import PALETTE, normalize as normalize_phrase
    inner=(pick('piano_inner_voice', (False, True) if family == 'grouped_piano' and style != 'strict-four-part-v1' else (False,), 'structure'))
    if type(inner) is not bool or inner and (family!='grouped_piano' or style=='strict-four-part-v1'):
        raise ValueError('AUTOMATIC_MUSIC_INNER_VOICE_SCOPE')
    variety.update(texture_palette=value.get('texture_palette',list(PALETTE)),piano_inner_voice=inner)
    if 'phrase_interaction' in value:
        from score_data_generator.notation.functional_dialogue import MODES
        if (family not in ('grouped_piano', 'fretted_guitar') or not development
                or style == 'strict-four-part-v1' or value.get('harmony', 'auto') != 'auto'
                or accompaniment != 'auto' or 'selection_mode' not in variety
                or variety['repetition_windows'] or 'piano_hand_plan' in value or 'fingering_plan' in value
                or family == 'grouped_piano' and 'sustained_chords' not in variety['texture_palette']):
            raise ValueError('FUNCTIONAL_DIALOGUE_AUTHORITY_CONFLICT')
        interactions = tuple(m for m in MODES if not evolving or m != 'ostinato')
        variety['phrase_interaction'] = pick('phrase_interaction', interactions, 'activity')
    from score_data_generator.notation.role_motion import NAMED_FORMS, FORMS
    from score_data_generator.notation.music_development import allows_form_draw, allows_outline
    scope = dict(logical_family=family, body_measures=count,
        advanced_harmony=advanced, music_style=style, variety=variety,
        harmony_mode='auto' if value.get('harmony', 'auto') == 'auto' else 'explicit')
    flexible = allows_form_draw(scope)
    forms = FORMS if flexible else NAMED_FORMS
    form_weights = None
    if flexible and development:
        # Free music assigns one half to a procedural route and one half
        # to the three named architectures together. Explicit forms stay fixed.
        from score_data_generator.notation.selection_law import laws_for
        form_law, = laws_for(variety['selection_mode'], seed, 'form', ('span',))
        form_weights = (*([1] * len(NAMED_FORMS)),
                        len(NAMED_FORMS) if form_law == 'free' else 3 * len(NAMED_FORMS))
    variety['phrase_form']=pick('phrase_form',forms if development else ('unselected',),'structure',
                               weights=form_weights)
    # A name drawn for an open request fixes the order of phrase functions.
    # It says nothing about an authentic approach, the soprano or attack phase.
    # Explicit forms and explicitly placed harmony keep their original duties.
    if (development and value.get('phrase_form', 'auto') == 'auto'
            and variety['phrase_form'] in NAMED_FORMS and allows_outline(scope)):
        variety['form_scope'] = 'outline'
        receipts.append(dict(field='form_scope', origin='derived', selected='outline',
                             authority='automatic phrase roles with a reachable tonic close'))
    variety=normalize_phrase(variety, role_policy=True)
    from score_data_generator.notation.musical_variety import FUNCTIONAL_POLICY
    harmony=value.get('harmony','auto')
    if harmony!='auto' and type(harmony) is not dict:
        raise ValueError('AUTOMATIC_MUSIC_REQUIRED_HARMONY_CANNOT_BE_OFF')
    if 'stream_offsets' in value and type(value['stream_offsets']) is not dict:
        raise ValueError('RULE_MUSIC_STREAM_OFFSETS')
    raw=build_request(family,grade,root_seed=seed,meter=meter,policy_id=FUNCTIONAL_POLICY,
        body_measures=count,primary_pages=pages,parts=parts,all_parts=all_parts,
        concert_fifths=fifths,mode=mode,minor_policy=minor,music_style=style,advanced_harmony=advanced,
        variety=variety,capture=value.get('capture'),budgets=value.get('budgets'),
        stream_offsets=value.get('stream_offsets'),
        declared_harmony=None if harmony=='auto' else harmony)
    music=raw['families'][0]['music']
    if 'range_profile' in music.get('instrumentation', {}):
        receipts.append(dict(field='range_profile', origin='derived',
            selected=music['instrumentation']['range_profile'],
            authority='selected instrumental resources; explicit declared ranges remain locked'))
    for field in ('piano_hand_plan','fingering_plan'):
        if field in value:music[field]=deepcopy(value[field])
    display=value.get('harmony_display',False)
    if type(display) is not bool:raise ValueError('AUTOMATIC_MUSIC_HARMONY_DISPLAY_BOOL')
    if harmony!='auto' and 'harmony_display' in value and harmony.get('display')!=display:
        raise ValueError('AUTOMATIC_MUSIC_HARMONY_DISPLAY_AUTHORITY')
    if harmony=='auto':music['harmony']['display']=display
    if 'time_controls' in value and value['time_controls']!='auto':
        if set(value)&{'quarter_bpm','tempo_word','tempo_change'}:
            raise ValueError('AUTOMATIC_MUSIC_TEMPO_DUAL_AUTHORITY')
        music['time_controls']=deepcopy(value['time_controls'])
    else:
        bpm=pick('quarter_bpm',(72,84,96,108,120),'time')
        # Words are presentation labels attached to actual time controls, not
        # universal BPM definitions. None explicitly omits the optional word.
        words={72:'Andante',84:'Andante',96:'Moderato',108:'Moderato',120:'Allegro'}
        word=value.get('tempo_word','auto')
        if word=='auto':word=words[bpm]
        if word is not None and (type(word) is not str or not word.strip()):
            raise ValueError('AUTOMATIC_MUSIC_TEMPO_WORD')
        first=dict(kind='tempo',measure_index=1,beat_unit=4,beat_dots=0,bpm=bpm)
        if word is not None:first['text']=word
        music['time_controls']=[first]
        change=pick('tempo_change',('none','middle'),'time',weights=(4,1))
        if change=='middle':
            target=choose([selected_policy,seed,'time','middle_bpm'],tuple(n for n in (72,84,96,108,120) if n!=bpm))
            music['time_controls'].append(dict(kind='tempo',measure_index=count//2+1,
                beat_unit=4,beat_dots=0,bpm=target,text=words[target]))
        receipts.append(dict(field='time_controls',origin='resolved',selected=deepcopy(music['time_controls']),
            authority='existing time_controls'))
    ps=value.get('presentation_seed',integer([selected_policy,seed,'presentation'],2**63))
    if type(ps) is not int or not 0<=ps<2**63:raise ValueError('AUTOMATIC_MUSIC_PRESENTATION_SEED')
    picked={r['field'] for r in receipts}
    for field in ('instrument','parts','all_parts','harmony','harmony_display','advanced_harmony','time_controls',
            'stream_offsets','repetition_windows','capture','budgets','tempo_word'):
        if field in value and field not in picked:
            receipts.append(dict(field=field,origin='explicit',selected=deepcopy(value[field]),authority='existing component owner'))
    receipts.append(dict(field='fonts',origin='locked_resource_default',selected=['bravura']))
    receipts.append(dict(field='presentation_seed',origin='explicit' if 'presentation_seed' in value else 'derived',
        selected=ps,address=None if 'presentation_seed' in value else [selected_policy,seed,'presentation']))
    receipts.append(dict(field='phrase_texture',origin='resolved',selected=deepcopy(variety),
        authority='notation.phrase_texture',scopes=['piece_palette','phrase_pattern_activity_register','event_tone_order']))
    return ResolvedMusicRequest(raw,tuple(receipts),value.get('presentation','auto'),ps,pages,selected_policy)


def select_presentation(score, selection, presentation_seed, *, automatic_register=False, automatic_rests=False,
                        automatic_clefs=False):
    """Resolve header and tempo independently, after music has been fixed."""
    from score_data_generator.notation.document_presentation import (
        sample_presentation, PartLabelDisplay, LABEL_POLICY, TEMPO_CONTENTS,
        TempoPresentation, TEMPO_POLICY, BAR_TEMPO_POLICY)
    if selection is None or selection is False:
        return {},dict(origin='off',music_rng_consumed=False)
    if selection=='auto':options={}
    elif type(selection) is dict and not set(selection)-{'labels','tempo','slur_placement','tab_harmonic_placement','tab_presentation','sustain_notation',
            'piano_engraving','adaptive_staff_gap','piano_display','staff_clefs'}:options=selection
    else:raise ValueError('AUTOMATIC_MUSIC_PRESENTATION_SELECTION')
    labels=options.get('labels','auto');tempo=options.get('tempo','auto')
    if labels is not None and labels is not False and type(labels) not in (str, dict):
        raise ValueError('AUTOMATIC_MUSIC_LABEL_SELECTION')
    if tempo is not None and tempo is not False and type(tempo) is not str:
        raise ValueError('AUTOMATIC_MUSIC_TEMPO_SELECTION')
    pair=None
    if labels not in ('auto',None,False):
        if type(labels) is str and labels in ('full','abbreviated','none'):
            pair=(labels,labels)
        elif type(labels) is dict:
            part=PartLabelDisplay.from_mapping(dict(policy_id=LABEL_POLICY,**labels))
            pair=part.first_system,part.subsequent_systems
        else:raise ValueError('AUTOMATIC_MUSIC_LABEL_SELECTION')
    if tempo not in ('auto',None,False) and tempo not in TEMPO_CONTENTS:
        raise ValueError('AUTOMATIC_MUSIC_TEMPO_SELECTION')
    receipt=sample_presentation(score,presentation_seed,
        auto_labels=labels=='auto',auto_tempo=tempo=='auto')
    components=deepcopy(receipt['concrete_page_components'])
    if pair is not None:
        components['part_label_display']=PartLabelDisplay(LABEL_POLICY,*pair).as_mapping()
    if tempo not in ('auto', None, False):
        components['tempo_presentation']=TempoPresentation(TEMPO_POLICY,tempo,'staff_start').as_mapping()
    if 'piano_engraving' in options or 'adaptive_staff_gap' in options:
        if score.family not in ('piano_grand_staff', 'piano_vocal') or (
                'adaptive_staff_gap' in options and score.family != 'piano_grand_staff'):
            raise ValueError('AUTOMATIC_MUSIC_PIANO_ENGRAVING_CONTEXT')
        from score_data_generator.notation.piano_engraving import normalize as piano_engraving
        from score_data_generator.notation.adaptive_staff_gap import normalize as adaptive_staff_gap
        if 'piano_engraving' in options:
            components['piano_engraving'] = piano_engraving(options['piano_engraving'])
        if 'adaptive_staff_gap' in options:
            components['adaptive_staff_gap'] = adaptive_staff_gap(options['adaptive_staff_gap'])
    if 'staff_clefs' in options or automatic_clefs:
        from score_data_generator.notation.register_reading import STAFF_CLEFS, staff_readings
        choice = options.get('staff_clefs', 'auto')
        if score.family != 'ensemble_score_bounded' or (choice != 'auto' and choice is not False):
            raise ValueError('AUTOMATIC_MUSIC_STAFF_CLEFS')
        if choice == 'auto' and any(p.instrument_id in ('cello','bassoon') for p in score.parts):
            readings = staff_readings(score.as_mapping())
            if readings:
                components['staff_clefs'] = STAFF_CLEFS
                receipt['staff_readings'] = dict(clefs=readings, music_rng_consumed=False)
    if 'piano_display' in options or automatic_register:
        from score_data_generator.notation.piano_engraving import PIANO_LAYOUT_FAMILIES, POLICY
        from score_data_generator.notation.piano_display import normalize as display_selection
        from score_data_generator.notation.register_reading import automatic_display
        if score.family not in PIANO_LAYOUT_FAMILIES:
            raise ValueError('AUTOMATIC_MUSIC_PIANO_DISPLAY_CONTEXT')
        choice = options.get('piano_display', 'auto')
        if choice == 'auto':
            chosen = automatic_display(score, presentation_seed, min_lines=4 if automatic_register else 3)
            receipt['register_reading'] = dict(selection='implicit' if automatic_register else 'auto',
                measure_boundaries=True, changed=chosen is not None, music_rng_consumed=False)
        elif choice is False:
            chosen = None
        else:
            chosen = display_selection(choice)
        if chosen is not None:
            components['piano_display'] = chosen
            components.setdefault('piano_engraving', {'policy_id': POLICY})
    if 'slur_placement' in options:
        from score_data_generator.notation.slur_placement import SlurPlacement
        slur = SlurPlacement.from_mapping(options['slur_placement'])
        slur.validate_source(score)
        components['slur_placement'] = slur.as_mapping()
    if 'tab_harmonic_placement' in options:
        from score_data_generator.notation.tab_harmonic_placement import TabHarmonicPlacement
        harmonic = TabHarmonicPlacement.from_mapping(options['tab_harmonic_placement'])
        harmonic.validate_source(score)
        components['tab_harmonic_placement'] = harmonic.as_mapping()
    if 'tab_presentation' in options:
        from score_data_generator.notation.tab_presentation import TabPresentation
        TabPresentation.from_mapping(options['tab_presentation'])
        if score.musical is None or score.musical.tablature is None:
            raise ValueError('AUTOMATIC_MUSIC_TAB_PRESENTATION_CONTEXT')
    if 'sustain_notation' in options:
        from score_data_generator.notation.sustain_carriers import SustainNotation
        components['sustain_notation'] = SustainNotation.from_mapping(options['sustain_notation']).as_mapping()
    elif automatic_rests:
        from score_data_generator.notation.sustain_carriers import MEASURE_RESTS, rest_carriers
        if rest_carriers(score.as_mapping(), subdivided=True):
            components['sustain_notation'] = {'policy_id': MEASURE_RESTS}
    if ('tempo_presentation' in components and score.composition_strategy is not None
            and score.composition_strategy.selection.policy_id == 'instrumental-section-strategy-v1'
            and score.musical is not None and score.musical.tempo_timeline is not None
            and score.musical.tempo_timeline.policy_id == 'bar-boundary-tempo-v2'):
        components['tempo_presentation'].update(policy_id=BAR_TEMPO_POLICY,
            horizontal_anchor='bar_start_or_staff_start',overrides=[])
    return components,{**receipt,'explicit_locks':deepcopy(options),'concrete_page_components':components}


def compile_automatic_plan(binding, selection, *, sibling_pages=None, candidates=None):
    from score_data_generator.dataset.validation_session import source_validation_scope
    with source_validation_scope():
        return _compile_automatic_plan(binding, selection, sibling_pages=sibling_pages, candidates=candidates)


def _document_budgets(base, request, ceiling):
    """Respect each caller-supplied bound after separating the logical source."""
    budgets = dict(base.content['budgets'])
    if ceiling is None:
        return budgets
    parent, = base.parents
    if (parent.get('score_views') or type(ceiling) is not int
            or not 4 < parent['page_count'] < ceiling <= 16):
        raise ValueError('AUTOMATIC_PHYSICAL_PAGE_LIMIT')
    explicit = request.get('budgets', {})
    fonts = len(parent['fonts'])
    per_page = fonts * (1 + len(parent['capture_specs']))
    limit = ceiling
    for key, multiplier in (('max_clean_pages', fonts), ('max_images', per_page),
                            ('max_total_score_pixels', per_page * budgets['max_image_pixels'])):
        if key in explicit:
            limit = min(limit, explicit[key] // multiplier)
    if limit < parent['page_count']:
        raise ValueError('AUTOMATIC_PHYSICAL_PAGE_LIMIT')
    return {**budgets, 'max_pages_per_parent': limit, 'max_clean_pages': limit * fonts}


def _compile_automatic_plan(binding, selection, *, sibling_pages=None, candidates=None):
    from score_data_generator.contracts import canonical_json_bytes
    from .generation_plan import compile_generation_plan
    from .page_target import fixed_music_reflow, pressure_candidates, view_pressure_candidates
    from score_data_generator.composition.general import compose_general
    resolved=selection if isinstance(selection,ResolvedMusicRequest) else resolve_request(selection)
    source_plan=compile_generation_plan(binding,resolved.request)
    base=fixed_music_reflow(source_plan,resolved.primary_pages,
        sibling_pages=sibling_pages,candidates=candidates)
    score,_=compose_general(base.request(base.parents[0]))
    original = next((row['original'] for row in resolved.choices
                     if row['field'] == 'public_conditions' and 'original' in row), None)
    auto_register = (score.family in ('piano_grand_staff', 'piano_vocal')
                     and original is not None and original.get('presentation', 'auto') == 'auto'
                     and score.musical is not None and score.musical.composition is not None
                     and not getattr(score, 'piano_display_plan', None))
    auto_rests = (score.family == 'ensemble_score_bounded' and original is not None
                  and original.get('presentation', 'auto') == 'auto'
                  and score.score_variation is not None and score.view_projection is None
                  and any(e.kind == 'rest' for e in score.events))
    auto_clefs = (score.family == 'ensemble_score_bounded' and original is not None
                  and original.get('presentation', 'auto') == 'auto' and score.view_projection is None)
    components,presentation=select_presentation(score,resolved.presentation,resolved.presentation_seed,
                                               automatic_register=auto_register, automatic_rests=auto_rests,
                                               automatic_clefs=auto_clefs)
    request=deepcopy(resolved.request)
    music = request['families'][0]['music']
    music['page_layout'].update(components)
    if base.parents[0].get('score_views'):
        # A TAB-specific page can be derived before the document draw. Keep
        # its own placement rules and inherit the same optional heading and
        # tempo as standard, unless the view supplied its own component.
        if 'page_layout' in music['views']:
            for key in ('part_label_display', 'tempo_presentation', 'staff_clefs'):
                if key in components:
                    music['views']['page_layout'].setdefault(key, deepcopy(components[key]))
        current = music['views'].get('page_components', {'policy_id':'view-page-components-v1','overrides':[]})
        views = base.parents[0]['score_views']
        representations = sorted({v.get('notation_representation','standard') for v in views})
        overrides = {k:components[k] for k in ('sustain_notation',) if k in components}
        # A single-page extracted part has its own full first heading. Do not
        # remove identifiers on later pages, changing rosters, TAB or SATB.
        if (len(score.parts)>1 and score.ensemble_context is None
                and 'labels' in presentation.get('decisions', {})
                and representations == ['standard']
                and all(v.get('part_index') and v['page_count']==1 for v in views)
                and 'part_label_display' not in music['views'].get('page_layout', {})
                and not any('part_label_display' in r['components'] for r in current['overrides'])):
            from score_data_generator.notation.document_presentation import PartLabelDisplay, LABEL_POLICY
            overrides['part_label_display'] = PartLabelDisplay(LABEL_POLICY,'full','none').as_mapping()
            presentation['part_label_override'] = deepcopy(overrides['part_label_display'])
        if overrides:
            music['views']['page_components'] = {'policy_id':current['policy_id'], 'overrides':[
                *current['overrides'], *[{'notation_representation':r,
                    'components':deepcopy(overrides)} for r in representations]]}
    if type(resolved.presentation) is dict and 'tab_presentation' in resolved.presentation:
        from score_data_generator.notation.view_page_components import add_tab_selection
        if original is not None:
            options = original.get('presentation')
            if type(options) is not dict or 'tab_presentation' not in options:
                presentation['default_tab_presentation'] = presentation['explicit_locks'].pop('tab_presentation')
        request['families'][0]['music'] = add_tab_selection(
            request['families'][0]['music'], resolved.presentation['tab_presentation'])
    # Only an omitted/auto document target may use inferred source pressure.
    # A supplied candidate map is the sole partition authority.
    rebalanced = False
    page_estimate = None
    primary_pages = resolved.primary_pages
    ceiling = next((r['selected'] for r in resolved.choices
                    if r['field'] == 'max_pages_per_parent' and r['origin'] == 'physical_document'
                    and r.get('constraint') == 'auto_ceiling'), None)
    physical = _document_budgets(base, request, ceiling)
    if candidates is None and original is not None and original.get('primary_pages', 'auto') == 'auto':
        from .page_target import adaptive_ensemble_target, adaptive_piano_target
        page = base.parents[0]['print_page_layout']
        previous = page['document_context']['candidates']
        target = None
        if not base.parents[0].get('score_views'):
            ensemble = score.family == 'ensemble_score_bounded'
            if ensemble:
                readings = presentation.get('staff_readings', {}).get('clefs', {})
                target = adaptive_ensemble_target(score, page, primary_pages, physical, readings=readings)
            else:
                target = adaptive_piano_target(score, page, primary_pages, physical)
        if target is None:
            preferred = pressure_candidates(score, previous)
        else:
            page_estimate, preferred = target
            primary_pages = page_estimate['primary_pages']
        adjusted = {'full_score': preferred} if preferred != previous or page_estimate else {}
        for view in base.parents[0].get('score_views', ()):
            if view['view_id'] in (sibling_pages or {}):
                continue
            rows = view_pressure_candidates(score, view)
            if rows != view['page_layout']['document_context']['candidates']:
                adjusted[view['view_id']] = rows
        if adjusted:
            candidates = adjusted
            rebalanced = True
    # Presentation disabled is a common source-only request. Reuse just this
    # call's validated plan when the concrete input bytes did not change.
    same_request = canonical_json_bytes(request) == canonical_json_bytes(resolved.request)
    projected=source_plan if same_request else compile_generation_plan(binding,request)
    expected_id = base.parents[0]['score_id']
    if 'piano_display' in components:
        from score_data_generator.notation.piano_display import display_source_identity
        expected_id = display_source_identity(expected_id, components['piano_display'])
        if (projected.parents[0]['composition']['music_content_key'] !=
                base.parents[0]['composition']['music_content_key']):
            raise ValueError('AUTOMATIC_MUSIC_DISPLAY_CHANGED_MUSIC')
    if (expected_id, base.parents[0]['seed']) != (projected.parents[0]['score_id'],projected.parents[0]['seed']):
        raise ValueError('AUTOMATIC_MUSIC_PRESENTATION_CHANGED_MUSICAL_IDENTITY')
    plan=base if same_request and not rebalanced else fixed_music_reflow(
        projected,primary_pages,sibling_pages=sibling_pages,candidates=candidates)
    for row in resolved.choices:
        if (row['field'] == 'max_pages_per_parent' and row['origin'] == 'physical_document'
                and plan.content['budgets']['max_pages_per_parent'] != row['selected']
                and not (row.get('constraint') == 'auto_ceiling'
                         and plan.content['budgets']['max_pages_per_parent'] <= physical['max_pages_per_parent'])):
            raise ValueError('AUTOMATIC_PHYSICAL_PAGE_LIMIT')
    report=resolved.as_mapping()|dict(presentation_receipt=presentation,
        concrete_request=request,music_source_semantic_sha256=score.semantic_sha256,
        plan_id=plan.plan_id,native_observation='NOT_RUN',distribution='NOT_COMPUTED')
    if page_estimate is not None:
        report.update(primary_pages=primary_pages, page_pressure=page_estimate)
        report['choices'] = tuple(
            {**row, 'selected':primary_pages, 'authority':(
                'post-composition adaptive ensemble pressure' if ensemble
                else 'post-composition adaptive piano pressure')}
            if row['field']=='primary_pages' and (
                row.get('scope')=='public_request' or row.get('origin')=='estimated_document')
            else row for row in report['choices'])
    return plan,report
