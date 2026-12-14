"""Opt-in bounded drum rhythm choices; old medium 4/4 request is unchanged."""
from copy import deepcopy
from .generation_request import _choices, _object

POLICY = "metered-drum-patterns-v1"


def percussion_music(value, family, *, canonical=False):
    from .generation_request import _music
    source = deepcopy(value)
    notation_selected = 'notation' in source
    notation = source.pop('notation', None)
    variation=source.pop('score_variation',None)
    if variation is not None:
        from score_data_generator.notation.score_variation import expand_music
        source=expand_music({**source,'score_variation':variation},family,canonical=canonical)
        source.pop('score_variation')
    spec = source.pop("percussion")
    from score_data_generator.notation.percussion_groove import selected, context, normalize_tempo
    groove = selected(spec)
    time_selected = 'time_controls' in source
    time_values = source.pop('time_controls', None) if groove else None
    repeat_selected = "measure_repeats" in source
    repeats = source.pop("measure_repeats", None)
    if type(spec) is not dict:raise ValueError("UNSUPPORTED_PERCUSSION_PATTERN_POLICY")
    has_grace = "grace_plan" in spec
    grace = spec.pop("grace_plan", None)
    has_technique = 'technique_plan' in spec
    technique = spec.pop('technique_plan', None)
    _object(spec, {"policy_id", "sticking", "measured_roll", "toms"} | ({'phrase_distribution', 'phrase_response'} if groove else set()), "percussion policy")
    spec = {"sticking": False, "measured_roll": not groove, "toms": family == "drumset", **spec}
    if (not groove and spec.get("policy_id") != POLICY) or any(type(spec[key]) is not bool for key in ("sticking", "measured_roll", "toms")):
        raise ValueError("UNSUPPORTED_PERCUSSION_PATTERN_POLICY")
    if family not in {"drumset", "percussion_single_line"} or family == "percussion_single_line" and spec["toms"]:
        raise ValueError("PERCUSSION_PATTERN_INSTRUMENT_SCOPE")
    if has_grace:
        from score_data_generator.notation.percussion_grace import normalize
        spec["grace_plan"] = normalize(grace)
    if has_technique:
        from score_data_generator.notation.percussion_techniques import normalize
        spec['technique_plan'] = normalize(technique)
    densities, meters = source.pop("densities", ["medium"]), source.pop("meters", [[4, 4]])
    _choices(densities, ("sparse", "medium", "dense"), "percussion density")
    if (type(meters) is not list or not meters or any(type(m) is not list or len(m) != 2
            or any(type(n) is not int for n in m) or tuple(m) not in {(3, 4), (4, 4), (6, 8)} for m in meters)
            or len({tuple(m) for m in meters}) != len(meters)):
        raise ValueError("UNSUPPORTED_PERCUSSION_PATTERN_METER")
    result = {**_music(source, family), "densities": densities, "meters": meters, "percussion": spec}
    if notation_selected:
        from .notation_request import normalize_notation
        result['notation'] = normalize_notation(notation, family, measure_count=max(result['measure_counts']))
    if variation is not None:
        if not groove:
            raise ValueError('SCORE_VARIATION_KIT_REQUIRES_GROOVE')
        result['score_variation']=variation
    if groove:
        if result['measure_counts'] != [8] or len(meters) != 1 or not time_selected:
            raise ValueError('PERCUSSION_GROOVE_CONTEXT')
        result['percussion'] = context(spec, family, 8, meters[0], repeats if repeat_selected else None)
        result['time_controls'] = normalize_tempo(time_values, meters[0])
    if repeat_selected:
        from score_data_generator.notation.measure_repeats import normalize_policy, selected_owner, selected_v2, selected_v3
        repeats = normalize_policy(repeats, 8)
        if groove:
            if not selected_v3(repeats):raise ValueError('PERCUSSION_GROOVE_REQUIRES_V3')
        elif (family != "drumset" or not selected_v2(repeats)
                or selected_owner(repeats) != ("part_1", "voice_1_1")
                or result["measure_counts"] != [8]
                or any(tuple(m) not in {(4, 4), (6, 8)} for m in meters)
                or spec["sticking"] or spec["measured_roll"] or has_grace or has_technique):
            raise ValueError("PERCUSSION_MEASURE_REPEAT_V2_CONTEXT")
        result["measure_repeats"] = repeats
    return result
