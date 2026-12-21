"""Adversarial admission traces without Docker. Real quorum tests run with ModelShield."""

import asyncio
import hashlib
import hmac
import json
from types import SimpleNamespace

import httpx
import pytest

from app import data_plane, grant_vault
from app.control_kv import transaction
from app.control_tls import authorized, client, require_peer
from app.coordination import Quorum, broker, encode
from app.distributed import DistributedPool
from app.modelshield import LocalFailure, ModelShield, configured
from app.replica_pool import parse_snapshot
from tests.test_replica_pool import STORE, sample, write

pytestmark = pytest.mark.anyio


def control(serve):
    return Quorum(STORE, "demo", "east", serve)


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
    assert {route.path for route in api.routes} == {"/permit", "/claim", "/release", "/current"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://broker"
    ) as c:
        assert (await c.get("/current", headers={"X-Client-Cert": STORE})).status_code == 403
        api.dependency_overrides[require_peer] = lambda: None
        for invalid in (dict(epoch=True), dict(slot="d"), dict(nonce=""), dict(token=3)):
            payload = dict(epoch=1, slot="a", nonce=STORE) | invalid
            assert (await c.post("/claim", json=payload)).status_code == 422


async def test_read_rotates_member_but_never_replays_an_ambiguous_write(tmp_path):
    raw = snapshot(tmp_path)
    calls = []

    async def serve(node, args, body):
        calls.append(node)
        if len(calls) != 2:
            raise TimeoutError
        assert args == ("get", q.active, "--consistency=l")
        return dict(kvs=[dict(key=encode(q.active), mod_revision=4, value=encode(encode(raw)))])

    q = control(serve)
    assert (await q.current())[0] == 4
    with pytest.raises(TimeoutError):
        await q.claim(4, "a", STORE)
    assert calls == ["kv1", "kv2", "kv2"]


@pytest.mark.parametrize("ttl", [0, 2, 181])
async def test_invalid_lease(ttl):
    with pytest.raises(ValueError):
        await control(None).elect(ttl)


async def test_election_and_global_barrier():
    async def serve(node, args, body):
        if args == ("lease", "grant", "5"):
            return dict(ID=66, TTL=5)
        txn.append(body.decode())
        return dict(header=dict(revision=19), succeeded=True)

    txn = []
    q = control(serve)
    assert await q.elect(5) == 19
    assert txn[0].startswith(f'create("{q.leader}") = "0"')
    assert "--lease=42" in txn[0]
    await q.drain(19, 20, 12)
    assert f'create("{q.leader}") = "19"' in txn[1]
    assert f'value("{q.leader}") = "{encode("east")}"' in txn[1]
    assert f'mod("{q.active}") = "20"' in txn[1]
    assert f'value("{q.pending}") = "{encode("12")}"' in txn[1]
    for slot in "abc":
        for actor in ("east", "west"):
            assert f'create("{q.slot(12, slot, actor)}") = "0"' in txn[1]


async def test_publication_is_one_conditional_write(tmp_path):
    raw = snapshot(tmp_path)
    old = parse_snapshot(raw, STORE, "demo")
    new = snapshot(tmp_path, 2)
    txns = []

    async def serve(node, args, body):
        if args[0] == "get":
            return dict(
                kvs=[dict(key=encode(q.active), mod_revision=8, value=encode(encode(raw)))]
            )
        txns.append(body.decode())
        return dict(header=dict(revision=12))

    q = control(serve)
    assert not await q.publish(10, 7, new, old.checksum, "2" * 64)
    assert not await q.publish(10, 8, raw, old.checksum, old.manifest)
    assert not await q.publish(10, 8, new, STORE, "2" * 64)
    with pytest.raises(ValueError):
        await q.publish(10, 8, new, old.checksum, STORE)
    assert not await q.publish(10, 8, new, old.checksum, "2" * 64)
    (txn,) = txns
    assert f'create("{q.pending}") = "0"' in txn
    assert f'mod("{q.active}") = "8"' in txn
    assert f"put {q.active} {encode(new)}" in txn
    assert f"put {q.pending} {encode('8')}" in txn


@pytest.mark.parametrize(
    "kind",
    [
        "wrong",
        "expired",
        "early",
        "missing",
        "extra",
        "revoked",
        "duplicate",
        "malformed",
        "overflow",
        "rotated",
    ],
)
async def test_identity_is_rechecked_for_every_request(tmp_path, kind):
    uri = "urn:modelshield:" + STORE + ":gateway:east"
    names = (("URI", uri),)
    current = (names, STORE, 10, 50)
    path = tmp_path / "accepted"
    path.write_text(STORE)
    assert authorized(current, STORE, "east", 20, tmp_path)
    pin = "c" * 64
    if kind == "wrong":
        current = ((("URI", uri.replace("east", "west")),), STORE, 10, 50)
    elif kind == "extra":
        current = (names * 2, STORE, 10, 50)
    elif kind == "expired":
        current = (names, STORE, 10, 20)
    elif kind == "early":
        current = (names, STORE, 21, 50)
    elif kind == "missing":
        path.unlink()
    else:
        path.write_text(
            dict(
                revoked=pin,
                duplicate=STORE + "\n" + STORE,
                malformed=STORE + "\n?",
                overflow=STORE + "\n" + pin + "\n" + "d" * 64,
                rotated=pin + "\n" + STORE,
            )[kind]
        )
    assert authorized(current, STORE, "east", 20, tmp_path) == (kind == "rotated")


