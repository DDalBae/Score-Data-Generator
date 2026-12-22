"""Independent advanced harmony joins to actual notes, bass and lane endpoints."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio
from .grammar_plan import _active
from score_data_generator.notation.advanced_tonality import selected,recipe,upper_degrees,tendency
from score_data_generator.notation.tonal_grammar import harmonic_context,tone_map,scale_spell
from score_data_generator.notation.voicing import pitch


def validate(source):
    variation=source.get('score_variation')
    if not selected(variation):return None
    if source.get('view_projection') is not None:
        return dict(status='PROJECTED_ADVANCED_PLAN_BOUND_TO_ORIGINAL_SOURCE')
    theory=variation['theory']; hp=source['structured_harmony']['policy']
    contexts=harmonic_context(theory,source['harmonies'],hp,selection=variation)
    voices={v['voice_id']:v for v in source['voices']}
    parts={p['part_id']:p for p in source['parts']}
    witnesses=[]
    for row,h,declared in zip(theory['intervals'],source['harmonies'],hp['events'],strict=True):
        if 'advanced' not in row:continue
        state=_active(source['state_timeline'],h['anchor']['staff_id'],row['measure_index'],Fraction(*row['onset']))
        r,alter,bass_degree=recipe(row,fifths=state['concert_key_fifths'],mode=state['key_mode'],minor=state['minor_policy'])
        from score_data_generator.notation.structured_harmony import normalize_recipe
        require(normalize_recipe(r,policy_id=hp['policy_id'])==hp['symbols'][declared['recipe_ref']],
            'ADVANCED_EXACT_RECIPE')
        tonic=(4*state['concert_key_fifths']+(5 if state['key_mode']=='minor' else 0))%7
        nominal=scale_spell(28+tonic+row['degree']-1,state['concert_key_fifths'],state['key_mode'],state['minor_policy'])
        require((h['root_step'],h['root_alter'])==('cdefgab'[nominal[1]%7],nominal[2]+alter)
            and declared['bass']['degree']==bass_degree,'ADVANCED_ROOT_INVERSION_AUTHORITY')
        following=next((c for c in contexts.values() if c['harmony_ref']==row['advanced']['target_harmony']),None)
        require(following is not None and following['degree']==row['advanced']['target_degree'],
            'ADVANCED_TARGET_FUNCTION')
        onset=Fraction(*row['onset']); end=onset+Fraction(*row['duration'])
        events=[e for e in source['events'] if e['measure_index']==row['measure_index']
            and onset<=_ratio(e['onset'])<end and e['notes']]
        heard=set(); owners=[]
        for e in events:
            part=parts[voices[e['voice_id']]['part_id']]
            for n in e['notes']:
                w=n['written_pitch'];dia=7*w['octave']+'cdefgab'.index(w['step'])+part['transposition_diatonic']
                natural=pitch('cdefgab'[dia%7],dia//7,0)
                require(n['sounding_midi']==pitch(w['step'],w['octave'],w['alter'])[0]+part['transposition_semitones'],
                    'ADVANCED_WRITTEN_SOUNDING')
                heard.add((dia%7,n['sounding_midi']-natural[0]));owners.append(n['note_id'])
        context=contexts[h['harmony_id']];tones=tone_map(context)
        required=set(upper_degrees(row,r))|{bass_degree}
        if row['advanced']['kind']=='augmented_dominant7':required.add(7)
        essential={p for p,d in tones.items() if d in required}
        require(essential<=heard,'ADVANCED_DEFINING_TONES_ACTUALLY_SOUND')
        if bass_degree!=1:
            actual=[e for e in events if voices[e['voice_id']]['role']=='bass' and _ratio(e['onset'])==onset]
            require(actual and all((n['sounding_midi']%12)==pitch(h['bass_step'],4,h['bass_alter'])[0]%12
                for e in actual for n in e['notes']),'ADVANCED_ACTUAL_INVERSION_BASS')
        witnesses.append(dict(rule_id=row['advanced']['kind'],harmony_id=h['harmony_id'],
            target_harmony_id=following['harmony_id'],note_ids=owners,required_spelled_tones=sorted(essential)))
    requested=set(variation['policy']['sampling']['advanced_harmony']['productions'])
    realized={w['rule_id'] for w in witnesses}
    require(requested<=realized,'ADVANCED_VOCABULARY_REALIZATION')
    modulation=theory.get('modulation')
    extras=realized-requested
    allowed=({'borrowed_iv'} if modulation and modulation['kind']=='chromatic_pivot' else
        {'german_aug6'} if modulation and modulation['kind']=='enharmonic_dominant_augmented_sixth' else set())
    require(extras<=allowed,'ADVANCED_UNDECLARED_SONORITY')
    arrivals=[]
    for h in contexts.values():
        if not h.get('tendency_arrival'):continue
        onset=Fraction(*h['onset']);end=onset+_ratio(h['duration']);heard=set();owners=[]
        for e in source['events']:
            if e['measure_index']!=h['measure_index'] or not onset<=_ratio(e['onset'])<end:continue
            part=parts[voices[e['voice_id']]['part_id']]
            for n in e['notes']:
                w=n['written_pitch'];dia=7*w['octave']+'cdefgab'.index(w['step'])+part['transposition_diatonic']
                natural=pitch('cdefgab'[dia%7],dia//7,0)
                heard.add((dia%7,n['sounding_midi']-natural[0]));owners.append(n['note_id'])
        tones=tone_map(h);required={1,3,7 if 7 in tones.values() else 5}
        require({p for p,d in tones.items() if d in required}<=heard,'ADVANCED_TENDENCY_ARRIVAL_COMPLETE_SONORITY')
        arrivals.append(dict(harmony_id=h['harmony_id'],from_kind=h['tendency_arrival'],
            required_degrees=sorted(required),note_ids=owners))
    return dict(status='ACTUAL_ADVANCED_SONORITIES_VERIFIED',witnesses=witnesses,tendency_arrivals=arrivals)


def validate_modulation(source, relation, rows, old, new):
    """Check real key/recipe/attack joins, independently of the automatic planner."""
    from .harmony_timeline import root_in,roman,spelled_tones,NATURAL,POLICY
    from score_data_generator.notation.structured_harmony import recipe_tones
    before,after=(rows[relation[k]] for k in ('before_harmony','after_harmony'))
    kind=relation['kind']; number=relation['key_change_measure']
    def tones(h):
        return dict(recipe_tones(dict(kind=h['harmony_kind'],quality=h['quality'],degrees=h['degrees']),policy_id=POLICY))
    def pcs(h):
        return {(NATURAL['cdefgab'.index(s)]+a)%12 for s,a in spelled_tones(h)}
    if kind=='chromatic_pivot':
        require(old['key_mode']=='major' and new['key_mode']=='major'
            and relation['old_degree']==4 and relation['new_degree']==2
            and relation['old_function']=='iv' and relation['new_function']=='ii'
            and (before['root_step'],before['root_alter'])==root_in(old,4)
            and (after['root_step'],after['root_alter'])==root_in(new,2)
            and tones(before)=={1:0,3:3,5:7},'MODULATION_CHROMATIC_PIVOT_FUNCTION')
    elif kind=='enharmonic_dominant_augmented_sixth':
        root,alter=root_in(new,6)
        # Lowered sixth is measured against the parallel major scale, once.
        require(old['key_mode']==new['key_mode']=='major'
            and relation['old_degree']==5 and relation['new_degree']==6
            and relation['old_function']=='V7' and relation['new_function']=='Ger+6'
            and (before['root_step'],before['root_alter'])==root_in(old,5)
            and (after['root_step'],after['root_alter'])==(root,alter-1)
            and tones(before)=={1:0,3:4,5:7,7:10}
            and tones(after)=={1:0,3:4,5:7,13:22},'MODULATION_DOMINANT_AUGMENTED_SIXTH_FUNCTION')
    else:
        for h,state,degree,function in ((before,old,relation['old_degree'],relation['old_function']),
                (after,new,relation['new_degree'],relation['new_function'])):
            require((h['root_step'],h['root_alter'])==root_in(state,degree)
                and function==roman(h,degree),'MODULATION_FUNCTION_AND_ROOT')
    if kind in ('common_chord_pivot','chromatic_pivot'):
        require(before is after,'MODULATION_PIVOT_SINGLE_EVENT')
        if selected(source.get('score_variation')):
            # A later V7-I elsewhere in the same key cannot attest the
            # selected pivot. Reconstruct adjacency from actual anchor time.
            ordered = sorted(rows, key=lambda ref: (rows[ref]['anchor']['measure_index'],
                                                    _ratio(rows[ref]['anchor']['onset'])))
            index = ordered.index(relation['before_harmony'])
            start = rows[relation['cadence'][0]]['anchor']
            require(before['anchor']['measure_index'] == number-1
                    and start['measure_index'] == number and _ratio(start['onset']) == 0
                    and ordered[index+1:index+3] == relation['cadence'],
                    'MODULATION_PIVOT_DESTINATION_CONNECTION')
        if kind=='common_chord_pivot':
            for state in (old,new):
                require(set(spelled_tones(before))<={root_in(state,d) for d in range(1,8)},
                    'MODULATION_PIVOT_SHARED_SPELLING')
        else:
            require(set(spelled_tones(after))<={root_in(new,d) for d in range(1,8)},
                'MODULATION_CHROMATIC_PIVOT_DESTINATION_SPELLING')
    else:
        require(after['anchor']['measure_index']==number and _ratio(after['anchor']['onset'])==0
            and before is not after,'MODULATION_REARTICULATION_BOUNDARY')
        if kind.startswith('enharmonic_'):
            require(pcs(before)==pcs(after) and len(pcs(before))==4
                and spelled_tones(before)!=spelled_tones(after),'MODULATION_ENHARMONIC_SPELLING')
        if kind=='enharmonic_diminished_seventh':
            require(all(tones(h)=={1:0,3:3,5:6,7:9} for h in (before,after)),
                'MODULATION_DIM7_REINTERPRETATION')
            following=min((h for h in rows.values() if (h['anchor']['measure_index'],_ratio(h['anchor']['onset']))>
                (after['anchor']['measure_index'],_ratio(after['anchor']['onset']))),
                key=lambda h:(h['anchor']['measure_index'],_ratio(h['anchor']['onset'])))
            require((following['root_step'],following['root_alter'])==root_in(new,1)
                and following['quality']=='minor','MODULATION_DIM7_IMMEDIATE_TONIC_RESOLUTION')
        if kind=='direct':
            require(relation['old_degree']==relation['new_degree']==1
                and old['key_mode']=='major' and new['key_mode']=='minor'
                and before['quality']=='major' and after['quality']=='minor',
                'MODULATION_DIRECT_PARALLEL_FUNCTION')
        incoming={r['event_ids'][-1] for r in source['relations'] if r['kind']=='tie'}
        attacks=[e for e in source['events'] if e['measure_index']==number
            and _ratio(e['onset'])==0 and e['notes']]
        require(attacks and not any(e['event_id'] in incoming for e in attacks),
            'MODULATION_EXPLICIT_REATTACK')
    dominant,tonic=(rows[k] for k in relation['cadence'])
    require(dominant['anchor']['measure_index']>=number
        and (dominant['anchor']['measure_index'],_ratio(dominant['anchor']['onset']))
            <(tonic['anchor']['measure_index'],_ratio(tonic['anchor']['onset']))
        and (dominant['root_step'],dominant['root_alter'])==root_in(new,5)
        and (tonic['root_step'],tonic['root_alter'])==root_in(new,1)
        and dominant['quality']==('major' if kind=='enharmonic_dominant_augmented_sixth' else 'dominant7')
        and tonic['quality']==('minor' if new['key_mode']=='minor' else 'major'),
        'MODULATION_DESTINATION_CADENCE')
