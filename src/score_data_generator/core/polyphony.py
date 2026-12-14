"""Explicit sustained piano texture policy; omitted requests retain old music."""
from dataclasses import dataclass

POLYPHONY_POLICY = "sustained-piano-polyphony-v1"
METER_POLYPHONY_POLICY = "sustained-piano-polyphony-v2"
PHRASE_POLYPHONY_POLICY = "sustained-piano-polyphony-v3"
METER_GROUPS = {(3, 4): (1, 1, 1), (6, 8): (3, 3)}
TEXTURES = ("melody_arpeggio_bass", "chordal_melody", "cross_staff_run")


@dataclass(frozen=True, slots=True)
class PolyphonyPolicy:
    policy_id: str
    texture: str
    piano_voice_count: int
    fast_base: int
    climax_64: bool
    partial_ties: bool
    chord_size: int
    min_fast_per_mille: int
    min_overlap_per_mille: int


@dataclass(frozen=True, slots=True)
class PolyphonyVoice:
    voice_id: str
    role: str


@dataclass(frozen=True, slots=True)
class PolyphonyWindow:
    start_measure: int
    end_measure: int
    fast_voice_id: str
    support_voice_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PolyphonyPlan:
    policy: PolyphonyPolicy
    part_id: str
    voice_roles: tuple[PolyphonyVoice, ...]
    windows: tuple[PolyphonyWindow, ...]


from .phrase_variation import PhraseVariationPlan


@dataclass(frozen=True, slots=True)
class PhrasePolyphonyPlan(PolyphonyPlan):
    phrase_variation: PhraseVariationPlan


def normalize_polyphony(value, *, family=None, meter=None, measures=None, grammar=None):
    if type(value) is dict and value.get('policy_id') == PHRASE_POLYPHONY_POLICY:
        from score_data_generator.notation.phrase_piano import normalize_polyphony as normalize_phrase
        return normalize_phrase(value, family=family, meter=meter, measures=measures, grammar=grammar)
    from score_data_generator.notation.accompaniment_patterns import METERED_POLICY, GROUPED_POLICIES, POLICIES, normalize_policy
    if type(value) is dict and "policy_id" in value and type(value["policy_id"]) is not str:
        raise ValueError("POLYPHONY_POLICY_VALUE")
    if type(value) is dict and value.get("policy_id") in POLICIES:
        row = normalize_policy(value)
        metered = row['policy_id'] == METERED_POLICY
        grouped = row['policy_id'] in GROUPED_POLICIES
        from score_data_generator.notation.meter_timeline import GROUPED_METERS
        if family is not None and family != "piano_grand_staff":
            raise ValueError("ACCOMPANIMENT_SINGLE_PIANO_REQUIRED")
        if meter is not None and tuple(meter) not in (GROUPED_METERS if grouped else {(3, 4), (4, 4)} if metered else {(4, 4)}):
            raise ValueError("ACCOMPANIMENT_COMMON_TIME_ONLY")
        from score_data_generator.notation.sectional_form import selected as form_selected, selected_v2, normalize as normalize_form
        form = form_selected(grammar)
        if form:
            normalize_form(grammar['section_form'], measures)
        if grouped and measures is not None and (type(measures) is not int
                or not (4 <= measures <= 128 if selected_v2(grammar) else measures in {8,16,32} if form else 4 <= measures <= 8)):
            raise ValueError("GROUPED_ACCOMPANIMENT_BAR_COUNT")
        if measures is not None and measures < 4:
            raise ValueError("ACCOMPANIMENT_FOUR_MEASURES_REQUIRED")
        if metered and measures is not None and (type(measures) is not int or measures > 16):
            raise ValueError("METERED_ACCOMPANIMENT_BAR_COUNT")
        return row
    defaults = dict(policy_id=POLYPHONY_POLICY, texture="melody_arpeggio_bass",
        piano_voice_count=3, fast_base=16, climax_64=False, partial_ties=False,
        chord_size=3, min_fast_per_mille=750, min_overlap_per_mille=750)
    if type(value) is not dict or set(value) - set(defaults):
        raise ValueError("POLYPHONY_POLICY_FIELDS")
    row = {**defaults, **value}
    if (row["policy_id"] not in {POLYPHONY_POLICY, METER_POLYPHONY_POLICY, PHRASE_POLYPHONY_POLICY} or row["texture"] not in TEXTURES
            or type(row["piano_voice_count"]) is not int or row["piano_voice_count"] not in {3, 4}
            or type(row["fast_base"]) is not int or row["fast_base"] not in {16, 32}
            or type(row["chord_size"]) is not int or row["chord_size"] not in {2, 3, 4, 5}
            or any(type(row[k]) is not bool for k in ("climax_64", "partial_ties"))
            or any(type(row[k]) is not int or row[k] != 750 for k in ("min_fast_per_mille", "min_overlap_per_mille"))):
        raise ValueError("POLYPHONY_POLICY_VALUE")
    if family is not None and family not in {"piano_grand_staff", "piano_vocal"}:
        raise ValueError("POLYPHONY_REQUIRES_PIANO_PART")
    if meter is not None:
        if row["policy_id"] == POLYPHONY_POLICY and tuple(meter) != (4, 4):
            raise ValueError("POLYPHONY_COMPLETE_COMMON_TIME_ONLY")
        if row["policy_id"] == METER_POLYPHONY_POLICY:
            if tuple(meter) not in METER_GROUPS:
                raise ValueError("POLYPHONY_V2_SIMPLE_TRIPLE_OR_COMPOUND_DUPLE")
            groups = (grammar or {}).get("beat_groups")
            if groups is not None and tuple(groups) != METER_GROUPS[tuple(meter)]:
                raise ValueError("POLYPHONY_V2_METRIC_GROUPS")
    if measures is not None and measures < 4:
        raise ValueError("POLYPHONY_FOUR_BAR_PHRASE_REQUIRED")
    if grammar and (grammar.get("pickup_duration") or grammar.get("midbar_clef")):
        raise ValueError("POLYPHONY_PICKUP_OR_MIDBAR_CLEF_NOT_IMPLEMENTED")
    return row
