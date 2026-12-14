"""Independent clock and state reconstruction, without the performance writer."""
from fractions import Fraction
from .contract import require


def projection(source):
    from .navigation import traversal as playback_traversal
    require(source.get('navigation', {}).get('policy_id') == 'bounded-score-navigation-v3'
        or source.get('grammar_plan', {}).get('policy', {}).get('metric_rhythm', {}).get('policy_id')
            == 'bounded-rational-rhythm-v1', 'VISIT_EXPLICIT_SOURCE_POLICY')
    require(not source.get('grace_groups') and 'temporal_domain' not in source, 'VISIT_UNRESOLVED_CLOCK')
    if 'tempo_timeline' in source:
        from .tempo_curve import validate_curve_source, V2
        validate_curve_source(source)
        policy = source['tempo_timeline']
        require(policy['policy_id'] == V2 and not policy['ramps'] and not policy['fermata_holds'],
            'VISIT_UNRESOLVED_CLOCK')
    q = lambda r: Fraction(r['numerator'], r['denominator'])
    wire = lambda r: {'numerator': r.numerator, 'denominator': r.denominator}
    traversal = playback_traversal(source)
    tempos = {}
    for row in source.get('time_controls', []):
        if row['kind'] != 'tempo': continue
        anchor = row['anchor']; at = (anchor['measure_index'], q(anchor['onset']))
        require(at not in tempos and row['scope'] == 'global' and type(row['metronome_bpm']) is int
            and row['metronome_bpm'] > 0 and type(row['beat_unit']) is int and row['beat_unit'] in (2,4,8,16)
            and type(row['beat_dots']) is int and 0 <= row['beat_dots'] <= 2, 'VISIT_TEMPO_AUTHORITY')
        tempos[at] = row
    require((1,Fraction(0)) in tempos, 'VISIT_INITIAL_TEMPO_REQUIRED')
    state_rows, segments, elapsed = [], [], Fraction(0)
    for visit in traversal['visits']:
        measure = visit['measure_index']; duration = q(visit['duration']); offset = q(visit['offset'])
        entry = []
        for staff in source['staves']:
            states = { (s['measure_index'], q(s['onset'])):s for s in source['state_timeline']
                if s['staff_id'] == staff['staff_id'] }
            entry.append(states[max(t for t in states if t <= (measure,Fraction(0)))]['state_id'])
        techniques = source.get('instrument_techniques', {}).get('states', [])
        axes = {}
        for c in techniques:
            a = c['anchor']; position = a['measure_index'], q(a['onset']); key = a['part_id'], c['axis']
            if position <= (measure,Fraction(0)) and (key not in axes or axes[key][0] < position):
                axes[key] = position, c['control_id']
        state_rows.append({'visit_id':visit['visit_id'], 'entry_state_ids':entry,
            'interior_state_ids':[s['state_id'] for s in source['state_timeline']
                if s['measure_index']==measure and q(s['onset'])>0],
            'entry_technique_ids':[axes[k][1] for k in sorted(axes)],
            'interior_technique_ids':[c['control_id'] for c in techniques
                if c['anchor']['measure_index']==measure and q(c['anchor']['onset'])>0]})
        boundaries = sorted({Fraction(0),duration} | {t[1] for t in tempos if t[0]==measure})
        require(boundaries[0]==0 and boundaries[-1]==duration, 'VISIT_TEMPO_CONTAINER')
        for a,b in zip(boundaries,boundaries[1:]):
            point = tempos[max(t for t in tempos if t <= (measure,a))]
            beat = sum((Fraction(1,point['beat_unit'] * 2**dot) for dot in range(point['beat_dots']+1)),Fraction(0))
            period = Fraction(15,point['metronome_bpm']) / beat
            delta = 4*(b-a)*period
            segments.append({'control_id':point['control_id'],'transition_id':None,'law':'linear_quarter_period',
                'start_quarter':wire(4*(offset+a)),'end_quarter':wire(4*(offset+b)),
                'start_quarter_period_seconds':wire(period),'end_quarter_period_seconds':wire(period),
                'start_seconds':wire(elapsed),'duration_seconds':wire(delta),'end_seconds':wire(elapsed+delta)})
            elapsed += delta
    return ({'policy_id':'bounded-metrical-visits-v1','traversal':traversal,'state_replay':state_rows,
        'performance':'EXACT_METRICAL_VISITS_NOT_HUMAN_ORNAMENT_REALIZATION'},
        {'policy_id':'metrical-visit-point-clock-v1','segments':segments,'total_seconds':wire(elapsed)})
