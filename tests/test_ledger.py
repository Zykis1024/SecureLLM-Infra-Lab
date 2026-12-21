import pytest

from app.access.ledger import inspect

TICKET = "t:" + "1" * 32
CONFIG = "v2:policy"
V1 = dict(config="v1:policy", day="1", daily="50", total="52")


def test_legacy_review():
    report = inspect(V1, {}, CONFIG)
    assert report["migratable"] and report["total"] == 52
    for phase in ("held", "sent"):
        result = inspect({**V1, TICKET: phase + ":1:1"}, {TICKET: 2}, CONFIG)
        assert not result["migratable"]
    assert inspect(dict(V1, total="53"), {}, CONFIG)["sha256"] != report["sha256"]


def test_corrupt_inventory():
    for change in (
        {"daily": "-1"},
        {"daily": "53"},
        {"config": "v2:policy"},
        {"total": "01"},
        {"unknown": "1"},
        {TICKET: "sent:1:1"},
        {"proof:" + TICKET: "a" * 64},
        {TICKET: "review:1:1"},
    ):
        with pytest.raises(ValueError):
            inspect(V1 | change, {}, CONFIG)


def test_reconciliation_inventory():
    now = dict(V1, config=CONFIG, outstanding="1")
    row = {**now, TICKET: "review:50:1"}
    assert inspect(row, {}, CONFIG)["outstanding"] == 1
    with pytest.raises(ValueError):
        inspect(row, {TICKET: 2}, CONFIG)
    with pytest.raises(ValueError):
        inspect(dict(row, outstanding="0"), {}, CONFIG)
    with pytest.raises(ValueError):
        inspect({**now, TICKET: "review:51:1"}, {}, CONFIG)
    resolved = {**now, "outstanding": "0", TICKET: "resolved:11:1"}
    with pytest.raises(ValueError):
        inspect(resolved, {TICKET: 2}, CONFIG)
    resolved["proof:" + TICKET] = "f" * 64
    assert inspect(resolved, {TICKET: 2}, CONFIG)["counts"] == {"resolved": 1}
