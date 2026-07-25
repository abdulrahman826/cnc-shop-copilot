"""Database engine and session management.

`get_db` is a generator dependency used via `Depends(get_db)` in routers --
it guarantees the session is closed after each request even if the request
raises an exception.
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import get_settings

settings = get_settings()

engine = create_engine(settings.database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session for the duration of a single request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
