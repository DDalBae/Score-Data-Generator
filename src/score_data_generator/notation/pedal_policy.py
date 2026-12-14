"""Pure exact-time sustain policy shared by producers and portable readers."""
from fractions import Fraction

POLICY = "piano-sustain-changes-v1"
POLICY_V2 = "piano-independent-pedals-v2"
AXES = ("sustain", "sostenuto", "soft")
STATES = {"sustain": {"off", "half", "full"}, "sostenuto": {"off", "on"}, "soft": {"tre_corde", "una_corda"}}
RELEASED = {"sustain": "off", "sostenuto": "off", "soft": "tre_corde"}
LABELS = {("sustain", "full"): "Ped.", ("sustain", "half"): "1/2 Ped.",
    ("sustain", "off"): "Ped. off", ("sostenuto", "on"): "Sost.",
    ("sostenuto", "off"): "Sost. off", ("soft", "una_corda"): "una corda", ("soft", "tre_corde"): "tre corde"}


def metric_axes_context(family, composition, grammar, pedal):
    """Select independent axes over the exact rational piano clock only.

    Pedal transitions, actual source times and pitch/continuity bounds retain
    their owners. Historical sustain and omitted selections do not opt in.
    """
    return (family == 'piano_grand_staff'
        and (composition or {}).get('policy_id') == 'composable-music-v1'
        and (grammar or {}).get('metric_rhythm', {}).get('policy_id') == 'bounded-rational-rhythm-v1'
        and (grammar or {}).get('continuity', {}).get('policy_id') == 'role-aware-phrase-continuity-v3'
        and (pedal or {}).get('policy_id') == POLICY_V2)


def _get(row, key, default=None):
    return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def axis_actions(timeline, axis):
    return tuple(a for a in _get(timeline, "actions") if _get(a, "axis", "sustain") == axis)


def intervals(timeline):
    """Active intervals only; another pedal never terminates this pedal."""
    return tuple((a, b) for axis in AXES
        for a, b in zip(axis_actions(timeline, axis), axis_actions(timeline, axis)[1:])
        if _get(a, "action") != "up")


def previous_action(timeline, action):
    rows = axis_actions(timeline, _get(action, "axis", "sustain"))
    index = next(i for i, a in enumerate(rows) if _get(a, "control_id") == _get(action, "control_id"))
    if not index:
        raise ValueError("REPEDAL_CHANGE_WITHOUT_PREVIOUS_SAME_AXIS")
    return rows[index - 1]


def label_for(action):
    return LABELS[(_get(action, "axis"), _get(action, "state"))]


def printed_measures(start, end, policy):
    """A released state has no positive-length ink in its next system.

    The release label still belongs to its exact source anchor. Historical v1
    keeps its original inclusive endpoint convention.
    """
    onset = _get(end, 'onset')
    time = Fraction(**onset) if isinstance(onset, dict) else onset
    stop = _get(end, 'measure_index') + 1
    if policy == POLICY_V2 and time == 0:
        stop -= 1
    return tuple(range(_get(start, 'measure_index'), stop))


def is_axis_label(control, timeline):
    if timeline is None or _get(timeline, "policy_id") != POLICY_V2:
        return False
    return any(_get(control, "control_id") == _get(a, "control_id") + "_label"
        and _get(control, "text") == label_for(a) and _get(control, "anchor") == _get(a, "anchor")
        for a in _get(timeline, "actions"))


def _normalize_axes(value, measures, meter):
    if (set(value) != {"policy_id", "part_id", "actions"}
            or value.get("part_id") not in {f"part_{i}" for i in range(1, 9)}
            or type(value.get("actions")) is not list or not 2 <= len(value["actions"]) <= 32):
        raise ValueError("PEDAL_AXES_POLICY_OR_FIELDS")
    result, previous, states = [], {}, dict(RELEASED)
    for row in value["actions"]:
        if type(row) is not dict or set(row) != {"axis", "state", "action", "measure_index", "onset"}:
            raise ValueError("PEDAL_AXES_ACTION_FIELDS")
        axis, state, action = row["axis"], row["state"], row["action"]
        if (type(axis) is not str or axis not in AXES or type(state) is not str or state not in STATES[axis]
                or type(action) is not str or action not in {"down", "change", "up"}
                or type(row["measure_index"]) is not int or not 1 <= row["measure_index"] <= (measures or 128)
                or type(row["onset"]) is not list or len(row["onset"]) != 2
                or any(type(x) is not int for x in row["onset"]) or row["onset"][1] <= 0):
            raise ValueError("PEDAL_AXES_ACTION_VALUE")
        time = Fraction(*row["onset"]); key = (row["measure_index"], time)
        if not 0 <= time < Fraction(*(meter or (4, 4))) or (time * 16).denominator != 1 or axis in previous and key <= previous[axis]:
            raise ValueError("PEDAL_AXES_ORDER_OR_TIME")
        active, selected = states[axis] != RELEASED[axis], state != RELEASED[axis]
        if (action == "down" and (active or not selected)
                or action == "up" and (not active or selected)
                or action == "change" and (axis != "sustain" or not active or not selected)):
            raise ValueError("PEDAL_AXES_INVALID_TRANSITION")
        previous[axis], states[axis] = key, state
        result.append({**row, "onset": [time.numerator, time.denominator]})
    if states != RELEASED:
        raise ValueError("PEDAL_AXES_UNCLOSED_STATE")
    return {**value, "actions": sorted(result, key=lambda r: (r["measure_index"], Fraction(*r["onset"]), AXES.index(r["axis"])))}


def normalize_repedal(value, *, measures=None, meter=None):
    if type(value) is dict and value.get("policy_id") == POLICY_V2:
        return _normalize_axes(value, measures, meter)
    if (type(value) is not dict or set(value) != {"policy_id", "part_id", "actions"}
            or value["policy_id"] != POLICY or type(value["part_id"]) is not str
            or value["part_id"] not in {f"part_{i}" for i in range(1,9)}
            or type(value["actions"]) is not list or not 3 <= len(value["actions"]) <= 6):
        raise ValueError("REPEDAL_POLICY_OR_FIELDS")
    result, previous = [], None
    for index,row in enumerate(value["actions"]):
        if type(row) is not dict or set(row) != {"action","measure_index","onset"}:
            raise ValueError("REPEDAL_ACTION_FIELDS")
        action = "down" if index == 0 else "up" if index == len(value["actions"])-1 else "change"
        onset = row["onset"]
        if (row["action"] != action or type(row["measure_index"]) is not int
                or not 1 <= row["measure_index"] <= (measures or 64)
                or type(onset) is not list or len(onset) != 2
                or any(type(n) is not int for n in onset) or onset[1] <= 0):
            raise ValueError("REPEDAL_ACTION_STATE_OR_TIME")
        time = Fraction(*onset)
        absolute = (row["measure_index"],time)
        if not 0 <= time < Fraction(*(meter or (4,4))) or (time*16).denominator != 1 or previous and absolute <= previous:
            raise ValueError("REPEDAL_ORDER_OR_TIMESTAMP_GRID")
        result.append({**row,"onset":[time.numerator,time.denominator]}); previous=absolute
    return {**value,"actions":result}
