"""One shared set of synthetic requests, independent of the transport environment."""

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from time import monotonic, sleep, time
from uuid import UUID

from app.observability.request_context import CHAT
from app.schemas import ChatResponse, ErrorResponse
from app.security.nemo import MARKERS, read_markers
from app.security.pipeline import MODE

EMAIL = "demo@example.com"
CUSTOMER = "DEMO-CUSTOMER-12345"
PRIVATE = "DEMO-PRIVATE-12345"
CLIENT_ID = "00000000-0000-4000-8000-000000000001"

WINDOW = 3
ALLOW = ("ALLOW", "ALLOW")
MASK = ("MASK", "ALLOW")


def payload(text="SYNTHETIC_CHAT", role="user", **extra):
    return {"messages": [{"role": role, "content": text}], **extra}


def identities():
    from tests.identities import Identities

    return Identities("quota", "isolated", "restart", *(f"case-{i}" for i in range(32)))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def normalized(body, status, answer):
    result = dict(body)
    if status == 200:
        ChatResponse.model_validate(body, strict=True)
        identifier = result.pop("id")
        assert identifier.startswith("chatcmpl-") and UUID(identifier[9:]).version == 4
        assert abs(result.pop("created") - time()) < 60
        assert result == {
            "model": "mock",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "Mock: " + answer},
                    "finish_reason": "stop",
                }
            ],
        }
    else:
        ErrorResponse.model_validate(body, strict=True)
        assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}
        assert body["error"]["code"] == answer and body["error"]["message"]
    return digest(result)


