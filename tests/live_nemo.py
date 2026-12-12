"""Real local HTTP comparison. Run with the nemo extra, without -O."""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from socket import socket
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock

import uvicorn

from app.adapters import MockModel
from app.factory import create_app
from app.observability.request_context import CHAT
from app.security.nemo import NemoAdapter
from app.security.pipeline import MODE
from tests.identities import Identities
from tests.live_audit import service

A, B = "client-a", "client-b"
INPUT = "[DEMO_NEMO_INPUT_BLOCK]"
OUTPUT = "[DEMO_NEMO_OUTPUT_BLOCK]"
EMAIL = "demo@example.com"


class CountingModel(MockModel):
    def __init__(self):
        self.calls = 0

    async def complete(self, messages):
        self.calls += 1
        prompt = messages[-1].content
        if prompt == "SYNTHETIC_FIXED":
            return OUTPUT
        if prompt == "SYNTHETIC_MASK":
            return EMAIL
        if prompt == "SYNTHETIC_NATIVE":
            return "[DEMO_OUTPUT_BLOCK]"
        return await super().complete(messages)


def serve(mode, path, fd):
    model = CountingModel()
    rail = None
    if mode != "native":
        rail = NemoAdapter()
        # Wrap the actual method without replacing its return value, except in the fault case.
        rail.sdk.check_async = AsyncMock(wraps=rail.sdk.check_async)
        if mode == "fault":
            rail.sdk.check_async.side_effect = RuntimeError("SYNTHETIC_EXCEPTION")
    app = create_app(model, rail=rail)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def measured(instance):
        async with original(instance):
            yield
        counts = [model.calls, rail.sdk.check_async.await_count if rail else 0]
        Path(path).with_suffix(".counts").write_text(json.dumps(counts))

    app.router.lifespan_context = measured
    with socket(fileno=int(fd)) as listener:
        uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[listener])


def verify(mode, keys, directory, expected, version):
    audit = (directory / "stdout").read_text()
    both = audit + (directory / "stderr").read_text()
    keys.check_private(both)
    for item in ("SYNTHETIC_", "[DEMO_", EMAIL, "[EMAIL]", "Authorization", "Bearer ", "Mock:"):
        assert item.lower() not in both.lower()
    groups = defaultdict(list)
    for event in map(json.loads, audit.splitlines()):
        assert event["policy_version"] == version
        assert event["event_schema_version"] == (2 if mode == "native" else 3)
        if mode != "native":
            assert (
                event["engine_mode"] == "hybrid" and event["engine_config_version"] == "1.0.0"
            )
        groups[event["request_id"]].append(event)
    assert groups.keys() == expected.keys()
    models = checks = 0
    for rid, (name, status, trace, label) in expected.items():
        events = groups[rid]
        assert all(e.get("client_id") == name for e in events)
        assert events[0]["stage"] == "AUTHENTICATION"
        start = 1
        if name:
            assert events[1]["stage"] == "RATE_LIMIT"
            start += 1
        end = events[-1]
        assert end["event_type"] == "request_completed" and end["status_code"] == status
        decisions = events[start:-1]
        actual = [
            (e["stage"], e.get("engine", "native"), e.get("action", "FAILED"))
            for e in decisions
        ]
        assert actual == trace
        checks += sum(engine == "nemo" for _, engine, _ in trace)
        models += int(any(stage == "OUTPUT" for stage, _, _ in trace))
        if mode != "native" and label in ("ok", "nemo_input", "nemo_output", "fault"):
            print(
                "trace",
                label,
                rid,
                name,
                status,
                [
                    (
                        e["stage"],
                        e.get("engine"),
                        e.get("action", e.get("outcome", e.get("reason_code"))),
                    )
                    for e in events
                ],
            )
    assert json.loads((directory / "test.counts").read_text()) == [models, checks]
    print(
        mode,
        len(groups),
        "IDs",
        len(audit.splitlines()),
        "events",
        models,
        "model calls",
        checks,
        "SDK checks",
        dict(Counter(x[1] for x in expected.values())),
        "privacy OK",
    )


