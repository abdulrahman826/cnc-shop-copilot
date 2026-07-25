"""Shared FastAPI dependency-injection callables.

Kept at the `app/` root (rather than inside a single layer) since dependencies
like `get_db` and `get_settings` are consumed across routers, services, and
repositories alike.

Auth model: this backend has no end-user login. n8n is its only client, and
WhatsApp is where real identity verification happens (a message only reaches
n8n from a phone number WhatsApp has already confirmed). So:

  1. `X-API-Key` proves the caller is our trusted n8n instance, not some
     other client that found the URL.
  2. `X-Employee-Phone` tells us *which* employee is acting; we look that
     phone number up to resolve their role for authorization.

Neither header is ever shown to or typed by the WhatsApp user directly --
n8n attaches both when it calls this API on their behalf.
"""

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.models.user import User, UserRole
from app.db.session import get_db
from app.repositories.user_repository import UserRepository


def verify_api_key(
    x_api_key: str = Header(
        ..., description="Shared secret proving the caller is our n8n instance."
    ),
    settings: Settings = Depends(get_settings),
) -> None:
    if x_api_key != settings.internal_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


def get_current_user(
    x_employee_phone: str = Header(
        ..., description="WhatsApp phone number of the employee performing this action."
    ),
    db: Session = Depends(get_db),
    _api_key_verified: None = Depends(verify_api_key),
) -> User:
    """Resolve the acting employee/admin from their WhatsApp phone number."""
    user = UserRepository(db).get_by_phone_number(x_employee_phone)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unknown or inactive employee phone number",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Gate admin-only endpoints (analytics/reports, material price history)."""
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


__all__ = [
    "Settings",
    "get_current_user",
    "get_db",
    "get_settings",
    "require_admin",
    "verify_api_key",
]
