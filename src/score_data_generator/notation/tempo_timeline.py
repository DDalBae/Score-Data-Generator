"""Explicit bar-start tempo semantics over existing exact symbolic time.

``time_controls`` is the only value authority. The selector adds no second BPM
store, and this portable owner imports neither the composer nor native tools.
"""
from fractions import Fraction
import re

POLICY = "bar-boundary-tempo-v1"
BAR_POLICY = "bar-boundary-tempo-v2"
CURVE_POLICY = "anchored-tempo-curve-v1"
CURVE_V2 = "anchored-tempo-curve-v2"
CURVE_LAW = "source-curve-linear-quarter-period-v1"
BEATS = {(4, 0), (8, 0), (4, 1)}


def normalize_policy(value):
    if expressive_curve_selected(value):
        return _normalize_expressive_curve(value)
    if curve_selected(value):
        return _normalize_curve(value)
    if (type(value) is not dict or set(value) != {"policy_id"}
            or type(value["policy_id"]) is not str or value["policy_id"] not in {POLICY, BAR_POLICY}):
        raise ValueError("TEMPO_TIMELINE_POLICY")
    return {"policy_id": value["policy_id"]}


def selected(value):
    if isinstance(value, dict):
        return "tempo_timeline" in value
    return getattr(getattr(value, "musical", None), "tempo_timeline", None) is not None


def _fraction(value):
    if type(value) is dict and set(value) == {"numerator", "denominator"}:
        value = [value["numerator"], value["denominator"]]
    if (type(value) not in {list, tuple} or len(value) != 2
            or any(type(v) is not int for v in value) or value[1] <= 0):
        raise ValueError("TEMPO_TIMELINE_FRACTION")
    return Fraction(*value)


def quarter_bpm(bpm, beat_unit, beat_dots, *, extended=False):
    if (type(bpm) is not int or not 40 <= bpm <= 200
            or type(beat_unit) is not int or type(beat_dots) is not int
            or (beat_unit, beat_dots) not in ({(u,d) for u in (2,4,8) for d in (0,1)} if extended else BEATS)):
        raise ValueError("TEMPO_TIMELINE_BPM_OR_BEAT")
    return bpm * Fraction(4, beat_unit) * (2 - Fraction(1, 2 ** beat_dots))


def check_controls(controls, measure_count, policy=None, *, meter=None, measure_durations=None, grammar=None):
    """Validate canonical request controls without changing legacy normalization."""
    if curve_selected(policy):
        return check_curve_controls(controls, measure_count, policy, meter=meter,
                                    measure_durations=measure_durations, grammar=grammar)
    policy_id = POLICY if policy is None else normalize_policy(policy)["policy_id"]
    if (type(measure_count) is not int or not 4 <= measure_count <= 8
            or type(controls) is not list or len(controls) not in
                ({2, 3} if policy_id == BAR_POLICY else {2})):
        raise ValueError("TEMPO_TIMELINE_TWO_OR_THREE_BAR_START_CONTROLS_REQUIRED"
            if policy_id == BAR_POLICY else "TEMPO_TIMELINE_TWO_BAR_START_CONTROLS_REQUIRED")
    previous = 0
    for index, row in enumerate(controls):
        if (type(row) is not dict or row.get("kind") != "tempo"
                or row.get("scope") != "global" or row.get("part_id") is not None
                or row.get("placement") != "above"
                or type(row.get("measure_index")) is not int
                or not previous < row["measure_index"] <= measure_count
                or index == 0 and row["measure_index"] != 1
                or _fraction(row.get("onset")) != 0):
            raise ValueError("TEMPO_TIMELINE_CONTROL_ORDER_OR_SCOPE")
        quarter_bpm(row.get("bpm"), row.get("beat_unit"), row.get("beat_dots"))
        previous = row["measure_index"]


