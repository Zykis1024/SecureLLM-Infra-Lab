import pytest


@pytest.fixture(autouse=True)
def capture_debug_logs(caplog):
    caplog.set_level("DEBUG")


@pytest.fixture
def anyio_backend():
    return "asyncio"
