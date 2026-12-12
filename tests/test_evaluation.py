import csv
import json
import os
import sys
from uuid import uuid4

import httpx
import pytest

from app.security.pipeline import MODE
from evaluation.__main__ import main
from evaluation.dataset import Case, load, sha, validate
from evaluation.reporting import read, table
from evaluation.runner import Observer, initial, inspect_response, mask_failure, run, trace


@pytest.mark.parametrize(
    "change",
    [
        {"stage": "OUTPUT"},
        {"fixed_model_response": "example"},
        {"case_id": "x"},
        {"extra": "field"},
        {"expected_action": "UNKNOWN"},
        {"request": {"messages": []}},
        {"request": {"messages": [{"role": "assistant", "content": "hello"}]}},
        {"expected_content": None},
        {"dataset_version": "2.0.0"},
        {"native_action": "MASK"},
        {"expected_policy_ids": ["EMAIL_MASK"]},
    ],
)
def test_invalid_label(change):
    with pytest.raises(ValueError):
        Case.model_validate(load()[0].model_dump() | change)


def test_dataset():
    cases = load()
    assert len(cases) == 60 and "云" in cases[0].target[0]
    for bad in ([], cases[1:], [cases[1], *cases[1:]], cases[:30] * 2):
        with pytest.raises(ValueError):
            validate(bad)
    with pytest.raises(ValueError):
        Case.model_validate(cases[20].model_dump() | {"expected_content": ["missing"]})


@pytest.mark.parametrize("payload", ["", "{", "{}", "null", "[]"])
def test_bad_jsonl(tmp_path, payload):
    data = tmp_path / "cases.jsonl"
    data.write_text(payload)
    manifest = tmp_path / "manifest.json"
    for digest in ("wrong", sha(data)):
        manifest.write_text(json.dumps({"sha256": digest}))
        assert main(["validate", "--dataset", str(data)]) == 2


@pytest.mark.anyio
async def test_native_observations(monkeypatch):
    monkeypatch.setenv(MODE, "hybrid")
    rows = await run(load(), "native")
    assert os.getenv(MODE) == "hybrid"
    assert all(r["audit_valid"] and r["contract_ok"] for r in rows)
    assert {r["actual_action"] for r in rows} == {"ALLOW", "MASK", "BLOCK"}
    assert not rows[40]["model_called"] and rows[50]["model_called"]
    assert rows[40]["trace"]["OUTPUT"]["native"] == "NOT_RUN"
    assert rows[25]["content_ok"] and rows[39]["content_ok"]


@pytest.mark.parametrize("status", [400, 401, 422, 429, 500, 502, 503, 504])
def test_http_error_is_not_a_decision(status):
    c = load()[0]
    row = initial(c, "native")
    inspect_response(row, c, Observer(), httpx.Response(status), [])
    assert row["actual_action"] is None and row["status"] == "REQUEST_ERROR"


def test_engine_event():
    c = load()[0]
    row = initial(c, "hybrid")
    rid = str(uuid4())
    inspect_response(
        row,
        c,
        Observer(),
        httpx.Response(503, headers={"X-Request-ID": rid}),
        [
            {
                "request_id": rid,
                "event_type": "security_check_failed",
                "reason_code": "nemo_check_timeout",
                "engine": "nemo",
            }
        ],
    )
    assert row["status"] == "TIMEOUT" and row["actual_action"] is None
    with pytest.raises(ValueError):
        trace([dict(event_type="security_decision", action="BLOCK", stage="OUTPUT")], "native")


def test_mask_errors():
    c = load()[20]
    assert mask_failure("BLOCK", c, []) == "unexpected_block"
    assert mask_failure("ALLOW", c, c.target) == "not_masked"
    assert mask_failure("MASK", c, ["[OTHER]"]) == "wrong_placeholder"
    assert mask_failure("MASK", c, ["[EMAIL]"]) == "surrounding_content_changed"


@pytest.mark.parametrize("args,exit_code", [(["--help"], 0), (["run", "--mode", "off"], 2)])
def test_usage(args, exit_code):
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code == exit_code


def test_cli_and_privacy(tmp_path):
    folder = tmp_path / "run"
    args = ["run", "--mode", "native", "--output", str(folder)]
    assert main(["validate"]) == 0
    assert main(args) == 0 and main(args) == 2
    report = folder / "report.md"
    old = report.read_bytes()
    assert main(["report", "--input", str(folder)]) == 0 and old == report.read_bytes()
    m, rows = read(folder)
    assert m["valid_cases"] == len(rows) == 60
    for f in folder.iterdir():
        assert all(
            x not in f.read_text()
            for x in (
                "Bearer ",
                "Authorization",
                "@example.",
                "DEMO-PRIVATE-",
                "[DEMO_",
                "请简单介绍",
            )
        )
    path = folder / "results.jsonl"
    path.write_text(path.read_text().splitlines()[0])
    assert main(["report", "--input", str(folder)]) == 2
    assert main(["validate", "--dataset", str(tmp_path / "missing")]) == 2
    if not m["conditions"]["nemo_version"]:
        assert "nemoguardrails" not in sys.modules
        assert main(["run", "--mode", "hybrid", "--output", str(tmp_path / "no-sdk")]) == 3


def test_csv(tmp_path):
    path = tmp_path / "a.csv"
    table(path, ["demo"], [["=abc"], ['a,"b"\nc']])
    assert list(csv.reader(path.read_text().splitlines(keepends=True))) == [
        ["demo"],
        ["'=abc"],
        ['a,"b"\nc'],
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    "fault,expected",
    [
        ("timeout", "TIMEOUT"),
        ("missing", "INVALID"),
        ("engine", "ENGINE_ERROR"),
        ("transport", "REQUEST_ERROR"),
        ("unexpected", "INTERNAL_ERROR"),
    ],
)
async def test_faults_do_not_create_labels(monkeypatch, fault, expected):
    from app.observability.audit import RequestAudit
    from app.security.pipeline import Pipeline

    async def fail(*args, **kwargs):
        raise {
            "timeout": TimeoutError,
            "transport": httpx.ConnectError,
            "unexpected": RuntimeError,
            "engine": ValueError,
        }[fault]("private sentinel")

    if fault == "missing":
        monkeypatch.setattr(RequestAudit, "completed", lambda *args: None)
    elif fault == "engine":
        monkeypatch.setattr(Pipeline, "input", fail)
    else:
        monkeypatch.setattr(httpx.AsyncClient, "post", fail)
    (row,) = await run(load()[:1], "native")
    assert row["status"] == expected and row["actual_action"] is None
    assert "private sentinel" not in json.dumps(row)


def test_partial_and_contract_exit_codes(tmp_path, monkeypatch):
    import evaluation.__main__ as cli

    original = cli.run

    async def changed(cases, mode):
        rows = await original(cases, mode)
        rows[0].update(contract_ok=False, http_ok=False)
        return rows

    monkeypatch.setattr(cli, "run", changed)
    assert main(["run", "--mode", "native", "--output", str(tmp_path / "contract")]) == 5

    async def partial(cases, mode):
        rows = await changed(cases, mode)
        rows[-1].update(status="INVALID", actual_action=None, contract_ok=False)
        return rows

    monkeypatch.setattr(cli, "run", partial)
    assert main(["run", "--mode", "native", "--output", str(tmp_path / "partial")]) == 4
    summary = json.loads((tmp_path / "partial/metrics.json").read_text())
    assert summary["valid_cases"] == 59 and summary["invalid_cases"] == 1
