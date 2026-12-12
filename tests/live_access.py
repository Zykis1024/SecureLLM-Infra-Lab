"""Real loopback authentication, recovery and admission checks. No persistent keys."""

import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import UUID

from app.observability.request_context import CHAT
from tests.identities import Identities
from tests.live_audit import CLIENT_ID, EMAIL, service

A, B = "client-a", "client-b"
NORMAL = "SYNTHETIC_CHAT"
KEYS = Identities(A, B)
OTHER = Identities("unknown")


def check_private(text):
    KEYS.check_private(text)
    OTHER.check_private(text)
    if "authorization" in text.lower() or "Bearer " in text:
        raise AssertionError("Unexpected authentication header in output")


def verify(directory, expected, version):
    raw = (directory / "stdout").read_text()
    both = raw + (directory / "stderr").read_text()
    check_private(both)
    for item in (EMAIL, "SYNTHETIC_", CLIENT_ID, "[DEMO_", "[EMAIL]"):
        assert item not in both
    groups = defaultdict(list)
    for event in map(json.loads, raw.splitlines()):
        assert event["policy_version"] == version and event["event_schema_version"] == 2
        groups[event["request_id"]].append(event)
    assert groups.keys() == expected.keys()
    samples = set()
    for rid, (name, status, remaining, retry, actions) in expected.items():
        events = groups[rid]
        auth, *middle, end = events
        assert auth["event_type"] == "authentication_decision"
        assert auth["outcome"] == ("REJECTED" if status == 401 else "SUCCESS")
        assert all(e.get("client_id") == name for e in events)
        if status != 401:
            rate = middle.pop(0)
            assert rate["event_type"] == "rate_limit_decision"
            assert rate["remaining"] == remaining and rate.get("retry_after_seconds") == retry
            assert rate["outcome"] == ("REJECTED" if status == 429 else "ALLOWED")
        assert [e["stage"] for e in middle] == ["INPUT", "OUTPUT"][: len(actions)]
        assert [e["action"] for e in middle] == actions
        assert end["event_type"] == "request_completed" and end["status_code"] == status
        if len(expected) == 6 and status not in samples:
            print(json.dumps(events, separators=(",", ":")))
            samples.add(status)
    print(f"{len(groups)} request IDs, {len(raw.splitlines())} events verified, privacy OK")


def instance(limit, window):
    return service("access", env=KEYS.child_env(limit=limit, window=window), verify=verify)


def post(client, name, content=NORMAL, malformed=False):
    headers = {"Content-Type": "application/json"}
    if name:
        headers.update((OTHER if name == "unknown" else KEYS).headers(name))
    data = (
        b'{"SYNTHETIC_JSON":'
        if malformed
        else json.dumps({"messages": [{"role": "user", "content": content}]}).encode()
    )
    r = client.post(CHAT, headers=headers, content=data)
    check_private(r.text + str(r.headers))
    rid = r.headers["x-request-id"]
    assert UUID(rid).version == 4 and rid != CLIENT_ID
    status = r.status_code
    codes = {401: "invalid_api_key", 429: "rate_limit_exceeded", 400: "invalid_json"}
    if status in codes:
        assert r.json()["error"]["code"] == codes[status]
    if status == 401:
        assert r.headers["www-authenticate"] == "Bearer"
        assert "x-ratelimit-limit" not in r.headers
        return rid, (None, 401, None, None, [])
    remaining = int(r.headers["x-ratelimit-remaining"])
    assert 0 <= remaining < int(r.headers["x-ratelimit-limit"])
    retry = None
    actions = []
    if status == 429:
        retry = int(r.headers["retry-after"])
        assert retry >= 1 and remaining == 0
    else:
        assert "retry-after" not in r.headers
        if status == 200:
            expected = "[EMAIL]" if content == EMAIL else content
            assert r.json()["choices"][0]["message"]["content"] == "Mock: " + expected
            actions = ["MASK" if content == EMAIL else "ALLOW", "ALLOW"]
        if status == 403:
            assert r.json()["error"]["code"] == "input_policy_blocked"
            actions = ["BLOCK"]
    return rid, (name, status, remaining, retry, actions)


def run():
    with instance(3, 10) as (client, expected):
        for name, code, left in [
            (None, 401, None),
            (A, 200, 2),
            (A, 200, 1),
            (A, 200, 0),
            (A, 429, 0),
            (B, 200, 2),
        ]:
            rid, record = post(client, name)
            assert record[1:3] == (code, left)
            expected[rid] = record
            print(name, *record[1:4])
        assert len(expected) == 6

    with instance(4, 60) as (client, expected):
        cases = [
            ("unknown", NORMAL, False, 401),
            (None, NORMAL, True, 401),
            (A, NORMAL, True, 400),
            (A, EMAIL, False, 200),
            (A, "[DEMO_BLOCK]", False, 403),
            (A, NORMAL, False, 200),
            (A, NORMAL, True, 429),
        ]
        for name, prompt, bad, status in cases:
            rid, record = post(client, name, prompt, bad)
            assert record[1] == status
            expected[rid] = record
        assert len(expected) == len(cases)

    with instance(1, 2) as (client, expected):
        for code in (200, 429, 200):
            rid, record = post(client, A)
            assert record[1] == code
            expected[rid] = record
            if code == 429:
                wait = record[3]
                assert 1 <= wait <= 2
                start = monotonic()
                sleep(wait + 0.1)
                print(f"retry-after {wait}, waited {monotonic() - start:.3f}s")
        assert len(expected) == 3
        print("Recovery 200 -> 429 -> 200")

    for limit, requests in [(5, [A] * 12), (3, [A, B] * 5)]:
        with instance(limit, 60) as (client, expected):
            start = monotonic()
            with ThreadPoolExecutor(max_workers=len(requests)) as pool:
                expected.update(pool.map(lambda name: post(client, name), requests))
            assert len(expected) == len(requests) and monotonic() - start < 60
            for name in sorted(set(requests)):
                counts = Counter(item[1] for item in expected.values() if item[0] == name)
                assert counts == {200: limit, 429: requests.count(name) - limit}
                print(name, dict(counts))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable verification")
    run()
