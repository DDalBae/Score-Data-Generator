"""Actual tonal lanes and arrivals, without a composer or saved PASS authority."""
from fractions import Fraction
from .contract import require
from .grouped_graph import _ratio
from .grammar_plan import _active
from score_data_generator.notation.tonal_grammar import (
    CADENTIAL_MOTIONS,selected,harmonic_context,melody_domains,melody_edge,tone_map,reserve_nonchords)
from score_data_generator.notation.voicing import pitch


def _sampled_melody_path(rows, domains, value, voice_id, *, varied):
    """Reconstruct the addressed draw from independently recovered music rows."""
    from score_data_generator.notation.selection_law import mode_for,laws_for,REVISION
    from score_data_generator.notation.path_sampling import sample_paths
    from score_data_generator.notation.musical_variety import transition,GRAPH_LIMITS
    mode=mode_for(value)
    require(mode is not None,'TONAL_SAMPLING_SELECTION_REQUIRED')
    seed=value['policy']['root_seed']
    laws=laws_for(mode,seed,['melody',voice_id],
        [row.get('development_section',row['harmony']['section_ref']) for row in rows])
    def advance(previous,option,index):
        current=domains[index][option];row=rows[index]
        before=rows[index-1] if index else None
        if varied:
            return transition(previous,current,before,row)
        cost=melody_edge(previous[0] if previous else None,current,before,row,
            previous[1] if previous else None)
        if cost is None:return None
        # Independently retain the approach only when future obligations need it.
        retain=value['theory'].get('policy_id')!='advanced-contextual-tonal-grammar-v1' or row.get('nonchord') in (
            'passing','neighbor','appoggiatura','escape')
        state=current,previous[0] if previous and retain else None
        return state,cost
    return sample_paths(tuple(tuple(range(len(domain))) for domain in domains),(),advance,
        law=laws[0],layer_laws=laws,address=[REVISION,seed,'melody_path',voice_id],limits=GRAPH_LIMITS)


def _sampled_melody_receipt(rows, domains, value, voice_id, *, varied):
    """Reuse only this reader's exact calculation within a fresh operation.

    This is not a producer receipt or an external validation result. Each caller
    still reconstructs actual source rows/domains and compares every observed
    pitch. A fresh package operation computes the path independently again.
    """
    from score_data_generator.contracts.json_codec import canonical_json_bytes
    from score_data_generator.notation.path_sampling import ALGORITHM, ARITHMETIC_REVISION, result_mapping
    from .validation_session import operation_computation_result
    def snapshot_value(value):
        # Reader inputs are plain musical rows, never typed Score objects.
        # Encode their exact rational times without importing the producer codec.
        if isinstance(value,Fraction):
            return dict(numerator=value.numerator,denominator=value.denominator)
        if type(value) in (tuple,list):return [snapshot_value(v) for v in value]
        if type(value) is dict:
            require(all(type(k) is str for k in value),'TONAL_SAMPLING_SNAPSHOT_KEY')
            return {k:snapshot_value(v) for k,v in value.items()}
        require(value is None or type(value) in (str,bool,int,float),'TONAL_SAMPLING_SNAPSHOT_TYPE')
        return value
    def inputs():
        return snapshot_value(dict(rows=rows,domains=domains,value=value,
            voice_id=voice_id,varied=varied))
    snapshot=inputs()
    frozen=canonical_json_bytes(snapshot)
    def compute():
        actual=rows.copy()
        material=None
        phrases=[]
        if varied:
            from score_data_generator.notation.long_motion import reserve_return
            material=reserve_return(actual,domains,value,voice_id)
            from score_data_generator.notation.surface_motion import plan_motion
            phrases=plan_motion(actual,domains,value,voice_id)
        selected=_sampled_melody_path(actual,domains,value,voice_id,varied=varied)
        require(canonical_json_bytes(inputs())==frozen,'TONAL_SAMPLING_INPUT_CHANGED')
        result=result_mapping(selected)
        if material is not None:
            result['material_return']=material
        if phrases:
            result['interior_motions']=phrases
        contact = [(j, row['register_contact']) for j, row in enumerate(actual)
                   if 'register_contact' in row]
        if contact:
            result['contact_lanes'] = contact
        return result
    result,_=operation_computation_result('dataset.tonal_grammar.melody_path',
        ALGORITHM+':'+ARITHMETIC_REVISION,snapshot,compute)
    require(canonical_json_bytes(inputs())==frozen,'TONAL_SAMPLING_INPUT_CHANGED')
    return result


