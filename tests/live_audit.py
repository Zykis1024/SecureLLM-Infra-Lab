"""Opt-in loopback verification. Run with python -m tests.live_audit."""

import json
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from socket import socket
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID

import httpx
import yaml

from app.observability.request_context import CHAT
from app.security.policy_loader import DEFAULT_PATH
from tests.identities import regression

EMAIL = "demo@example.com"
CUSTOMER = "DEMO-CUSTOMER-12345"
PRIVATE = "DEMO-PRIVATE-12345"
PROMPT = "请返回一条模拟客户信息"
MASKED = "测试邮箱 [EMAIL]，\n客户编号 [CUSTOMER_ID]。"
CLIENT_ID = "00000000-0000-4000-8000-000000000001"


def verify_logs(directory, expected, version):
    raw = (directory / "stdout").read_text()
    both = raw + (directory / "stderr").read_text()
    regression.check_private(both)
    for item in (
        EMAIL,
        CUSTOMER,
        PRIVATE,
        PROMPT,
        "SYNTHETIC_",
        CLIENT_ID,
        "[DEMO_",
        "[EMAIL]",
    ):
        assert item not in both
    groups = defaultdict(list)
    for event in map(json.loads, raw.splitlines()):
        assert event["policy_version"] == version
        groups[event["request_id"]].append(event)
    assert groups.keys() == expected.keys()
    for rid, (status, actions) in expected.items():
        auth, rate, *decisions, end = groups[rid]
        assert all(
            e["event_schema_version"] == 2 and e["client_id"] == "client-a" for e in groups[rid]
        )
        assert auth["stage"] == "AUTHENTICATION" and auth["outcome"] == "SUCCESS"
        assert rate["stage"] == "RATE_LIMIT" and rate["outcome"] == "ALLOWED"
        assert end["event_type"] == "request_completed" and end["status_code"] == status
        assert all(e["event_type"] == "security_decision" for e in decisions)
        assert [e["stage"] for e in decisions] == ["INPUT", "OUTPUT"][: len(actions)]
        assert [e["action"] for e in decisions] == actions
    print(f"{len(groups)} request IDs, {len(raw.splitlines())} events, privacy checks passed")


@contextmanager
def service(mode, *, env=None, verify=verify_logs, module="tests.live_audit"):
    with TemporaryDirectory() as temp, socket() as listener:
        directory = Path(temp)
        config = yaml.safe_load(DEFAULT_PATH.read_text())
        if mode in ("input", "output", "invalid"):
            config["policy_version"] = "1.0.1" if mode == "input" else "1.0.2"
            if mode == "invalid":
                config["policies"]["input"]["EMAIL_MASK"]["action"] = "SYNTHETIC_INVALID"
            else:
                config["policies"][mode]["EMAIL_MASK"]["action"] = "BLOCK"
        path = directory / "test.yaml"
        path.write_text(yaml.safe_dump(config))
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        print(f"{mode} 127.0.0.1:{port}", flush=True)
        cmd = [
            sys.executable,
            "-m",
            module,
            mode,
            str(path),
            str(listener.fileno()),
        ]
        with (directory / "stdout").open("w") as out, (directory / "stderr").open("w") as err:
            process = subprocess.Popen(
                cmd,
                env=regression.child_env() if env is None else env,
                stdout=out,
                stderr=err,
                pass_fds=(listener.fileno(),),
            )
            listener.close()
            try:
                if mode == "invalid":
                    assert process.wait(timeout=10) != 0
                    errors = (directory / "stderr").read_text()
                    assert "PolicyConfigurationError: policy_schema_invalid" in errors
                    assert "Application startup complete" not in errors
                    verify_logs(directory, {}, config["policy_version"])
                    yield None
                    return
                expected = {}
                with httpx.Client(
                    base_url=f"http://127.0.0.1:{port}",
                    trust_env=False,
                    headers={"X-Request-ID": CLIENT_ID, "X-Demo": "SYNTHETIC_HEADER"},
                ) as client:
                    deadline = monotonic() + 10
                    while process.poll() is None and monotonic() < deadline:
                        try:
                            response = client.get("/health")
                            assert response.status_code == 200 and response.json() == {
                                "status": "ok"
                            }
                            break
                        except httpx.ConnectError:
                            sleep(0.05)
                    else:
                        raise RuntimeError("Loopback startup failed")
                    yield client, expected
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        verify(directory, expected, config["policy_version"])