@pytest.mark.parametrize("selection", ["../x", "", STORE + "\n", "g" * 64])
async def test_selector_rejects_invalid_generations(tmp_path, selection):
    (tmp_path / "current").write_text(selection)
    with pytest.raises(ValueError):
        client(tmp_path)


@pytest.mark.parametrize("invalid", ["x\nput bad", "a b", '"bad"', "-bad"])
async def test_transaction_boundary(invalid):
    with pytest.raises(ValueError):
        transaction([(invalid, "mod", 1)], [])
    with pytest.raises(ValueError):
        transaction([], [("/path", invalid, None)])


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
            return httpx.Response(200, json=sample(boot=STORE))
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
            return httpx.Response(200, json=sample(boot=STORE))
        if req.url.path == "/current":
            return httpx.Response(200, json=dict(epoch=4, snapshot=encode(raw)))
        if req.url.path == "/permit":
            return httpx.Response(200, json={"grant": f"ms1.east.4.1700000000.{STORE}.{STORE}"})
        assert req.url.path == "/claim"
        return httpx.Response(200, json={"ok": True})

    async def cancel(*args):
        raise asyncio.CancelledError

    monkeypatch.setattr(data_plane, "snapshot", lambda: ("d" * 64, None))
    monkeypatch.setattr(ModelShield, "complete", cancel)
    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    with pytest.raises(asyncio.CancelledError):
        await pool.complete([], 1, SimpleNamespace(request_id="a"), None)
    assert pool.quarantined == {"a"} and pool.tickets["a"]["epoch"] == 4


def binding(**overrides):
    return data_plane.Binding(
        **(
            dict(
                credential="d" * 64,
                boot=STORE,
                manifest="1" * 64,
                request_id="test",
                timeout=15000,
                digest="2" * 64,
            )
            | overrides
        )
    )


@pytest.mark.parametrize(
    "invalid",
    [
        dict(boot=""),
        dict(request_id="a\nb"),
        dict(timeout=True),
        dict(timeout=15001),
        dict(timeout=0),
        dict(manifest="f" * 65),
        dict(digest="Z" * 64),
        dict(pin=STORE),
    ],
)
async def test_strict_permit(invalid):
    with pytest.raises(ValueError):
        binding(**invalid)


async def test_permit_once(tmp_path, monkeypatch):
    raw = snapshot(tmp_path)
    txns = []

    async def serve(node, args, body):
        if args[0] == "get":
            return dict(
                kvs=[dict(key=encode(q.active), mod_revision=4, value=encode(encode(raw)))]
            )
        txns.append(body.decode())
        return dict(header=dict(revision=5), succeeded=len(txns) == 1)

    q = control(serve)
    (tmp_path / "ring").write_text(
        json.dumps({"d" * 64: dict(side="east", start=1, expires=2**40, keys={"a": "c" * 64})})
    )

    async def issue(side, epoch, slot, binding):
        return grant_vault.sign(
            side, grant_vault.Grant(epoch=epoch, slot=slot, binding=binding), tmp_path
        )

    monkeypatch.setattr(data_plane, "issue", issue)
    assert not await q.permit(3, "a", STORE, binding())
    assert not await q.permit(4, "a", STORE, binding(manifest=STORE))
    assert not txns
    token = await q.permit(4, "a", STORE, binding())
    assert data_plane.TOKEN.fullmatch(token)
    prefix, tag = token.rsplit(".", 1)
    content = "\n".join(
        (
            prefix,
            "POST",
            "/v1/chat/completions",
            "a",
            STORE,
            "1" * 64,
            "d" * 64,
            "test",
            "15000",
            "2" * 64,
        )
    )
    assert tag == hmac.digest(b"c" * 64, content.encode(), "sha256").hex()
    assert not await q.permit(4, "a", STORE, binding())
    key = q.slot(4, "a")
    assert f'mod("{q.active}") = "4"' in txns[0]
    assert f'value("{key}") = "{encode("east/" + STORE)}"' in txns[0]
    assert f'create("{key}/issued") = "0"' in txns[0]
    assert f"put {key}/issued MQ==" in txns[0]
    await q.release(4, "a", STORE)
    assert f"del {key}/issued" in txns[-1]


