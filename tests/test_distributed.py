"""Adversarial admission traces without Docker. Real quorum tests run with ModelShield."""

import asyncio
import json

import httpx
import pytest

from app.coordination import Quorum, broker, compare, encode
from app.distributed import DistributedPool
from app.modelshield import LocalFailure, ModelShield, configured
from app.replica_pool import parse_snapshot
from tests.test_replica_pool import STORE, sample, write

pytestmark = pytest.mark.anyio


def control(serve):
    return Quorum(STORE, "demo", "east", httpx.MockTransport(serve))


def snapshot(tmp_path, n=1):
    path = tmp_path / "active"
    write(path, n, n, str(n))
    return path.read_bytes()


async def test_gateway_has_no_admin_rpc(monkeypatch):
    config = dict(
        SECURELLM_MODELSHIELD="consensus",
        SECURELLM_TRUST_INSTANCE=STORE,
        SECURELLM_MODEL_ID="demo",
        CONTROL_NODE="east",
    )
    for key, value in config.items():
        monkeypatch.setenv(key, value)
    assert isinstance(configured(config), DistributedPool)
    api = broker()
    assert {route.path for route in api.routes} == {"/claim", "/release", "/current"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://broker"
    ) as c:
        for invalid in (dict(epoch=True), dict(slot="d"), dict(nonce=""), dict(token=3)):
            payload = dict(epoch=1, slot="a", nonce=STORE) | invalid
            assert (await c.post("/claim", json=payload)).status_code == 422


async def test_read_rotates_member_but_never_replays_an_ambiguous_write(tmp_path):
    raw = snapshot(tmp_path)
    calls = []

    def serve(req):
        calls.append(req.url.host)
        if len(calls) != 2:
            raise httpx.ReadTimeout("lost")
        assert json.loads(req.content) == {"key": q.active, "serializable": False}
        return httpx.Response(
            200,
            json=dict(header={}, kvs=[dict(key=q.active, mod_revision="4", value=encode(raw))]),
        )

    q = control(serve)
    assert (await q.current())[0] == 4
    with pytest.raises(httpx.ReadTimeout):
        await q.claim(4, "a", STORE)
    assert calls == ["kv1", "kv2", "kv2"]


@pytest.mark.parametrize("ttl", [0, 2, 181])
async def test_invalid_lease(ttl):
    with pytest.raises(ValueError):
        await control(None).elect(ttl)


async def test_election_and_global_barrier():
    def serve(req):
        payload = json.loads(req.content)
        if req.url.path.endswith("/grant"):
            assert payload == {"TTL": "5"}
            return httpx.Response(200, json=dict(header={}, ID="66", TTL="5"))
        txn.append(payload)
        return httpx.Response(200, json=dict(header={"revision": "19"}, succeeded=True))

    txn = []
    q = control(serve)
    assert await q.elect(5) == 19
    assert txn[0]["compare"] == [compare(q.leader, "CREATE", 0)]
    assert txn[0]["success"][0]["request_put"]["lease"] == "66"
    await q.drain(19, 20, 12)
    assert txn[1]["compare"] == [
        compare(q.leader, "CREATE", 19),
        compare(q.leader, "VALUE", encode("east")),
        compare(q.active, "MOD", 20),
        compare(q.pending, "VALUE", encode("12")),
        *(compare(q.slot(12, slot), "CREATE", 0) for slot in "abc"),
    ]


