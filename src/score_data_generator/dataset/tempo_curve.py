"""Portable actual tempo IDs and independently reconstructed exact source time.

The selected law interpolates seconds per quarter note. No stored timestamp,
reported PASS, printed number, composer or native playback is an authority.
"""
from fractions import Fraction
import re

from .contract import require

POLICY = 'anchored-tempo-curve-v1'
LAW = 'source-curve-linear-quarter-period-v1'
V2 = 'anchored-tempo-curve-v2'
LAWS = {'linear_quarter_period','smoothstep_quarter_period','linear_quarter_bpm'}
_LEGACY = {'bar-boundary-tempo-v1', 'bar-boundary-tempo-v2'}
_BASE_REQUEST = {'kind', 'text', 'measure_index', 'onset', 'scope', 'part_id',
    'placement', 'bpm', 'beat_unit', 'beat_dots'}


def selected(source):
    return type(source.get('tempo_timeline')) is dict and source['tempo_timeline'].get('policy_id') in {POLICY,V2}


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}', value) is not None


def _fraction(value, *, onset=False, extended=False):
    if type(value) is dict and set(value) == {'numerator', 'denominator'}:
        value = [value['numerator'], value['denominator']]
    require(type(value) in (list, tuple) and len(value) == 2
        and all(type(n) is int for n in value) and value[1] > 0,
        'TEMPO_CURVE_FRACTION')
    result = Fraction(*value)
    require(list(value) == [result.numerator, result.denominator]
        and (not onset or result.denominator <= (2**20 if extended else 96))
        and (not extended or all(abs(v).bit_length() <= 63 for v in value)), 'TEMPO_CURVE_FRACTION_CANONICAL_OR_BOUND')
    return result


def _rate(bpm, beat_unit, beat_dots, *, extended=False):
    require(type(bpm) is int and 40 <= bpm <= 200 and type(beat_unit) is int
        and type(beat_dots) is int and (beat_unit, beat_dots) in ({(u,d) for u in (2,4,8) for d in (0,1)} if extended else {(4,0),(8,0),(4,1)}),
        'TEMPO_CURVE_BPM_OR_BEAT')
    return Fraction(4 * bpm, beat_unit) * (Fraction(3, 2) if beat_dots else 1)


def _policy(value):
    if type(value) is dict and value.get('policy_id') == V2:
        return _policy_v2(value)
    require(type(value) is dict and set(value) == {'policy_id', 'law', 'ramps'}
        and value['policy_id'] == POLICY and value['law'] == LAW
        and type(value['ramps']) is list and len(value['ramps']) <= 2, 'TEMPO_CURVE_POLICY')
    identities = set()
    for row in value['ramps']:
        require(type(row) is dict and set(row) == {
            'transition_id', 'start_control_id', 'end_control_id', 'marking'}
            and _identifier(row['transition_id']) and row['transition_id'] not in identities
            and _identifier(row['start_control_id']) and _identifier(row['end_control_id'])
            and type(row['marking']) is str and row['marking'] in {'rit.', 'accel.'}, 'TEMPO_CURVE_RAMP_FIELDS')
        identities.add(row['transition_id'])
    return value


def _measure_count(count, policy, grammar=None):
    grammar = grammar or {}
    pickup = grammar.get('metric_rhythm', {}).get('policy_id') == 'bounded-rational-rhythm-v1' and grammar.get('meter_timeline', {}).get('policy_id') == 'segmented-meter-timeline-v1' and (grammar.get('pickup_duration') is not None)
    return 9 <= count <= 32 if policy['policy_id'] == V2 and pickup else count in ({8, 16, 32} if policy['policy_id'] == V2 else {8})


