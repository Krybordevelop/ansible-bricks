"""FastAPI entrypoint for Ansiblete backend."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.credentials import router as credentials_router
from app.api.v1.health import router as health_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.modules import router as modules_router
from app.api.v1.playbooks import router as playbooks_router
from app.api.v1.projects import router as projects_router
from app.api.v1.roles import router as roles_router
from app.api.v1.tokens import router as tokens_router
from app.api.v1.users import router as users_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.db.session import dispose_engine, get_session_factory
from app.services.bootstrap import ensure_bootstrap_admin, is_valid_bootstrap_password


@asynccontextmanager
async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.bootstrap_on_startup and is_valid_bootstrap_password(
        settings.bootstrap_admin_password
    ):
        session_factory = get_session_factory()
        async with session_factory() as session:
            await ensure_bootstrap_admin(session, settings)
    try:
        yield
    finally:
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    application.include_router(health_router, prefix=settings.api_v1_prefix)
    application.include_router(auth_router, prefix=settings.api_v1_prefix)
    application.include_router(users_router, prefix=settings.api_v1_prefix)
    application.include_router(tokens_router, prefix=settings.api_v1_prefix)
    application.include_router(audit_router, prefix=settings.api_v1_prefix)
    application.include_router(projects_router, prefix=settings.api_v1_prefix)
    application.include_router(inventory_router, prefix=settings.api_v1_prefix)
    application.include_router(playbooks_router, prefix=settings.api_v1_prefix)
    application.include_router(roles_router, prefix=settings.api_v1_prefix)
    application.include_router(modules_router, prefix=settings.api_v1_prefix)
    application.include_router(credentials_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
