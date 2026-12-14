"""Grouped families share typed topology, rhythm/pitch grammar and truth owners."""
from score_data_generator.core.engraving import EngravingPlan
from score_data_generator.core.layout import LayoutFeatures
from score_data_generator.core.score import Score
from score_data_generator.core.score_features import GroupedFeatures, NotationFeatures, ScoreProfile
from dataclasses import replace
from fractions import Fraction
from .grouped_profiles import GROUPED_FAMILIES, grouped_topology


def build_grouped_intent(family, *, measure_count=4, page_count=1, meter=(4, 4), part_count=None, texture='independent', concert_fifths=0, register_profile='normal', time_controls=True):
    count = (2 if family == 'piano_vocal' else 4 if family == 'choir_satb_open' else 6) if part_count is None else part_count
    targets = grouped_targets(family, time_controls)
    value = {'schema_version': 'omr-grouped-intent-v1', 'measure_count': measure_count, 'page_count': page_count, 'meter_count': meter[0], 'meter_unit': meter[1], 'part_count': count, 'texture': texture, 'concert_fifths': concert_fifths, 'register_profile': register_profile, 'time_controls': time_controls, 'targets': targets}
    validate_grouped_intent(value, family)
    return value


def grouped_targets(family, time_controls):
    targets = ["topology:staff_groups", "rest:full_measure"]
    if family == "ensemble_score_bounded":
        targets += ["sound:mixed", "part:transposing", "staff:single_line"]
    if time_controls:
        targets += ["time:tempo", "time:expression", "time:rehearsal", "time:metronome"]
    return sorted(targets)


def validate_grouped_intent(value, family):
    fields = {'schema_version', 'measure_count', 'page_count', 'meter_count', 'meter_unit', 'part_count', 'texture', 'concert_fifths', 'register_profile', 'time_controls', 'targets'}
    if type(value) is not dict or set(value) != fields or value['schema_version'] != 'omr-grouped-intent-v1' or (family not in GROUPED_FAMILIES):
        raise ValueError('INVALID_GROUPED_INTENT')
    numeric = ('measure_count', 'page_count', 'meter_count', 'meter_unit', 'part_count', 'concert_fifths')
    if any((type(value[key]) is not int for key in numeric)) or type(value['time_controls']) is not bool:
        raise ValueError('INVALID_GROUPED_PARAMETER_TYPE')
    measures, pages = (value['measure_count'], value['page_count'])
    if not 1 <= pages <= 4 or not 4 <= measures <= 16 or measures % pages or (not 2 <= measures // pages <= 4):
        raise ValueError('GROUPED_MEASURE_PAGE_BUDGET')
    if (value['meter_count'], value['meter_unit']) not in {(4, 4), (3, 4), (6, 8)}:
        raise ValueError('UNSUPPORTED_GROUPED_METER')
    if value['part_count'] not in ({2} if family == 'piano_vocal' else {4} if family == 'choir_satb_open' else {6, 7, 8}):
        raise ValueError('UNSUPPORTED_GROUPED_PART_COUNT')
    if value['texture'] not in {'independent', 'homophonic', 'imitative'} or value['register_profile'] not in {'normal', 'low', 'high'} or (not -2 <= value['concert_fifths'] <= 2):
        raise ValueError('UNSUPPORTED_GROUPED_MUSIC_PROFILE')
    if type(value['targets']) is not list or value['targets'] != grouped_targets(family, value['time_controls']):
        raise ValueError('INVALID_GROUPED_TARGETS')


def compose_grouped(request):
    from score_data_generator.contracts.composition_request import validate_request_fields
    validate_request_fields(request)
    from score_data_generator.core.score import Score
    from score_data_generator.core.engraving import EngravingPlan
    from score_data_generator.core.notation_features import DisplayMeasure, TonalState
    from score_data_generator.core.layout import SystemLayout
    from score_data_generator.core.grouped_layout import grouped_time_layout
    from .grouped_events import grouped_events, grouped_controls
    intent, identity = request["intent"], request["score_id"]
    validate_grouped_intent(intent, request["family"])
    if request["page_count"] != intent["page_count"]:
        raise ValueError("GROUPED_REQUEST_PAGE_MISMATCH")
    parts, staves, voices, groups = grouped_topology(identity, request["family"], intent["part_count"])
    nominal = Fraction(intent["meter_count"], intent["meter_unit"])
    measures = tuple(DisplayMeasure(f"m_{identity}_{n:03d}", n, nominal, nominal_duration=nominal, display_number=str(n))
        for n in range(1, intent["measure_count"] + 1))
    states = []
    for staff in staves:
        part = next(p for p in parts if p.part_id == staff.part_id)
        bass = part.instrument_id in {"voice_tenor", "voice_bass", "cello", "bassoon"} or part.instrument_id == "piano" and staff.number == 3
        unpitched = staff.sound_kind == "unpitched"
        fifths = 0 if unpitched else intent["concert_fifths"]
        shape, line = ("perc", 1) if unpitched else ("C", 3) if part.instrument_id == "viola" else ("F", 4) if bass else ("G", 2)
        states.append(TonalState(f"state_{identity}_s{staff.number}_m001", 1, Fraction(0), staff.staff_id,
            shape, line, fifths + (2 if part.instrument_id == "clarinet_bb" else 0), intent["meter_count"], intent["meter_unit"],
            part.transposition_semitones, part.transposition_diatonic, concert_key_fifths=fifths,
            beat_groups=(3, 3) if intent["meter_unit"] == 8 else (1,) * intent["meter_count"]))
    events, relations = grouped_events(identity, request["seed"], intent, parts, staves, voices, measures, states)
    score = Score(identity, identity, request["input_plan_id"], request["seed"], request["family"],
        request["split"], parts, staves, voices, measures, events, tuple(states), relations,
        profile=ScoreProfile.GROUPED, notation=NotationFeatures(),
        grouping=GroupedFeatures(staff_groups=groups))
    score = grouped_controls(score, intent, request.get("continuity"))
    if request.get("continuity"):
        from .continuation import extend_document_spans
        score = extend_document_spans(score, request["continuity"], {"layout": {"page_count": intent["page_count"]}})
    score.validate()
    per_page = len(measures) // intent["page_count"]
    systems = []
    for page in range(intent["page_count"]):
        local = measures[page * per_page:(page + 1) * per_page]
        for offset in range(0, len(local), 2):
            ordinal = len(systems) + 1
            systems.append(SystemLayout(f"sys_{identity}_{ordinal:03d}", ordinal, page + 1,
                tuple(m.number for m in local[offset:offset + 2])))
    engraving = EngravingPlan(identity, score.semantic_sha256, "bravura", "Bravura", tuple(systems),
        page_width=2970, page_height=4200, profile="modern_full_score_core_v2",
        layout=LayoutFeatures(engraving_seed=request["engraving_seed"],
                              time_control_layout=grouped_time_layout(score)))
    engraving.validate(score)
    return score, engraving
