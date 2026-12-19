"""Uvicorn entry point. Invalid access settings stop startup before serving requests."""

import os

from app import modelshield
from app.deepseek import configured
from app.factory import create_app

app = create_app(
    local=modelshield.configured(),
    provider=configured(),
    metrics_enabled=os.environ.get("SECURELLM_METRICS") == "1",
)