class Suite:
    def __init__(self, keys, window=WINDOW, mode="native"):
        self.mode = mode
        self.keys = keys
        self.window = window
        self.records = {}
        self.expected = {}
        self.timings = []

    def record(self, name, status, start, **fields):
        assert name not in self.records
        self.records[name] = dict(http=status, **fields)
        self.timings.append(
            dict(
                case=name,
                expected=status,
                observed=status,
                status="PASS",
                duration_ms=round(1000 * (monotonic() - start), 3),
            )
        )

    def post(self, client, name, data, status, answer, actions=(), who="auto"):
        start = monotonic()
        if who == "auto":
            who = f"case-{len(self.records)}"
        headers = {"Content-Type": "application/json", "X-Request-ID": CLIENT_ID}
        if who:
            headers.update(self.keys.headers(who))
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        r = client.post(CHAT, headers=headers, content=raw)
        self.keys.check_private(r.text + str(r.headers))
        assert r.status_code == status and r.headers["content-type"].startswith(
            "application/json"
        )
        rid = r.headers["x-request-id"]
        assert UUID(rid).version == 4 and rid != CLIENT_ID and rid not in self.expected
        retry = None
        if status == 401:
            assert r.headers["www-authenticate"] == "Bearer"
            assert not any(k.startswith("x-ratelimit-") for k in r.headers)
        else:
            assert r.headers["x-ratelimit-limit"] == "1"
            assert r.headers["x-ratelimit-remaining"] == "0"
        if status == 429:
            retry = int(r.headers["retry-after"])
            assert 1 <= retry <= self.window
        else:
            assert "retry-after" not in r.headers
        self.expected[rid] = (name, who, status, actions, retry)
        self.record(
            name,
            status,
            start,
            body=normalized(r.json(), status, answer),
            code=answer if status != 200 else "ok",
            request_id="unique-v4",
            quota="absent" if not who else "1/0",
            retry_valid=retry is not None,
        )

    def run(self, client):
        for path in ("/health", "/openapi.json", "/docs"):
            start = monotonic()
            r = client.get(path)
            assert r.status_code == 200
            if path == "/health":
                assert r.json() == {"status": "ok"}
            elif path == "/docs":
                assert "SwaggerUIBundle" in r.text and "/openapi.json" in r.text
            else:
                doc = r.json()
                assert "get" in doc["paths"]["/health"]
                assert {"BearerAuth": []} in doc["paths"][CHAT]["post"]["security"]
                assert doc["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
                assert {"ChatRequest", "ChatResponse"} <= doc["components"]["schemas"].keys()
            self.record(path, 200, start, body=digest(r.text if path == "/docs" else r.json()))
        self.post(client, "english", payload("Hello Docker"), 200, "Hello Docker", ALLOW)
        self.post(
            client, "chinese", payload("你好，Docker", model="mock"), 200, "你好，Docker", ALLOW
        )
        multi = payload("last")
        multi["messages"].insert(0, {"role": "system", "content": "first"})
        self.post(client, "multi", multi, 200, "last", ALLOW)
        self.post(client, "email", payload(EMAIL), 200, "[EMAIL]", MASK)
        self.post(
            client,
            "identifiers",
            payload(CUSTOMER + " " + PRIVATE),
            200,
            "[CUSTOMER_ID] [PRIVATE_ID]",
            MASK,
        )
        self.post(
            client, "input", payload("[DEMO_BLOCK]"), 403, "input_policy_blocked", ("BLOCK",)
        )
        self.post(
            client,
            "output",
            payload("[DEMO_OUTPUT_BLOCK]"),
            403,
            "output_policy_blocked",
            ("ALLOW", "BLOCK"),
        )
        if self.mode == "hybrid":
            markers = read_markers(MARKERS)
            self.post(
                client,
                "nemo-input",
                payload(markers.input_marker),
                403,
                "input_policy_blocked",
                ("ALLOW",),
            )
            self.post(
                client,
                "nemo-output",
                payload(markers.output_marker),
                403,
                "output_policy_blocked",
                ALLOW,
            )
        self.post(client, "missing-auth", payload(), 401, "invalid_api_key", who=None)
        self.post(client, "malformed", b'{"SYNTHETIC_JSON":', 400, "invalid_json")
        for name, body in {
            "empty": {"messages": []},
            "missing": {},
            "model": payload(model="other"),
            "stream": payload(stream=True),
            "role": payload(role="other"),
            "length": payload("a" * 4097),
        }.items():
            self.post(client, name, body, 422, "invalid_request")
        self.post(client, "quota", payload(), 200, "SYNTHETIC_CHAT", ALLOW, "quota")
        self.post(client, "limited", payload(), 429, "rate_limit_exceeded", who="quota")
        self.post(client, "isolated", payload(), 200, "SYNTHETIC_CHAT", ALLOW, "isolated")
        sleep(self.window + 0.1)
        self.post(client, "recovered", payload(), 200, "SYNTHETIC_CHAT", ALLOW, "quota")

    def audit(self, stdout, stderr):
        both = stdout + stderr
        self.keys.check_private(both)
        for marker in (
            EMAIL,
            CUSTOMER,
            PRIVATE,
            "SYNTHETIC_",
            CLIENT_ID,
            "[DEMO_",
            "[EMAIL]",
            "Bearer ",
            "你好",
            "Hello Docker",
            "Mock: ",
            "authorization",
        ):
            assert marker not in both
        groups = defaultdict(list)
        for line in stdout.splitlines():
            e = json.loads(line)
            assert datetime.fromisoformat(e.pop("timestamp")).tzinfo
            assert e["policy_version"] == "1.0.0"
            if self.mode == "hybrid":
                assert e["event_schema_version"] == 3 and e["engine_mode"] == "hybrid"
                assert e["engine_config_version"] == "1.0.0"
            else:
                assert e["event_schema_version"] == 2 and "engine_mode" not in e
            groups[e.pop("request_id")].append(e)
        assert groups.keys() == self.expected.keys()
        for rid, (name, who, status, actions, retry) in self.expected.items():
            events = groups[rid]
            auth, *checks, end = events
            assert all(e.get("client_id") == who for e in events)
            assert auth["event_type"] == "authentication_decision"
            assert auth["outcome"] == ("SUCCESS" if who else "REJECTED")
            if who:
                rate = checks.pop(0)
                assert rate["event_type"] == "rate_limit_decision"
                assert rate["outcome"] == ("REJECTED" if retry else "ALLOWED")
                assert rate["limit"] == 1 and rate["remaining"] == 0
                assert rate["window_seconds"] == self.window
                assert rate.pop("retry_after_seconds", None) == retry
            trace = []
            for stage, action in zip(("INPUT", "OUTPUT")[: len(actions)], actions, strict=True):
                trace.append((stage, "native", action))
                if self.mode == "hybrid" and action != "BLOCK":
                    blocked = name == "nemo-" + stage.lower()
                    trace.append((stage, "nemo", "BLOCK" if blocked else "ALLOW"))
            assert [
                (e["stage"], e.get("engine", "native"), e["action"]) for e in checks
            ] == trace
            for e in checks:
                if self.mode == "hybrid":
                    assert e["engine"] in {"native", "nemo"}
                if e.get("engine") == "nemo":
                    assert e.pop("duration_ms") >= 0
            assert all(e["event_type"] == "security_decision" for e in checks)
            if self.mode == "hybrid":
                self.records[name]["trace"] = trace
            assert end["event_type"] == "request_completed" and end["status_code"] == status
            assert end.pop("duration_ms") >= 0
            self.records[name].update(audit=digest(events), events=len(events), actions=actions)


def host(keys, mode="native"):
    from tests.live_audit import service

    suite = Suite(keys, mode=mode)

    def verify(directory, expected, version):
        suite.audit((directory / "stdout").read_text(), (directory / "stderr").read_text())

    with service(
        "access", env={**keys.child_env(limit=1, window=WINDOW), MODE: mode}, verify=verify
    ) as (
        client,
        _,
    ):
        suite.run(client)
    return suite.records


def compare(left, right):
    names = sorted(left.keys() | right.keys())
    assert names
    differences = [n for n in names if left.get(n) != right.get(n)]
    return dict(
        total=len(names),
        matches=len(names) - len(differences),
        differences=differences,
        host=left,
        container=right,
    )
