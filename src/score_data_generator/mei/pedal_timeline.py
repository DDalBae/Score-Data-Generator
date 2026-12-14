"""MEI5 timestamp pedal intervals; native bounce alone has no V notch."""
from .grouped import time_stamp
from score_data_generator.notation.pedal_policy import AXES, axis_actions


def pedal_time_controls(measure, score, number, node):
    timeline = getattr(getattr(score,"musical",None),"pedal_timeline",None)
    if timeline is None or timeline.part_id not in {p.part_id for p in score.parts}:
        return
    from score_data_generator.notation.score_display import staff_numbers
    staff = staff_numbers(score.as_mapping())[timeline.staff_id]
    for i,action in enumerate(timeline.actions):
        if action.anchor.measure_index != number:
            continue
        axis = getattr(action, "axis", "sustain")
        same = axis_actions(timeline, axis)
        position = same.index(action)
        attrs={"dir":"bounce" if action.action=="change" else action.action,
            "tstamp":time_stamp(action.anchor,score),"staff":staff,"place":"below","form":"line","vgrp":33 + 10 * AXES.index(axis)}
        if action.action != "up" and position+1<len(same):
            end=same[position+1].anchor
            attrs["tstamp2"]=f"{end.measure_index-number}m+{time_stamp(end,score)}"
        node(measure,"pedal",action.control_id,attrs)
