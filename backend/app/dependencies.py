"""Shared FastAPI dependency-injection callables.

Kept at the `app/` root (rather than inside a single layer) since dependencies
like `get_db` and `get_settings` are consumed across routers, services, and
repositories alike.
"""

from app.config.settings import Settings, get_settings
from app.db.session import get_db

__all__ = ["get_db", "get_settings", "Settings"]
