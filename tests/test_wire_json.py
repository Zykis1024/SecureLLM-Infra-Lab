import pytest

from app.wire_json import decode_response


@pytest.mark.parametrize(
    "raw",
    [
        b'{"a":{"x":0,"x":1}}',
        b'{"a":1,"\\u0061":2}',
        b'{"x":NaN}',
        b'{"x":-Infinity}',
        b'{"x":1e500}',
        b"[]",
        b"null",
        b'{"v":"\xff"}',
        b"[" * 5000 + b"]" * 5000,
    ],
)
def test_invalid_wire(raw):
    with pytest.raises(ValueError):
        decode_response(raw)


def test_valid_wire():
    assert decode_response(bytearray(b'{"code":1,"delay":0.5}')) == {"code": 1, "delay": 0.5}