def validate_source(source):
    """Check actual control ownership; no persisted timing or PASS is trusted."""
    if hasattr(source, "as_mapping"):
        source = source.as_mapping()
    if curve_selected(source.get('tempo_timeline')):
        return validate_curve_source(source)
    stages = source.get("composition", {}).get("resolved_music", {}).get("stages", [])
    tempo_stages = [row for row in stages if row.get("stage_id") == "tempo_timeline"]
    if not selected(source):
        if tempo_stages:
            raise ValueError("TEMPO_TIMELINE_SOURCE_SELECTOR_MISSING")
        return
    policy = normalize_policy(source["tempo_timeline"])
    integrated=source.get('composition_strategy',{}).get('selection',{}).get('policy_id')in ('instrumental-section-strategy-v1',)
    if (source.get("family") != "piano_grand_staff" and not integrated
            or source.get("composition", {}).get("policy_id") != "composable-music-v1"
            or len(tempo_stages) != 1 or tempo_stages[0].get("algorithm") != policy["policy_id"]
            or tempo_stages[0].get("owner") != "notation.tempo_timeline"
            or tempo_stages[0].get("produces") != ["tempo_intervals"]):
        raise ValueError("TEMPO_TIMELINE_SOURCE_CONTEXT")
    measures = source.get("measures", [])
    if ([m.get("number") for m in measures] != list(range(1, len(measures) + 1))
            or any(_fraction(m.get("duration")) <= 0 for m in measures)):
        raise ValueError("TEMPO_TIMELINE_MEASURE_TIME")
    staves = source.get("staves", [])
    if not staves:
        raise ValueError("TEMPO_TIMELINE_SOURCE_OWNER")
    upper = min(staves, key=lambda s: s["number"])
    controls = source.get("time_controls", [])
    rows = []
    ids = set()
    for control in controls:
        anchor = control.get("anchor", {})
        identity = control.get("control_id")
        if (type(identity) is not str or not identity or identity in ids
                or anchor.get("kind") != "musical_time"
                or anchor.get("staff_id") != upper["staff_id"]
                or anchor.get("part_id") != upper["part_id"]):
            raise ValueError("TEMPO_TIMELINE_SOURCE_OWNER")
        ids.add(identity)
        rows.append({"kind": control.get("kind"), "scope": control.get("scope"),
            "placement": control.get("placement"), "part_id": None,
            "measure_index": anchor.get("measure_index"), "onset": anchor.get("onset"),
            "bpm": control.get("metronome_bpm"), "beat_unit": control.get("beat_unit"),
            "beat_dots": control.get("beat_dots")})
    check_controls(rows, len(measures), policy)


