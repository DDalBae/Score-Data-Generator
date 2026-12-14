"""Check real boundary attacks, held leaves and arrivals from package bytes.

No composer, event materializer, original RUN or native renderer is imported.
"""
from fractions import Fraction
from .composition_strategy import require,q


def tonal_context_at(actual, measure):
    """Reconstruct active tonal values from the package's selected chronology."""
    context=actual['selection'].get('tonal_context') or {}
    result=(actual.get('concert_fifths',0),context.get('mode','major'),context.get('minor_policy','natural'))
    for row in context.get('key_changes',()):
        if row['measure_index']>measure:break
        result=(row['concert_fifths'],row['mode'],row['minor_policy'])
    return result


def _require_degree_spelling(note, concert_reference, part, code):
    """Independent diatonic/transposition check, not producer spelling replay."""
    displacement = note['sounding_midi'] - concert_reference[0]
    require(displacement % 12 == 0, code)
    diatonic = concert_reference[1] + 7*(displacement//12) - part['transposition_diatonic']
    step, octave = 'cdefgab'[diatonic % 7], diatonic//7
    written = note['sounding_midi'] - part['transposition_semitones']
    natural = 12*(octave+1) + (0,2,4,5,7,9,11)[diatonic % 7]
    require(note['written_pitch'] == dict(step=step, octave=octave, alter=written-natural), code)


def _boundary_voice_mode(source, voice_id, measure):
    """Resolve copy ownership from declared players, not producer receipts."""
    context=source.get('ensemble_context')
    if context is None:return 'independent',None
    from score_data_generator.notation.ensemble_context import player_for,subgroup_state
    selected=context['selection']; voices=source['voices']
    voice=next(v for v in voices if v['voice_id']==voice_id)
    player=player_for(selected,voice['part_id'])
    members=[v for v in voices if v['part_id']==voice['part_id']]
    if player['subgroups']:
        state=subgroup_state(selected,player['player_id'],measure)
        subgroup=player['subgroups'][members.index(voice)]
        if subgroup not in state['active_subgroups']:return 'inactive',None
        if state['mode'] in ('unis','tutti') and voice!=members[0]:
            return 'unison',members[0]['voice_id']
    for window in selected['unison_windows']:
        if window['follower_part_id']==voice['part_id'] and window['start_measure']<=measure<=window['end_measure']:
            return 'unison',next(v['voice_id'] for v in voices if v['part_id']==window['leader_part_id'])
    return 'independent',None


def validate_boundary_source(source, *, surface_ids=()):
    actual=source['composition_strategy']; rows=actual.get('boundaries',())
    harmonies=actual.get('harmonic_intervals',())
    if not harmonies:
        require(not rows and not source.get('harmonies'),'STRATEGY_UNSELECTED_BOUNDARY_AUTHORITY')
        return set(),set(surface_ids)
    from score_data_generator.notation.tonal_grammar import scale_spell,diatonic_recipe,FUNCTIONS,TRANSITIONS
    from score_data_generator.notation.structured_harmony import BASE_DEGREES
    voice_ids={v['voice_id'] for v in source['voices']}
    owner_rows={(r['left_section'],r['right_section'],r['voice_id']):r for r in rows}
    require(len(owner_rows)==len(rows),'STRATEGY_BOUNDARY_OWNER_UNIQUE')
    by={(e['voice_id'],e['measure_index'],q(e['onset'])):e for e in source['events']}
    ties=set();nonchord=set(surface_ids)
    for row in rows:
        if row['voice_id'] not in voice_ids:continue
        modes=[_boundary_voice_mode(source,row['voice_id'],m) for m in (row['preparation_measure'],row['measure_index'])]
        copied=row.get('source_voice_id')
        if copied is None:
            require(all(mode=='independent' for mode,_ in modes),'STRATEGY_BOUNDARY_INDEPENDENT_OWNER')
        else:
            require(all((mode,owner)==('unison',copied) for mode,owner in modes),'STRATEGY_BOUNDARY_COPY_OWNER')
            original=owner_rows.get((row['left_section'],row['right_section'],copied))
            values=('preparation_measure','preparation_onset','measure_index','unit','kind',
                'preparation_pitch','arrival_pitch','resolution_pitch','expected_arrival_pitch_class',
                'preparation_pitch_class','resolution_step','concert_fifths','mode','minor_policy')
            require(original is not None and all(row[k]==original[k] for k in values),
                'STRATEGY_BOUNDARY_COPY_VALUES')
        context_bar=row['preparation_measure'] if row['left_authority']=='functional' else row['measure_index']
        fifths,mode,minor=tonal_context_at(actual,context_bar)
        tonic=(4*fifths+(5 if mode=='minor' else 0))%7
        scale=[scale_spell(28+tonic+i,fifths,mode,'harmonic' if mode=='minor' else minor)[0]%12 for i in range(7)]
        require((row['concert_fifths'],row['mode'],row['minor_policy'])==(fifths,mode,minor),
            'STRATEGY_BOUNDARY_TONAL_AUTHORITY')
        keys=((row['preparation_measure'],q(row['preparation_onset'])),(row['measure_index'],Fraction(0)),
            (row['measure_index'],q(row['unit'])))
        events=[by.get((row['voice_id'],bar,onset)) for bar,onset in keys]
        require(all(e is not None and len(e['notes'])==1 and q(e['duration'])==q(row['unit']) for e in events),
            'STRATEGY_BOUNDARY_ACTUAL_EVENT')
        a,b,c=events;notes=[e['notes'][0] for e in events];pitches=[n['sounding_midi'] for n in notes]
        require(pitches==[row['preparation_pitch'],row['arrival_pitch'],row['resolution_pitch']],
            'STRATEGY_BOUNDARY_ACTUAL_PITCH')
        require(row['preparation_measure']+1==row['measure_index']
            and q(a['onset'])+q(a['duration'])==q(source['measures'][a['measure_index']-1]['duration']),
            'STRATEGY_BOUNDARY_CONTIGUOUS_TIME')
        voice=next(v for v in source['voices'] if v['voice_id']==row['voice_id'])
        part=next(p for p in source['parts'] if p['part_id']==voice['part_id'])
        require(row['part_id']==part['part_id'] and row['instrument_id']==part['instrument_id'],
            'STRATEGY_BOUNDARY_RESOURCE_OWNER')
        state=max((s for s in source['state_timeline'] if s['staff_id']==voice['semantic_staff_id']
            and (s['measure_index'],q(s['onset']))<=(row['measure_index'],Fraction(0))),
            key=lambda s:(s['measure_index'],q(s['onset'])))
        require((state['meter_count'],state['meter_unit'],state['beat_groups'])==
            (row['meter_count'],row['meter_unit'],row['beat_groups'])
            and (state['concert_key_fifths'],state['key_mode'],state['minor_policy'])==tonal_context_at(actual,row['measure_index']),
            'STRATEGY_BOUNDARY_ACTIVE_STATE')
        if row['kind']=='leading_resolution':
            step=(scale[0]-scale[6])%12
            require(pitches[0]%12==scale[6] and pitches[1]==pitches[0]+step
                and pitches[2]==pitches[1] and pitches[1]%12==scale[0], 'STRATEGY_LEADING_RESOLUTION')
        elif row['kind']=='prepared_seventh_resolution':
            step=-((scale[3]-scale[2])%12)
            require(pitches[0]==pitches[1] and pitches[2]==pitches[1]+step
                and pitches[0]%12==scale[3] and pitches[2]%12==scale[2]
                and notes[0]['written_pitch']==notes[1]['written_pitch'], 'STRATEGY_PREPARED_RESOLUTION')
            ties.add((notes[0]['note_id'],notes[1]['note_id']));nonchord.add(notes[1]['note_id'])
        else:raise ValueError('STRATEGY_BOUNDARY_KIND')
        if mode == 'minor':
            # Infer degree letters independently from the selected tonal
            # tendency, then transpose both chromatic and diatonic distance.
            offsets = (6,7,7) if row['kind']=='leading_resolution' else (3,3,2)
            for note, offset in zip(notes, offsets, strict=True):
                reference = scale_spell(28+tonic+offset,fifths,mode,'harmonic')
                _require_degree_spelling(note,reference,part,'STRATEGY_BOUNDARY_DIATONIC_SPELLING')
        require(row['resolution_step']==step and row['preparation_pitch_class']==pitches[0]%12,
            'STRATEGY_BOUNDARY_DISPLACEMENT_UNIT')
        require(row['expected_arrival_pitch_class']==pitches[2]%12,'STRATEGY_BOUNDARY_ARRIVAL')
    # Harmony is declared only in functional sections. Its basic typed Harmony
    # objects retain real durations and source spelling even with display OFF.
    emitted=source.get('harmonies',())
    require(len(emitted)==len(harmonies),'STRATEGY_FUNCTIONAL_HARMONY_COUNT')
    for h,e in zip(harmonies,emitted,strict=True):
        fifths,mode,minor=tonal_context_at(actual,h['measure_index'])
        tonic=(4*fifths+(5 if mode=='minor' else 0))%7
        require((h['concert_fifths'],h['mode'],h['minor_policy'])==(fifths,mode,minor), 'STRATEGY_FUNCTIONAL_ACTIVE_KEY')
        recipe,alter=diatonic_recipe(h['degree'],fifths=fifths,mode=mode,minor=minor,seventh=h['quality'].endswith('7'))
        root=scale_spell(28+tonic+h['degree']-1,fifths,mode,minor)
        pcs=[(root[0]+alter+n)%12 for _,n in BASE_DEGREES[recipe['quality']]]
        require(h['function']==FUNCTIONS[h['degree']] and h['pitch_classes']==pcs
            and (h['root_step'],h['root_alter'],h['quality'])==('cdefgab'[root[1]%7],root[2]+alter,recipe['quality']),
            'STRATEGY_FUNCTIONAL_RECIPE')
        require(e['anchor']['measure_index']==h['measure_index'] and q(e['anchor']['onset'])==q(h['onset'])
            and q(e['duration'])==q(h['duration']) and e['root_step']==h['root_step']
            and e['root_alter']==h['root_alter'] and e['quality']==h['quality']
            and e['display'] is (source['family'] == 'lead_sheet'
                and source['composition']['resolved_presentation']['harmony_display'] is True),
            'STRATEGY_FUNCTIONAL_HARMONY_BINDING')
        owned_notes=[(event,n) for event in source['events'] if event['measure_index']==h['measure_index']
            and q(event['onset']) < q(h['onset'])+q(h['duration'])
            and q(h['onset']) < q(event['onset'])+q(event['duration']) for n in event['notes']
            if n.get('sound_kind','pitched')=='pitched' and n['note_id'] not in nonchord]
        notes=[n for _,n in owned_notes]
        require(notes and all(n['sounding_midi']%12 in pcs for n in notes),'STRATEGY_ACTUAL_FUNCTIONAL_TONES')
        if mode == 'minor':
            for event,note in owned_notes:
                degree,interval=next((degree,interval) for degree,interval in BASE_DEGREES[recipe['quality']]
                    if (root[0]+alter+interval)%12 == note['sounding_midi']%12)
                voice=next(v for v in source['voices'] if v['voice_id']==event['voice_id'])
                part=next(p for p in source['parts'] if p['part_id']==voice['part_id'])
                _require_degree_spelling(note,(root[0]+alter+interval,root[1]+degree-1),part,
                    'STRATEGY_FUNCTIONAL_DIATONIC_SPELLING')
    for section in actual['sections']:
        if section.get('pitch_authority')!='functional':continue
        for bar in range(section['start_measure'],section['end_measure']+1):
            local=[h for h in harmonies if h['measure_index']==bar]
            at=Fraction(0)
            for h in local:
                require(q(h['onset'])==at and q(h['duration'])>0,'STRATEGY_HARMONIC_INTERVAL_PARTITION')
                at+=q(h['duration'])
            require(at==q(source['measures'][bar-1]['duration']),'STRATEGY_HARMONIC_INTERVAL_CLOSURE')
    for a,b in zip(harmonies,harmonies[1:]):
        if a['section_id']==b['section_id']:
            require(b['degree'] in TRANSITIONS[a['degree']],'STRATEGY_FUNCTIONAL_EDGE')
    return ties,nonchord
