"""Explicit metric rhythm windows; exact time before pitch allocation.

This portable owner describes local ratios separately from effective leaf time.
It is shared by request, the existing planned composer, and reader reconstruction.
"""
from score_data_generator.notation.variation_context import form_graph
from fractions import Fraction

POLICY = "composable-metric-rhythm-v1"
PICKUP_POLICY = "composable-metric-rhythm-v2"
TIMELINE = "bar-meter-timeline-v3"
from .metric_segments import POLICY as SEGMENT_TIMELINE
RATIOS = ((2, 3), (3, 2), (5, 4), (7, 4))
PICKUP_DURATIONS = (Fraction(1, 8), Fraction(1, 4), Fraction(3, 8))


def _get(value, key, default=None):
    return value.get(key, default) if type(value) is dict else getattr(value, key, default)


def _grammar(value):
    """Unwrap public music, typed grammar, or saved musical source."""
    if _get(value, "metric_rhythm") is not None or _get(value, "pickup_duration") is not None:
        return value
    for name in ("grammar", "music", "musical"):
        nested = _get(value, name)
        if nested is not None:
            return _grammar(nested)
    plan = _get(value, "grammar_plan")
    if plan is not None:
        return _grammar(_get(plan, "policy"))
    return value


def selected(value):
    from .rational_tuplets import selected as rational_selected
    if rational_selected(value):
        return True
    if pickup_selected(value):
        return True
    if type(value) is dict:
        if value.get("policy_id") == POLICY:
            return True
        if "metric_rhythm" in value:
            return selected(value["metric_rhythm"])
        return selected(value.get("grammar", value.get("grammar_plan", {}).get("policy")))
    return getattr(getattr(value, "metric_rhythm", None), "policy_id", None) == POLICY


def pickup_selected(value):
    grammar = _grammar(value)
    return _get(_get(grammar, "metric_rhythm", grammar), "policy_id") == PICKUP_POLICY or rational_pickup(grammar)


def rational_pickup(value):
    grammar=_grammar(value)
    return (_get(_get(grammar,'metric_rhythm'),'policy_id')=='bounded-rational-rhythm-v1'
        and _get(_get(grammar,'meter_timeline'),'policy_id')==SEGMENT_TIMELINE
        and _get(grammar,'pickup_duration') is not None)


def body_source_index(body_index, *, pickup=False):
    """Map a body ordinal once; public state/time indices are already source indices."""
    if type(body_index) is not int or body_index < 1 or type(pickup) is not bool:
        raise ValueError("METRIC_RHYTHM_BODY_INDEX")
    return body_index + int(pickup)


def body_measure_count(source_count, *, pickup=False):
    if (type(source_count) is not int or type(pickup) is not bool
            or source_count < 1 + int(pickup)):
        raise ValueError("METRIC_RHYTHM_SOURCE_COUNT")
    return source_count - int(pickup)


def pickup_duration_from_grammar(value):
    """Read the one length authority, preserving strict saved rational shape."""
    grammar = _grammar(value)
    value = _get(grammar, "pickup_duration")
    if not pickup_selected(grammar):
        if value is not None:
            raise ValueError("METRIC_RHYTHM_PICKUP_REQUIRES_V2")
        return None
    if type(value) is Fraction:
        duration = value
    elif type(value) is dict:
        if (set(value) != {'numerator','denominator'}
                or any(type(n) is not int or n.bit_length() > 64 for n in value.values())
                or value['denominator'] <= 0):
            raise ValueError('METRIC_RHYTHM_PICKUP_RATIONAL')
        duration = Fraction(value['numerator'],value['denominator'])
        if value != {'numerator':duration.numerator,'denominator':duration.denominator}:
            raise ValueError('METRIC_RHYTHM_PICKUP_NONCANONICAL')
    elif type(value) is list:
        duration = rational(value, positive=True)
    else:
        raise ValueError("METRIC_RHYTHM_PICKUP_DURATION")
    if duration not in PICKUP_DURATIONS:
        raise ValueError("METRIC_RHYTHM_PICKUP_DURATION")
    return duration


