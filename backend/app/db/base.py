"""Declarative base for all SQLAlchemy models.

Phase 2 will add model modules under `app/db/models/` (e.g. `material.py`,
`quotation.py`) that import and subclass `Base` from here. Alembic's
`env.py` points at `Base.metadata` so new models are auto-discovered for
autogenerate as long as they're imported somewhere on the import path.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base class for all ORM models."""