def _pair(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def timing_projection(source):
    """Recompute exact source seconds; this is not audio or native MIDI proof."""
    if hasattr(source, "as_mapping"):
        source = source.as_mapping()
    if curve_selected(source.get('tempo_timeline')):
        return curve_timing_projection(source)
    validate_source(source)
    if not selected(source):
        raise ValueError("TEMPO_TIMELINE_EXPLICIT_SELECTION_REQUIRED")
    prefix = [Fraction(0)]
    for measure in source["measures"]:
        prefix.append(prefix[-1] + _fraction(measure["duration"]))
    controls = source["time_controls"]
    elapsed, segments = Fraction(0), []
    for index, control in enumerate(controls):
        measure = control["anchor"]["measure_index"]
        start = prefix[measure - 1]
        end = (prefix[controls[index + 1]["anchor"]["measure_index"] - 1]
            if index + 1 < len(controls) else prefix[-1])
        rate = quarter_bpm(control["metronome_bpm"], control["beat_unit"], control["beat_dots"])
        duration = 240 * (end - start) / rate
        segments.append({"control_id": control["control_id"], "measure_index": measure,
            "start_whole_note": _pair(start), "end_whole_note": _pair(end),
            "quarter_equivalent_bpm": _pair(rate), "start_seconds": _pair(elapsed),
            "duration_seconds": _pair(duration), "end_seconds": _pair(elapsed + duration)})
        elapsed += duration
    return {"policy_id": source["tempo_timeline"]["policy_id"], "segments": segments, "total_seconds": _pair(elapsed)}


def seconds_at(source, measure_index, onset=Fraction(0)):
    """Exact attack time; a boundary attack uses its new control interval."""
    if hasattr(source, "as_mapping"):
        source = source.as_mapping()
    if curve_selected(source.get('tempo_timeline')):
        return curve_seconds_at(source, measure_index, onset)
    projection = timing_projection(source)
    if (type(measure_index) is not int or not 1 <= measure_index <= len(source["measures"])
            or type(onset) is not Fraction or not 0 <= onset < _fraction(source["measures"][measure_index - 1]["duration"])):
        raise ValueError("TEMPO_TIMELINE_ATTACK_TIME")
    position = sum((_fraction(m["duration"]) for m in source["measures"][:measure_index - 1]), Fraction(0)) + onset
    segment = next(row for row in reversed(projection["segments"])
        if _fraction(row["start_whole_note"]) <= position)
    return (_fraction(segment["start_seconds"]) + 240 *
        (position - _fraction(segment["start_whole_note"])) / _fraction(segment["quarter_equivalent_bpm"]))


def curve_selected(value):
    return type(value) is dict and value.get('policy_id') in {CURVE_POLICY, CURVE_V2}


def expressive_curve_selected(value):
    return type(value) is dict and value.get('policy_id') == CURVE_V2


def ramp_law(policy, ramp):
    return ramp['law'] if expressive_curve_selected(policy) else policy['law']


def _normalize_expressive_curve(value):
    from .tempo_math import LAWS
    if (set(value) != {'policy_id', 'ramps', 'metric_relations', 'fermata_holds'}
            or any(type(value[k]) is not list or len(value[k]) > cap for k,cap in
                (('ramps',8),('metric_relations',4),('fermata_holds',4)))):
        raise ValueError('TEMPO_CURVE_V2_FIELDS_OR_BUDGET')
    ids, rows = set(), []
    for row in value['ramps']:
        if (type(row) is not dict or set(row) != {'transition_id','start_control_id','end_control_id','marking','law'}
                or type(row.get('law')) is not str or row['law'] not in LAWS):
            raise ValueError('TEMPO_CURVE_V2_RAMP_LAW')
        legacy = _normalize_curve({'policy_id':CURVE_POLICY, 'law':CURVE_LAW,
            'ramps':[{k:v for k,v in row.items() if k != 'law'}]})['ramps'][0]
        if legacy['transition_id'] in ids: raise ValueError('TEMPO_CURVE_RAMP_ID_OR_ENDPOINT')
        ids.add(legacy['transition_id']); rows.append({**legacy,'law':row['law']})
    metrics = []
    for row in value['metric_relations']:
        if (type(row) is not dict or set(row) != {'relation_id','control_id','old_beat_unit','old_beat_dots','new_beat_unit','new_beat_dots'}):
            raise ValueError('TEMPO_METRIC_RELATION_FIELDS')
        for key in ('relation_id','control_id'): control_identity(row[key])
        for side in ('old','new'):
            quarter_bpm(60,row[side+'_beat_unit'],row[side+'_beat_dots'],extended=True)
        if row['relation_id'] in ids: raise ValueError('TEMPO_ANNOTATION_DUPLICATE_ID')
        ids.add(row['relation_id']); metrics.append(dict(row))
    holds = []
    for row in value['fermata_holds']:
        if (type(row) is not dict or set(row) != {'hold_id','note_ids','extra_seconds'}
                or type(row['note_ids']) is not list or not row['note_ids']
                or len(row['note_ids']) > 16 or any(type(n) is not str or not n for n in row['note_ids'])
                or len(set(row['note_ids'])) != len(row['note_ids'])):
            raise ValueError('TEMPO_FERMATA_HOLD_FIELDS')
        control_identity(row['hold_id'])
        extra = _curve_fraction(row['extra_seconds'], extended=True)
        if not 0 <= extra <= 5 or row['hold_id'] in ids: raise ValueError('TEMPO_HOLD_BOUND_OR_ID')
        ids.add(row['hold_id']); holds.append({**row,'extra_seconds':_pair(extra)})
    return {'policy_id':CURVE_V2,'ramps':rows,'metric_relations':metrics,'fermata_holds':holds}


def control_identity(value):
    if type(value) is not str or re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,63}', value) is None:
        raise ValueError('TEMPO_CURVE_CONTROL_ID')
    return value