def _validate_points(points, durations, policy, *, grammar=None):
    _policy(policy)
    extended = policy["policy_id"] == V2
    require(_measure_count(len(durations), policy, grammar) and all(type(d) is Fraction and d > 0 for d in durations),
        'TEMPO_CURVE_EIGHT_MEASURES')
    require(1 <= len(points) <= (32 if extended else 8), 'TEMPO_CURVE_POINT_COUNT')
    prefix = [Fraction(0)]
    for duration in durations:
        prefix.append(prefix[-1] + duration)
    by_id, ordered, previous = {}, [], Fraction(-1)
    for point in points:
        identity, number = point['control_id'], point['measure_index']
        require(_identifier(identity) and identity not in by_id and type(number) is int
            and 1 <= number <= len(durations), 'TEMPO_CURVE_CONTROL_ID_OR_MEASURE')
        onset = _fraction(point['onset'], onset=True, extended=extended)
        require(0 <= onset < durations[number - 1], 'TEMPO_CURVE_POINT_BOUNDARY')
        position = prefix[number - 1] + onset
        require(position > previous and (ordered or position == 0), 'TEMPO_CURVE_POINT_ORDER_OR_INITIAL')
        rate = _rate(point['bpm'], point['beat_unit'], point['beat_dots'], extended=extended)
        target = point.get('return_to_control_id')
        require(target is None or _identifier(target) and target in by_id
            and by_id[target]['rate'] == rate, 'TEMPO_CURVE_RETURN_RATE_OR_PRIOR_ID')
        if point['text'] == 'a tempo':
            require(target is not None, 'TEMPO_CURVE_A_TEMPO_REFERENCE_REQUIRED')
        current = {**point, 'position': position, 'rate': rate, 'period': Fraction(60, 1) / rate}
        by_id[identity] = current
        ordered.append(current)
        previous = position
    ramps, previous_end = {}, Fraction(-1)
    for ramp in policy['ramps']:
        start, end = ramp['start_control_id'], ramp['end_control_id']
        require(ramp['transition_id'] not in by_id and start in by_id and end in by_id,
            'TEMPO_CURVE_RAMP_CONTROL_MEMBERSHIP')
        index = next(i for i, point in enumerate(ordered) if point['control_id'] == start)
        require(index + 1 < len(ordered) and ordered[index + 1]['control_id'] == end,
            'TEMPO_CURVE_RAMP_ADJACENT_POINTS')
        first, last = by_id[start], by_id[end]
        require(first['position'] >= previous_end and start not in ramps,
            'TEMPO_CURVE_RAMP_ORDER_OR_OVERLAP')
        require(first['rate'] != last['rate'] and ramp['marking'] == (
            'rit.' if first['rate'] > last['rate'] else 'accel.'), 'TEMPO_CURVE_RAMP_DIRECTION_OR_EQUAL')
        ramps[start] = ramp
        previous_end = last['position']
    if extended:
        _validate_metrics(policy, ordered, ramps)
    return ordered, ramps, prefix


def validate_request_controls(controls, durations, policy, *, grammar=None):
    """Canonical request replay; extra expression controls keep their own role."""
    require(type(controls) is list and len(controls) <= (32 if policy.get('policy_id')==V2 else 12), 'TEMPO_CURVE_REQUEST_CONTROLS')
    points = []
    for row in controls:
        tempo = type(row) is dict and row.get('kind') == 'tempo'
        fields = _BASE_REQUEST | ({'control_id', 'return_to_control_id'} if tempo else set())
        require(type(row) is dict and set(row) == fields and row['kind'] in {'tempo', 'expression', 'rehearsal'}
            and type(row['text']) is str and re.fullmatch(r'[A-Za-z0-9 .-]{0,40}', row['text']) is not None,
            'TEMPO_CURVE_REQUEST_FIELDS')
        if tempo:
            require(row['scope'] == 'global' and row['part_id'] is None and row['placement'] == 'above',
                'TEMPO_CURVE_POINT_SCOPE')
            points.append(row)
    _validate_points(points, durations, policy, grammar=grammar)
    return points


