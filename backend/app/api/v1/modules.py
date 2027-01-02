"""Dynamic Ansible Module Catalog and per-module option schema API endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_client_ip,
    require_operator,
    require_viewer,
)
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.errors import ErrorResponse, ValidationErrorResponse
from app.schemas.modules import (
    ModuleCatalogListResponse,
    ModuleCatalogRefreshResponse,
    ModuleCategory,
    ModuleDetailResponse,
)
from app.services.audit import record_audit_log
from app.services.module_catalog import ModuleCatalogService, get_module_catalog_service

router = APIRouter(prefix="/modules", tags=["modules"])


@router.get(
    "",
    response_model=ModuleCatalogListResponse,
    responses={
        401: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="List and search curated and installed Ansible modules (Viewer+)",
)
async def list_modules_endpoint(
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    catalog: Annotated[ModuleCatalogService, Depends(get_module_catalog_service)],
    settings: Annotated[Settings, Depends(get_settings)],
    search: Annotated[str | None, Query(max_length=128)] = None,
    category: Annotated[ModuleCategory | None, Query()] = None,
    curated_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ModuleCatalogListResponse:
    return await catalog.list_modules(
        search=search,
        category=category,
        curated_only=curated_only,
        limit=limit,
        offset=offset,
        timeout_seconds=settings.module_catalog_timeout_seconds,
    )


@router.post(
    "/refresh",
    response_model=ModuleCatalogRefreshResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Clear and reload the in-memory Ansible module catalog cache (Operator+)",
)
async def refresh_modules_endpoint(
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    catalog: Annotated[ModuleCatalogService, Depends(get_module_catalog_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ModuleCatalogRefreshResponse:
    result = await catalog.refresh(timeout_seconds=settings.module_catalog_timeout_seconds)
    record_audit_log(
        db,
        action="module_catalog.refresh",
        resource_type="module_catalog",
        resource_id="global",
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "total": result.total,
            "curated_count": result.curated_count,
            "refreshed_at": result.refreshed_at.isoformat(),
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return result


@router.get(
    "/{fqcn:path}",
    response_model=ModuleDetailResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Retrieve normalized metadata and option schemas for a module FQCN (Viewer+)",
)
async def get_module_detail_endpoint(
    fqcn: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    catalog: Annotated[ModuleCatalogService, Depends(get_module_catalog_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ModuleDetailResponse:
    return await catalog.get_module_detail(
        fqcn,
        timeout_seconds=settings.module_catalog_timeout_seconds,
    )
