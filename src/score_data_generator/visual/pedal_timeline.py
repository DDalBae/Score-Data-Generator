"""Actual native timestamp spans and qualified change-notch ownership."""
from .geometry import envelope_for_shapes
from .semantic_join import source_id
from score_data_generator.core.wire import json_value
from score_data_generator.mei.grouped import time_stamp
from score_data_generator.notation.pedal_policy import intervals, AXES, POLICY_V2, printed_measures


def pedal_fragments(index,score,engraving,page_no,owner):
    timeline=getattr(getattr(score,"musical",None),"pedal_timeline",None)
    if timeline is None or timeline.part_id not in {p.part_id for p in score.parts}:return []
    from score_data_generator.rendering.pedal_notch import validate_pedal_notches,RECEIPT
    validate_pedal_notches(index,score)
    from score_data_generator.notation.score_display import staff_numbers
    staff=staff_numbers(score.as_mapping())[timeline.staff_id]
    page_measures={n for s in engraving["systems"] if s["page_number"]==page_no for n in s["measure_numbers"]}
    rows=[]
    for start,end in intervals(timeline):
        touches=bool(page_measures.intersection(printed_measures(start.anchor,end.anchor,timeline.policy_id)))
        fragments=[]
        for node in index.source_instances(start.control_id):
            if "pedal" not in node.get("class","").split() or index.hidden[node]:continue
            attrs=(node.get("data-dir"),node.get("data-form"),node.get("data-staff"),node.get("data-tstamp"),node.get("data-tstamp2"))
            expected=("bounce" if start.action=="change" else "down","line",str(staff),time_stamp(start.anchor,score),
                f"{end.anchor.measure_index-start.anchor.measure_index}m+{time_stamp(end.anchor,score)}")
            if attrs!=expected:raise ValueError("REPEDAL_NATIVE_TIMESTAMP_BINDING")
            if timeline.policy_id==POLICY_V2 and node.get("data-vgrp")!=str(33+10*AXES.index(start.axis)):
                raise ValueError("PEDAL_AXES_NATIVE_LANE_BINDING")
            shapes=index.descendant_shapes(node)
            if not shapes:raise ValueError("REPEDAL_NATIVE_LINE_MISSING")
            contains=start.action=="change" and "spanning" not in node.get("class","").split()
            notch=[s.shape_number for s in shapes if s.element.get("data-omr-pedal-notch-shape")=="true"]
            if bool(notch)!=contains or bool(node.get(RECEIPT))!=contains:raise ValueError("REPEDAL_NATIVE_CHANGE_NOTCH_REQUIRED")
            fragments.append({"fragment_id":f"{owner(node)['page_id']}.{start.control_id}.fragment_{len(fragments):03d}",
                "fragment_index":len(fragments),"source_svg_id":start.control_id,**owner(node),
                "semantic_staff_id":timeline.staff_id,"display_staff_id":timeline.staff_id,"voice_id":None,
                "geometry":envelope_for_shapes(index,shapes),"shape_numbers":[s.shape_number for s in shapes],
                "contains_change":contains,"notch_shape_numbers":notch})
        if touches!=bool(fragments):raise ValueError("REPEDAL_NATIVE_PAGE_FRAGMENT_MEMBERSHIP")
        if fragments:rows.append({"relation_id":start.control_id,"kind":"pedal","value":"time_change_span",
            "event_ids":[],"note_ids":[],"start_event_id":None,"end_event_id":None,
            "start_anchor":json_value(start.anchor),"end_anchor":json_value(end.anchor),
            "start_action":start.action,"end_action":end.action,"semantic_staff_id":timeline.staff_id,"voice_id":None,
            **({"pedal_axis":start.axis,"start_state":start.state,"end_state":end.state} if timeline.policy_id==POLICY_V2 else {}),
            "fragments":fragments,"source_endpoint_validation":"PASSED","actual_symbol_validation":"PASSED"})
    return rows
