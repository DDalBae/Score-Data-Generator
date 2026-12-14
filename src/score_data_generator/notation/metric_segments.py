"""Exact declared meter segments inside a notated container.

Changes carry the segment lengths. Containers not explicitly split use one
complete bar of the last active meter; no hidden spacer time is introduced.
"""
from fractions import Fraction
from .meter_timeline import MetricMeasure

POLICY = 'segmented-meter-timeline-v1'


class SegmentedMetricMeasure(MetricMeasure):
    @property
    def metric_phase(self):
        # Each declared segment starts at phase zero. This is not an anacrusis.
        return Fraction(0)


def selected(value):
    if value is None:return False
    if type(value) is dict:
        return value.get('policy_id') == POLICY or selected(value.get('meter_timeline')) or selected(
            value.get('grammar',value.get('grammar_plan',{}).get('policy')))
    return getattr(value,'policy_id',None)==POLICY or selected(getattr(value,'meter_timeline',None))


def require(condition, reason):
    if not condition: raise ValueError('METRIC_SEGMENT_'+reason)


def rational(value):
    require(type(value) is list and len(value)==2 and all(type(x) is int and abs(x)<=2**20 for x in value)
        and value[1]>0, 'RATIONAL')
    result=Fraction(*value)
    require([result.numerator,result.denominator]==value and result.denominator<=2**20,'CANONICAL_RATIONAL')
    return result


def normalize(value, *, initial_meter=None, initial_groups=None, measure_count=None):
    from .meter_timeline import normalize_groups
    require(type(value) is dict and set(value)=={'policy_id','changes'} and value['policy_id']==POLICY
        and type(value['changes']) is list and 2<=len(value['changes'])<=32, 'POLICY')
    if measure_count is not None:require(type(measure_count) is int and 4<=measure_count<=32,'CONTAINER_COUNT')
    if initial_meter is not None:normalize_groups(initial_meter,initial_groups)
    rows, previous, cursor = [], None, Fraction(0)
    active = tuple(initial_meter) if initial_meter is not None else None
    for row in value['changes']:
        require(type(row) is dict and set(row)=={'measure_index','meter','beat_groups','onset','duration'},'FIELDS')
        number=row['measure_index']
        require(type(number) is int and 1<=number<=(measure_count or 32),'INDEX')
        normalize_groups(row['meter'],row['beat_groups'])
        start,duration=rational(row['onset']),rational(row['duration'])
        require(duration>0 and duration<=Fraction(*row['meter']),'DURATION')
        if previous is None or number!=previous:
            require((previous is None or previous<number) and start==0,'ORDER_OR_INITIAL_SEGMENT')
            if active is not None:require(tuple(row['meter'])==active,'CONTAINER_ENTRY_METER')
            cursor=Fraction(0)
        require(start==cursor,'GAP_OR_OVERLAP')
        cursor+=duration
        require(cursor<=2 and cursor.denominator<=2**20,'CONTAINER_CAP')
        rows.append({**row,'meter':list(row['meter']),'beat_groups':list(row['beat_groups'])})
        previous,active=number,tuple(row['meter'])
    require(any(a['measure_index']==b['measure_index'] and a['meter']!=b['meter'] for a,b in zip(rows,rows[1:])),
        'ACTUAL_MIDBAR_CHANGE_REQUIRED')
    return {'policy_id':POLICY,'changes':rows}


def metrics(value, initial_meter, initial_groups, measure_count, *, pickup_duration=None):
    from .meter_timeline import MetricMeasure, group_intervals
    value=normalize(value,initial_meter=initial_meter,initial_groups=initial_groups,measure_count=measure_count)
    meter,groups=tuple(initial_meter),tuple(initial_groups)
    if pickup_duration is not None:
        require(type(pickup_duration) is Fraction and 0<pickup_duration<Fraction(*meter)
            and all(c['measure_index']!=1 for c in value['changes']),'PICKUP_AUTHORITY')
    rows,prefix=[],Fraction(0)
    for number in range(1,measure_count+1):
        selected_rows=[c for c in value['changes'] if c['measure_index']==number]
        first_meter,first_groups=meter,groups
        segments=selected_rows or [{'onset':[0,1],'duration':[meter[0],meter[1]],
            'meter':list(meter),'beat_groups':list(groups)}]
        intervals=[];duration=Fraction(0)
        for segment in segments:
            meter,groups=tuple(segment['meter']),tuple(segment['beat_groups'])
            start=Fraction(*segment['onset']); length=Fraction(*segment['duration'])
            intervals.extend((start+a,start+min(b,length)) for a,b in group_intervals(meter,groups) if a<length)
            duration=start+length
        if number==1 and pickup_duration is not None:
            phase=duration-pickup_duration
            intervals=[(max(a,phase)-phase,b-phase) for a,b in intervals if b>phase]
            duration=pickup_duration
            rows.append(MetricMeasure(number,first_meter,first_groups,duration,prefix,tuple(intervals)))
        else:
            rows.append(SegmentedMetricMeasure(number,first_meter,first_groups,duration,prefix,tuple(intervals)))
        prefix+=duration
    return tuple(rows)


def changes(value, initial_meter, initial_groups):
    """Only changed state axes get a carrier; duration declarations remain source."""
    if type(value) is not dict:
        from score_data_generator.core.wire import json_value
        value=json_value(value)
    current=tuple(initial_meter),tuple(initial_groups)
    result=[]
    for row in value['changes']:
        state=tuple(row['meter']),tuple(row['beat_groups'])
        if state!=current:
            result.append(row)
            current=state
    return result


def require_duration(score, measure):
    """Core validators never allow irregular bars by kind alone."""
    policy=score.musical.grammar_plan.policy if score.musical and score.musical.grammar_plan else None
    require(selected(policy),'EXPLICIT_CONTEXT_REQUIRED')
    from score_data_generator.core.wire import json_value
    first=next(s for s in score.state_timeline if s.measure_index==1 and s.onset==0)
    context=metrics(json_value(policy.meter_timeline),(first.meter_count,first.meter_unit),first.beat_groups,len(score.measures),
        pickup_duration=policy.pickup_duration)
    row=context[measure.number-1]
    require(measure.duration==row.duration and measure.nominal_duration==row.nominal_duration,'SOURCE_CONTAINER_DURATION')
    return row


def carriers(score, event):
    """Inline state, one printed carrier per staff with exact layer anchors."""
    from .state_display import changed_axes, previous_state
    voices = [v.voice_id for v in score.voices if v.semantic_staff_id==event.semantic_staff_id]
    for state in score.state_timeline:
        if not (state.onset and state.staff_id==event.semantic_staff_id
                and (state.measure_index,state.onset)==(event.measure_index,event.onset)):
            continue
        axes=changed_axes(previous_state(score,state),state)
        for axis in ('clef','meter'):
            if axis in axes:
                yield state,axis,state.state_id+'_'+axis+'_'+event.voice_id,event.voice_id==voices[0]
