"""Compile the selected time/recipe catalog through the existing chord owner."""
from dataclasses import replace
from fractions import Fraction
from score_data_generator.core.grammar import GrammarHarmony
from score_data_generator.core.time_controls import TimeAnchor
from score_data_generator.notation.harmony_timeline import validate_partition
from .tonality import tonic_step, spelled_scale_pitch
from .structured_harmony import from_recipe


def harmonies(identity, intent, staves, measures, states):
    from .planned_grammar import _state
    value = validate_partition(intent['harmony'], {m.number:m.duration for m in measures})
    rows, decisions = [], []
    for event in value['events']:
        number=event['measure_index']; onset=Fraction(*event['onset'])
        state=_state(states,staves[0].staff_id,number,onset)
        degree=event['root_degree']-1
        root=spelled_scale_pitch(28+tonic_step(state.concert_key_fifths,state.key_mode)+degree,
            state.concert_key_fifths,state.key_mode,state.minor_policy,ascending=True)
        root=replace(root,alter=root.alter+event['root_alter'])
        if not -2<=root.alter<=2:raise ValueError('HARMONY_TIMELINE_ROOT_SPELLING')
        recipe=value['symbols'][event['recipe_ref']]
        row=from_recipe(f"harm_{identity}_{event['event_id']}",
            TimeAnchor(number,onset,staves[0].part_id,staves[0].staff_id),Fraction(*event['duration']),
            root.step,root.alter,recipe,value,slash=False,
            bass_degree=event['bass']['degree'] if event['bass'] else None)
        rows.append(row)
        decisions.append(GrammarHarmony(row.harmony_id,degree,
            'tonic' if degree==0 else 'dominant' if degree==4 else 'predominant' if degree in {1,3} else 'continuation'))
    return tuple(rows),tuple(decisions)
