"""Fixed argv and stage plans. No command is evaluated from user text."""

from pathlib import Path

SOURCE = "app evaluation integration scripts tests".split()
PY = ".venv/bin/python"
NEMO = ".venv-nemo/bin/python"
RUFF = ".venv/bin/ruff"
TEST = ["-m", "pytest", "-q", "-W", "error"]
EVAL = [PY, "-m", "evaluation"]
DOCKER = "scripts/docker/"
COMPOSE = DOCKER + "compose.sh"
RUNTIME = DOCKER + "runtime.sh"
SCRIPTS = sorted(str(f) for f in Path(DOCKER).glob("*.sh")) + ["scripts/ops/run.sh"]
UV = ["uv", "sync", "--locked", "--no-build", "--python", "3.12"]
COMMANDS = {
    "sync": UV,
    "sync-nemo": [*UV, "--extra", "nemo"],
    "lock": ["uv", "lock", "--check", "--offline"],
    "deps": ["uv", "pip", "check", "--python", PY],
    "deps-nemo": ["uv", "pip", "check", "--python", NEMO],
    "lint": [RUFF, "check", *SOURCE],
    "format-check": [RUFF, "format", "--check", *SOURCE],
    "format": [RUFF, "format", *SOURCE],
    "compile": [PY, "-m", "compileall", "-q", "-f", *SOURCE],
    "makefile": ["make", "-n", "help"],
    "test": [PY, *TEST, "tests"],
    "test-enhanced": [NEMO, *TEST, "tests", "integration"],
    "test-nemo": [NEMO, *TEST, "integration", "-m", "nemo"],
    "test-docker": [
        PY,
        *TEST,
        *sorted(str(f) for f in Path("tests").glob("test_*docker*.py")),
        "tests/test_image_targets.py",
        "tests/test_runtime_hardening.py",
    ],
    "test-compose": [PY, *TEST, "tests/test_compose.py"],
    "test-ops": [PY, *TEST, "tests/test_operations.py"],
    "dataset": [*EVAL, "validate"],
    "reproduce": [
        *EVAL,
        "reproduce",
        "--first",
        "experiments/phase-2.6",
        "--second",
        "experiments/phase-2.6/repeat",
    ],
    "runtime-validate": [RUNTIME, "validate"],
    "runtime-inspect": [RUNTIME, "inspect", "all"],
    "runtime-test": [RUNTIME, "test", "all"],
    "smoke": [DOCKER + "smoke-test.sh"],
    "compose-validate": [COMPOSE, "validate"],
    "integration": [COMPOSE, "integration", "dual"],
    "evaluate": [COMPOSE, "evaluate"],
    "benchmark": [COMPOSE, "benchmark"],
    "verify-compose": [COMPOSE, "verify"],
}
for target in ("native", "hybrid", "evaluation"):
    COMMANDS["runtime-test-" + target] = [RUNTIME, "test", target]

QUALITY = "lock deps lint format-check compile shell makefile".split()
PYTHON = QUALITY + "deps-nemo test test-enhanced dataset reproduce".split()
DOCKER_SUITE = "runtime-validate smoke inspect runtime-test".split()
PLANS = {
    "setup": ["sync", "deps"],
    "setup-nemo": ["sync-nemo", "deps-nemo"],
    "setup-all": ["sync", "deps", "sync-nemo", "deps-nemo"],
    "check": QUALITY,
    "test-all": ["test", "test-enhanced"],
    "verify-fast": [*QUALITY, "test-ops"],
    "verify-python": PYTHON,
    "verify-docker": DOCKER_SUITE,
    "verify": [*PYTHON, *DOCKER_SUITE, "verify-compose"],
}
SERVICES = set(
    "up up-native up-hybrid up-dual status ports health logs stats down "
    "restart recreate".split()
)
IMAGES = {"dev-check", "images"} | {
    op + suffix
    for op in ("build", "inspect")
    for suffix in ("", "-native", "-hybrid", "-evaluation")
}
TOOLS = {
    "doctor",
    "doctor-python",
    "doctor-docker",
    "version",
    "diagnose",
    "clean",
    "clean-dry-run",
    "shell",
}
SERVICES.update({"up-current-native", "up-current-hybrid", "up-current-dual"})
CURRENT = set(
    "doctor-current build-current clean-current integration-current "
    "evaluate-current runtime-current compose-current rebuild-current".split()
)
IMAGES.update(CURRENT)
TOOLS.add("doctor-historical")
PLANS["verify-historical"] = ["doctor", *PLANS["verify"]]
PLANS["verify-current"] = [
    *PYTHON,
    "runtime-validate",
    "doctor-current",
    "runtime-current",
    "compose-current",
]
PLANS["verify-reproducibility"] = ["doctor-current", "rebuild-current"]
PLANS["verify-final"] = [*PLANS["verify-current"], "rebuild-current"]