def check(client, case):
    prompt, status, answer, *actions = case
    if isinstance(prompt, bytes):
        data = prompt
    else:
        payload = (
            prompt
            if isinstance(prompt, dict)
            else {"messages": [{"role": "user", "content": prompt}]}
        )
        data = json.dumps(payload).encode()
    response = client.post(
        CHAT + "?q=SYNTHETIC_QUERY",
        content=data,
        headers={**regression.headers(), "content-type": "application/json"},
    )
    assert response.status_code == status
    result = response.json()
    value = (
        result["error"]["code"] if status != 200 else result["choices"][0]["message"]["content"]
    )
    assert value == answer
    rid = response.headers["x-request-id"]
    assert rid != CLIENT_ID and UUID(rid).version == 4
    return rid, (status, actions)


def run():
    normal = ("请介绍一下Docker", 200, "Mock: 请介绍一下Docker", "ALLOW", "ALLOW")
    mask = (EMAIL, 200, "Mock: [EMAIL]", "MASK", "ALLOW")
    block = ("[DEMO_BLOCK]", 403, "input_policy_blocked", "BLOCK")
    rejected = ("[DEMO_OUTPUT_BLOCK]", 403, "output_policy_blocked", "ALLOW", "BLOCK")
    invalid = ({"messages": []}, 422, "invalid_request")
    mixed = [normal, mask, block, rejected, invalid]
    cases = mixed + [
        (
            f"{EMAIL} {CUSTOMER} {PRIVATE}",
            200,
            "Mock: [EMAIL] [CUSTOMER_ID] [PRIVATE_ID]",
            "MASK",
            "ALLOW",
        ),
        (b'{"SYNTHETIC_JSON":', 400, "invalid_json"),
        ({}, 422, "invalid_request"),
        (
            {"messages": [{"role": "user", "content": "demo"}], "SYNTHETIC_FIELD": "x"},
            422,
            "invalid_request",
        ),
    ]
    with service("default") as (client, expected):
        assert "SwaggerUIBundle" in client.get("/docs").text
        responses = client.get("/openapi.json").json()["paths"][CHAT]["post"]["responses"]
        assert all("X-Request-ID" in entry["headers"] for entry in responses.values())
        expected.update(check(client, c) for c in cases)
        with ThreadPoolExecutor(max_workers=10) as pool:
            expected.update(pool.map(lambda c: check(client, c), mixed * 4))
        assert len(expected) == len(cases) + 20
    for mode, checks in {
        "masked": [
            (PROMPT, 200, MASKED, "ALLOW", "MASK"),
            (PRIVATE, 200, MASKED, "MASK", "MASK"),
        ],
        "blocked": [(PROMPT, 403, "output_policy_blocked", "ALLOW", "BLOCK")],
        "input": [(EMAIL, 403, "input_policy_blocked", "BLOCK")],
        "output": [(PROMPT, 403, "output_policy_blocked", "ALLOW", "BLOCK")],
    }.items():
        with service(mode) as (client, expected):
            expected.update(check(client, c) for c in checks)
            assert len(expected) == len(checks)
    with service("invalid"):
        print("Invalid policy rejected before startup")
    with service("default") as (client, expected):
        expected.update([check(client, mask)])


def serve(mode, path, fd):
    import uvicorn

    from app.factory import create_app

    if mode == "access":
        from app.main import app

        with socket(fileno=int(fd)) as sock:
            uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[sock])
        return

    from tests.fixed_replies import FixedResponseModel

    backend = None
    if mode in ("masked", "output"):
        backend = FixedResponseModel(f"测试邮箱 {EMAIL}，\n客户编号 {CUSTOMER}。")
    if mode == "blocked":
        backend = FixedResponseModel("[DEMO_OUTPUT_BLOCK] " + EMAIL)
    app = create_app(backend, policy_path=Path(path)) if mode != "default" else create_app()
    with socket(fileno=int(fd)) as sock:
        uvicorn.Server(uvicorn.Config(app, access_log=False)).run(sockets=[sock])


if __name__ == "__main__":
    if len(sys.argv) == 1:
        if not __debug__:
            raise RuntimeError("Run without -O to enable verification")
        run()
    else:
        serve(*sys.argv[1:])