@pytest.mark.parametrize("invalid", ["deny", "issuer", "epoch", "extra", "short"])
async def test_never_dispatch_without_bound_permit(tmp_path, invalid, monkeypatch):
    monkeypatch.setattr(data_plane, "snapshot", lambda: ("d" * 64, None))
    raw = snapshot(tmp_path)
    paths = []
    token = f"ms1.east.4.1700000000.{STORE}.{STORE}"

    def serve(req):
        assert req.url.scheme == "https"
        paths.append(req.url.path)
        if req.url.path == "/releasez":
            return httpx.Response(200, json=sample(boot=STORE))
        if req.url.path == "/current":
            return httpx.Response(200, json=dict(epoch=4, snapshot=encode(raw)))
        if req.url.path == "/permit":
            payload = json.loads(req.content)
            assert (
                payload["binding"]
                == binding(
                    digest=hashlib.sha256(ModelShield.payload([], 1)).hexdigest()
                ).model_dump()
            )
            replies = dict(
                deny={},
                issuer=dict(grant=token.replace("east", "west")),
                epoch=dict(grant=token.replace(".4.", ".3.")),
                extra=dict(grant=token, key=True),
                short=dict(grant=token[:-1]),
            )
            return httpx.Response(403 if invalid == "deny" else 200, json=replies[invalid])
        assert req.url.path in ("/claim", "/release")
        return httpx.Response(200, json={"ok": True})

    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    audit = SimpleNamespace(request_id="test", local_call=lambda *a: None)
    with pytest.raises(LocalFailure, match="runtime_untrusted"):
        await pool.complete([], 1, audit, None)
    assert paths[-3:] == ["/claim", "/permit", "/release"]
    assert not pool.tickets and not pool.quarantined and not pool.active


@pytest.mark.parametrize("kind", ["expired", "wrong_side", "pin", "extra", "missing", "early"])
async def test_vault_authentication(kind):
    pin = STORE
    uri = (("URI", "urn:broker:east"),)
    assert grant_vault.authorized((uri, pin, 10, 20), "east", pin, 10)
    peer = {
        "expired": (uri, pin, 10, 15),
        "wrong_side": ((("URI", "urn:broker:west"),), pin, 10, 20),
        "pin": (uri, "c" * 64, 10, 20),
        "extra": (uri * 2, pin, 10, 20),
        "missing": None,
        "early": (uri, pin, 16, 20),
    }[kind]
    assert not grant_vault.authorized(peer, "east", pin, 15)


@pytest.mark.parametrize(
    "kind", ["expired", "other", "retired", "truncated", "third", "bad_key"]
)
async def test_vault_rotation_window(tmp_path, kind):
    grant = grant_vault.Grant(epoch=4, slot="a", binding=binding())
    pin = grant.binding.credential
    ring = tmp_path / "ring"
    entry = dict(side="east", start=1, expires=2**40, keys=dict(a=STORE))
    ring.write_text(json.dumps({pin: entry, "e" * 64: entry}))
    assert data_plane.TOKEN.fullmatch(grant_vault.sign("east", grant, tmp_path))
    invalid = {
        "expired": {pin: entry | {"expires": 1}},
        "other": {pin: entry | {"side": "west"}},
        "retired": {"e" * 64: entry},
        "truncated": {},
        "third": {pin: entry, "e" * 64: entry, "f" * 64: entry},
        "bad_key": {pin: entry | {"keys": dict(a="short")}},
    }
    ring.write_text(json.dumps(invalid[kind]))
    with pytest.raises(ValueError):
        grant_vault.sign("east", grant, tmp_path)


async def test_no_local_signing_fallback(tmp_path):
    (tmp_path / "a.key").write_text(STORE)
    with pytest.raises(ValueError, match="signer_unavailable"):
        await data_plane.issue("east", 1, "a", binding(), tmp_path)
    assert "expiry_seconds 0" in data_plane.metrics(tmp_path)


async def test_freeze_tls_context_across_rotation(monkeypatch):
    ctx = object()
    monkeypatch.setattr(data_plane, "snapshot", lambda: ("d" * 64, ctx))

    async def serve(req):
        assert json.loads(req.content)["binding"]["credential"] == "d" * 64
        monkeypatch.setattr(data_plane, "snapshot", lambda: ("e" * 64, object()))
        return httpx.Response(200, json={"grant": f"ms1.east.4.1700000000.{STORE}.{STORE}"})

    pool = DistributedPool(STORE, "demo", transport=httpx.MockTransport(serve))
    pool.tickets["a"] = dict(slot="a", epoch=4, nonce=STORE)
    original = ModelShield("compose", "v1", secure=True, boot=STORE, manifest=STORE, slot="a")
    selected = await pool.authorize(original, [], 1, SimpleNamespace(request_id="a"))
    assert selected.verification() is ctx
    assert selected.grant not in repr(selected)