def _return_edge(local, tied, material, rhythm):
    """Verify fresh pitches and rhythmic transformations against actual events."""
    size = len(material['steps']) + 1
    require(3 <= size <= 5 and material['direction'] in (-1, 1), 'TONAL_RETURN_LENGTH')
    reverse = material.get('pitch_order') == 'retrograde'
    require('pitch_order' not in material or reverse and 'side' in material,
            'TONAL_RETURN_PITCH_ORDER')
    windows=[]
    for role,direction in (('statement',1),('answer',material['direction'])):
        start=material[role]
        events=local[start:start+size]
        require(start>=0 and len(events)==size and all(e['measure_index']==material[role+'_bar']
                and e['voice_id']==material['voice_id'] for e in events)
                and all(len(e['notes'])==1 and e['notes'][0]['note_id'] not in tied for e in events),
                'TONAL_RETURN_FRESH_ATTACKS')
        notes=[e['notes'][0]['sounding_midi'] for e in events]
        times=[_ratio(e['onset']) for e in events]
        if reverse and role == 'answer':
            notes = notes[::-1]
        require([b-a for a,b in zip(notes,notes[1:])]==[direction*d for d in material['steps']],
                'TONAL_RETURN_SOUNDING_INTERVALS')
        windows.append((events[0]['measure_index'],[b-a for a,b in zip(times,times[1:])],
                        [e['event_id'] for e in events]))
    (m,gaps,statement),(n,returns,answer)=windows
    require(len(set(statement + answer)) == 2 * size, 'TONAL_RETURN_EVENT_IDENTITY')
    require(n-m>=4 and min(*gaps,*returns)>0, 'TONAL_RETURN_ONSET_RELATION')
    observed = dict(statement_events=statement,answer_events=answer,steps=material['steps'],
                    direction=material['direction'])
    if reverse:
        observed['pitch_order'] = 'retrograde'
    if rhythm == 'displaced':
        # Both endpoints stay fixed relative to the first attack. Measure
        # the signed displacement independently from each side of the cell.
        delta = returns[0] - gaps[0]
        shift = [delta.numerator, delta.denominator]
        require(size == 3 and returns != gaps[::-1] and delta == gaps[1] - returns[1]
                and abs(delta) in (Fraction(1,32), Fraction(1,16), Fraction(1,8))
                and material.get('middle_shift') == shift, 'TONAL_RETURN_ONSET_RELATION')
        return dict(observed, time_scale=[1,1], middle_shift=shift)
    require(rhythm in ('forward','retrograde') and 'middle_shift' not in material, 'TONAL_RETURN_RHYTHM')
    if rhythm == 'retrograde':
        gaps = gaps[::-1]
    a,c=gaps[0],returns[0]
    require(all(a*y==c*x for x,y in zip(gaps,returns,strict=True)),
            'TONAL_RETURN_ONSET_RELATION')
    return dict(observed,time_scale=[(c/a).numerator,(c/a).denominator])


def _observed_return(local, relations, material):
    tied={note for r in relations if r['kind']=='tie' for note in r['note_ids'][1:]}
    primary = _return_edge(local, tied, material, 'forward')
    if 'connected' in material:
        extension = material['connected']
        side = extension['side']
        require(side in ('before', 'after') and extension['voice_id'] == material['voice_id'],
                'TONAL_RETURN_CONNECTION_OWNER')
        extra = _return_edge(local, tied, extension, extension['rhythm'])
        # The bridge is a slice of the exact original notes, even when a
        # simultaneous player has identical pitches and the same rhythm.
        anchor = primary['statement_events' if side == 'before' else 'answer_events']
        fragment = extra['answer_events' if side == 'before' else 'statement_events']
        require(any(anchor[i:i + len(fragment)] == fragment for i in range(len(anchor))),
                'TONAL_RETURN_CONNECTED_ATTACKS')
        primary['connected'] = dict(extra, side=side, rhythm=extension['rhythm'])
    return primary


