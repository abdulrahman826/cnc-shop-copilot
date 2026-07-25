"""FastAPI exception handlers.

Registered against the app in `main.py`. Translates the internal exception
hierarchy (and any unhandled exception) into a consistent JSON error body, so
API consumers never see a raw traceback or an inconsistent error shape.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.exceptions import AppException

logger = logging.getLogger(__name__)


def _error_response(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"message": message}})


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    logger.warning("Handled application exception: %s", exc.message)
    return _error_response(exc.status_code, exc.message)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception while processing %s %s", request.method, request.url.path)
    return _error_response(500, "Internal server error")


def register_exception_handlers(app: FastAPI) -> None:
    """Wire the exception handlers into the FastAPI app instance."""
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