def _normalize_curve(value):
    if (set(value) != {'policy_id', 'law', 'ramps'} or value.get('law') != CURVE_LAW
            or type(value.get('ramps')) is not list or len(value['ramps']) > 2):
        raise ValueError('TEMPO_CURVE_POLICY_FIELDS_OR_LAW')
    rows, ids = [], set()
    for row in value['ramps']:
        if (type(row) is not dict or set(row) != {'transition_id', 'start_control_id', 'end_control_id', 'marking'}
                or type(row.get('marking')) is not str or row['marking'] not in {'rit.', 'accel.'}):
            raise ValueError('TEMPO_CURVE_RAMP_FIELDS')
        for key in ('transition_id', 'start_control_id', 'end_control_id'):
            control_identity(row[key])
        if row['transition_id'] in ids or row['start_control_id'] == row['end_control_id']:
            raise ValueError('TEMPO_CURVE_RAMP_ID_OR_ENDPOINT')
        ids.add(row['transition_id']); rows.append(dict(row))
    return {'policy_id': CURVE_POLICY, 'law': CURVE_LAW, 'ramps': rows}


def _curve_fraction(value, *, extended=False):
    result = _fraction(value)
    raw = list(value.values()) if type(value) is dict else value
    if result.denominator > (2**20 if extended else 96) or extended and any(abs(v).bit_length() > 63 for v in raw):
        raise ValueError('TEMPO_CURVE_ONSET_DENOMINATOR')
    canonical = _pair(result) if type(value) is dict else [result.numerator, result.denominator]
    if (dict(value) if type(value) is dict else list(value)) != canonical:
        raise ValueError('TEMPO_CURVE_CANONICAL_FRACTION')
    return result


def curve_measure_count(measure_count, policy, grammar=None):
    from .metric_rhythm import rational_pickup
    if type(measure_count) is not int:
        return False
    if expressive_curve_selected(policy) and rational_pickup(grammar):
        return 9 <= measure_count <= 32
    return measure_count in ({8,16,32} if expressive_curve_selected(policy) else {8})


