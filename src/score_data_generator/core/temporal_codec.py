"""Strict explicit temporal wire boundary over the existing Score aggregate."""
from .music_types import Part, Staff, Voice, Relation
from .temporal import (LocalEvent, LocalState, LocalTimeDomain, TemporalDocument,
    FreeEvent, FreeRegion, MetricalRegion, CadenzaTimeDomain, LocalBar, WaitUntilSync, PartClockDomain)
from .wire import _wire_value, json_value

from score_data_generator.contracts.score_schema import score_profile, score_metadata
FIELDS = {"score_id": str, "document_id": str, "input_plan_id": str, "seed": int,
    "family": str, "split": str, "parts": tuple[Part, ...], "staves": tuple[Staff, ...],
    "voices": tuple[Voice, ...], "events": tuple[LocalEvent, ...], "state_timeline": tuple[LocalState, ...],
    "relations": tuple[Relation, ...], "accidental_policy": str, "temporal_domain": LocalTimeDomain}


def encode(score):
    return {**score_metadata("local_time"), "time_unit": "whole_note",
        **{k: json_value(getattr(score, k)) for k in FIELDS}}


def decode(value, *, validate=True):
    from .score import Score
    if (type(value) is not dict or set(value) != {*FIELDS, "schema_version", "contract_revision", "feature_profile", "time_unit"}
            or score_profile(value) != "local_time" or value["time_unit"] != "whole_note"):
        raise ValueError("TEMPORAL_SCORE_WIRE_FIELDS")
    fields = {k: _wire_value(t, value[k], "score." + k) for k, t in FIELDS.items()
        if k not in {"events", "temporal_domain"}}
    raw = value["temporal_domain"]
    if type(raw) is dict and raw.get("policy_id") == "metrical-free-metrical-v1":
        types = {"policy_id": str, "local_bars": tuple[LocalBar, ...], "sync_ids": tuple[str, ...],
            "quarter_bpm": int, "waits": tuple[WaitUntilSync, ...], "tempo_beat_unit": int, "tempo_beat_dots": int}
        if set(raw) != {*types, "regions"} or type(raw["regions"]) is not list or type(value["events"]) is not list:
            raise ValueError("FREE_TIME_WIRE_FIELDS")
        regions = tuple(_wire_value(FreeRegion if r.get("kind") == "free" else MetricalRegion, r, "region") for r in raw["regions"])
        fields["temporal_domain"] = CadenzaTimeDomain(**{k:_wire_value(t,raw[k],k) for k,t in types.items()}, regions=regions)
        fields["events"] = tuple(_wire_value(FreeEvent if e.get("anchor",{}).get("kind") == "free_region_sequence"
            else LocalEvent, e, "event") for e in value["events"])
    else:
        fields["temporal_domain"] = _wire_value(PartClockDomain if type(raw) is dict and raw.get('policy_id')=='part-clock-local-bars-v1'
            else LocalTimeDomain, raw, "temporal_domain")
        fields["events"] = _wire_value(tuple[LocalEvent, ...], value["events"], "events")
    result = Score(**fields, measures=())
    if validate:
        result.validate()
    return result


def decode_engraving(value, score=None):
    from .engraving_codec import _COMMON
    from .engraving import EngravingPlan
    fields = {**_COMMON, "temporal_document": TemporalDocument}
    if (type(value) is not dict or set(value) != {*fields, "schema_version", "encoded_breaks"}
            or value["schema_version"] != "omr_engraving_plan_local_time_v1" or value["encoded_breaks"] is not True):
        raise ValueError("TEMPORAL_ENGRAVING_WIRE_FIELDS")
    result = EngravingPlan(**{k: _wire_value(t, value[k], "engraving." + k) for k, t in fields.items()})
    if score is not None:
        result.validate(score)
    return result
