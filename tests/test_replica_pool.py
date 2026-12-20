"""Exercise rollout races without model files, Docker or the network."""

import asyncio
import hashlib
import json

import httpx
import pytest

from app.modelshield import PIN, LocalFailure, configured
from app.observability.request_context import CHAT
from app.replica_pool import ReplicaPool
from tests.identities import regression_app
from tests.test_modelshield import answer, client, prompt, reply

pytestmark = pytest.mark.anyio
STORE = "a" * 64
KEY = "b" * 64


def write(path, sequence=1, revision=1, manifest="1", revoked=0, instance=STORE):
    body = (
        f"MS-TRUST-1 {instance} demo {'c' * 64} 1 {sequence} {manifest * 64} {revision} 0\n"
        f"{KEY} lab {revoked}\n"
    ).encode()
    path.write_bytes(body + f"checksum {hashlib.sha256(body).hexdigest()}\n".encode())
    path.chmod(0o600)


def sample(sequence=1, **fields):
    return (
        dict(
            model="demo",
            version=f"v{sequence}",
            manifest=str(sequence) * 64,
            key_id=KEY,
            publisher="lab",
            sequence=sequence,
            busy=False,
        )
        | fields
    )


def pool(path, handler):
    return ReplicaPool(STORE, "demo", path=path, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    "change", ["checksum", "mode", "symlink", "store", "sequence", "revision", "fork", "empty"]
)
async def test_corrupt_or_replayed_state(tmp_path, change):
    path = tmp_path / "active"
    write(path, 2, 5, "2")
    local = pool(path, lambda _: httpx.Response(200, json=sample(2)))
    assert local.floor().sequence == 2
    if change == "checksum":
        path.write_bytes(path.read_bytes()[:-2] + b"x\n")
    elif change == "mode":
        path.chmod(0o644)
    elif change == "symlink":
        target = path.rename(tmp_path / "swap")
        path.symlink_to(target)
    elif change == "store":
        write(path, 3, 6, "3", instance="d" * 64)
    elif change == "sequence":
        write(path, 1, 6)
    elif change == "revision":
        write(path, 2, 4, "2")
    elif change == "fork":
        write(path, 2, 6, "3")
    else:
        path.write_bytes(b"")
    with pytest.raises(LocalFailure, match="runtime_untrusted"):
        await local.reserve()


@pytest.mark.parametrize(
    "kind",
    ["stale", "future", "wrong_key", "wrong_digest", "revoked", "bool", "missing", "large"],
)
async def test_no_eligible_replica(tmp_path, kind):
    path = tmp_path / "active"
    write(path, 2, 4, "2", int(kind == "revoked"))
    cases = {
        "stale": sample(1),
        "future": sample(3),
        "wrong_key": sample(2, key_id="c" * 64),
        "wrong_digest": sample(2, manifest="d" * 64),
        "revoked": sample(2),
        "bool": sample(True, manifest="2" * 64),
        "missing": {},
        "large": sample(2, version="x" * 1100),
    }

    def serve(req):
        assert req.method == "GET" and "authorization" not in req.headers
        return httpx.Response(200, json=cases[kind])

    with pytest.raises(LocalFailure, match="model_unavailable"):
        await pool(path, serve).reserve()


async def test_cutover_during_probe(tmp_path):
    path = tmp_path / "active"
    write(path)

    async def serve(req):
        if req.url.host == "modelshield-c":
            write(path, 2, 2, "2")
            return httpx.Response(200, json=sample(2))
        return httpx.Response(200, json=sample())

    assert (await pool(path, serve).reserve()).slot == "c"


async def test_exclusive_reservation_and_down_peer(tmp_path):
    path = tmp_path / "active"
    write(path)

    def serve(req):
        if req.url.host == "modelshield":
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=sample())

    local = pool(path, serve)
    first, second = await asyncio.gather(local.reserve(), local.reserve())
    assert {first.slot, second.slot} == {"b", "c"}
    with pytest.raises(LocalFailure, match="model_busy"):
        await local.reserve()


@pytest.mark.parametrize("failure", ["echo", "network", "none"])
async def test_single_pinned_post_and_cleanup(tmp_path, failure):
    path = tmp_path / "active"
    write(path)
    posts = []

    def serve(req):
        if req.url.path == "/runtimez":
            return httpx.Response(200, json=dict(status="verified", reason="none", checks=7))
        if req.method == "GET":
            return httpx.Response(200, json=sample())
        posts.append(req.url.host)
        assert "authorization" not in req.headers and req.headers[PIN] == "1" * 64
        if failure == "network":
            raise httpx.ReadError("unknown delivery")
        res = reply(req, answer("private-output"))
        res.headers[PIN] = ("2" if failure == "echo" else "1") * 64
        return res

    local = pool(path, serve)
    records = []
    app = regression_app(local=local, metrics_enabled=True, audit_sink=records.append)
    async with client(app) as c:
        response = await c.post(CHAT, json=prompt(), headers={PIN: "untrusted"})
        assert response.status_code == (200 if failure == "none" else 503)
        if failure != "none":
            assert "private-output" not in response.text
        metrics = (await c.get("/metrics")).text
    assert posts == ["modelshield"] and not local.active
    assert "securellm_pool_authority_valid 1" in metrics
    for slot in "abc":
        assert f'securellm_pool_active{{slot="{slot}"}} 0' in metrics
        assert f'securellm_runtime_state{{slot="{slot}",reason="verified"}} 1' in metrics
    assert "1" * 64 not in metrics + str(records)
    assert any(json.loads(line).get("model_version") == "v1" for line in records)


async def test_fixed_configuration():
    with pytest.raises(ValueError):
        configured({"SECURELLM_MODELSHIELD": "pool"})
    local = configured(
        {
            "SECURELLM_MODELSHIELD": "pool",
            "SECURELLM_TRUST_INSTANCE": STORE,
            "SECURELLM_MODEL_ID": "demo",
        }
    )
    assert isinstance(local, ReplicaPool)


async def test_active_lease_survives_promotion(tmp_path):
    path = tmp_path / "active"
    write(path)
    admitted, finish = asyncio.Event(), asyncio.Event()

    async def serve(req):
        candidate = req.url.host == "modelshield-c"
        if req.url.path == "/releasez":
            return httpx.Response(200, json=sample(2 if candidate else 1))
        if req.url.path == "/runtimez":
            return httpx.Response(200, json=dict(status="verified", reason="none", checks=5))
        if not candidate:
            admitted.set()
            await finish.wait()
        result = reply(req, answer("new" if candidate else "old"))
        result.headers[PIN] = ("2" if candidate else "1") * 64
        return result

    local = pool(path, serve)
    app = regression_app(local=local, metrics_enabled=True, audit_sink=lambda _: None)
    async with client(app) as c, asyncio.timeout(3):
        old = asyncio.create_task(c.post(CHAT, json=prompt()))
        try:
            await admitted.wait()
            write(path, 2, 2, "2")
            new = await c.post(CHAT, json=prompt())
            assert new.json()["choices"][0]["message"]["content"] == "new"
            assert not old.done() and local.active == {"a"}
            assert 'securellm_pool_active{slot="a"} 1' in (await c.get("/metrics")).text
        finally:
            finish.set()
        assert (await old).json()["choices"][0]["message"]["content"] == "old"
        assert not local.active
