"""Finite public bar-start meter policy, without producer or native imports."""
from dataclasses import dataclass
from fractions import Fraction

POLICY = "bar-meter-timeline-v1"
METERS = ((3, 4), (4, 4))
GROUPED_POLICY = "bar-meter-timeline-v2"
CONTEXT_POLICY = "bar-meter-timeline-v3"
GROUPED_METERS = ((2, 4), (3, 4), (4, 4), (2, 2), (3, 8), (6, 8),
                  (9, 8), (12, 8), (5, 8), (7, 8))
GROUPS = {
    (2, 4): ((1, 1),), (3, 4): ((1, 1, 1),), (4, 4): ((1, 1, 1, 1),),
    (2, 2): ((1, 1),), (3, 8): ((3,),), (6, 8): ((3, 3),),
    (9, 8): ((3, 3, 3),), (12, 8): ((3, 3, 3, 3),),
    (5, 8): ((2, 3), (3, 2)), (7, 8): ((2, 2, 3), (2, 3, 2), (3, 2, 2)),
}


def selected(value):
    """Recognize explicit grouped versions; never infer a policy from meter size."""
    from .metric_segments import selected as segmented
    if segmented(value): return True
    if type(value) is dict:
        if value.get("policy_id") in {GROUPED_POLICY, CONTEXT_POLICY}:
            return True
        if "meter_timeline" in value:
            return selected(value["meter_timeline"])
        plan = value.get("grammar_plan")
        grammar = value.get("grammar", plan.get("policy", {}) if type(plan) is dict else {})
        if type(grammar) is dict:
            return selected(grammar.get("meter_timeline"))
        return False
    return (getattr(value, "policy_id", None) in {GROUPED_POLICY, CONTEXT_POLICY}
            or getattr(getattr(value, "meter_timeline", None), "policy_id", None) in {GROUPED_POLICY, CONTEXT_POLICY})


def normalize_groups(meter, groups):
    if (type(meter) not in (tuple, list) or len(meter) != 2
            or any(type(n) is not int for n in meter) or tuple(meter) not in GROUPS):
        raise ValueError("GROUPED_METER_VALUE")
    if (type(groups) not in (tuple, list) or any(type(n) is not int for n in groups)
            or tuple(groups) not in GROUPS[tuple(meter)]):
        raise ValueError("GROUPED_METER_ORDERED_GROUPS")
    return tuple(groups)


@dataclass(frozen=True, slots=True)
class MetricMeasure:
    measure_index: int
    meter: tuple[int, int]
    beat_groups: tuple[int, ...]
    duration: Fraction
    absolute_start: Fraction
    group_intervals: tuple[tuple[Fraction, Fraction], ...]

    @property
    def nominal_duration(self):
        return Fraction(*self.meter)

    @property
    def metric_phase(self):
        """Metrical position of local zero, never an elapsed-time offset."""
        return self.nominal_duration - self.duration


def _normalize_grouped(value, *, initial_meter, initial_groups, measure_count, section_form=None):
    from .sectional_form import selected_v2, normalize as normalize_form
    long_form = selected_v2({'section_form': section_form})
    if long_form:
        normalize_form(section_form, measure_count)
        if value['policy_id'] != CONTEXT_POLICY:
            raise ValueError('SECTION_FORM_METRIC_TIMELINE_REQUIRED')
    extended = value["policy_id"] == CONTEXT_POLICY
    if measure_count is not None and (type(measure_count) is not int or (not 4 <= measure_count <= 128 if long_form else measure_count not in {8, 16, 32} if extended else not 4 <= measure_count <= 8)):
        raise ValueError("GROUPED_METER_MEASURE_COUNT")
    changes = value["changes"]
    if type(changes) is not list or not 0 <= len(changes) <= (15 if extended else 7):
        raise ValueError("GROUPED_METER_CHANGES")
    active = None
    if initial_meter is not None:
        groups = normalize_groups(initial_meter, initial_groups)
        active = (tuple(initial_meter), groups)
    elif initial_groups is not None:
        raise ValueError("GROUPED_METER_INITIAL_REQUIRED")
    previous, result = 1, []
    for change in changes:
        if type(change) is not dict or set(change) != {"measure_index", "meter", "beat_groups"}:
            raise ValueError("GROUPED_METER_CHANGE_FIELDS")
        number = change["measure_index"]
        if type(number) is not int or not previous < number <= (measure_count or (128 if long_form else 32 if extended else 8)):
            raise ValueError("GROUPED_METER_CHANGE_ORDER_OR_RANGE")
        if type(change["meter"]) is not list or type(change["beat_groups"]) is not list:
            raise ValueError("GROUPED_METER_CHANGE_WIRE")
        groups = normalize_groups(change["meter"], change["beat_groups"])
        state = tuple(change["meter"]), groups
        if state == active:
            raise ValueError("GROUPED_METER_REDUNDANT_CHANGE")
        result.append({"measure_index": number, "meter": list(state[0]), "beat_groups": list(groups)})
        active, previous = state, number
    return {"policy_id": value["policy_id"], "changes": result}


def group_intervals(meter, groups):
    """Ordered exact intervals shared by metrical allocation and its readers."""
    groups = normalize_groups(meter, groups)
    cursor, result = Fraction(0), []
    for group in groups:
        end = cursor + Fraction(group, meter[1])
        result.append((cursor, end))
        cursor = end
    if cursor != Fraction(*meter):
        raise ValueError('GROUPED_METER_EXACT_CLOSURE')
    return tuple(result)


