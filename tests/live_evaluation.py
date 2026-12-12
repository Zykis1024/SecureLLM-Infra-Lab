"""Compare a short, preselected sequence on ASGI and a loopback Uvicorn child."""

import asyncio
import json
import sys
from collections import Counter, defaultdict
from socket import socket

import uvicorn

from app.adapters import MockModel
from app.factory import create_app
from app.observability.request_context import CHAT
from app.security.pipeline import MODE
from evaluation.dataset import MODES, load
from evaluation.runner import run
from tests.identities import Identities
from tests.live_audit import service


def selected():
    return [c for c in load() if c.case_id.endswith(("001", "006"))]


class Scripted(MockModel):
    def __init__(self):
        self.replies = iter(c.fixed_model_response for c in selected() if c.stage == "OUTPUT")

    async def complete(self, messages):
        if list(messages) == OUTPUT_PROMPT:
            return next(self.replies)
        return await super().complete(messages)


OUTPUT_PROMPT = next(c.request.messages for c in selected() if c.stage == "OUTPUT")


def check(mode):
    cases = selected()
    reference = asyncio.run(run(cases, mode))
    keys = Identities("client-a")

    def verify(directory, expected, version):
        logs = (directory / "stdout").read_text()
        keys.check_private(logs + (directory / "stderr").read_text())
        assert all(
            s not in logs
            for s in (
                "@example.",
                "[DEMO_",
                "DEMO-PRIVATE-",
                "DEMO-CUSTOMER-",
                "Bearer ",
                "Mock:",
            )
        )
        groups = defaultdict(list)
        for e in map(json.loads, logs.splitlines()):
            groups[e["request_id"]].append(e)
        assert groups.keys() == expected.keys() and len(groups) == len(cases)
        for rid, events in groups.items():
            row = expected[rid]
            assert events[-1]["status_code"] == row["http_status"]
            assert events[0]["outcome"] == "SUCCESS" and events[1]["outcome"] == "ALLOWED"
            assert [
                (e["stage"], e.get("engine", "native"), e["action"]) for e in events[2:-1]
            ] == [
                (stage, engine, action)
                for stage, steps in row["trace"].items()
                for engine, action in steps.items()
                if action != "NOT_RUN"
            ]
        print(
            mode,
            len(groups),
            "linked",
            len(logs.splitlines()),
            "events",
            Counter(r["http_status"] for r in reference),
        )

    with service(
        mode, env=keys.child_env() | {MODE: mode}, verify=verify, module="tests.live_evaluation"
    ) as (client, expected):
        for c, row in zip(cases, reference, strict=True):
            assert row["contract_ok"]
            r = client.post(CHAT, json=c.request.model_dump(), headers=keys.headers())
            assert r.status_code == row["http_status"]
            if r.status_code == 200:
                texts = c.target if c.contract(mode) == "ALLOW" else c.expected_content
                assert (
                    r.json()["choices"][0]["message"]["content"]
                    == ("Mock: " if c.stage == "INPUT" else "") + texts[-1]
                )
            else:
                assert r.json()["error"]["code"] == c.stage.lower() + "_policy_blocked"
            expected[r.headers["X-Request-ID"]] = row


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    if len(sys.argv) > 1:
        with socket(fileno=int(sys.argv[-1])) as listener:
            uvicorn.Server(uvicorn.Config(create_app(Scripted()), access_log=False)).run(
                sockets=[listener]
            )
    else:
        for mode in MODES:
            check(mode)
