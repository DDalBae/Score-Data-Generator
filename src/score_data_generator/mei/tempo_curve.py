"""Native text anchors for source-owned tempo transitions; no copied rates."""
from score_data_generator.notation.document_presentation import curve_selected,curve_presentation,page
from .grouped import time_stamp


def curve_controls(measure,score,number,node,*,engraving=None,source=None):
    if not curve_selected(score):return
    source=score.as_mapping() if source is None else source
    curve_presentation(source,page(engraving))
    controls={control.control_id:control for control in score.time_controls if control.kind=='tempo'}
    from score_data_generator.notation.score_display import staff_numbers
    staves=staff_numbers(source)
    for row in source['tempo_timeline']['ramps']:
        start,end=controls[row['start_control_id']],controls[row['end_control_id']]
        if start.anchor.measure_index!=number:continue
        if start.text.strip()==row['marking']:raise ValueError('TEMPO_CURVE_DUPLICATE_POINT_WORD')
        node(measure,'dir',row['transition_id'],{'tstamp':time_stamp(start.anchor,score),
            'staff':staves[start.anchor.staff_id],'place':'above','type':'tempo-curve',
            'corresp':'#'+start.control_id+' #'+end.control_id,'vo':'4vu'},row['marking'])