PLATFORM = {"platform", "capabilities", "doctor-platform", "doctor-ci"}
TOOLS.update(PLATFORM)
COMMANDS["test-platform"] = [PY, *TEST, "tests/test_platform.py"]
PLANS["verify-platform"] = ["doctor-platform", "doctor-ci", "test-platform"]

CI_CHECKS = {"suite-fast", "suite-default", "suite-enhanced", "paired", "test-ci"}
FAST = ["doctor-platform", "doctor-ci", *QUALITY, "suite-fast"]
EVALUATION = ["dataset", "reproduce", "paired"]
CI_PLANS = {
    "ci-fast": FAST,
    "ci-default": ["doctor-ci", "suite-default"],
    "ci-enhanced": ["doctor-python", "suite-enhanced", *EVALUATION],
    "ci-evaluation": ["doctor-python", *EVALUATION],
    "ci-full": [*FAST, "suite-default", "doctor-python", "suite-enhanced", *EVALUATION],
}
PLANS.update(CI_PLANS)

IMAGE_CI = {"ci-docker-preflight", "ci-docker-build", "ci-docker-repro"}
COMMANDS["test-docker-ci"] = [PY, *TEST, "tests/test_image_ci.py"]
CONTAINER_CI = {"ci-container-preflight", "ci-container-integration"}
COMMANDS["test-container-ci"] = [PY, *TEST, "tests/test_container_ci.py"]
COMMANDS["test-ci-evidence"] = [PY, *TEST, "tests/test_evidence.py"]
EVIDENCE = {"ci-cache-plan", "ci-evidence-pack", "ci-evidence-verify"}
COMMANDS["test-delivery"] = [PY, *TEST, "tests/test_delivery.py"]
DELIVERY = set(
    "version-check release-plan delivery-preflight delivery-rehearsal "
    "delivery-verify rollback-plan rollback-rehearsal".split()
)
COMMANDS["test-acceptance"] = [PY, *TEST, "tests/test_acceptance.py"]
KUBE = {"kube-prepare", "kube-doctor", "kube-verify"}
COMMANDS["test-kube"] = [PY, *TEST, "tests/test_kind_lab.py"]
WORKLOADS = set(
    "kube-render kube-up kube-tune kube-status kube-smoke kube-down kube-rehearse".split()
)
COMMANDS["test-workloads"] = [PY, *TEST, "tests/test_workloads.py"]
COMMANDS["test-reliability"] = [PY, *TEST, "tests/test_reliability.py"]
PLATFORM_LAB = {"kube-platform-prepare", "kube-platform-verify"}
COMMANDS["test-kube-platform"] = [PY, *TEST, "tests/test_kube_platform.py"]
OBS = set("obs-prepare obs-up obs-status obs-bench obs-verify obs-down".split())
COMMANDS["test-observability"] = [PY, *TEST, "tests/test_observability.py"]
DEEPSEEK = {"deepseek-serve", "deepseek-live", "deepseek-key", "deepseek-verify"}
COMMANDS["test-deepseek"] = [PY, *TEST, "tests/test_deepseek.py"]
PUBLIC = (
    DEEPSEEK
    | OBS
    | PLATFORM_LAB
    | {"kube-reliability"}
    | WORKLOADS
    | KUBE
    | {"ci-history", "ci-acceptance"}
    | DELIVERY
    | (
        EVIDENCE
        | CONTAINER_CI
        | IMAGE_CI
        | {"test-ci"}
        | (set(COMMANDS) | set(PLANS) | SERVICES | IMAGES | TOOLS)
        - set(
            "sync sync-nemo deps deps-nemo lock makefile shell dataset "
            "runtime-current compose-current rebuild-current".split()
        )
    )
)