def validate_curve_source(source):
    """Actual source/projection owners and values, never a reported receipt."""
    composition = source.get('composition', {})
    require(type(composition) is dict, 'TEMPO_CURVE_STAGE_TYPE')
    resolved = composition.get('resolved_music', {})
    require(type(resolved) is dict, 'TEMPO_CURVE_STAGE_TYPE')
    stages = resolved.get('stages', [])
    require(type(stages) is list and all((type(s) is dict for s in stages)), 'TEMPO_CURVE_STAGE_TYPE')
    curve_stages = [s for s in stages if s.get('algorithm') in {POLICY, V2}]
    if 'tempo_timeline' not in source:
        require(not curve_stages, 'TEMPO_CURVE_SELECTOR_REQUIRED')
        return None
    policy = source['tempo_timeline']
    if type(policy) is dict and type(policy.get('policy_id')) is str and (policy['policy_id'] in _LEGACY):
        require(set(policy) == {'policy_id'} and (not curve_stages), 'TEMPO_CURVE_UNREQUESTED_FIELDS')
        return None
    _policy(policy)
    require(source.get('composition', {}).get('policy_id') == 'composable-music-v1' and source.get('family') in {'piano_grand_staff', 'ensemble_score_bounded'}, 'TEMPO_CURVE_SOURCE_SCOPE')
    tempo_stages = [s for s in stages if s.get('stage_id') == 'tempo_timeline']
    require(len(tempo_stages) == 1 and tempo_stages == curve_stages and (tempo_stages[0].get('owner') == 'notation.tempo_timeline') and (tempo_stages[0].get('requires') == (['frame', 'metric_context'] if 'meter_timeline' in source.get('grammar_plan', {}).get('policy', {}) else ['frame'])) and (tempo_stages[0].get('produces') == ['tempo_intervals']), 'TEMPO_CURVE_SOURCE_STAGE')
    measures = source.get('measures')
    grammar = source.get('grammar_plan', {}).get('policy')
    require(type(measures) is list and _measure_count(len(measures), policy, grammar) and ([m.get('number') for m in measures] == list(range(1, len(measures) + 1))), 'TEMPO_CURVE_EIGHT_MEASURES')
    durations = tuple((_fraction(m['duration']) for m in measures))
    staves, parts, controls = (source.get('staves'), source.get('parts'), source.get('time_controls'))
    require(type(staves) is list and staves and (type(parts) is list) and parts and (type(controls) is list) and all((type(c) is dict for c in controls)), 'TEMPO_CURVE_SOURCE_OWNER')
    staff = min(staves, key=lambda s: s['number'])
    require(staff['part_id'] in {p['part_id'] for p in parts}, 'TEMPO_CURVE_SOURCE_OWNER')
    identities, points = (set(), [])
    for control in controls:
        identity = control.get('control_id')
        require(type(identity) is str and identity and (identity not in identities), 'TEMPO_CURVE_CONTROL_ID_OR_MEASURE')
        identities.add(identity)
        if control.get('kind') != 'tempo':
            require('return_to_control_id' not in control, 'TEMPO_CURVE_NON_TEMPO_RETURN')
            continue
        anchor = control.get('anchor')
        require(type(anchor) is dict and set(anchor) == {'kind', 'measure_index', 'onset', 'part_id', 'staff_id'} and (anchor['kind'] == 'musical_time') and (anchor['staff_id'] == staff['staff_id']) and (anchor['part_id'] == staff['part_id']) and (control.get('scope') == 'global') and (control.get('placement') == 'above'), 'TEMPO_CURVE_SOURCE_OWNER')
        require(type(control.get('text')) is str and 'return_to_control_id' in control, 'TEMPO_CURVE_SOURCE_POINT_FIELDS')
        bpm = control.get('metronome_bpm')
        unit, dots = (control.get('beat_unit'), control.get('beat_dots'))
        _rate(bpm, unit, dots, extended=policy['policy_id'] == V2)
        require(control.get('metronome_quarter_bpm') == (bpm if (unit, dots) == (4, 0) else None) and (control.get('metronome_quarter_bpm') is None or type(control['metronome_quarter_bpm']) is int), 'TEMPO_CURVE_SOURCE_QUARTER_ALIAS')
        if policy['policy_id'] == V2:
            metric = next((r for r in policy['metric_relations'] if r['control_id'] == identity), None)
            require(control.get('timeline_policy') == V2 and control.get('metric_relation') == metric, 'TEMPO_CURVE_V2_CONTROL_BINDING')
        points.append({'control_id': identity, 'kind': 'tempo', 'text': control['text'], 'measure_index': anchor['measure_index'], 'onset': anchor['onset'], 'bpm': bpm, 'beat_unit': unit, 'beat_dots': dots, 'return_to_control_id': control['return_to_control_id']})
    ordered, ramps, prefix = _validate_points(points, durations, policy, grammar=grammar)
    for collection, field in (('events', 'event_id'), ('relations', 'relation_id'), ('notation_controls', 'control_id'), ('state_timeline', 'state_id'), ('measures', 'measure_id'), ('staff_groups', 'group_id'), ('grace_groups', 'group_id')):
        identities.update((row[field] for row in source.get(collection, []) if field in row))
    identities.update((note['note_id'] for event in source.get('events', []) for note in event.get('notes', [])))
    require(not any((ramp['transition_id'] in identities for ramp in policy['ramps'])), 'TEMPO_CURVE_SOURCE_ID_COLLISION')
    if policy['policy_id'] == V2:
        validate_hold_source(source)
    return {'points': ordered, 'ramps': ramps, 'measure_starts': prefix}


