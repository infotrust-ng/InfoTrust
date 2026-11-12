import math

import pytest

from app.services.integrity import canonical_hash, canonical_json_bytes


def test_canonical_json_is_stable_utf8_and_order_independent():
    left = {"z": ["élection", 1], "a": {"b": True, "a": None}}
    right = {"a": {"a": None, "b": True}, "z": ["élection", 1]}
    assert canonical_json_bytes(left) == canonical_json_bytes(right)
    assert canonical_json_bytes(left) == b'{"a":{"a":null,"b":true},"z":["\xc3\xa9lection",1]}'
    assert len(canonical_hash(left)) == 64
    assert canonical_hash(left) == canonical_hash(right)


def test_non_finite_number_is_rejected():
    with pytest.raises(ValueError):
        canonical_json_bytes({"score": math.nan})
