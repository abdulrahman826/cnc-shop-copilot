"""Shared pytest fixtures."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Settings are required (database_url, secret_key) -- provide test defaults
# before importing the app so Settings() doesn't fail validation when no
# .env is present in CI or a fresh checkout.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

import app.db.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db_session() -> Session:
    """An isolated in-memory SQLite session with the full schema created.

    Used to exercise model relationships and repository behavior without a
    real Postgres instance -- the actual app always targets Postgres via
    `DATABASE_URL`; this is purely a fast, hermetic test double.
    """
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
