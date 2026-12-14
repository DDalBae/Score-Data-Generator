"""Bounded public local-bar selection, independently of native and file I/O."""
from fractions import Fraction
from score_data_generator.core.wire import _wire_value

POLICY = "shared-pulse-local-bars-v1"
METERS = {(2, 4), (3, 4), (4, 4), (3, 8), (6, 8), (9, 8), (12, 8), (5, 8), (7, 8), (2, 2)}


def normalize(value):
    if type(value) is dict and value.get('policy_id')=='part-clock-local-bars-v1':
        from .part_tempo import normalize as part_normalize
        return part_normalize(value)
    if type(value) is dict and value.get("policy_id") == "metrical-free-metrical-v1":
        fields = {"policy_id", "meter", "groups", "bars_before", "bars_after", "quarter_bpm",
            "solo_role", "tempo_beat_unit", "tempo_beat_dots"}
        if (set(value) != fields or value["meter"] not in ([4,4], [6,8])
                or value["groups"] != ([1,1,1,1] if value["meter"] == [4,4] else [3,3])
                or any(type(value[k]) is not int for k in ("bars_before","bars_after","quarter_bpm","tempo_beat_unit","tempo_beat_dots"))
                or (value["bars_before"],value["bars_after"],value["quarter_bpm"],value["tempo_beat_unit"]) != (4,4,96,4)
                or value["tempo_beat_dots"] != (0 if value["meter"] == [4,4] else 1)
                or value["solo_role"] not in ("right_hand_melody", "clarinet_bb")
                or any(type(n) is not int for n in value["meter"]+value["groups"])):
            raise ValueError("CADENZA_SELECTION_FIELDS")
        from copy import deepcopy
        return deepcopy(value)
    if (type(value) is not dict or set(value) != {"policy_id", "parts", "span_duration", "span_count", "quarter_bpm", "flat_tuplet_first_group"}
            or value["policy_id"] != POLICY or type(value["span_count"]) is not int or value["span_count"] != 2
            or type(value["quarter_bpm"]) is not int or value["quarter_bpm"] != 96
            or type(value["flat_tuplet_first_group"]) is not bool
            or type(value["parts"]) is not list or len(value["parts"]) != 3):
        raise ValueError("LOCAL_TIME_SELECTION_FIELDS")
    span = _wire_value(Fraction, value["span_duration"], "temporal.span_duration")
    if not 0 < span <= 8:
        raise ValueError("LOCAL_TIME_SPAN_BOUND")
    for n, row in enumerate(value["parts"]):
        if (type(row) is not dict or set(row) != {"instrument", "meter", "groups", "bars_per_span"}
                or row["instrument"] != ("flute", "clarinet_bb", "cello")[n]
                or type(row["meter"]) is not list or len(row["meter"]) != 2
                or any(type(x) is not int for x in row["meter"]) or tuple(row["meter"]) not in METERS
                or type(row["groups"]) is not list or not row["groups"] or any(type(x) is not int or x <= 0 for x in row["groups"])
                or sum(row["groups"]) != row["meter"][0] or type(row["bars_per_span"]) is not int
                or not 1 <= row["bars_per_span"] <= 16
                or Fraction(*row["meter"]) * row["bars_per_span"] != span):
            raise ValueError("LOCAL_TIME_PART_METER_CLOSURE")
    if value["flat_tuplet_first_group"] and Fraction(value["parts"][0]["groups"][0], value["parts"][0]["meter"][1]) != Fraction(1, 4):
        raise ValueError("LOCAL_TIME_FLAT_TUPLET_GROUP")
    from copy import deepcopy
    return deepcopy(value)
def explain(raw):
    """Pure explanation of the explicit source request; never compose or render."""
    from score_data_generator.contracts import canonical_sha256
    result = {'raw_request_sha256': canonical_sha256(raw), 'native_invocations': 0, 'required_validation': 'NOT_RUN'}
    try:
        if set(raw) != {'family', 'seed', 'split', 'temporal_domain'} or raw['family'] not in ('chamber_score', 'piano_grand_staff') or type(raw['seed']) is not int or (not 0 <= raw['seed'] < 2 ** 63) or (raw['split'] not in {'train', 'validation', 'test'}):
            raise ValueError('LOCAL_TIME_REQUEST_FIELDS')
        selected = normalize(raw['temporal_domain'])
        if selected['policy_id'] == 'part-clock-local-bars-v1' and raw['family'] != 'chamber_score':
            raise ValueError('PART_CLOCK_SOURCE_TOPOLOGY')
        if selected['policy_id'] == 'metrical-free-metrical-v1':
            if (raw['family'] == 'piano_grand_staff') != (selected['solo_role'] == 'right_hand_melody'):
                raise ValueError('CADENZA_SOLO_TOPOLOGY')
    except (ValueError, TypeError, KeyError) as exc:
        return {**result, 'status': 'REJECTED', 'reason': str(exc), 'owner': 'notation.local_time', 'request_path': 'temporal_domain'}
    if selected['policy_id'] == 'part-clock-local-bars-v1':
        return {**result, 'status': 'SELECTED_REQUIRES_QUALIFICATION', 'selected': selected, 'source_api': 'notation.part_tempo.with_part_tempos', 'source_id': 'localtime-' + result['raw_request_sha256'][:24], 'dependencies': ['exact immutable shared-pulse source', 'part-scoped tempo integrals', 'independent sync check'], 'column_semantics': 'nominal_time_columns_not_wall_time', 'performance': 'SOURCE_TIMED_NOT_YET_VERIFIED'}
    if selected['policy_id'] == 'metrical-free-metrical-v1':
        return {**result, 'status': 'SELECTED_REQUIRES_QUALIFICATION', 'selected': selected, 'source_api': 'composition.general.compose_general', 'source_id': 'localtime-' + result['raw_request_sha256'][:24], 'dependencies': ['common Score', 'free sequence anchor', 'typed wait-until-sync', 'region-sync-document-v1', 'independent temporal source/MEI/SVG/package reader'], 'performance': 'UNRESOLVED_FREE_TIME', 'complete_midi_without_realization': 'REJECTED', 'musical_measure_count': 'EIGHT_METRICAL_BARS_PLUS_ONE_UNCOUNTED_FREE_REGION'}
    return {**result, 'status': 'SELECTED_REQUIRES_QUALIFICATION', 'selected': selected, 'source_api': 'composition.general.compose_general', 'source_id': 'localtime-' + result['raw_request_sha256'][:24], 'dependencies': ['common Score', 'local bar closure', 'written/sounding instrument range', 'region-sync-document-v1', 'native part meters and barlines', 'independent temporal source/MEI/SVG/package reader'], 'inherited': ['common Cell and tonal pitch', 'common renderer and staff masks', 'neutral single-page capture'], 'excluded': ['free time', 'independent part clocks', 'part meter changes', 'cross-sync tie', 'navigation', 'TAB'], 'musical_measure_count': 'PER_PART_LOCAL_BARS_NOT_RENDER_WINDOWS', 'performance': 'NOT_COMPUTED'}