def validate_pickup_context(grammar, *, meter=None, measure_count=None):
    """The new temporal opt-in does not widen historical metric policies."""
    from .sectional_form import selected_v2
    duration = pickup_duration_from_grammar(grammar)
    if duration is None:
        return None
    timeline = _get(grammar, "meter_timeline")
    changes = _get(timeline, "changes", ())
    if rational_pickup(grammar):
        if (measure_count is not None and (type(measure_count) is not int or not 9<=measure_count<=32)
                or any(_get(c,'measure_index')==1 for c in changes)
                or meter is not None and duration>=Fraction(*meter)):
            raise ValueError('METRIC_SEGMENT_PICKUP_CONTEXT')
        return duration
    def allowed_meter(value, choices):
        return (type(value) in (tuple, list) and len(value) == 2
            and all(type(n) is int for n in value) and tuple(value) in choices)
    if (not selected_v2(grammar) or _get(timeline, "policy_id") != TIMELINE
            or measure_count is not None and (type(measure_count) is not int or not 9 <= measure_count <= 64)
            or meter is not None and not allowed_meter(meter, {(4, 4), (6, 8)})
            or type(changes) not in (tuple, list) or len(changes) > 2
            or any(not allowed_meter(_get(change, "meter"), {(3, 4), (4, 4), (6, 8)}) for change in changes)
            or meter is not None and duration >= Fraction(*meter)):
        raise ValueError("METRIC_RHYTHM_PICKUP_CONTEXT")
    return duration


def secondary_partitions(intervals, starts, levels):
    """Return indices *after* which only the primary beam continues.

    Expose eighth pulses within a compound beat or a very fast simple
    beat. Leave four regular sixteenths in a quarter intact. A cut must
    leave at least two linked stems on both sides, including after any
    preceding cut. Nongrid tuplets and explicit subdivisions are separate.
    """
    if len(starts) < 4:
        return ()
    group = next(((a, b) for a, b in intervals if a <= starts[0] <= starts[-1] < b), None)
    if not group or (group[1] - group[0] <= Fraction(1, 4) and max(levels) < 3):
        return ()
    cuts = []
    begin = 0
    for j in range(2, len(starts)-1):
        if (j - begin >= 2 and min(levels[j-2:j+2]) >= 2
                and ((starts[j] - group[0]) * 8).denominator == 1):
            cuts.append(j - 1)
            begin = j
    return tuple(cuts)


def metric_context_from_grammar(grammar, initial_meter, initial_groups, measure_count):
    """Actual time and clipped groups; phase is used only for metric strength."""
    from .meter_timeline import metric_context
    row = _grammar(grammar)
    if type(row) is not dict:
        # Typed composer callers serialize here; portable wire readers never
        # import the Score/codec package.
        from score_data_generator.core.wire import json_value
        row = json_value(row)
    pickup = validate_pickup_context(row, meter=initial_meter, measure_count=measure_count)
    return metric_context(row["meter_timeline"], initial_meter, initial_groups, measure_count,
        section_form=row.get("section_form"), pickup_duration=pickup)


def rational(value, *, positive=False):
    if (type(value) not in (tuple, list) or len(value) != 2
            or any(type(n) is not int or n.bit_length() > 64 for n in value)
            or not 1 <= value[1] <= 2**20 or value[0] < (1 if positive else 0)):
        raise ValueError("METRIC_RHYTHM_FRACTION")
    return Fraction(*value)


def _ratio(value, allowed=RATIOS):
    if (type(value) is not list or len(value) != 2
            or any(type(n) is not int for n in value) or tuple(value) not in allowed):
        raise ValueError("METRIC_RHYTHM_LOCAL_RATIO")
    return tuple(value)


