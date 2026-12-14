"""Bind prepared cells to the shared guitar surface owner before events."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.wire import json_value
from score_data_generator.notation.guitar_surface import allocate


def prepare(intent, policy, voices, parts, measures, states, harmonies, schedule,
        register_plan, controlled, structural):
    from score_data_generator.core.tablature import setups_for_intent
    from score_data_generator.notation.guitar_chart import realization_cells
    from .constrained_voicing import _written
    rows=[]; spans=[]
    for span in schedule:
        local=[h for h in harmonies if h.anchor.measure_index==span.measure_index]
        cells=realization_cells(span.cells,local,span.start)
        spans.append(replace(span,cells=cells))
        cursor=span.start
        for cell in cells:
            for i,d in enumerate(cell.durations):
                rows.append(dict(voice_id=span.voice_id,measure_index=span.measure_index,
                    onset=cursor,duration=d.effective,kind='rest' if i in cell.rest_indices else 'chord'))
                cursor+=d.effective
        if cursor != span.start+span.duration:
            raise ValueError('GUITAR_SURFACE_PREPARED_TIME_BINDING')
    source=dict(parts=json_value(parts),voices=json_value(voices),measures=json_value(measures),
        state_timeline=json_value(states),harmonies=json_value(harmonies),events=rows,
        score_variation=controlled,register_plan=register_plan,
        structured_harmony=dict(policy=intent['harmony']),grammar_plan=dict(policy=json_value(policy)),
        tablature=dict(setups=json_value(setups_for_intent(intent))))
    allocated,witnesses=allocate(source,intent['tablature']['harmony_chart'],structural)
    pitches={k:tuple(_written(p,parts[0]) for p in v['pitches']) for k,v in allocated.items()}
    tied={(w['voice_id'],w['from_measure']):_written(w['held'],parts[0]) for w in witnesses}
    return tuple(spans),pitches,tied