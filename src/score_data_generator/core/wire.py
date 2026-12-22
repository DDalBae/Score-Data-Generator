"""JSON projection and metadata of current typed contracts."""
from dataclasses import fields, is_dataclass
from fractions import Fraction
from typing import Any

from score_data_generator.contracts.typed_wire import _wire_value, rational


def json_value(value: Any) -> Any:
    # Most leaves are ordinary scalars. Do not ask dataclasses/Fraction/type
    # machinery about every pitch, identifier and duration numerator.
    if type(value) in (str, int, bool, float, type(None)):
        return value
    if is_dataclass(value):
        return {field.name: json_value(getattr(value, field.name)) for field in fields(value)
            if not (field.metadata.get("omit_none") and getattr(value, field.name) is None)}
    if isinstance(value, Fraction):
        return rational(value)
    if isinstance(value, dict):
        return {key: json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_value(item) for item in value]
    return value


def _wire_payload(value: Any, metadata: dict[str, Any], path: str) -> dict[str, Any]:
    if type(value) is not dict:
        raise ValueError(f"EXPECTED_JSON_OBJECT:{path}")
    for key, expected in metadata.items():
        if key not in value or type(value[key]) is not type(expected) or value[key] != expected:
            raise ValueError(f"UNSUPPORTED_WIRE_METADATA:{path}.{key}")
    return {key: item for key, item in value.items() if key not in metadata}