def normalize(value, *, metrics=None):
    from .rational_tuplets import selected as rational_selected, normalize as normalize_rational
    if rational_selected(value):
        return normalize_rational(value, metrics=metrics)
    context = value.get('context') if type(value) is dict else None
    if (type(value) is not dict or set(value) - {"slurs", "context"} != {"policy_id", "variation_seed", "windows"}
            or type(value["policy_id"]) is not str or value["policy_id"] not in {POLICY, PICKUP_POLICY}
            or type(value["variation_seed"]) is not int
            or not 0 <= value["variation_seed"] <= 15 or type(value["windows"]) is not list
            or len(value["windows"]) > 256 or 'context' in value and context not in ('controlled-form-v2', 'rule-sampled-music-v2')):
        raise ValueError("METRIC_RHYTHM_SELECTION")
    pickup = value["policy_id"] == PICKUP_POLICY
    if pickup and context != "controlled-form-v2":
        raise ValueError("METRIC_RHYTHM_PICKUP_CONTROLLED_CONTEXT")
    result, ends = [], {}
    for row in value["windows"]:
        fields = {"voice_id", "measure_index", "onset", "kind", "ratio", "span", "pattern"}
        if type(row) is not dict or row.get("kind") not in {"flat", "mixed", "nested"}:
            raise ValueError("METRIC_RHYTHM_WINDOW")
        if row["kind"] == "nested":
            fields |= {"inner_ratio", "inner_slot"}
        if set(row) != fields:
            raise ValueError("METRIC_RHYTHM_WINDOW_FIELDS")
        import re
        if (type(row["voice_id"]) is not str or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", row["voice_id"]) is None
                or type(row["measure_index"]) is not int or not (2 if pickup else 1) <= row["measure_index"] <= (128 if context == 'rule-sampled-music-v2' else 64 if context else 32)):
            raise ValueError("METRIC_RHYTHM_OWNER_OR_BAR")
        start, span = rational(row["onset"]), rational(row["span"], positive=True)
        ratio = _ratio(row["ratio"])
        if row["kind"] == "nested":
            _ratio(row["ratio"], ((3, 2), (5, 4)))
            _ratio(row["inner_ratio"], ((3, 2), (5, 4)))
            if (span != Fraction(1, 4) or type(row["inner_slot"]) is not int
                    or not 0 <= row["inner_slot"] < ratio[0]):
                raise ValueError("METRIC_RHYTHM_NESTED_WINDOW")
        elif row["kind"] == "mixed" and span not in (Fraction(1, 8), Fraction(1, 4), Fraction(1, 2)):
            raise ValueError("METRIC_RHYTHM_MIXED_SPAN")
        if row["pattern"] not in ({"notes", "last_rest"} if row["kind"] == "flat" else
                {"long_short", "long_short_rest"} if row["kind"] == "mixed" else
                {"notes", "last_rest", "long_short", "long_short_rest"}):
            raise ValueError("METRIC_RHYTHM_PATTERN")
        key = row["voice_id"], row["measure_index"]
        if start < ends.get(key, Fraction(0)):
            raise ValueError("METRIC_RHYTHM_WINDOW_ORDER_OR_OVERLAP")
        ends[key] = start + span
        if metrics is not None and (row["measure_index"] > len(metrics)
                or start + span > metrics[row["measure_index"] - 1].duration):
            raise ValueError("METRIC_RHYTHM_CROSS_BAR")
        item = {**row, "onset": [start.numerator, start.denominator], "span": [span.numerator, span.denominator]}
        leaves(item)  # Bound notation, product arithmetic, and closure at admission.
        result.append(item)
    canonical = {"policy_id": value["policy_id"], "variation_seed": value["variation_seed"], "windows": result}
    if context:
        canonical['context'] = context
    if "slurs" in value:
        slurs = value["slurs"]
        if (type(slurs) is not list or not 1 <= len(slurs) <= 16 or any(type(s) is not dict
                or set(s) - {"group"} != {"voice_id", "measure_index"} or type(s["voice_id"]) is not str
                or "group" in s and (not context or type(s["group"]) is not int or not 0 <= s["group"] < 12)
                or type(s["measure_index"]) is not int or not 1 <= s["measure_index"] <= (len(metrics) if metrics else 128 if context == 'rule-sampled-music-v2' else 64 if context else 32)
                for s in slurs) or len({(s["voice_id"], s["measure_index"]) for s in slurs}) != len(slurs)):
            raise ValueError("METRIC_RHYTHM_SLUR_SELECTION")
        if metrics is not None:
            for slur in slurs:
                if 'group' not in slur:
                    continue
                number = slur['measure_index']
                intervals = metrics[number-1].group_intervals
                if slur['group'] >= len(intervals):
                    raise ValueError("METRIC_RHYTHM_SLUR_GROUP")
                a,b = intervals[slur['group']]
                if any(w['measure_index']==number and w['voice_id']==slur['voice_id']
                       and Fraction(*w['onset']) < b and a < Fraction(*w['onset']) + Fraction(*w['span'])
                       for w in result):
                    raise ValueError("METRIC_RHYTHM_SLUR_GROUP_OVERLAP")
        canonical["slurs"] = [dict(s) for s in slurs]
    return canonical


