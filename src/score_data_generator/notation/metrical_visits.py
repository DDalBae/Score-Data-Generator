"""Explicit metrical visit clock; printed state is replayed on every visit.

This owner supplies exact seconds to the existing SMF writer. It never changes
the Score or assigns a duration to an uncomputed ornament.
"""
from fractions import Fraction
from score_data_generator.core.navigation import playback_traversal
from score_data_generator.core.score import Score
from .tempo_math import wire

PROFILE = 'bounded-metrical-visits-v1'
POLICY = 'source-timed-metrical-visits-v1'


def q(value):
    return Fraction(value['numerator'], value['denominator'])


def scope(source):
    from .rational_tuplets import selected as rational
    from score_data_generator.core.navigation_plan import selected as navigation
    if (not (navigation(source.get('navigation')) or rational(source)) or 'temporal_domain' in source
            or source.get('grace_groups')):
        raise ValueError('METRICAL_VISITS_EXPLICIT_CONTEXT_REQUIRED')
    score = Score.from_mapping(source)
    traversal = playback_traversal(score)
    return {'policy_id': PROFILE, 'traversal': traversal, 'state_replay': state_replay(source, traversal['visits']),
        'performance': 'EXACT_METRICAL_VISITS_NOT_HUMAN_ORNAMENT_REALIZATION'}


def state_replay(source, visits):
    rows = []
    techniques = source.get('instrument_techniques', {}).get('states', [])
    for visit in visits:
        number = visit['measure_index']
        states = [max((s for s in source['state_timeline'] if s['staff_id'] == staff['staff_id']
            and (s['measure_index'], q(s['onset'])) <= (number, Fraction(0))),
            key=lambda s: (s['measure_index'], q(s['onset'])))['state_id'] for staff in source['staves']]
        changes = [s['state_id'] for s in source['state_timeline'] if s['measure_index'] == number and q(s['onset']) > 0]
        active = {}
        for row in sorted(techniques, key=lambda c: (c['anchor']['measure_index'], q(c['anchor']['onset']))):
            a = row['anchor']
            if (a['measure_index'], q(a['onset'])) <= (number, Fraction(0)):
                active[a['part_id'], row['axis']] = row['control_id']
        rows.append({'visit_id': visit['visit_id'], 'entry_state_ids': states, 'interior_state_ids': changes,
            'entry_technique_ids': [v for k,v in sorted(active.items())],
            'interior_technique_ids': [c['control_id'] for c in techniques
                if c['anchor']['measure_index'] == number and q(c['anchor']['onset']) > 0]})
    return rows


def clock(source, visits):
    if 'tempo_timeline' in source:
        from .tempo_timeline import validate_curve_source, CURVE_V2
        policy = validate_curve_source(source)
        if policy['policy_id'] != CURVE_V2 or policy['ramps'] or policy['fermata_holds']:
            raise ValueError('METRICAL_VISITS_CURVE_NOT_SELECTED')
    points = [c for c in source.get('time_controls', []) if c['kind'] == 'tempo']
    points.sort(key=lambda c: (c['anchor']['measure_index'], q(c['anchor']['onset'])))
    if (not points or (points[0]['anchor']['measure_index'], q(points[0]['anchor']['onset'])) != (1, Fraction(0))
            or any(c['scope'] != 'global' or type(c['metronome_bpm']) is not int or c['metronome_bpm'] <= 0
                or type(c['beat_unit']) is not int or c['beat_unit'] not in (2,4,8,16)
                or type(c['beat_dots']) is not int or not 0 <= c['beat_dots'] <= 2 for c in points)
            or len({(c['anchor']['measure_index'], q(c['anchor']['onset'])) for c in points}) != len(points)):
        raise ValueError('METRICAL_VISITS_EXACT_POINT_TEMPO_REQUIRED')
    seconds, segments = Fraction(0), []
    for visit in visits:
        number, offset, duration = visit['measure_index'], q(visit['offset']), q(visit['duration'])
        active = max((c for c in points if (c['anchor']['measure_index'], q(c['anchor']['onset'])) <= (number, Fraction(0))),
            key=lambda c: (c['anchor']['measure_index'], q(c['anchor']['onset'])))
        local = [(Fraction(0), active)] + [(q(c['anchor']['onset']),c) for c in points
            if c['anchor']['measure_index'] == number and q(c['anchor']['onset']) > 0]
        for i,(start,c) in enumerate(local):
            end = local[i+1][0] if i+1 < len(local) else duration
            if not 0 <= start < end <= duration:
                raise ValueError('METRICAL_VISITS_TEMPO_OUTSIDE_CONTAINER')
            unit = Fraction(4,c['beat_unit']) * (2 - Fraction(1, 2**c['beat_dots']))
            period = Fraction(60,c['metronome_bpm']) / unit
            elapsed = 4 * (end-start) * period
            segments.append({'control_id': c['control_id'], 'transition_id': None, 'law': 'linear_quarter_period',
                'start_quarter': wire(4*(offset+start)), 'end_quarter': wire(4*(offset+end)),
                'start_quarter_period_seconds': wire(period), 'end_quarter_period_seconds': wire(period),
                'start_seconds': wire(seconds), 'duration_seconds': wire(elapsed), 'end_seconds': wire(seconds+elapsed)})
            seconds += elapsed
    return {'policy_id': 'metrical-visit-point-clock-v1', 'segments': segments, 'total_seconds': wire(seconds)}