def _wire(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def timing_projection(source):
    """Fresh exact synthetic timing, explicitly separate from native playback."""
    checked = validate_curve_source(source)
    require(checked is not None, 'TEMPO_CURVE_EXPLICIT_SELECTION_REQUIRED')
    if source['tempo_timeline']['policy_id']==V2:
        return timing_v2(source,checked)
    points, ramps = checked['points'], checked['ramps']
    elapsed, segments = Fraction(0), []
    for index, point in enumerate(points):
        next_point = points[index + 1] if index + 1 < len(points) else None
        end = next_point['position'] if next_point is not None else checked['measure_starts'][-1]
        ramp = ramps.get(point['control_id'])
        end_period = next_point['period'] if ramp is not None else point['period']
        duration = 4 * (end - point['position']) * (point['period'] + end_period) / 2
        segments.append({'control_id': point['control_id'],
            'transition_id': ramp['transition_id'] if ramp is not None else None,
            'start_quarter': _wire(4 * point['position']), 'end_quarter': _wire(4 * end),
            'start_quarter_period_seconds': _wire(point['period']),
            'end_quarter_period_seconds': _wire(end_period),
            'start_seconds': _wire(elapsed), 'duration_seconds': _wire(duration),
            'end_seconds': _wire(elapsed + duration)})
        elapsed += duration
    return {'policy_id': POLICY, 'law': LAW, 'segments': segments, 'total_seconds': _wire(elapsed)}


def _timestamp(source, measure_index, onset, *, endpoint=False):
    checked = validate_curve_source(source)
    require(checked is not None, 'TEMPO_CURVE_EXPLICIT_SELECTION_REQUIRED')
    require(type(measure_index) is int and 1 <= measure_index <= len(source["measures"]) and type(onset) is Fraction,
        'TEMPO_CURVE_ATTACK_TIME')
    starts = checked['measure_starts']
    duration = starts[measure_index] - starts[measure_index - 1]
    require(0 <= onset < duration or endpoint and onset == duration, 'TEMPO_CURVE_ATTACK_TIME')
    position = starts[measure_index - 1] + onset
    projection = timing_projection(source)
    if source['tempo_timeline']['policy_id']==V2:
        return seconds_v2(projection,4*position)
    segment = next(s for s in reversed(projection['segments']) if _fraction(s['start_quarter']) <= 4 * position)
    u = 4 * position - _fraction(segment['start_quarter'])
    length = _fraction(segment['end_quarter']) - _fraction(segment['start_quarter'])
    first = _fraction(segment['start_quarter_period_seconds'])
    last = _fraction(segment['end_quarter_period_seconds'])
    return _fraction(segment['start_seconds']) + first * u + (last - first) * u * u / (2 * length)


def seconds_at(source, measure_index, onset=Fraction(0)):
    return _timestamp(source, measure_index, onset, endpoint=True)


def duration_between(source, start_measure, start_onset, end_measure, end_onset):
    """Notated interval/tie time is the difference of complete endpoint times."""
    start = _timestamp(source, start_measure, start_onset, endpoint=True)
    end = _timestamp(source, end_measure, end_onset, endpoint=True)
    require(end >= start, 'TEMPO_CURVE_DURATION_ORDER')
    return end - start


def _policy_v2(value):
    require(set(value)=={'policy_id','ramps','metric_relations','fermata_holds'}
        and all(type(value[k]) is list and len(value[k])<=cap for k,cap in
            (('ramps',8),('metric_relations',4),('fermata_holds',4))), 'TEMPO_V2_POLICY')
    ids=set()
    for row in value['ramps']:
        require(type(row) is dict and set(row)=={'transition_id','start_control_id','end_control_id','law','marking'}
            and all(_identifier(row[k]) for k in ('transition_id','start_control_id','end_control_id'))
            and type(row['law']) is str and row['law'] in LAWS
            and row['marking'] in {'rit.','accel.'},'TEMPO_V2_RAMP')
        require(row['transition_id'] not in ids,'TEMPO_ANNOTATION_DUPLICATE_ID'); ids.add(row['transition_id'])
    for row in value['metric_relations']:
        require(type(row) is dict and set(row)=={'relation_id','control_id','old_beat_unit','old_beat_dots','new_beat_unit','new_beat_dots'}
            and _identifier(row['relation_id']) and _identifier(row['control_id']),'TEMPO_METRIC_FIELDS')
        for side in ('old','new'): _rate(60,row[side+'_beat_unit'],row[side+'_beat_dots'],extended=True)
        require(row['relation_id'] not in ids,'TEMPO_ANNOTATION_DUPLICATE_ID');ids.add(row['relation_id'])
    for row in value['fermata_holds']:
        require(type(row) is dict and set(row)=={'hold_id','note_ids','extra_seconds'} and _identifier(row['hold_id'])
            and type(row['note_ids']) is list and 1<=len(row['note_ids'])<=16
            and all(type(n) is str and n for n in row['note_ids'])
            and len(set(row['note_ids']))==len(row['note_ids']),'TEMPO_HOLD_FIELDS')
        require(0<=_fraction(row['extra_seconds'],onset=True,extended=True)<=5
            and row['hold_id'] not in ids,'TEMPO_HOLD_BOUND_OR_ID');ids.add(row['hold_id'])
    return value


def _validate_metrics(policy, points, ramps):
    locations={p['control_id']:i for i,p in enumerate(points)}
    ends={r[k] for r in ramps.values() for k in ('start_control_id','end_control_id')}
    used=set()
    for row in policy['metric_relations']:
        target=row['control_id'];i=locations.get(target,0)
        require(i>0 and target not in ends and target not in used and row['relation_id'] not in locations,
            'TEMPO_METRIC_POSITION_OR_RAMP_ENDPOINT')
        old,new=(_rate(60,row[s+'_beat_unit'],row[s+'_beat_dots'],extended=True)/60 for s in ('old','new'))
        require(points[i]['rate']*old==points[i-1]['rate']*new
            and (points[i]['beat_unit'],points[i]['beat_dots'])==(row['new_beat_unit'],row['new_beat_dots']),
            'TEMPO_METRIC_EQUAL_DURATION_DIRECTION')
        used.add(target)


def validate_hold_source(source):
    policy=source.get('tempo_timeline',{})
    if policy.get('policy_id')!=V2:return []
    _policy_v2(policy)
    starts=[Fraction(0)]
    for m in source['measures']:starts.append(starts[-1]+_fraction(m['duration']))
    leaves={n['note_id']:e for e in source['events'] for n in e.get('notes',[])}
    outgoing={r['note_ids'][0] for r in source.get('relations',[]) if r['kind']=='tie'}
    used=set();positions=set();rows=[]
    for hold in policy['fermata_holds']:
        require(all(n in leaves and n not in used and n not in outgoing for n in hold['note_ids']),
            'TEMPO_HOLD_ENDING_LEAF_REQUIRED')
        events=[leaves[n] for n in hold['note_ids']]
        ends={starts[e['measure_index']-1]+_fraction(e['onset'])+_fraction(e['duration']) for e in events}
        require(len(ends)==1 and not ends&positions,'TEMPO_HOLD_BOUNDARY_OR_DUPLICATE')
        position=ends.pop();positions.add(position);used.update(hold['note_ids'])
        rows.append({**hold,'position':position})
    return rows


def integral_v2(law,length,u,rate0,rate1):
    """Independent 80-digit integration; log uses its convergent atanh series."""
    from decimal import Decimal,localcontext
    require(law in LAWS and all(type(v) is Fraction for v in (length,u,rate0,rate1))
        and length>0 and 0<=u<=length and min(rate0,rate1)>0,'TEMPO_INTEGRAL_ARGUMENT')
    a,b=60/rate0,60/rate1
    if law=='linear_quarter_period':return a*u+(b-a)*u*u/(2*length)
    if law=='smoothstep_quarter_period':return a*u+(b-a)*(u**3/length**2-u**4/(2*length**3))
    if rate0==rate1:return a*u
    with localcontext() as ctx:
        ctx.prec=80
        dec=lambda v:Decimal(v.numerator)/Decimal(v.denominator)
        ratio=dec((rate0+(rate1-rate0)*u/length)/rate0)
        z=(ratio-1)/(ratio+1);power=z;series=z;n=3
        while True:
            power*=z*z;term=power/n;series+=term
            if abs(term)<Decimal('1e-76'):break
            n+=2
            require(n<4096,'TEMPO_INDEPENDENT_LOG_CONVERGENCE')
        return 120*series/dec((rate1-rate0)/length)


def timing_v2(source,checked):
    from decimal import localcontext
    from score_data_generator.notation.tempo_math import add,wire
    points=checked['points'];segments=[];elapsed=Fraction(0)
    for i,p in enumerate(points):
        following=points[i+1] if i+1<len(points) else None
        end=following['position'] if following else checked['measure_starts'][-1]
        ramp=checked['ramps'].get(p['control_id'])
        r1=following['rate'] if ramp else p['rate'];law=ramp['law'] if ramp else 'linear_quarter_period'
        duration=integral_v2(law,4*(end-p['position']),4*(end-p['position']),p['rate'],r1)
        if type(duration) is not Fraction:
            with localcontext() as ctx:ctx.prec=50;duration=+duration
        finish=add(elapsed,duration)
        segments.append({'control_id':p['control_id'],'transition_id':ramp['transition_id'] if ramp else None,'law':law,
            'start_quarter':_wire(4*p['position']),'end_quarter':_wire(4*end),
            'start_quarter_period_seconds':_wire(p['period']),'end_quarter_period_seconds':_wire(60/r1),
            'start_seconds':wire(elapsed),'duration_seconds':wire(duration),'end_seconds':wire(finish)})
        elapsed=finish
    return {'policy_id':V2,'segments':segments,'total_seconds':wire(elapsed)}


def seconds_v2(projection,q):
    from score_data_generator.notation.tempo_math import add,unwire
    row=next(s for s in reversed(projection['segments']) if _fraction(s['start_quarter'])<=q)
    start,end=_fraction(row['start_quarter']),_fraction(row['end_quarter'])
    return add(unwire(row['start_seconds']),integral_v2(row['law'],end-start,q-start,
        60/_fraction(row['start_quarter_period_seconds']),60/_fraction(row['end_quarter_period_seconds'])))