def leaves(window):
    """(base, effective ratio, rest), inner slice, and local inner ratio.

    A doubled leaf consumes two numerator units. The parent encompasses every
    leaf while the inner relation encompasses its contiguous replacement slice.
    """
    outer = tuple(window["ratio"])
    span = rational(window["span"], positive=True)
    base = Fraction(outer[1], 1) / span
    if base.denominator != 1 or base not in {2, 4, 8, 16, 32}:
        raise ValueError("METRIC_RHYTHM_NOTATED_BASE")
    base = int(base)
    nested = window["kind"] == "nested"
    local = tuple(window["inner_ratio"]) if nested else outer
    pattern = window["pattern"]
    weights = [2] + [1] * (local[0] - 2) if pattern.startswith("long_short") else [1] * local[0]
    inner_base = base * local[1] if nested else base
    ratio = (outer[0] * local[0], outer[1] * local[1]) if nested else outer
    packet = tuple((inner_base // w, ratio, i == len(weights) - 1 and pattern.endswith("rest"))
        for i, w in enumerate(weights))
    if any(b not in {1, 2, 4, 8, 16, 32, 64} for b, _, _ in packet):
        raise ValueError("METRIC_RHYTHM_LEAF_BASE")
    inner_range = None
    if nested:
        slot = window["inner_slot"]
        packet = ((base, outer, False),) * slot + packet + ((base, outer, False),) * (outer[0] - slot - 1)
        inner_range = slot, slot + len(weights)
    actual = sum((Fraction(1, b) * Fraction(r[1], r[0]) for b, r, _ in packet), Fraction(0))
    if actual != span or actual.denominator > 2**20:
        raise ValueError("METRIC_RHYTHM_EFFECTIVE_CLOSURE")
    return packet, inner_range, local if nested else None


def check_context(family, intent):
    """Closed opt-in context, with existing engines retaining their old guards."""
    from .music_features import resolve_presentation
    grammar = intent.get('grammar', {})
    from .rule_music import instrumental_route
    rule_route = instrumental_route(intent, family)
    rule_tab = rule_route is not None and rule_route.logical_family == 'fretted_guitar'
    pickup = pickup_selected(grammar)
    if grammar.get('metric_rhythm', {}).get('context') == 'rule-sampled-music-v2':
        from .rule_sampling import long_selected, validate_length
        if not long_selected(intent.get('score_variation')):
            raise ValueError('METRIC_RHYTHM_LONG_RULE_AUTHORITY')
        validate_length(intent['score_variation'], intent['measure_count'])
    if 'context' in grammar.get('metric_rhythm', {}) and (not form_graph(intent.get('score_variation'))):
        raise ValueError('METRIC_RHYTHM_CONTROLLED_CONTEXT')
    if pickup and (not rational_pickup(grammar)) and (not form_graph(intent.get('score_variation'))):
        raise ValueError('METRIC_RHYTHM_PICKUP_CONTROLLED_CONTEXT')
    from .sectional_form import selected_v2
    form = selected_v2(grammar)
    from .pedal_policy import metric_axes_context
    metric_pedals = metric_axes_context(family, intent.get('composition'), grammar, intent.get('repedal'))
    if family not in {'piano_grand_staff', 'ensemble_score_bounded'} or intent.get('composition', {}).get('policy_id') != 'composable-music-v1' or grammar.get('meter_timeline', {}).get('policy_id') not in {TIMELINE, SEGMENT_TIMELINE} or (not 4 <= intent['measure_count'] <= 128 if form else not 9 <= intent['measure_count'] <= 32 if rational_pickup(grammar) else intent['measure_count'] not in {8, 16, 32}) or (intent['page_count'] != 1) or (intent['register_profile'] != 'normal') or (intent['rest_plan'] != 'none') or (intent['navigation'] != 'none') or any((k in intent for k in (*(() if rule_tab else ('tablature',)), *(() if metric_pedals else ('repedal',)), 'rhythm_section', 'measure_repeats', 'ensemble_interaction', *(() if 'score_variation' in intent else ('beat_repeats',))))):
        raise ValueError('METRIC_RHYTHM_COMPOSABLE_CONTEXT')
    page = intent.get('page_layout', {})
    if page.get('policy_id') != 'printable-score-page-v1' or page.get('profile') != 'standard' or page.get('length_mode') != 'fixed' or (page.get('page_format') != 'A4_portrait'):
        raise ValueError('METRIC_RHYTHM_PAGE_CONTEXT')
    if family == 'piano_grand_staff':
        if intent.get('polyphony', {}).get('policy_id') not in {'grouped-piano-accompaniment-v1', 'grouped-piano-accompaniment-v2', *({'planned-piano-textures-v1', 'planned-piano-textures-v2', 'planned-piano-textures-v3', 'difficulty-planned-piano-textures-v1', 'rule-planned-piano-textures-v1'} if 'score_variation' in intent else set())} or grammar.get('continuity', {}).get('policy_id') != 'role-aware-phrase-continuity-v3' or intent['part_count'] != 1:
            raise ValueError('METRIC_RHYTHM_PIANO_DEPENDENCIES')
    else:
        parts = intent.get('instrumentation', {}).get('parts', [])
        from .capability_routing import MIXED_POLICY
        max_parts = 8 if rule_route is not None and rule_route.policy_id == MIXED_POLICY else 4
        if not (1 if rule_route else 2) <= len(parts) <= max_parts or intent['part_count'] != len(parts) or (rule_route is None and any((p['instrument_id'] not in {'flute', 'clarinet_bb', 'cello'} for p in parts))) or ('polyphony' in intent) or ('continuity' in grammar):
            raise ValueError('METRIC_RHYTHM_INSTRUMENTAL_DEPENDENCIES')
        if pickup and [p['instrument_id'] for p in parts] != ['flute', 'clarinet_bb', 'cello']:
            raise ValueError('METRIC_RHYTHM_PICKUP_INSTRUMENTATION')
    metrics = metric_context_from_grammar(grammar, (intent['meter_count'], intent['meter_unit']), grammar['beat_groups'], intent['measure_count'])
    normalize(grammar['metric_rhythm'], metrics=metrics)
    if form:
        from .tonal_context import check_context as check_tonal
        from .harmony_response import check_context as check_response
        check_tonal(family, intent)
        check_response(family, intent)
    resolve_presentation(intent)


def validate_canonical_grammar(value, *, meter, measure_count, family):
    """Portable closed wire boundary, without planner/composer imports."""
    from .meter_timeline import normalize_timeline
    from .state_context import normalize as normalize_state
    from .phrase_continuity import normalize_continuity
    from .sectional_form import selected_v2
    form = selected_v2(value)
    pickup = pickup_selected(value)
    tonal = form and 'tonal_context' in value
    required = {"policy_id", "style", "mode", "minor_policy", "beat_groups", "meter_display",
        "rhythm_targets", "pickup_duration", "key_changes", "midbar_clef", "metric_rhythm",
        "meter_timeline", "tuplet_presentation", "state_context"}
    if (type(value) is not dict or set(value) - {"continuity", "section_form", *({'tonal_context'} if form else set())} != required
            or family not in {"piano_grand_staff", "ensemble_score_bounded"}
            or type(measure_count) is not int or (not 4 <= measure_count <= 128 if form else not 9<=measure_count<=32 if rational_pickup(value) else measure_count not in {8, 16, 32})
            or value["policy_id"] != "planned-tonal-rhythm-v1" or value["style"] != "naturalistic"
            or (value["mode"] != "major" or value["minor_policy"] != "natural") and not tonal
            or value["rhythm_targets"] != [] or value["pickup_duration"] is not None and not pickup
            or value["midbar_clef"] is not False or value["meter_display"] != "numeric"
            or value["tuplet_presentation"] != {"number_format": "ratio", "bracket": "visible", "beam_subdivision": 0}):
        raise ValueError("METRIC_RHYTHM_CANONICAL_GRAMMAR")
    if "section_form" in value:
        from .sectional_form import normalize as normalize_form
        normalize_form(value["section_form"], measure_count)
    timeline = value["meter_timeline"]
    if (timeline.get("policy_id") not in {TIMELINE, SEGMENT_TIMELINE} or timeline != normalize_timeline(timeline,
            initial_meter=meter, initial_groups=value["beat_groups"], measure_count=measure_count, section_form=value.get('section_form'))):
        raise ValueError("METRIC_RHYTHM_CANONICAL_TIMELINE")
    metrics = metric_context_from_grammar(value, meter, value["beat_groups"], measure_count)
    if value["metric_rhythm"] != normalize(value["metric_rhythm"], metrics=metrics):
        raise ValueError("METRIC_RHYTHM_CANONICAL_WINDOWS")
    changes = value["key_changes"]
    if (type(changes) is not list or len(changes) > (16 if tonal else 3) or any(type(c) is not dict
            or set(c) != {"measure_index", "concert_fifths", "mode", "minor_policy"}
            or type(c["measure_index"]) is not int or not 2 <= c["measure_index"] <= measure_count
            or type(c["concert_fifths"]) is not int or not -7 <= c["concert_fifths"] <= 7
            or (c["mode"] != "major" or c["minor_policy"] != "natural") and not tonal for c in changes)
            or [c["measure_index"] for c in changes] != sorted({c["measure_index"] for c in changes})):
        raise ValueError("METRIC_RHYTHM_CANONICAL_KEYS")
    if tonal:
        from .tonal_context import grammar_scope
        grammar_scope(value, family=family, meter=meter, measures=measure_count)
    if value["state_context"] != normalize_state(value["state_context"], measure_count=measure_count if form or rational_pickup(value) else 8):
        raise ValueError("METRIC_RHYTHM_CANONICAL_STATE")
    continuity = value.get("continuity")
    if family == "piano_grand_staff":
        if (type(continuity) is not dict or continuity != normalize_continuity(continuity)
                or continuity["policy_id"] != "role-aware-phrase-continuity-v3"):
            raise ValueError("METRIC_RHYTHM_CONTINUITY_REQUIRED")
    elif continuity is not None:
        raise ValueError("METRIC_RHYTHM_INSTRUMENTAL_CONTINUITY")


def normalize_grammar_context(value, *, meter=None, measure_count=None, family=None, fifths=None, music_context=None):
    from score_data_generator.planning.grammar_request import normalize_grammar
    from .meter_timeline import normalize_timeline
    from .state_context import normalize as normalize_state
    from .sectional_form import selected_v2
    form = selected_v2(value)
    pickup = pickup_selected(value)
    if pickup and type(value.get("pickup_duration")) is not list:
        raise ValueError("GRAMMAR_PICKUP_DURATION")
    if form and measure_count is None:
        from .sectional_form import normalize as normalize_form
        measure_count = sum(s['measure_count'] for s in normalize_form(value['section_form'])['sections'])
    extra = {"metric_rhythm", "meter_timeline", "tuplet_presentation", "continuity", "state_context", "section_form"}
    pickup_duration = pickup_duration_from_grammar(value) if pickup else None
    # The ordinary field owner still validates spelling, keys, and all types.
    # Its historical tonal guard remains complete-bar-only.  The new owner's
    # strict length validation above and full context below own the opt-in.
    if pickup:
        extra.add("pickup_duration")
    base = normalize_grammar({k: v for k, v in value.items() if k not in extra},
        meter=meter, measure_count=measure_count, family=None, fifths=fifths, music_context=music_context)
    if pickup:
        base["pickup_duration"] = [pickup_duration.numerator, pickup_duration.denominator]
    if (family not in {None, "piano_grand_staff", "ensemble_score_bounded"}
            or measure_count is not None and (not 4 <= measure_count <= 128 if form else not 9<=measure_count<=32 if rational_pickup(value) else measure_count not in {8, 16, 32})
            or base["style"] != "naturalistic" or base["mode"] != "major" and not (form and 'tonal_context' in base)
            or base["rhythm_targets"] or base["pickup_duration"] is not None and not pickup
            or base["midbar_clef"] or base["meter_display"] != "numeric"
            or set(base) - {"policy_id", "style", "mode", "minor_policy", "beat_groups", "meter_display",
                "rhythm_targets", "pickup_duration", "key_changes", "midbar_clef", *({'tonal_context'} if form else set())}):
        raise ValueError("METRIC_RHYTHM_GRAMMAR_CONTEXT")
    timeline = normalize_timeline(value.get("meter_timeline"), initial_meter=meter,
        initial_groups=base["beat_groups"] if meter is not None else None, measure_count=measure_count, section_form=value.get('section_form'))
    if timeline["policy_id"] not in {TIMELINE, SEGMENT_TIMELINE}:
        raise ValueError("METRIC_RHYTHM_TIMELINE_DEPENDENCY")
    display = {"number_format": "ratio", "bracket": "visible", "beam_subdivision": 0}
    if value.get("tuplet_presentation", display) != display:
        raise ValueError("METRIC_RHYTHM_VISIBLE_LOCAL_RATIOS_REQUIRED")
    context_grammar = {**base, "meter_timeline": timeline, "metric_rhythm": value["metric_rhythm"],
        **({"section_form": value["section_form"]} if "section_form" in value else {})}
    if pickup:
        validate_pickup_context(context_grammar, meter=meter, measure_count=measure_count)
    metric = metric_context_from_grammar(context_grammar, meter, base["beat_groups"], measure_count) if meter is not None and measure_count is not None else None
    base.update(meter_timeline=timeline, metric_rhythm=normalize(value["metric_rhythm"], metrics=metric),
        tuplet_presentation=display,
        state_context=normalize_state(value.get("state_context", {"policy_id": "pitched-state-context-v1", "clef_changes": [], "ties": []}), measure_count=measure_count if (form or rational_pickup(value)) and measure_count is not None else 8))
    if "section_form" in value:
        from .sectional_form import normalize as normalize_form
        base["section_form"] = normalize_form(value["section_form"], measure_count)
    if "continuity" in value:
        from score_data_generator.core.continuity import normalize_continuity
        base["continuity"] = normalize_continuity(value["continuity"])
        if base["continuity"]["policy_id"] != "role-aware-phrase-continuity-v3" or family == "ensemble_score_bounded":
            raise ValueError("METRIC_RHYTHM_CONTINUITY_DEPENDENCY")
    elif family == "piano_grand_staff":
        raise ValueError("METRIC_RHYTHM_CONTINUITY_REQUIRED")
    if family is not None and meter is not None and measure_count is not None:
        validate_canonical_grammar(base, meter=meter, measure_count=measure_count, family=family)
    return base


def validate_music_selection(music, family):
    """Public axes/view boundary; actual intents undergo check_context as well."""
    from .sectional_form import selected_v2
    form = selected_v2(music)
    pickup = pickup_selected(music)
    if (family not in {"piano_grand_staff", "ensemble_score_bounded"}
            or music.get("composition", {}).get("policy_id") != "composable-music-v1"
            or music["page_counts"] != [1] or music["register_profiles"] != ["normal"]
            or any(type(n) is not int or (not 4 <= n <= 128 if form else not 9<=n<=32 if rational_pickup(music) else n not in {8, 16, 32}) for n in music["measure_counts"])
            or music["continuity_spans"] or music["tie_at_page_boundary"]):
        raise ValueError("METRIC_RHYTHM_REQUEST_AXES")
    if pickup:
        if not rational_pickup(music) and not form_graph(music.get('score_variation')):
            raise ValueError('METRIC_RHYTHM_PICKUP_CONTROLLED_CONTEXT')
        for meter in music['meters']:
            for count in music['measure_counts']:
                validate_pickup_context(music['grammar'], meter=meter, measure_count=count)
    view = music["views"]
    if 'cue_overlay' in view:
        from .part_cue_overlay import validate_music_selection as validate_cue_selection
        from .difficulty import V2_POLICY as difficulty_policy
        if not (family=='ensemble_score_bounded' and form
                and music.get('score_variation',{}).get('policy_id')==difficulty_policy):
            raise ValueError('METRIC_RHYTHM_CUE_EXPLICIT_CONTEXT')
        validate_cue_selection(music,family)
        return
    from .rule_music import instrumental_route
    route = instrumental_route(music, family)
    tab = route is not None and route.logical_family == 'fretted_guitar'
    if (set(view) - {"part_indices", "page_count", "compress_rests", "written_policy", "parent_count", "bundle_policy", "page_layout", "page_components", "harmony_policy", "ossia_views", *({'tab_part_indices'} if tab else set()), *({'ensemble_views'} if route is not None and music.get('ensemble_context') else set())}
            or view["page_count"] != 1 or view["compress_rests"] is not False
            or view["written_policy"] != "written" or view["parent_count"] is not None
            or view.get("harmony_policy", "written") != "written"):
        raise ValueError("METRIC_RHYTHM_VIEW_SCOPE")
    if family == "piano_grand_staff":
        if view["part_indices"] or "bundle_policy" in view:
            raise ValueError("METRIC_RHYTHM_PIANO_VIEW")
    else:
        from .instrumental_views import instrumentation
        parts = instrumentation(music.get("instrumentation"), rule_selection=music.get('score_variation'),
            guitar_chart=music.get('tablature', {}).get('harmony_chart'))
        from .metric_segments import selected as segmented
        from .rational_tuplets import crosses
        if (segmented(music) or crosses(music['grammar'])) and not view['part_indices'] and 'bundle_policy' not in view:
            return  # These explicit temporal contexts may select full score alone.
        if pickup and [p['instrument_id'] for p in parts] != ['flute', 'clarinet_bb', 'cello']:
            raise ValueError('METRIC_RHYTHM_PICKUP_INSTRUMENTATION')
        if ('bundle_policy' not in view and music.get('tempo_timeline',{}).get('policy_id')=='anchored-tempo-curve-v2'):
            indices=view['part_indices']
            if (type(indices) is not list or not 1<=len(indices)<=2 or len(set(indices))!=len(indices)
                    or any(type(n) is not int or not 1<=n<=len(parts) for n in indices)):
                raise ValueError('METRIC_RHYTHM_EXPLICIT_SUBSET')
            return
        from .difficulty import selected as difficulty_selected
        variation = music.get('score_variation', {})
        from .rule_sampling import selected as rule_selected
        if (tab and rule_selected(variation) and len(parts) == 1
                and 'bundle_policy' not in view and view['part_indices'] == [1]
                and view.get('tab_part_indices') == [1] and 'page_components' in view):
            # Explicit view-component selection may qualify the one existing
            # guitar part in both representations. This adds no part, changes
            # no source owner, and leaves historical metric view guards intact.
            from .view_page_components import ViewPageComponents
            ViewPageComponents.from_mapping(view['page_components'])
            return
        if (rule_selected(variation) and 'bundle_policy' not in view and view['part_indices'] == []):
            return  # Explicit routing may qualify a full score before all-parts selection.
        if (difficulty_selected(variation) and 'batch' in variation
                and 'bundle_policy' not in view and view['part_indices'] == []):
            # Only this explicit source survey/print mode admits full-only.
            # An all-parts selection still requires every original part.
            return
        if (view.get("bundle_policy") != {"policy_id": "instrumental-all-parts-v2"}
                or view["part_indices"] != list(range(1, len(parts) + 1))
                or any(type(n) is not int for n in view["part_indices"])):
            raise ValueError("METRIC_RHYTHM_ALL_PARTS_REQUIRED")