def check_curve_controls(controls, measure_count, policy, *, meter=None, measure_durations=None, grammar=None):
    """One control-ID authority over actual musical positions and endpoint rates."""
    policy = normalize_policy(policy)
    extended = expressive_curve_selected(policy)
    if not curve_measure_count(measure_count, policy, grammar):
        raise ValueError('TEMPO_CURVE_EIGHT_MEASURES')
    if type(controls) is not list or not all(type(c) is dict for c in controls):
        raise ValueError('TEMPO_CURVE_CONTROL_LIST')
    points = [c for c in controls if c.get('kind') == 'tempo']
    if not 1 <= len(points) <= (32 if extended else 8):
        raise ValueError('TEMPO_CURVE_POINT_COUNT')
    durations = None
    if measure_durations is not None:
        if (type(measure_durations) not in {tuple, list} or len(measure_durations) != measure_count
                or any(type(d) is not Fraction or d <= 0 for d in measure_durations)):
            raise ValueError('TEMPO_CURVE_MEASURE_DURATIONS')
        durations = tuple(measure_durations)
    elif meter is not None:
        if (type(meter) not in {tuple, list} or len(meter) != 2
                or any(type(v) is not int for v in meter) or tuple(meter) not in {(4, 4), (6, 8)}):
            raise ValueError('TEMPO_CURVE_METER')
        durations = (Fraction(*meter),) * measure_count
    seen, previous = {}, None
    for point in points:
        identity = control_identity(point.get('control_id'))
        number = point.get('measure_index'); onset = _curve_fraction(point.get('onset'), extended=extended)
        if (point.get('scope') != 'global' or point.get('part_id') is not None
                or point.get('placement') != 'above' or type(number) is not int or not 1 <= number <= measure_count
                or onset < 0 or durations is not None and onset >= durations[number - 1]
                or identity in seen or previous is not None and (number, onset) <= previous
                or previous is None and (number, onset) != (1, Fraction(0))):
            raise ValueError('TEMPO_CURVE_POINT_ORDER_TIME_OR_SCOPE')
        rate = quarter_bpm(point.get('bpm'), point.get('beat_unit'), point.get('beat_dots'), extended=extended)
        return_id = point.get('return_to_control_id')
        if return_id is not None:
            control_identity(return_id)
            if return_id not in seen or seen[return_id][1] != rate:
                raise ValueError('TEMPO_CURVE_RETURN_RATE_OR_REFERENCE')
        if point.get('text') == 'a tempo' and return_id is None:
            raise ValueError('TEMPO_CURVE_RETURN_REFERENCE_REQUIRED')
        seen[identity] = ((number, onset), rate)
        previous = number, onset
    prior_end = None
    for ramp in policy['ramps']:
        if ramp['transition_id'] in seen or any(ramp[k] not in seen for k in ('start_control_id', 'end_control_id')):
            raise ValueError('TEMPO_CURVE_RAMP_ENDPOINT_REQUIRED')
        (start, rate0), (end, rate1) = (seen[ramp[k]] for k in ('start_control_id', 'end_control_id'))
        if start >= end or prior_end is not None and start < prior_end:
            raise ValueError('TEMPO_CURVE_RAMP_ORDER_OR_OVERLAP')
        if any(start < time < end for time, _ in seen.values()):
            raise ValueError('TEMPO_CURVE_POINT_INSIDE_RAMP')
        if rate0 == rate1 or ramp['marking'] != ('rit.' if rate1 < rate0 else 'accel.'):
            raise ValueError('TEMPO_CURVE_RAMP_DIRECTION_OR_EQUAL_RATE')
        prior_end = end
    if extended:
        ramp_endpoints = {r[k] for r in policy['ramps'] for k in ('start_control_id','end_control_id')}
        metric_points = set()
        for relation in policy['metric_relations']:
            target = relation['control_id']
            order = list(seen)
            if (target not in seen or order.index(target) == 0 or target in ramp_endpoints
                    or target in metric_points or relation['relation_id'] in seen):
                raise ValueError('TEMPO_METRIC_POSITION_OR_RAMP_ENDPOINT')
            index = order.index(target)
            point = points[index]
            old = quarter_bpm(60,relation['old_beat_unit'],relation['old_beat_dots'],extended=True)/60
            new = quarter_bpm(60,relation['new_beat_unit'],relation['new_beat_dots'],extended=True)/60
            if ((point['beat_unit'],point['beat_dots']) != (relation['new_beat_unit'],relation['new_beat_dots'])
                    or seen[target][1] != seen[order[index-1]][1] * new / old):
                raise ValueError('TEMPO_METRIC_EQUAL_DURATION_DIRECTION')
            metric_points.add(target)
    return points