def metric_context(timeline, initial_meter, initial_groups, measure_count, *, section_form=None,
        pickup_duration=None):
    """Reconstruct exact whole-note bar/group intervals from immutable intent."""
    from .metric_segments import selected as segmented, metrics as segment_metrics
    if segmented(timeline):
        if section_form is not None:
            raise ValueError('METRIC_SEGMENT_SECTION_OR_PICKUP_CONFLICT')
        return segment_metrics(timeline,initial_meter,initial_groups,measure_count,pickup_duration=pickup_duration)
    policy = normalize_timeline(timeline, initial_meter=initial_meter,
        initial_groups=initial_groups, measure_count=measure_count, section_form=section_form)
    if policy["policy_id"] not in {GROUPED_POLICY, CONTEXT_POLICY}:
        raise ValueError("GROUPED_METER_POLICY_REQUIRED")
    if pickup_duration is not None and (type(pickup_duration) is not Fraction
            or not Fraction(0) < pickup_duration < Fraction(*initial_meter)):
        raise ValueError("GROUPED_METER_PICKUP_DURATION")
    meter, groups = tuple(initial_meter), tuple(initial_groups)
    changes = {c["measure_index"]: c for c in policy["changes"]}
    prefix, result = Fraction(0), []
    for number in range(1, measure_count + 1):
        if number in changes:
            meter = tuple(changes[number]["meter"])
            groups = tuple(changes[number]["beat_groups"])
        intervals = group_intervals(meter, groups)
        cursor = intervals[-1][1]
        duration = Fraction(*meter)
        if cursor != duration:
            raise ValueError("GROUPED_METER_EXACT_CLOSURE")
        if number == 1 and pickup_duration is not None:
            phase = duration - pickup_duration
            intervals = tuple((max(left, phase) - phase, right - phase)
                for left, right in intervals if right > phase)
            duration = pickup_duration
        result.append(MetricMeasure(number, meter, groups, duration, prefix, tuple(intervals)))
        prefix += duration
    return tuple(result)


def _meter(value, *, wire=False):
    if (type(value) not in ((list,) if wire else (list, tuple)) or len(value) != 2
            or any(type(n) is not int for n in value) or tuple(value) not in METERS):
        raise ValueError("METER_TIMELINE_METER")
    return tuple(value)


def normalize_timeline(value, *, initial_meter=None, measure_count=None, initial_groups=None, section_form=None):
    """Validate a closed ordered policy; never sort or repair requested changes."""
    from .metric_segments import selected as segmented, normalize as normalize_segments
    if segmented(value):
        if section_form is not None: raise ValueError('METRIC_SEGMENT_SECTION_CONFLICT')
        return normalize_segments(value,initial_meter=initial_meter,initial_groups=initial_groups,measure_count=measure_count)
    if type(value) is not dict or set(value) != {"policy_id", "changes"}:
        raise ValueError("METER_TIMELINE_FIELDS")
    if value["policy_id"] in {GROUPED_POLICY, CONTEXT_POLICY}:
        return _normalize_grouped(value, initial_meter=initial_meter,
            initial_groups=initial_groups, measure_count=measure_count, section_form=section_form)
    if type(value["policy_id"]) is not str or value["policy_id"] != POLICY:
        raise ValueError("METER_TIMELINE_POLICY")
    changes = value["changes"]
    if type(changes) is not list or not 1 <= len(changes) <= 4:
        raise ValueError("METER_TIMELINE_CHANGES")
    if measure_count is not None and (type(measure_count) is not int or not 4 <= measure_count <= 16):
        raise ValueError("METER_TIMELINE_MEASURE_COUNT")
    active = _meter(initial_meter) if initial_meter is not None else None
    previous, result = 1, []
    for change in changes:
        if type(change) is not dict or set(change) != {"measure_index", "meter"}:
            raise ValueError("METER_TIMELINE_CHANGE_FIELDS")
        number = change["measure_index"]
        if type(number) is not int or not previous < number <= (measure_count or 16):
            raise ValueError("METER_TIMELINE_CHANGE_ORDER_OR_RANGE")
        meter = _meter(change["meter"], wire=True)
        if meter == active:
            raise ValueError("METER_TIMELINE_REDUNDANT_CHANGE")
        result.append({"measure_index": number, "meter": list(meter)})
        active, previous = meter, number
    return {"policy_id": POLICY, "changes": result}


def meter_for_measure(timeline, initial_meter, measure_index, initial_groups=None, *, section_form=None):
    """Resolve the requested bar state, independently of generated events."""
    from .metric_segments import selected as segmented
    if segmented(timeline):
        active=tuple(initial_meter)
        for change in timeline['changes']:
            if (change['measure_index'],Fraction(*change['onset']))>(measure_index,Fraction(0)):break
            active=tuple(change['meter'])
        return active
    from .sectional_form import selected_v2
    long_form = selected_v2({'section_form': section_form})
    if type(measure_index) is not int or not 1 <= measure_index <= (128 if long_form else 32 if timeline.get("policy_id") == CONTEXT_POLICY else 16):
        raise ValueError("METER_TIMELINE_MEASURE_INDEX")
    if selected(timeline) and initial_groups is None:
        # Numeric time-control lookup can use an already selected timeline
        # without inventing its separately owned initial grouping.
        if (type(initial_meter) not in (tuple, list) or len(initial_meter) != 2
                or any(type(n) is not int for n in initial_meter) or tuple(initial_meter) not in GROUPED_METERS):
            raise ValueError("GROUPED_METER_VALUE")
        row = normalize_timeline(timeline, section_form=section_form)
    else:
        row = normalize_timeline(timeline, initial_meter=initial_meter, initial_groups=initial_groups, section_form=section_form)
    active = tuple(initial_meter) if selected(row) else _meter(initial_meter)
    for change in row["changes"]:
        if change["measure_index"] > measure_index:
            break
        active = tuple(change["meter"])
    return active
