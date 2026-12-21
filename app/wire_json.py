"""Unambiguous UTF-8 JSON for control, health and inference responses."""

import json
import math


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate response field")
    return result


def _finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("nonfinite response number")
    return value


def decode_response(body: bytes | bytearray) -> dict:
    # Callers enforce endpoint-specific byte limits before decoding.
    try:
        data = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_float=_finite,
            parse_constant=_finite,
        )
    except RecursionError:
        raise ValueError("nested response") from None
    if not isinstance(data, dict):
        raise ValueError("invalid response")
    return data
