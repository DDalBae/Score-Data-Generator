"""Exact scalar and dataclass contracts shared with the portable reader."""
from dataclasses import fields, is_dataclass
from fractions import Fraction
from types import UnionType
from typing import Any, get_args, get_origin, get_type_hints


def rational(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _wire_value(expected: Any, value: Any, path: str) -> Any:
    """Decode the exact versioned JSON shape, without coercion or defaulting."""
    if expected is Fraction:
        if type(value) is not dict or set(value) != {"numerator", "denominator"}:
            raise ValueError(f"INVALID_RATIONAL_SHAPE:{path}")
        numerator, denominator = value["numerator"], value["denominator"]
        if type(numerator) is not int or type(denominator) is not int or denominator <= 0:
            raise ValueError(f"INVALID_RATIONAL_VALUE:{path}")
        result = Fraction(numerator, denominator)
        if rational(result) != value:
            raise ValueError(f"NONCANONICAL_RATIONAL:{path}")
        return result
    origin, args = get_origin(expected), get_args(expected)
    if origin is UnionType:
        if value is None and type(None) in args:
            return None
        alternatives = tuple(kind for kind in args if kind is not type(None))
        if len(alternatives) == 1:
            return _wire_value(alternatives[0], value, path)
        raise ValueError(f"UNSUPPORTED_WIRE_UNION:{path}")
    if origin is tuple:
        if type(value) is not list:
            raise ValueError(f"EXPECTED_JSON_ARRAY:{path}")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_wire_value(args[0], item, f"{path}[{index}]")
                for index, item in enumerate(value))
        if len(value) != len(args):
            raise ValueError(f"INVALID_ARRAY_CARDINALITY:{path}")
        return tuple(_wire_value(kind, item, f"{path}[{index}]")
            for index, (kind, item) in enumerate(zip(args, value)))
    if expected in {str, int, bool}:
        if type(value) is not expected:
            raise ValueError(f"INVALID_PRIMITIVE_TYPE:{path}")
        return value
    if is_dataclass(expected):
        if type(value) is not dict:
            raise ValueError(f"EXPECTED_JSON_OBJECT:{path}")
        declared = {field.name for field in fields(expected)}
        optional = {field.name for field in fields(expected) if field.metadata.get("omit_none")}
        if set(value) - declared or declared - set(value) - optional:
            raise ValueError(f"INVALID_OBJECT_KEYS:{path}:"
                f"missing={sorted(declared - set(value))}:extra={sorted(set(value) - declared)}")
        if any(name in value and value[name] is None for name in optional):
            raise ValueError(f"NONCANONICAL_OPTIONAL_NULL:{path}")
        hints = get_type_hints(expected)
        return expected(**{name: _wire_value(hints[name], item, f"{path}.{name}")
            for name, item in value.items()})
    raise ValueError(f"UNSUPPORTED_WIRE_TYPE:{path}")
