"""Shared pytest fixtures."""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Settings are required (database_url, secret_key) -- provide test defaults
# before importing the app so Settings() doesn't fail validation when no
# .env is present in CI or a fresh checkout.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("INTERNAL_API_KEY", "test-api-key")

import app.db.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.dependencies import get_db  # noqa: E402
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
    # StaticPool + check_same_thread=False: an in-memory SQLite DB only exists
    # within one connection, and TestClient runs the ASGI app in a different
    # thread than the test itself. Without StaticPool, SQLAlchemy's default
    # SingletonThreadPool for :memory: hands each thread its own (empty)
    # database. A single test never touches the connection concurrently, so
    # sharing one connection across threads is safe here.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def api_client(db_session: Session) -> TestClient:
    """A TestClient wired to the in-memory `db_session` (instead of the real
    Postgres `DATABASE_URL`) and pre-authenticated with the shared API key.

    Callers still need to set `X-Employee-Phone` per-request (or per-user)
    since that identifies *which* employee is acting.
    """

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    test_client = TestClient(app)
    test_client.headers.update({"X-API-Key": os.environ["INTERNAL_API_KEY"]})
    try:
        yield test_client
    finally:
        app.dependency_overrides.clear()
