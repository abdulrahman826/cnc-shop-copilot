"""Liveness/health-check endpoint.

Intentionally unversioned (not under /api/v1) -- this is an infrastructure
endpoint for load balancers/uptime monitors, not a business resource.
"""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def get_health() -> dict[str, str]:
    """Return a simple liveness signal."""
    return {"status": "ok"}