def validate_curve_source(source):
    """Validate actual source controls; endpoint values never come from a ramp."""
    if hasattr(source, 'as_mapping'):
        source = source.as_mapping()
    policy = normalize_policy(source.get('tempo_timeline'))
    composition = source.get('composition', {})
    stages = composition.get('resolved_music', {}).get('stages', [])
    owners = [s for s in stages if s.get('stage_id') == 'tempo_timeline']
    if source.get('family') not in {'piano_grand_staff', 'ensemble_score_bounded'} or composition.get('policy_id') != 'composable-music-v1' or len(owners) != 1 or (owners[0].get('algorithm') != policy['policy_id']) or (owners[0].get('owner') != 'notation.tempo_timeline') or (owners[0].get('produces') != ['tempo_intervals']):
        raise ValueError('TEMPO_CURVE_SOURCE_CONTEXT')
    measures = source.get('measures', [])
    grammar = source.get('grammar_plan', {}).get('policy')
    if type(measures) is not list or not curve_measure_count(len(measures), policy, grammar) or [m.get('number') for m in measures] != list(range(1, len(measures) + 1)):
        raise ValueError('TEMPO_CURVE_MEASURE_TIME')
    durations = tuple((_fraction(m['duration']) for m in measures))
    staves = source.get('staves', [])
    if not staves:
        raise ValueError('TEMPO_CURVE_SOURCE_OWNER')
    upper = min(staves, key=lambda s: s['number'])
    controls = source.get('time_controls', [])
    if type(controls) is not list:
        raise ValueError('TEMPO_CURVE_CONTROL_LIST')
    rows, ids = ([], set())
    for control in controls:
        identity = control_identity(control.get('control_id'))
        if identity in ids:
            raise ValueError('TEMPO_CURVE_CONTROL_ID')
        ids.add(identity)
        if control.get('kind') != 'tempo':
            if 'return_to_control_id' in control:
                raise ValueError('TEMPO_CURVE_NON_TEMPO_RETURN')
            continue
        anchor = control.get('anchor', {})
        if anchor.get('kind') != 'musical_time' or anchor.get('staff_id') != upper['staff_id'] or anchor.get('part_id') != upper['part_id'] or ('return_to_control_id' not in control):
            raise ValueError('TEMPO_CURVE_SOURCE_OWNER')
        rows.append({'control_id': identity, 'return_to_control_id': control['return_to_control_id'], 'kind': 'tempo', 'text': control.get('text'), 'scope': control.get('scope'), 'placement': control.get('placement'), 'part_id': None, 'measure_index': anchor.get('measure_index'), 'onset': anchor.get('onset'), 'bpm': control.get('metronome_bpm'), 'beat_unit': control.get('beat_unit'), 'beat_dots': control.get('beat_dots')})
        if expressive_curve_selected(policy):
            metric = next((r for r in policy['metric_relations'] if r['control_id'] == identity), None)
            if control.get('timeline_policy') != CURVE_V2 or control.get('metric_relation') != metric:
                raise ValueError('TEMPO_CURVE_V2_CONTROL_BINDING')
    check_curve_controls(rows, len(measures), policy, measure_durations=durations, grammar=grammar)
    identities = set(ids)
    for collection, field in (('events', 'event_id'), ('relations', 'relation_id'), ('notation_controls', 'control_id'), ('state_timeline', 'state_id'), ('measures', 'measure_id'), ('staff_groups', 'group_id'), ('grace_groups', 'group_id')):
        identities.update((row[field] for row in source.get(collection, []) if field in row))
    identities.update((n['note_id'] for event in source.get('events', []) for n in event.get('notes', [])))
    if any((r['transition_id'] in identities for r in policy['ramps'])):
        raise ValueError('TEMPO_CURVE_SOURCE_ID_COLLISION')
    if expressive_curve_selected(policy):
        validate_holds(source, policy)
    return policy


def validate_holds(source, policy):
    """A hold references actual ending leaves, never a second metrical clock."""
    starts = [Fraction(0)]
    for measure in source['measures']: starts.append(starts[-1]+_fraction(measure['duration']))
    leaves = {n['note_id']:e for e in source['events'] for n in e.get('notes',[])}
    outgoing = {n for r in source.get('relations',[]) if r['kind']=='tie' for n in r['note_ids'][:1]}
    used, result = set(), []
    for hold in policy['fermata_holds']:
        if any(n not in leaves or n in used or n in outgoing for n in hold['note_ids']):
            raise ValueError('TEMPO_HOLD_ENDING_LEAF_REQUIRED')
        ends = {starts[leaves[n]['measure_index']-1]+_fraction(leaves[n]['onset'])+_fraction(leaves[n]['duration']) for n in hold['note_ids']}
        if len(ends)!=1: raise ValueError('TEMPO_HOLD_SIMULTANEOUS_END_REQUIRED')
        used.update(hold['note_ids'])
        result.append({**hold,'position':ends.pop()})
    if len({r['position'] for r in result}) != len(result): raise ValueError('TEMPO_HOLD_DUPLICATE_BOUNDARY')
    return result


