"""Shared pytest fixtures."""

import os

import pytest
from fastapi.testclient import TestClient

# Settings are required (database_url, secret_key) -- provide test defaults
# before importing the app so Settings() doesn't fail validation when no
# .env is present in CI or a fresh checkout.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
