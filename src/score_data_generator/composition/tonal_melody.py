"""Contextual melody allocation inside the existing prepared-cell pipeline."""
from fractions import Fraction
from score_data_generator.core.wire import json_value
from score_data_generator.notation.tonal_grammar import harmonic_context, melody_domains, melody_edge, reserve_nonchords, melody_state


def allocate(controlled, harmony_policy, voices, parts, measures, harmonies, schedule, register_plan, phrases, *, voicing=None, texture=None):
    from .candidate_graph import solve
    from score_data_generator.notation.musical_variety import selected as varied_selected, prepare_rows, transition, GRAPH_LIMITS
    varied=varied_selected(controlled)
    from .constrained_voicing import _written
    from score_data_generator.notation.register_plan import window_for
    context=harmonic_context(controlled['theory'],json_value(harmonies),harmony_policy,selection=controlled)
    starts={};cursor=Fraction(0)
    for m in measures:starts[m.number]=cursor;cursor+=m.duration
    result={}
    for voice in voices:
        if voice.role!='melody':continue
        part=next(p for p in parts if p.part_id==voice.part_id)
        rows=[];ordinals={}
        for span in schedule:
            if span.voice_id!=voice.voice_id:continue
            at=span.start
            window=window_for(register_plan,voice.voice_id,span.measure_index)
            section=next(s for s in controlled['sections'] if s['start_measure']<=span.measure_index<s['start_measure']+s['measure_count'])
            # Transformed motive values already belong to the form owner.
            motive=next(p.motive_degrees for p in phrases if p.voice_id==voice.voice_id and p.start_measure==section['start_measure'])
            for cell in span.cells:
                for j,d in enumerate(cell.durations):
                    if j not in cell.rest_indices:
                        h=max((h for h in harmonies if h.anchor.measure_index==span.measure_index and h.anchor.onset<=at),key=lambda h:h.anchor.onset)
                        pos=ordinals.get(section['section_id'],0);ordinals[section['section_id']]=pos+1
                        tonic=(4*span.state.concert_key_fifths+(5 if span.state.key_mode=='minor' else 0))%7
                        rows.append(dict(key=(voice.voice_id,span.measure_index,at),onset=at,duration=d.effective,
                            time=starts[span.measure_index]+at,state=json_value(span.state),
                            harmony=context[h.harmony_id],low=window['sounding_min'],high=window['sounding_max'],
                            center=window['center_midi']+part.transposition_semitones,target=tonic+motive[pos%len(motive)]))
                        if controlled.get('development'):
                            rows[-1].update(development_section=section['section_id'],
                                motive_delta=motive[pos%len(motive)]-motive[(pos-1)%len(motive)] if pos else None)
                        if varied:rows[-1].update(variety_motive=motive,variety_tonic=tonic)
                    at+=d.effective
        if not rows:raise ValueError('TONAL_MELODY_NO_ATTACKS')
        if varied and getattr(texture, 'planned_textures', False):
            from score_data_generator.notation.accompaniment_patterns import BLOCK_CARRIERS, reserve_chord_room
            blocks = []
            for span in schedule:
                if span.voice_id!=texture.accompaniment_voice:
                    continue
                pattern = texture.pattern_at(span.measure_index,span.start)
                if pattern=='voiced_arpeggio':
                    from .constrained_voicing import _arpeggio_cells
                    carrier=next(v for v in voices if v.voice_id==span.voice_id)
                    slots=voicing['slots'] if voicing else ()
                    slot=next((r for r in slots if r['voice_id']==span.voice_id),None)
                    if not slot:
                        continue
                    _,order,sounding=_arpeggio_cells(texture,span,carrier,len(slot['occurrences']))
                    for lane,(t,length) in zip(order,sounding,strict=True):
                        blocks.append((span.voice_id,span.measure_index,t,t+length,lane))
                    continue
                if pattern not in BLOCK_CARRIERS:
                    continue
                t=span.start
                for cell in span.cells:
                    for j,d in enumerate(cell.durations):
                        if j not in cell.rest_indices:
                            blocks.append((span.voice_id,span.measure_index,t,t+d.effective,None))
                        t+=d.effective
            reserve_chord_room(rows, controlled, register_plan, voicing, harmony_policy, blocks, context)
        if (register_plan or {}).get('joint_context'):
            from score_data_generator.notation.register_feasibility import reserve_bass_room
            reserve_bass_room(rows, register_plan, controlled, harmony_policy, context,
                              ((p.voice_id, p.end_measure) for p in phrases if p.cadence != 'continuation'),
                              {m.number: m.duration for m in measures})
        if varied:prepare_rows(rows,controlled,voice.voice_id)
        reserve_nonchords(rows,controlled,controlled['meter'],voice.voice_id)
        domains=melody_domains(rows,controlled['theory'])
        frontier_index=0
        def advance(state,choice,index):
            nonlocal frontier_index
            frontier_index=index
            current=domains[index][choice]
            before=rows[index-1] if index else None
            if varied:return transition(state,current,before,rows[index])
            cost=melody_edge(state[0] if state else None,current,before,rows[index],state[1] if state else None)
            return None if cost is None else (melody_state(current,state[0] if state else None,rows[index],controlled['theory']),cost)
        try:
            from score_data_generator.notation.selection_law import mode_for,laws_for,REVISION
            mode=mode_for(controlled)
            layers=tuple(tuple(range(len(d))) for d in domains)
            if mode is None:
                selected=solve(layers,(),advance,**({'limits':GRAPH_LIMITS} if varied else {}))
                path=selected.path
            else:
                from score_data_generator.notation.path_sampling import sample_paths, ALGORITHM, ARITHMETIC_REVISION
                from score_data_generator.dataset.validation_session import operation_computation_result
                seed=controlled['policy']['root_seed']
                laws=laws_for(mode,seed,['melody',voice.voice_id],
                    [r.get('development_section',r['harmony']['section_ref']) for r in rows])
                address=[REVISION,seed,'melody_path',voice.voice_id]
                # A different page split may require another Score. Only
                # this exact producer graph is reusable across those calls.
                snapshot=json_value(dict(rows=rows,domains=domains,controlled=controlled,
                    varied=varied,laws=laws,address=address,limits=GRAPH_LIMITS))
                def sample():
                    if varied:
                        from score_data_generator.notation.long_motion import reserve_return
                        reserve_return(rows,domains,controlled,voice.voice_id)
                        from score_data_generator.notation.surface_motion import plan_motion
                        plan_motion(rows,domains,controlled,voice.voice_id)
                    return list(sample_paths(layers,(),advance,law=laws[0],layer_laws=laws,
                                             address=address,limits=GRAPH_LIMITS).path)
                path,_=operation_computation_result('producer.tonal_melody.path',
                    ALGORITHM+':'+ARITHMETIC_REVISION,snapshot,sample)
        except ValueError as error:
            if str(error)!='CANDIDATE_GRAPH_NO_PATH':raise
            i=frontier_index
            raise ValueError('TONAL_MELODY_NO_PATH',dict(index=i,rows=rows[max(0,i-1):i+1],
                domains=domains[max(0,i-1):i+1])) from error
        for row,domain,index in zip(rows,domains,path,strict=True):
            result[row['key']]=(_written(domain[index],part),)
    return result