def hold_notation_controls(source):
    """Reuse the ordinary fermata owner on each explicit ending event."""
    policy=source.get('tempo_timeline',{})
    if not expressive_curve_selected(policy): return []
    rows=[]
    for hold in validate_holds(source,policy):
        selected=set(hold['note_ids'])
        events=[e for e in source['events'] if any(n['note_id'] in selected for n in e.get('notes',[]))]
        for i,event in enumerate(events,1):
            rows.append({'control_id':f"{hold['hold_id']}_fermata_{i}",'kind':'fermata','value':'normal',
                'event_ids':[event['event_id']], 'note_ids':[], 'staff_id':event['display_staff_id'],
                'voice_id':event['voice_id'],'placement':'above','strokes':None,
                'performance_policy':'NOT_COMPUTED_PERFORMANCE','display_policy':'ordinary'})
    return rows


def tempo_controls(source):
    """Common selected timeline consumes only tempo, retaining other controls."""
    if hasattr(source, 'as_mapping'): source = source.as_mapping()
    validate_source(source)
    return [c for c in source['time_controls'] if c['kind'] == 'tempo']


def curve_timing_projection(source):
    if hasattr(source, 'as_mapping'): source = source.as_mapping()
    policy = validate_curve_source(source)
    if expressive_curve_selected(policy):
        return _expressive_timing_projection(source, policy)
    prefix = [Fraction(0)]
    for measure in source['measures']: prefix.append(prefix[-1] + 4 * _fraction(measure['duration']))
    points = [c for c in source['time_controls'] if c['kind'] == 'tempo']
    locations = [prefix[c['anchor']['measure_index'] - 1] + 4 * _fraction(c['anchor']['onset']) for c in points]
    ramps = {r['start_control_id']: r for r in policy['ramps']}
    elapsed, segments = Fraction(0), []
    for index, control in enumerate(points):
        start = locations[index]; end = locations[index + 1] if index + 1 < len(points) else prefix[-1]
        rate = quarter_bpm(control['metronome_bpm'], control['beat_unit'], control['beat_dots'])
        tau0 = Fraction(60, 1) / rate
        ramp = ramps.get(control['control_id'])
        tau1 = (Fraction(60, 1) / quarter_bpm(points[index + 1]['metronome_bpm'],
            points[index + 1]['beat_unit'], points[index + 1]['beat_dots'])) if ramp is not None else tau0
        duration = (end - start) * (tau0 + tau1) / 2
        segments.append({'control_id': control['control_id'],
            'transition_id': ramp['transition_id'] if ramp else None,
            'start_quarter': _pair(start), 'end_quarter': _pair(end),
            'start_quarter_period_seconds': _pair(tau0), 'end_quarter_period_seconds': _pair(tau1),
            'start_seconds': _pair(elapsed), 'duration_seconds': _pair(duration), 'end_seconds': _pair(elapsed + duration)})
        elapsed += duration
    return {'policy_id': CURVE_POLICY, 'law': CURVE_LAW, 'segments': segments, 'total_seconds': _pair(elapsed)}


