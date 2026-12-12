"""Test the real byte reader, parser, schema and immutable runtime policy."""

import subprocess
import sys
from dataclasses import FrozenInstanceError

import pytest
import yaml

from app.factory import create_app
from app.security.policies import DEFAULT_INPUT, DEFAULT_OUTPUT
from app.security.policy_loader import (
    DEFAULT_PATH,
    MAX_BYTES,
    PolicyConfigurationError,
    load_security_policy,
)


def test_defaults_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    policy = load_security_policy()
    assert (policy.schema_version, policy.policy_version) == (1, "1.0.0")
    assert (policy.input, policy.output) == (DEFAULT_INPUT, DEFAULT_OUTPUT)
    with pytest.raises(FrozenInstanceError):
        policy.input.masks[0].replacement = "changed"
    with pytest.raises(TypeError):
        policy.output.blocks[0] = ()
    with pytest.raises(FrozenInstanceError):
        policy.policy_version = "changed"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("unknown", True),
        ("schema_version", True),
        ("schema_version", "1"),
        ("schema_version", 2),
        ("policy_version", "1"),
        ("policy_version", "1.2.3\n"),
        ("policy_version", "1.2." + "3" * 29),
        ("policy_version", None),
        ("policies.input", None),
        ("policies.output", None),
        ("policies.extra", {}),
        ("policies.input.UNKNOWN", {"enabled": True, "action": "BLOCK"}),
        ("policies.output.EMAIL_MASK", None),
        ("policies.input.EMAIL_MASK.enabled", "false"),
        ("policies.input.EMAIL_MASK.enabled", 1),
        ("policies.input.EMAIL_MASK.action", "ALLOW"),
        ("policies.output.PRIVATE_ID_MASK.action", "BAD"),
        ("policies.output.CUSTOMER_ID_MASK.unexpected", True),
        ("policies.input.DEMO_BLOCK.action", "MASK"),
        ("policies.output.DEMO_OUTPUT_BLOCK.action", "MASK"),
    ],
)
def test_bad_schema_rejects_app_creation(tmp_path, key, value):
    settings = yaml.safe_load(DEFAULT_PATH.read_text())
    section = settings
    *path, name = key.split(".")
    for part in path:
        section = section[part]
    if value is None:
        del section[name]
    else:
        section[name] = value
    file = tmp_path / "test.yaml"
    file.write_text(yaml.safe_dump(settings))
    with pytest.raises(PolicyConfigurationError, match="policy_schema_invalid"):
        create_app(policy_path=file)


@pytest.mark.parametrize(
    "document",
    [
        "",
        "42",
        "input: [",
        "x: !unsupported value",
        "x: &label value\ny: *label",
        "x: *unknown",
        "<<: {a: b}",
        "x: " + "{x: " * 10 + "1" + "}" * 10,
        " " * (MAX_BYTES + 1),
        DEFAULT_PATH.read_text() + "\n---\n{}",
        DEFAULT_PATH.read_text() + "\nschema_version: 1",
        DEFAULT_PATH.read_text().replace("  input:", "  input: {}\n  input:"),
        DEFAULT_PATH.read_text().replace(
            "    EMAIL_MASK:", "    EMAIL_MASK: {}\n    EMAIL_MASK:"
        ),
        DEFAULT_PATH.read_text().replace("enabled: true", "enabled: false, enabled: true"),
        DEFAULT_PATH.read_text().replace("true", "yes"),
        DEFAULT_PATH.read_text().replace("DEMO_BLOCK:", "DEMO_OUTPUT_BLOCK:"),
    ],
    ids=[
        "empty",
        "scalar",
        "syntax",
        "tag",
        "anchor",
        "alias",
        "merge",
        "depth",
        "size",
        "multi",
        "root-key",
        "stage-key",
        "rule-key",
        "field-key",
        "implicit-bool",
        "wrong-stage",
    ],
)
def test_invalid_document(tmp_path, document):
    path = tmp_path / "policy.yaml"
    path.write_text(document)
    with pytest.raises(PolicyConfigurationError):
        load_security_policy(path)


def test_file_errors(tmp_path):
    for path in (tmp_path, tmp_path / "missing"):
        with pytest.raises(PolicyConfigurationError, match="policy_read_failed"):
            load_security_policy(path)
    file = tmp_path / "binary"
    file.write_bytes(b"\xff")
    with pytest.raises(PolicyConfigurationError, match="policy_yaml_invalid"):
        load_security_policy(file)


@pytest.mark.parametrize("bad", ["SYNTHETIC_CONFIG: {", "SYNTHETIC_CONFIG: private"])
def test_invalid_startup_process_does_not_print_document(tmp_path, bad):
    path = tmp_path / "policy.yaml"
    path.write_text(bad)
    code = (
        "from pathlib import Path; import sys; from app.factory import create_app; "
        "create_app(policy_path=Path(sys.argv[1]))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(path)], capture_output=True, text=True, timeout=15
    )
    assert proc.returncode != 0
    assert "PolicyConfigurationError: policy_" in proc.stderr
    assert "SYNTHETIC_CONFIG" not in proc.stdout + proc.stderr