async def test_publication_is_one_conditional_write(tmp_path):
    raw = snapshot(tmp_path)
    old = parse_snapshot(raw, STORE, "demo")
    new = snapshot(tmp_path, 2)
    txns = []

    def serve(req):
        if req.url.path.endswith("/range"):
            return httpx.Response(
                200,
                json=dict(
                    header={}, kvs=[dict(key=q.active, mod_revision="8", value=encode(raw))]
                ),
            )
        txns.append(json.loads(req.content))
        return httpx.Response(200, json={"header": {"revision": "12"}})

    q = control(serve)
    assert not await q.publish(10, 7, new, old.checksum, "2" * 64)
    assert not await q.publish(10, 8, raw, old.checksum, old.manifest)
    assert not await q.publish(10, 8, new, STORE, "2" * 64)
    with pytest.raises(ValueError):
        await q.publish(10, 8, new, old.checksum, STORE)
    assert not await q.publish(10, 8, new, old.checksum, "2" * 64)
    (txn,) = txns
    assert txn["compare"] == [
        *q.fence(10),
        compare(q.pending, "CREATE", 0),
        compare(q.active, "MOD", 8),
    ]
    release, barrier = txn["success"]
    assert release["request_put"]["value"] == encode(new)
    assert barrier["request_put"] == dict(key=q.pending, value=encode("8"))


@pytest.mark.parametrize(
    "kind", ["old", "fork", "bool", "corrupt", "missing", "large", "offline"]
)
async def test_never_fall_back_to_cached_authority(tmp_path, kind):
    raw = snapshot(tmp_path)
    good = {"epoch": 7, "snapshot": encode(raw)}
    bad = {
        "old": dict(good, epoch=6),
        "fork": dict(good, snapshot=encode(snapshot(tmp_path, 2))),
        "bool": dict(good, epoch=True),
        "corrupt": dict(good, snapshot="!"),
        "missing": {},
        "large": dict(good, snapshot="x" * 46000),
        "offline": good,
    }[kind]
    queue = [
        httpx.Response(200, json=good),
        httpx.Response(503 if kind == "offline" else 200, json=bad),
    ]
    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(lambda _: queue.pop(0)))
    await pool.observe()
    with pytest.raises(LocalFailure, match="runtime_untrusted"):
        await pool.observe()
    assert pool.epoch == 7 and pool.last.sequence == 1


async def test_promotion_between_probe_and_claim(tmp_path):
    raw = snapshot(tmp_path)

    def serve(req):
        if req.url.path == "/releasez":
            return httpx.Response(200, json=sample())
        if req.url.path == "/current":
            return httpx.Response(200, json=dict(epoch=4, snapshot=encode(raw)))
        assert req.url.path == "/claim" and json.loads(req.content)["epoch"] == 4
        return httpx.Response(200, json={"ok": False})

    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    with pytest.raises(LocalFailure, match="model_busy"):
        await pool.reserve()
    assert not pool.tickets


@pytest.mark.parametrize("phase", ["claim", "release"])
async def test_ambiguous_ack_retains_nonce(phase):
    seen = []

    def serve(req):
        seen.append(json.loads(req.content))
        if req.url.path == "/" + phase and len(seen) < 3:
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json={"ok": len(seen) == 1})

    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    if phase == "claim":
        with pytest.raises(LocalFailure):
            await pool.claim(6, "a")
    else:
        assert await pool.claim(6, "a")
        await pool.release("a")
    assert not await pool.claim(6, "a")
    await asyncio.gather(pool.flush("a", pool.pending["a"]), pool.flush("a", pool.pending["a"]))
    assert not pool.pending and all(row == seen[0] for row in seen)


async def test_cancelled_inference_does_not_release_slot(tmp_path, monkeypatch):
    raw = snapshot(tmp_path)

    def serve(req):
        if req.url.path == "/releasez":
            return httpx.Response(200, json=sample())
        if req.url.path == "/current":
            return httpx.Response(200, json=dict(epoch=4, snapshot=encode(raw)))
        assert req.url.path == "/claim"
        return httpx.Response(200, json={"ok": True})

    async def cancel(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr(ModelShield, "complete", cancel)
    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    with pytest.raises(asyncio.CancelledError):
        await pool.complete([], 1, None, None)
    assert pool.quarantined == {"a"} and pool.tickets["a"]["epoch"] == 4