def curve_seconds_at(source, measure_index, onset=Fraction(0)):
    """Closed event endpoints use exact integral; source controls remain half-open."""
    if hasattr(source, 'as_mapping'): source = source.as_mapping()
    projection = curve_timing_projection(source)
    if (type(measure_index) is not int or not 1 <= measure_index <= len(source['measures'])
            or type(onset) is not Fraction or not 0 <= onset <= _fraction(source['measures'][measure_index - 1]['duration'])):
        raise ValueError('TEMPO_CURVE_QUERY_TIME')
    q = 4 * (sum((_fraction(m['duration']) for m in source['measures'][:measure_index - 1]), Fraction(0)) + onset)
    if expressive_curve_selected(source.get('tempo_timeline')):
        from .tempo_math import add, integral, unwire
        row = next(s for s in reversed(projection['segments']) if _fraction(s['start_quarter']) <= q)
        start,end = _fraction(row['start_quarter']),_fraction(row['end_quarter'])
        return add(unwire(row['start_seconds']), integral(row['law'],end-start,q-start,
            60/_fraction(row['start_quarter_period_seconds']),60/_fraction(row['end_quarter_period_seconds'])))
    row = next(s for s in reversed(projection['segments']) if _fraction(s['start_quarter']) <= q)
    start, end = _fraction(row['start_quarter']), _fraction(row['end_quarter'])
    tau0, tau1 = _fraction(row['start_quarter_period_seconds']), _fraction(row['end_quarter_period_seconds'])
    u = q - start
    return _fraction(row['start_seconds']) + tau0 * u + (tau1 - tau0) * u * u / (2 * (end - start))


def _expressive_timing_projection(source, policy):
    from .tempo_math import add, integral, wire
    prefix = [Fraction(0)]
    for m in source['measures']: prefix.append(prefix[-1]+4*_fraction(m['duration']))
    points = [c for c in source['time_controls'] if c['kind']=='tempo']
    positions = [prefix[c['anchor']['measure_index']-1]+4*_fraction(c['anchor']['onset']) for c in points]
    ramps = {r['start_control_id']:r for r in policy['ramps']}
    elapsed, segments = Fraction(0), []
    for i,point in enumerate(points):
        start,end=positions[i],positions[i+1] if i+1<len(points) else prefix[-1]
        rate0=quarter_bpm(point['metronome_bpm'],point['beat_unit'],point['beat_dots'],extended=True)
        ramp=ramps.get(point['control_id'])
        following=points[i+1] if ramp else point
        rate1=quarter_bpm(following['metronome_bpm'],following['beat_unit'],following['beat_dots'],extended=True)
        law=ramp['law'] if ramp else 'linear_quarter_period'
        duration=integral(law,end-start,end-start,rate0,rate1)
        finish=add(elapsed,duration)
        segments.append({'control_id':point['control_id'],'transition_id':ramp['transition_id'] if ramp else None,
            'law':law,'start_quarter':_pair(start),'end_quarter':_pair(end),
            'start_quarter_period_seconds':_pair(60/rate0),'end_quarter_period_seconds':_pair(60/rate1),
            'start_seconds':wire(elapsed),'duration_seconds':wire(duration),'end_seconds':wire(finish)})
        elapsed=finish
    return {'policy_id':CURVE_V2,'segments':segments,'total_seconds':wire(elapsed)}


def principal_music_projection(source):
    """Compare realized principal music; normalize only its inherent source-ID prefix.

    This projection is evidence to compare with actual accepted source bytes,
    not an asserted lineage or permission to reuse a render.
    """
    from copy import deepcopy
    if hasattr(source, 'as_mapping'): source = source.as_mapping()
    identity = source.get('score_id')
    if type(identity) is not str or not identity: raise ValueError('TEMPO_PRINCIPAL_SOURCE_ID')
    excluded = {'score_id', 'document_id', 'sample_id', 'input_plan_id', 'composition', 'time_controls',
                'tempo_timeline', 'view_projection'}
    row = {k: deepcopy(v) for k, v in source.items() if k not in excluded}
    row['principal_time_controls'] = deepcopy([c for c in source.get('time_controls', []) if c['kind'] != 'tempo'])
    for harmony in row.get('harmonies', []):
        harmony.pop('display', None); harmony.pop('suffix_convention', None)
    hpolicy = row.get('structured_harmony', {}).get('policy', {})
    hpolicy.pop('display', None); hpolicy.pop('suffix_convention', None)
    def normalize(value, field=''):
        if type(value) is str:
            return value.replace(identity, '<principal-source>') if field.endswith(('_id', '_ids')) else value
        if type(value) is dict: return {k: normalize(v, k) for k, v in value.items()}
        if type(value) is list: return [normalize(v, field) for v in value]
        return value
    return normalize(row)