def compare(mode, keys):
    hybrid = mode != "native"

    def inspect_logs(*args):
        verify(mode, keys, *args)

    with service(
        mode,
        env={**keys.child_env(limit=7), MODE: "hybrid" if hybrid else "native"},
        module="tests.live_nemo",
        verify=inspect_logs,
    ) as (client, expected):
        api = client.get("/openapi.json").json()
        assert api["paths"][CHAT]["post"]["security"] == [{"BearerAuth": []}]
        assert "security" not in api["paths"]["/health"]["get"]
        assert "SwaggerUIBundle" in client.get("/docs").text

        def send(label, name, prompt, status, actions="", answer=None):
            response = client.post(
                CHAT,
                headers=keys.headers(name) if name else {},
                json={"messages": [{"role": "user", "content": prompt}]},
            )
            keys.check_private(response.text + str(response.headers))
            assert response.status_code == status
            if status == 200:
                content = response.json()["choices"][0]["message"]["content"]
                assert content == (answer if answer is not None else "Mock: " + prompt)
            else:
                assert prompt not in response.text and OUTPUT not in response.text
                code = response.json()["error"]["code"]
                if status == 401:
                    assert (
                        code == "invalid_api_key"
                        and response.headers["www-authenticate"] == "Bearer"
                    )
                elif status == 429:
                    assert code == "rate_limit_exceeded"
                    assert int(response.headers["retry-after"]) >= 1
                    assert response.headers["x-ratelimit-remaining"] == "0"
                elif status == 503:
                    assert code == "input_check_failed"
                else:
                    assert (
                        code == ("output" if "output" in label else "input") + "_policy_blocked"
                    )
            stages = [
                ("INPUT", "native"),
                ("INPUT", "nemo"),
                ("OUTPUT", "native"),
                ("OUTPUT", "nemo"),
            ]
            if not hybrid:
                stages = stages[::2]
            matches = {"A": "ALLOW", "M": "MASK", "B": "BLOCK", "F": "FAILED"}
            trace = [
                (*step, matches[act])
                for step, act in zip(stages[: len(actions)], actions, strict=True)
            ]
            return response.headers["x-request-id"], (name, status, trace, label)

        if mode == "fault":
            expected.update([send("fault", A, "SYNTHETIC_FAULT", 503, "AF")])
            return
        allow = "AAAA" if hybrid else "AA"
        cases = [
            ("anon", None, "SYNTHETIC_NONE", 401),
            ("ok", A, "SYNTHETIC_OK", 200, allow),
            ("masked", A, EMAIL, 200, "MAAA" if hybrid else "MA", "Mock: [EMAIL]"),
            ("native_input", A, "[DEMO_BLOCK]", 403, "B"),
            ("nemo_input", A, INPUT, 403 if hybrid else 200, "AB" if hybrid else "AA"),
            ("output_mask", A, "SYNTHETIC_MASK", 200, "AAMA" if hybrid else "AM", "[EMAIL]"),
            (
                "nemo_output",
                A,
                "SYNTHETIC_FIXED",
                403 if hybrid else 200,
                "AAAB" if hybrid else "AA",
                OUTPUT,
            ),
            ("native_output", A, "SYNTHETIC_NATIVE", 403, "AAB" if hybrid else "AB"),
            ("limited", A, "SYNTHETIC_LIMITED", 429),
        ]
        expected.update(send(*case) for case in cases)
        parallel = [("parallel", B, f"SYNTHETIC_{i}", 200, allow) for i in range(5)]
        parallel.extend(
            [("limited", A, "SYNTHETIC_A", 429), ("anon", None, "SYNTHETIC_NONE", 401)]
        )
        with ThreadPoolExecutor(max_workers=7) as pool:
            expected.update(pool.map(lambda args: send(*args), parallel))
        assert len(expected) == len(cases) + len(parallel)
        print("concurrent", mode, dict(Counter(v[1] for v in list(expected.values())[-7:])))


def invalid_start(keys):
    with TemporaryDirectory() as temp:
        file = Path(temp) / "markers.yaml"
        file.write_text("unknown: SYNTHETIC_BAD")
        code = (
            "from app.factory import create_app;from pathlib import Path;import sys;"
            "create_app(nemo_path=Path(sys.argv[1]))"
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(file)],
            env={**keys.child_env(), MODE: "hybrid"},
            capture_output=True,
            text=True,
            timeout=10,
        )
        keys.check_private(result.stdout + result.stderr)
        assert result.returncode != 0 and "nemo_config_invalid" in result.stderr
        assert "SYNTHETIC_BAD" not in result.stderr
        print("invalid hybrid configuration stopped before serving")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    if len(sys.argv) > 1:
        serve(*sys.argv[1:])
    else:
        keys = Identities(A, B)
        invalid_start(keys)
        for mode in ("native", "hybrid", "fault"):
            compare(mode, keys)
