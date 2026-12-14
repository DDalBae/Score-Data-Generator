"""Closed engraving wire codecs; optional policy omission preserves old bytes."""
from .layout import LayoutDecision, LayoutFeatures, NativeReadability, SystemLayout
from .layout_candidates import NativeLayoutV1
from .local_layout import NativeLocalVisualV1
from .grouped_layout import GroupedTimeLayoutV1
from .page_layout import PageLayout
from .state_display import StateDisplayPolicy
from .wire import _wire_payload, _wire_value, json_value


_COMMON = {"score_id": str, "semantic_sha256": str, "font_id": str, "font_family": str,
    "systems": tuple[SystemLayout, ...], "profile": str, "page_width": int, "page_height": int,
    "last_system_justification": str}
_LAYOUT = {"engraving_seed": int, "layout_policy": str, "layout_decision": LayoutDecision | None}
_POLICIES = {"native_readability": NativeReadability, "native_layout": NativeLayoutV1,
             "local_visual": NativeLocalVisualV1, "time_control_layout": GroupedTimeLayoutV1, "page_layout": PageLayout}


def encode_engraving(engraving):
    payload = {name: json_value(getattr(engraving, name)) for name in _COMMON}
    if engraving.temporal_document is not None:
        return {"schema_version": "omr_engraving_plan_local_time_v1", "encoded_breaks": True,
            **payload, "temporal_document": json_value(engraving.temporal_document)}
    if engraving.state_display is not None:
        payload['state_display'] = engraving.state_display.as_mapping()
    if engraving.layout is not None:
        payload.update({name: json_value(getattr(engraving.layout, name)) for name in _LAYOUT})
        for name in _POLICIES:
            value = getattr(engraving.layout, name)
            if value is not None:
                payload[name] = value.as_mapping()
    return {"schema_version": "omr_engraving_plan_core_v2" if engraving.layout is not None
            else "omr_engraving_plan_core_v1", "encoded_breaks": True, **payload}


def decode_engraving(value, score=None):
    if type(value) is dict and value.get("schema_version") == "omr_engraving_plan_local_time_v1":
        from .temporal_codec import decode_engraving as decode_temporal
        return decode_temporal(value, score)
    from .engraving import EngravingPlan
    if type(value) is not dict:
        raise ValueError("EXPECTED_JSON_OBJECT:engraving")
    version = value.get("schema_version")
    if version not in {"omr_engraving_plan_core_v1", "omr_engraving_plan_core_v2"}:
        raise ValueError("UNSUPPORTED_WIRE_METADATA:engraving.schema_version")
    payload = _wire_payload(value, {"schema_version": version, "encoded_breaks": True}, "engraving")
    expanded = version == "omr_engraving_plan_core_v2"
    types = _COMMON | (_LAYOUT if expanded else {})
    optional = set(_POLICIES) | {'state_display'} if expanded else set()
    if not set(types) <= set(payload) or set(payload) - set(types) - optional:
        raise ValueError("INVALID_OBJECT_KEYS:engraving")
    decoded = {name: _wire_value(kind, payload[name], "engraving." + name) for name, kind in types.items()}
    layout = None
    if expanded:
        policies = {}
        for name, kind in _POLICIES.items():
            if name in payload:
                if name == "native_readability" and payload[name] is None:
                    raise ValueError("NONCANONICAL_EMPTY_NATIVE_READABILITY_POLICY")
                policies[name] = kind.from_mapping(payload[name])
        layout = LayoutFeatures(**{name: decoded[name] for name in _LAYOUT}, **policies)
    state_display = StateDisplayPolicy.from_mapping(payload['state_display']) if 'state_display' in payload else None
    engraving = EngravingPlan(**{name: decoded[name] for name in _COMMON}, layout=layout,
        state_display=state_display)
    engraving._validate_layout()
    if score is not None:
        engraving.validate(score)
        if layout is not None:
            if layout.local_visual is not None:
                layout.local_visual.validate(score)
            if layout.time_control_layout is not None:
                layout.time_control_layout.validate(score)
    return engraving
