"""Bind existing exact rhythm spans to the shared guitar event planner."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.wire import json_value


def prepare(intent, policy, seed, voices, parts, measures, states, harmonies,
        schedule, register_plan, controlled, structural, phrase_plan, phrases):
    from score_data_generator.core.tablature import setups_for_intent
    from score_data_generator.notation.guitar_chart import realization_cells
    from score_data_generator.notation.guitar_realization import plan
    from score_data_generator.notation.guitar_surface import selected, allocate, joint_selected, joint_structural_path
    rows=[]; spans=[]; counts={}
    voice_plans={v.voice_id:v for v in phrase_plan.voices}
    for span in schedule:
        if span.measure_index in voice_plans[span.voice_id].rest_measures:
            continue
        local=[h for h in harmonies if h.anchor.measure_index==span.measure_index]
        cells=realization_cells(span.cells,local,span.start)
        ordinal,cell_index=counts.get(span.voice_id,(0,0))
        if not span.start:cell_index=0
        spans.append(replace(span,cells=cells,ordinal_before=ordinal,cell_index_before=cell_index))
        cursor=span.start
        for cell in cells:
            for i,d in enumerate(cell.durations):
                rows.append(dict(voice_id=span.voice_id,measure_index=span.measure_index,
                    onset=cursor,duration=d.effective,kind='rest' if i in cell.rest_indices else 'note'))
                cursor+=d.effective;ordinal+=1
            cell_index+=1
        counts[span.voice_id]=(ordinal,cell_index)
        if cursor!=span.start+span.duration:
            raise ValueError('GUITAR_REALIZATION_PREPARED_TIME_BINDING')
    source=dict(seed=seed,parts=json_value(parts),voices=json_value(voices),measures=json_value(measures),
        state_timeline=json_value(states),harmonies=json_value(harmonies),events=rows,
        score_variation=controlled,register_plan=register_plan,
        structured_harmony=dict(policy=intent['harmony']),
        phrase_plan=json_value(phrase_plan),
        grammar_plan=dict(policy=json_value(policy),phrases=json_value(phrases)),
        tablature=dict(setups=json_value(setups_for_intent(intent))))
    selection=intent['tablature']['harmony_chart']
    if joint_selected(selection):
        from score_data_generator.notation.guitar_surface import _structural_cost
        path=tuple(structural[h.harmony_id] for h in harmonies)
        path,_,_=joint_structural_path(source,selection,path,_structural_cost(path))
        structural={h.harmony_id:v for h,v in zip(harmonies,path,strict=True)}
    surface=None;surface_pitches={};tied=None
    if selected(selection):
        from .constrained_voicing import _written
        surface,witnesses=allocate(source,selection,structural)
        surface_pitches={k:tuple(_written(p,parts[0]) for p in v['pitches']) for k,v in surface.items()}
        tied={(w['voice_id'],w['from_measure']):_written(w['held'],parts[0]) for w in witnesses}
    planned=plan(source,selection,structural,surface=surface)
    return tuple(spans),planned,surface_pitches,tied,structural
