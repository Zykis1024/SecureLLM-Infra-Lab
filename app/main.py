"""Uvicorn entry point. Invalid access settings stop startup before serving requests."""

from app.factory import create_app

app = create_app()
