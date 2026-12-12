"""Offline release contracts. Live Docker checks are separate Make targets."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts.docker import catalog
from scripts.docker import compose_config as cfg
from scripts.ops import __main__ as cli
from scripts.ops import core, services, tasks
from scripts.ops import release as rel

CTX = "desktop-linux"


@pytest.fixture
def bundle(monkeypatch):
    rev = "a" * 40
    source = {"source_commit": rev, "source_tree": "b" * 40}
    data = dict(
        source=source, release="c" * 32, images={}, mode="current", schema=1, context=CTX
    )
    monkeypatch.setattr(rel, "identity", lambda: source.copy())
    for name in rel.TARGETS:
        files = rel.inputs(name)
        data["images"][name] = dict(
            versioned_reference=rel.reference(name, rev, data["release"]),
            image_id="sha256:" + "d" * 64,
            target=name,
            source_commit=rev,
            source_tree=source["source_tree"],
            inputs=files,
            inputs_digest=rel.sha(rel.encoded(files)),
            platform="linux/arm64",
            package_count=15,
            size_bytes=123,
            python="3.12",
        )
    return data


def test_image_set_is_complete(bundle):
    assert rel.validate(bundle, CTX) == bundle
    del bundle["images"]["native"]
    with pytest.raises(core.Failure):
        rel.validate(bundle, CTX)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target", "hybrid"),
        ("platform", "linux/amd64"),
        ("source_commit", "f" * 40),
        ("image_id", "abc"),
        ("versioned_reference", cfg.HISTORY["native"]["versioned_reference"]),
        ("inputs_digest", "0" * 64),
        ("source_tree", "0" * 40),
        ("inputs", {}),
    ],
)
def test_reject_drift(bundle, field, value):
    bundle["images"]["native"][field] = value
    with pytest.raises(core.Failure):
        rel.validate(bundle, CTX)


def test_validate_source_and_context(bundle, monkeypatch):
    monkeypatch.setattr(rel, "identity", lambda: {})
    with pytest.raises(core.Failure):
        rel.validate(bundle, CTX)
    assert rel.validate(bundle, CTX, False) == bundle
    with pytest.raises(core.Failure):
        rel.validate(bundle, "default", False)


def test_dirty_tree_stops_build(monkeypatch):
    monkeypatch.setattr(rel, "git", Mock(return_value=" M Dockerfile"))
    with pytest.raises(core.Failure):
        rel.identity()


def test_independent_checkout_tags(bundle):
    first = bundle["images"]["native"]
    assert (
        rel.reference("native", first["source_commit"], "b" * 32)
        != first["versioned_reference"]
    )
    with pytest.raises(core.Failure):
        rel.reference("native", first["source_commit"], "../foo")


def test_legacy_unaffected_by_temporary_selection(bundle):
    assert cfg.selected() is cfg.HISTORY
    with (
        pytest.raises(KeyboardInterrupt),
        catalog.select(bundle["images"], cfg.PROFILES, cfg.target),
    ):
        override = Path(catalog.extra_files()[1])
        services_doc = json.loads(override.read_text())["services"]
        assert set(services_doc) == set(cfg.PROFILES)
        for key, options in services_doc.items():
            assert options == {
                "image": bundle["images"][cfg.target(key)]["versioned_reference"]
            }
        assert cfg.selected() is bundle["images"] and cfg.source()
        assert services.manager() == "current-" + bundle["release"]
        raise KeyboardInterrupt
    assert cfg.selected() is cfg.HISTORY and not override.exists()
    assert services.manager() == "ops-v1" and catalog.extra_files() == []


def test_current_selection_does_not_consult_pinned_ids(bundle):
    with catalog.select(bundle["images"], cfg.PROFILES, cfg.target):
        assert cfg.selected()["evaluation"]["image_id"] != cfg.HISTORY["evaluation"]["image_id"]
        source = cfg.source()["services"]["gateway-hybrid"]
        with pytest.raises(RuntimeError):
            cfg.check_service("gateway-hybrid", source, True)


def test_wrong_live_id_blocks_inspection_and_cleanup(bundle, monkeypatch):
    lab = Mock(target="native")
    lab.docker.return_value = "sha256:" + "f" * 64
    monkeypatch.setattr(rel, "Run", Mock(return_value=lab))
    with pytest.raises(core.Failure):
        rel.remove(CTX, bundle["images"])
    assert len(lab.docker.call_args_list) == 1


def test_real_label_contract(bundle):
    row = bundle["images"]["native"]
    lab = Mock(target="native")
    labels = {
        rel.OWNER: rel.SOURCE,
        rel.REV: row["source_commit"],
        rel.VARIANT: "native",
        rel.DIGEST: row["inputs_digest"],
    }

    def probe():
        lab.docker.side_effect = [
            row["image_id"],
            json.dumps([row["image_id"], "linux", "arm64", labels]),
        ]
        return rel.probe(lab, row)

    assert probe()
    labels[rel.REV] = "f" * 40
    with pytest.raises(core.Failure):
        probe()


def test_tag_absent(bundle):
    lab = Mock()
    lab.docker.return_value = ""
    row = bundle["images"]["hybrid"]
    assert not rel.probe(lab, row, True)
    with pytest.raises(core.Failure) as e:
        rel.probe(lab, row)
    assert e.value.code == 3


def test_reuse_does_not_publish_new_tags(bundle, monkeypatch):
    monkeypatch.setattr(rel, "read", Mock(return_value=bundle))
    monkeypatch.setattr(rel, "safe", lambda p: Mock(exists=Mock(return_value=p == rel.STATE)))
    monkeypatch.setattr(rel, "probe", Mock(return_value=True))
    monkeypatch.setattr(rel, "produce", Mock(side_effect=AssertionError))
    assert rel.build_current(CTX)["result"] == "REUSED"


def test_partial_build_unwinds_before_publication(monkeypatch):
    monkeypatch.setattr(rel, "safe", lambda p: Mock(exists=Mock(return_value=False)))
    monkeypatch.setattr(rel, "identity", Mock(return_value={}))
    monkeypatch.setattr(rel, "atomic", Mock(side_effect=AssertionError))
    remove = Mock()
    monkeypatch.setattr(rel, "remove", remove)

    def fail(ctx, source, release, images):
        images["native"] = {}
        raise KeyboardInterrupt

    monkeypatch.setattr(rel, "produce", fail)
    with pytest.raises(KeyboardInterrupt):
        rel.build_current(CTX)
    remove.assert_called_once_with(CTX, {"native": {}})


def test_manual_interlock(monkeypatch):
    monkeypatch.setattr(rel, "safe", lambda p: Mock(exists=Mock(return_value=True)))
    for fn in [rel.clean, rel.build_current]:
        with pytest.raises(core.Failure):
            fn(CTX)


def test_identity_difference_is_distinct_from_semantic_drift():
    old = dict(
        source_commit="a",
        platform="b",
        dependencies_sha256="c",
        files_sha256="d",
        layers=["e"],
        image_id="f",
    )
    assert not rel.compare(old, dict(old, image_id="g"))["image_id"]
    for key in ("dependencies_sha256", "files_sha256", "platform", "source_commit"):
        with pytest.raises(core.Failure):
            rel.compare(old, dict(old, **{key: "changed"}))


def test_plans_are_disjoint():
    assert "rebuild-current" in tasks.PLANS["verify-final"]
    assert not set(tasks.PLANS["verify-historical"]) & tasks.CURRENT
    assert not set(tasks.PLANS["verify-current"]) & {
        "inspect",
        "runtime-test",
        "verify-compose",
        "doctor",
    }
    assert "compose-current" in tasks.PLANS["verify-current"]


def test_blocked_preflight_skips_dependent_steps(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "execute", Mock(return_value=""))
    Path("compose.yaml").touch()
    dispatch = Mock(side_effect=core.Failure(3, "missing release"))
    monkeypatch.setattr(cli, "dispatch", dispatch)
    assert cli.run("verify-reproducibility", True) == 3
    data = json.loads(capsys.readouterr().out)
    assert [r["status"] for r in data["checks"]] == ["UNAVAILABLE", "SKIP"]
    assert dispatch.call_count == 1


def test_direct_control_uses_this_compose_run(tmp_path, monkeypatch):
    from scripts.docker import compose

    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "new-run"
    folder.mkdir()
    lab = Mock(run_id="control", out=Path("artifacts") / "phase-3.4" / "control")
    monkeypatch.setattr(compose, "Run", Mock(return_value=lab))
    monkeypatch.setattr(cfg, "selected", Mock(side_effect=LookupError("selection")))
    with pytest.raises(LookupError, match="selection"):
        compose.reference(CTX, "native", folder)
    assert lab.out == folder / lab.run_id
    assert lab.out.is_dir()
    assert not (tmp_path / "artifacts").exists()