def melody(source,voice):
    from score_data_generator.notation.guitar_realization import selected as guitar_events
    if guitar_events((source.get('tablature') or {}).get('harmony_chart',{}).get('policy')):
        from .guitar_surface import validate_realization_tonal
        return validate_realization_tonal(source,voice)
    from score_data_generator.notation.guitar_surface import selected as surface_selected
    if surface_selected((source.get('tablature') or {}).get('harmony_chart', {}).get('policy')):
        from .guitar_surface import validate_tonal
        return validate_tonal(source, voice)
    from .sectional_form import _v2_motives,validate_v2_voice_roles
    from score_data_generator.notation.register_plan import window_for
    value=source['score_variation'];theory=value['theory']
    from score_data_generator.notation.musical_variety import selected as varied_selected, prepare_rows, transition, GRAPH_LIMITS
    varied=varied_selected(value)
    form=source['grammar_plan']['policy']['section_form']
    validate_v2_voice_roles(source,form)
    motives=_v2_motives(form)
    contexts=harmonic_context(theory,source['harmonies'],source['structured_harmony']['policy'],selection=value)
    part=next(p for p in source['parts'] if p['part_id']==voice['part_id'])
    local=sorted((e for e in source['events'] if e['voice_id']==voice['voice_id'] and e['notes']),
        key=lambda e:(e['measure_index'],_ratio(e['onset'])))
    rows=[];observed=[];ordinals={}
    from score_data_generator.notation.role_motion import selected as role_selected
    role_context=role_selected(value)
    if role_context:
        from .harmonics import validate_harmonics
        validate_harmonics(source)
    starts={};cursor=Fraction(0)
    for m in source['measures']:starts[m['number']]=cursor;cursor+=_ratio(m['duration'])
    for event in local:
        require(len(event['notes'])==1 and event['kind']=='note','TONAL_MELODY_SINGLE_LANE')
        at=_ratio(event['onset']);bar=event['measure_index']
        state=_active(source['state_timeline'],voice['semantic_staff_id'],bar,at)
        window=window_for(source['register_plan'],voice['voice_id'],bar)
        h=max((h for h in source['harmonies'] if h['anchor']['measure_index']==bar and _ratio(h['anchor']['onset'])<=at),key=lambda h:_ratio(h['anchor']['onset']))
        section=next(s for s in value['sections'] if s['start_measure']<=bar<s['start_measure']+s['measure_count'])
        ordinal=ordinals.get(section['section_id'],0);ordinals[section['section_id']]=ordinal+1
        motive=motives[section['section_id'],voice['voice_id']]
        tonic=(4*state['concert_key_fifths']+(5 if state['key_mode']=='minor' else 0))%7
        rows.append(dict(onset=at,duration=_ratio(event['duration']),harmony=contexts[h['harmony_id']],
            time=starts[bar]+at,state=state,
            low=window['sounding_min'],high=window['sounding_max'],center=window['center_midi']+part['transposition_semitones'],
            target=tonic+motive[ordinal%len(motive)]))
        if value.get('development'):
            rows[-1].update(development_section=section['section_id'],
                motive_delta=motive[ordinal%len(motive)]-motive[(ordinal-1)%len(motive)] if ordinal else None)
        if varied:rows[-1].update(variety_motive=motive,variety_tonic=tonic)
        note=event['notes'][0];wp=note['written_pitch']
        dia=7*wp['octave']+'cdefgab'.index(wp['step'])+part['transposition_diatonic']
        natural=pitch('cdefgab'[dia%7],dia//7,0)
        from score_data_generator.notation.harmonics import mapping_offset
        base=note['sounding_midi']-(mapping_offset(source,note['note_id']) if role_context else 0)
        require(pitch(wp['step'],wp['octave'],wp['alter'])[0]+part['transposition_semitones']==base,
            'TONAL_WRITTEN_SOUNDING_BINDING')
        observed.append((base,dia,base-natural[0]))
    require(rows,'TONAL_MELODY_REQUIRED')
    if theory['style']=='strict-four-part-v1':
        # S is a joint decision lane. Its selected path belongs to the complete
        # independent four-lane reconstruction, not a frozen RH graph.
        from .constrained_voicing import validate as validate_joint
        return dict(status='ACTUAL_STRICT_SOPRANO_JOINTLY_VERIFIED',joint=validate_joint(source))
    if varied and value.get('kind')=='grouped' and source.get('voicing'):
        from score_data_generator.notation.accompaniment_patterns import BLOCK_CARRIERS, reserve_chord_room
        intervals = (source.get('polyphony') or {}).get('interval_patterns', ())
        blocks = []
        carriers = {v['voice_id'] for v in source['voices'] if v['role']=='broken_chord'}
        for event in source['events']:
            if event['voice_id'] not in carriers or len(event['notes'])<2:
                continue
            m, t = event['measure_index'], _ratio(event['onset'])
            if any(i['measure_index']==m and i['pattern'] in BLOCK_CARRIERS
                   and _ratio(i['onset'])<=t<_ratio(i['onset'])+_ratio(i['duration']) for i in intervals):
                blocks.append((event['voice_id'], m, t, t+_ratio(event['duration']), None))
        from score_data_generator.notation.musical_variety import texture_order
        events_by_id = {e['event_id']:e for e in source['events']}
        for group in source['voicing'].get('texture_groups', ()):
            v, m = group['voice_id'], group['measure_index']
            members = [events_by_id[e] for e in group['event_ids']]
            if v not in carriers:
                continue
            slots=source['voicing']['policy']['slots']
            slot=next(r for r in slots if r['voice_id']==v)
            order=texture_order(value,v,m,len(slot['occurrences']),len(members),
                durations=tuple(_ratio(e['duration']) for e in members),start=_ratio(group['onset']))
            for event,lane in zip(members,order,strict=True):
                t=_ratio(event['onset'])
                blocks.append((v, m, t, t+_ratio(event['duration']),lane))
        reserve_chord_room(rows, value, source['register_plan'], source['voicing']['policy'],
                           source['structured_harmony']['policy'], blocks, contexts)
    if source['register_plan'].get('joint_context'):
        from score_data_generator.notation.register_feasibility import reserve_bass_room
        reserve_bass_room(rows, source['register_plan'], value, source['structured_harmony']['policy'], contexts,
                          ((p['voice_id'], p['end_measure']) for p in source['grammar_plan']['phrases']
                           if p['cadence'] != 'continuation'),
                          {m['number']: _ratio(m['duration']) for m in source['measures']})
    if varied:prepare_rows(rows,value,voice['voice_id'])
    reserve_nonchords(rows,value,value['meter'],voice['voice_id'])
    domains=melody_domains(rows,theory)
    table={(): (0,())};checks=states=0
    limits=GRAPH_LIMITS if varied else (1024,64,65536,8388608)
    require(len(domains)<=limits[0],'TONAL_MELODY_LAYER_BOUND')
    from score_data_generator.notation.selection_law import mode_for
    sampling=None
    if mode_for(value) is not None:
        sampling=_sampled_melody_receipt(rows,domains,value,voice['voice_id'],varied=varied)
        path=sampling['path'];checks=sampling['checked_transitions']
    else:
        # Independent exhaustive Bellman recurrence, no production optimizer import.
        for index,domain in enumerate(domains):
            after={}
            for previous,(cost,path) in table.items():
                for option,current in enumerate(domain):
                    checks+=1;require(checks<=limits[3],'TONAL_TRANSITION_BOUND')
                    edge=melody_edge(previous[0] if previous else None,current,rows[index-1] if index else None,rows[index],
                        previous[1] if previous else None)
                    if edge is None:continue
                    proposed=cost+edge,path+(option,)
                    retain=theory['policy_id']!='advanced-contextual-tonal-grammar-v1' or rows[index].get('nonchord') in (
                        'passing','neighbor','appoggiatura','escape')
                    state=current,previous[0] if previous and retain else None
                    if varied:
                        actual=transition(previous,current,rows[index-1] if index else None,rows[index])
                        if actual is None:continue
                        state,edge=actual
                        proposed=cost+edge,path+(option,)
                    if state not in after or proposed<after[state]:after[state]=proposed
            states+=len(after)
            require(after and len(after)<=limits[1] and states<=limits[2],'TONAL_MELODY_FINITE_GRAPH')
            table=after
        _,path=min(table.values())
    expected=[domain[index] for domain,index in zip(domains,path,strict=True)]
    try:
        require(observed==expected,'TONAL_ACTUAL_MELODY_SAMPLED_PATH' if sampling is not None else 'TONAL_ACTUAL_MELODY_OPTIMUM')
    except ValueError as error:
        # Preserve the guard and its public error code. The first actual
        # mismatch explains a failed immutable input without another compile.
        import json
        from score_data_generator.contracts.typed_wire import rational
        index=next(i for i,(actual,wanted) in enumerate(zip(observed,expected,strict=True))
            if actual!=wanted)
        error.add_note(json.dumps(dict(voice_id=voice['voice_id'],
            event_id=local[index]['event_id'],index=index,actual=observed[index],
            expected=expected[index],context=rows[index]),default=rational,sort_keys=True,separators=(',',':')))
        raise
    witnesses=[]
    for c in theory['cadences']:
        before=[e for e,r in zip(local,rows) if r['harmony']['harmony_ref']==c['from_harmony']]
        after=[e for e,r in zip(local,rows) if r['harmony']['harmony_ref']==c['to_harmony']]
        require(before and after,'TONAL_CADENCE_BOTH_INTERVAL_ATTACKS')
        witnesses.append(dict(rule_id=c['kind'],voice_id=voice['voice_id'],
            from_event=before[-1]['event_id'],to_event=after[0]['event_id'],arrival_event=after[-1]['event_id']))
    nonchords=[dict(kind=r['nonchord'],event_ids=[e['event_id'] for e in local[i-1:i+2]],
        note_ids=[e['notes'][0]['note_id'] for e in local[i-1:i+2]],
        times=[dict(numerator=x['time'].numerator,denominator=x['time'].denominator) for x in rows[i-1:i+2]])
        for i,r in enumerate(rows) if r.get('nonchord')]
    for witness in nonchords:
        if witness['kind'] in ('suspension','retardation','pedal'):
            ties=[r for r in source['relations'] if r['kind']=='tie'
                and r['event_ids']==witness['event_ids'][:2] and r['note_ids']==witness['note_ids'][:2]
                and r['voice_id']==voice['voice_id']]
            require(len(ties)==1,'TONAL_SUSPENSION_PREPARED_TIE_REQUIRED')
            witness['preparation_tie_id']=ties[0]['relation_id']
            if witness['kind']=='pedal':
                release=[r for r in source['relations'] if r['kind']=='tie'
                    and r['event_ids']==witness['event_ids'][1:] and r['note_ids']==witness['note_ids'][1:]
                    and r['voice_id']==voice['voice_id']]
                require(len(release)==1,'TONAL_PEDAL_HOLD_TO_RELEASE_TIE_REQUIRED')
                witness['release_tie_id']=release[0]['relation_id']
    requested=set(value['policy'].get('sampling',{}).get('advanced_harmony',{}).get('nonchords',()))
    require(requested<={w['kind'] for w in nonchords},'ADVANCED_NONCHORD_REALIZATIONS_REQUIRED')
    result={'status':'ACTUAL_MELODY_RECONSTRUCTED','cadences':witnesses,'nonchords':nonchords,'checked_transitions':checks}
    if sampling is not None:
        departures = []
        for j, row in enumerate(rows):
            if not row.get('reply_departure'):
                continue
            distance = observed[j][0] - observed[j-1][0]
            require(1 <= abs(distance) <= 7, 'TONAL_REPLY_DEPARTURE')
            departures.append(dict(step=distance, events=[e['event_id'] for e in local[j-1:j+1]]))
        if departures:
            result['reply_departures'] = departures
        if 'contact_lanes' in sampling:
            contacts = []
            for j, upper in sampling.pop('contact_lanes'):
                require(observed[j][0] <= upper, 'TONAL_REGISTER_CONTACT')
                contacts.append(dict(event_id=local[j]['event_id'], sounding_ceiling=upper))
            result['contact_lanes'] = contacts
        if 'material_return' in sampling:
            result['material_return']=_observed_return(local,source['relations'],sampling.pop('material_return'))
        if 'interior_motions' in sampling:
            movements=[]
            for phrase in sampling.pop('interior_motions'):
                j,kind = phrase['center'],phrase['motion']
                if kind in ('rise', 'fall'):
                    left, right = local[j-1:j+1]
                    distance = observed[j][0]-observed[j-1][0]
                    sign = 1 if kind == 'rise' else -1
                    require(1 <= sign*distance <= 7 and
                            rows[j-1]['time']+rows[j-1]['duration'] == rows[j]['time'] and
                            rows[j-1]['harmony']['harmony_ref'] == rows[j]['harmony']['harmony_ref'],
                            'TONAL_ANCHOR_MOTION')
                    movements.append(dict(motion=kind, steps=[distance],
                                          events=[left['event_id'], right['event_id']]))
                    continue
                steps = [observed[k][0]-observed[k-1][0] for k in (j,j+1)]
                require(all(1<=abs(step)<=7 for step,name in zip(steps,('leave','approach'),strict=True)
                            if name==kind or kind=='both'),'TONAL_MOTION_INTERVAL')
                movements.append(dict(motion=kind,steps=steps,
                    events=[e['event_id'] for e in local[j-1:j+2]]))
            result['interior_motions']=movements
        result['sampling']=sampling
    return result


def _cadence_arrivals(rows, cadences):
    """Bind each claim to neighbouring realized harmony rows in score order."""
    edges = {(a['harmony_ref'], b['harmony_ref']): (a,b) for a,b in zip(rows,rows[1:])}
    for goal in cadences:
        edge = edges.get((goal['from_harmony'],goal['to_harmony']))
        require(edge is not None,'TONAL_CADENCE_ADJACENT_HARMONIES')
        a,b = edge
        kind = goal['kind'].removeprefix('modal_')
        require((a['degree'], b['degree']) in CADENTIAL_MOTIONS.get(kind, ()),
                'TONAL_CADENCE_ROOT_MOTION')
        yield goal, b


def validate(source):
    if not selected(source.get('score_variation')):return None
    result=[melody(source,v) for v in source['voices'] if v['role']=='melody']
    require(result,'TONAL_ACTUAL_MELODY_REQUIRED')
    contexts=harmonic_context(source['score_variation']['theory'],source['harmonies'],source['structured_harmony']['policy'],selection=source['score_variation'])
    selection = source['score_variation']
    if (selection['policy']['sampling'].get('variety') or {}).get('form_scope') == 'outline':
        _check_outline_end(selection['theory'])
    basses={v['voice_id']:v for v in source['voices'] if v['role']=='bass'}
    bass_witness=[]
    for goal,h in _cadence_arrivals(tuple(contexts.values()), source['score_variation']['theory']['cadences']):
        for voice in basses:
            attacks=[e for e in source['events'] if e['voice_id']==voice and e['measure_index']==h['measure_index']
                and _ratio(e['onset'])==Fraction(*h['onset']) and e['notes']]
            require(len(attacks)==1 and len(attacks[0]['notes'])==1,'TONAL_CADENCE_BASS_ARRIVAL')
            note=attacks[0]['notes'][0]
            require(note['sounding_midi']%12==pitch(h['root_step'],4,h['root_alter'])[0]%12,
                'TONAL_CADENCE_ROOT_BASS')
            bass_witness.append({'kind':goal['kind'],'event_id':attacks[0]['event_id'],'note_id':note['note_id']})
    return dict(status='ACTUAL_TONAL_SOURCE_VERIFIED',melody=result,bass_cadences=bass_witness,
        bass_scope='OBSERVED' if basses else 'NO_BASS_VOICE_SELECTED')


def _check_outline_end(theory):
    """Check the last edge in score order, independently of the list of goals."""
    rows = theory['intervals']
    require(len(rows) >= 2, 'TONAL_OUTLINE_CLOSE')
    a,b = rows[-2:]
    closing = [c for c in theory['cadences'] if c['to_harmony'] == b['harmony_ref']]
    require(len(closing) == 1 and closing[0]['from_harmony'] == a['harmony_ref']
            and closing[0]['section_ref'] == b['section_ref']
            and closing[0]['kind'] in ('PAC','IAC','plagal') and b['degree'] == 1
            and (a['degree'], b['degree']) in CADENTIAL_MOTIONS[closing[0]['kind']],
            'TONAL_OUTLINE_CLOSE')
