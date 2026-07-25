"""FastAPI application entry point.

Run with: uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config.settings import get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.routers import admin_reports, health, laser_cutting_rates, materials, quotations, users

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(settings.log_level)
    yield


def create_app() -> FastAPI:
    """Application factory -- keeps app construction testable and import-safe."""
    app = FastAPI(
        title=settings.app_name,
        description="Internal quotation assistant for a CNC laser cutting shop.",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(health.router)

    api_v1_prefix = "/api/v1"
    app.include_router(users.router, prefix=api_v1_prefix)
    app.include_router(materials.router, prefix=api_v1_prefix)
    app.include_router(laser_cutting_rates.router, prefix=api_v1_prefix)
    app.include_router(quotations.router, prefix=api_v1_prefix)
    app.include_router(admin_reports.router, prefix=api_v1_prefix)

    return app


app = create_app()
