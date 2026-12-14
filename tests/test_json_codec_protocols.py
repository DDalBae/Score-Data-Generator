"""Canonical wire bytes and external-container rejection remain authoritative."""
from collections import UserDict, UserList, OrderedDict
from enum import IntEnum
import math
from types import MappingProxyType

import pytest

from score_data_generator.contracts.json_codec import (
    ContractEncodingError, canonical_json_bytes, parse_json_strict,
)


class Integer(IntEnum):
    ONE = 1


class Text(str):
    pass


class Real(float):
    pass


@pytest.mark.parametrize("wrap", [dict, UserDict, OrderedDict, MappingProxyType])
def test_protocol_containers_and_scalar_subclasses_keep_exact_wire_bytes(wrap):
    value = wrap({Text("z"): UserList([Integer.ONE, Real(-0.0), True, None]),
        "é": (math.nextafter(0., 1.), Real(1.5), Text("\ud55c\uae00"))})
    expected = '{"z":[1,-0.0,true,null],"é":[5e-324,1.5,"\ud55c\uae00"]}'.encode()
    assert canonical_json_bytes(value) == expected
    assert canonical_json_bytes(parse_json_strict(expected)) == expected


@pytest.mark.parametrize("value, message", [
    ({"nested": [float("nan")]}, "non-finite JSON numbers are forbidden"),
    (UserDict(x=Real(float("inf"))), "non-finite JSON numbers are forbidden"),
    (UserList([Text("e\u0301")]), "JSON string must already be NFC-normalized"),
    ({Text("e\u0301"): 1}, "JSON object key must already be NFC-normalized"),
    ({1: "x"}, "JSON object keys must be unique strings"),
    ({"x": b"bytes"}, "unsupported value: bytes"),
    ({"x": bytearray(b"bytes")}, "unsupported value: bytearray"),
    ({"x": {1, 2}}, "unsupported value: set"),
])
def test_nested_external_values_keep_exact_rejection(value, message):
    with pytest.raises(ContractEncodingError) as caught:
        canonical_json_bytes(value)
    assert str(caught.value) == message


def test_external_mapping_duplicate_items_are_still_rejected():
    class DuplicateItems(UserDict):
        def items(self):
            return [("key", 1), ("key", 2)]
    with pytest.raises(ContractEncodingError, match="unique strings"):
        canonical_json_bytes(DuplicateItems())


def test_mutated_external_values_are_validated_again():
    value = {"nested": ["ok"]}
    assert canonical_json_bytes(value) == b'{"nested":["ok"]}'
    value["nested"][0] = "e\u0301"
    with pytest.raises(ContractEncodingError, match="NFC"):
        canonical_json_bytes(value)
