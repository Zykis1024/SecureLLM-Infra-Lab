"""Exercise the service configuration boundary and actual module initialization."""

import json
import subprocess
import sys
from dataclasses import FrozenInstanceError

import pytest

from app.access.authentication import Authenticator
from app.access.config import (
    LIMIT,
    REGISTRY,
    WINDOW,
    AccessConfig,
    AccessConfigError,
    load_access,
)
from tests.identities import Identities


def test_default_values_and_frozen_snapshot():
    keys = Identities("client-a", "client-b")
    env = keys.settings()
    settings = load_access({REGISTRY: env[REGISTRY]})
    env.clear()
    assert settings.limit == settings.window == 60
    assert len(settings.registry) == 2
    with pytest.raises(FrozenInstanceError):
        settings.limit = 7
    keys.check_private(repr(settings) + repr(Authenticator(settings)))


@pytest.mark.parametrize(
    "raw",
    ["", " ", "null", "[]", "true", "{", "{}", "1", "x" * 32769],
    ids=[
        "empty",
        "space",
        "null",
        "array",
        "bool",
        "syntax",
        "no-clients",
        "number",
        "oversize",
    ],
)
def test_invalid_registry(raw):
    with pytest.raises(AccessConfigError):
        load_access({REGISTRY: raw})


@pytest.mark.parametrize("name", ["", "A", "client a", "client\n", "x" * 65, "测试"])
def test_invalid_identity(name):
    with pytest.raises(AccessConfigError):
        load_access(Identities(name).settings())


@pytest.mark.parametrize("value", ["", "x" * 64, "0" * 63, "a" * 65, None, [], True])
def test_invalid_digest(value):
    with pytest.raises(AccessConfigError):
        load_access({REGISTRY: json.dumps({"demo": value})})


@pytest.mark.parametrize("duplicate", ["client", "digest"])
def test_duplicate_pair_rejected_before_mapping_conversion(duplicate):
    keys = Identities("a", "b")
    a, b = json.loads(keys.settings()[REGISTRY]).values()
    field = "a" if duplicate == "client" else "b"
    value = b if duplicate == "client" else a
    raw = f'{{"a":"{a}","{field}":"{value}"}}'
    with pytest.raises(AccessConfigError) as exc:
        load_access({REGISTRY: raw})
    keys.check_private(str(exc.value))


@pytest.mark.parametrize(("count", "limit"), [(129, 1), (11, 10000)])
def test_bounded_state(count, limit):
    keys = Identities(*(str(n) for n in range(count)))
    with pytest.raises(AccessConfigError):
        load_access(keys.settings(limit))


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        (LIMIT, "0"),
        (LIMIT, "-1"),
        (LIMIT, "1.1"),
        (LIMIT, "10001"),
        (LIMIT, True),
        (WINDOW, "0"),
        (WINDOW, "NaN"),
        (WINDOW, "inf"),
        (WINDOW, "86401"),
        (WINDOW, " 10"),
        (WINDOW, "true"),
    ],
)
def test_bad_quota(key, bad):
    env = Identities("a").settings()
    env[key] = bad
    with pytest.raises(AccessConfigError, match="rate_limit_config_invalid"):
        load_access(env)


def test_injected_settings_are_also_strict():
    config = load_access(Identities("a").settings())
    with pytest.raises(AccessConfigError):
        AccessConfig(config.registry, limit=True)
    with pytest.raises(AccessConfigError):
        AccessConfig(config.registry, window=1.5)


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("missing", "auth_config_missing"),
        ("empty", "auth_registry_empty"),
        ("invalid", "auth_config_invalid"),
        ("limit", "rate_limit_config_invalid"),
    ],
)
def test_real_startup_rejects_and_redacts(case, code):
    keys = Identities("client-a")
    env = keys.child_env()
    if case == "missing":
        del env[REGISTRY]
    elif case == "empty":
        env[REGISTRY] = "{}"
    elif case == "invalid":
        env[REGISTRY] += "SYNTHETIC_CONFIG_DETAIL"
    else:
        env[LIMIT] = "SYNTHETIC_CONFIG_DETAIL"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "0",
            "--no-access-log",
        ],
        env=env,
        timeout=10,
        capture_output=True,
        text=True,
    )
    logs = result.stdout + result.stderr
    keys.check_private(logs)
    assert result.returncode != 0
    assert "SYNTHETIC_CONFIG_DETAIL" not in logs and "Application startup complete" not in logs
    assert f"AccessConfigError: {code}" in logs
