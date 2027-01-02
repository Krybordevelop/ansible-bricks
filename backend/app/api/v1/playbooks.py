"""Playbook File CRUD and YAML/Structural Validation API endpoints."""

from __future__ import annotations

import uuid
from functools import partial
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_client_ip,
    require_operator,
    require_viewer,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.db.models import Project
from app.db.session import get_db
from app.schemas.errors import ErrorResponse, ValidationErrorResponse
from app.schemas.playbooks import (
    PlaybookCreateRequest,
    PlaybookDetailResponse,
    PlaybookListResponse,
    PlaybookUpdateRequest,
    PlaybookValidateRequest,
    PlaybookValidationResult,
    PlaybookYamlErrorResponse,
)
from app.services.audit import record_audit_log
from app.services.playbooks import (
    create_playbook,
    delete_playbook,
    list_playbooks,
    read_playbook,
    update_playbook,
    validate_playbook_yaml,
)
from app.services.project_files import verify_project_root_containment

router = APIRouter(prefix="/projects/{project_id}/playbooks", tags=["playbooks"])


async def _get_project_and_root(
    db: AsyncSession,
    project_id: uuid.UUID,
    settings: Settings,
) -> tuple[Project, Path]:
    project = await db.get(Project, project_id)
    if project is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PROJECT_NOT_FOUND,
            detail="Project not found.",
        )
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    return project, project_root


@router.get(
    "",
    response_model=PlaybookListResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List .yml/.yaml playbooks recursively under playbooks/ (Viewer+)",
)
async def list_playbooks_endpoint(
    project_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlaybookListResponse:
    _project, project_root = await _get_project_and_root(db, project_id, settings)
    return await anyio.to_thread.run_sync(
        partial(list_playbooks, project_root, max_bytes=settings.project_file_max_bytes)
    )


@router.post(
    "",
    response_model=PlaybookDetailResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": PlaybookYamlErrorResponse},
    },
    summary="Create a new playbook under playbooks/ (Operator+)",
)
async def create_playbook_endpoint(
    project_id: uuid.UUID,
    body: PlaybookCreateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlaybookDetailResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    detail, used_starter = await anyio.to_thread.run_sync(
        partial(
            create_playbook,
            project_root,
            path=body.path,
            name=body.name,
            content=body.content,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="playbook.create",
        resource_type="playbook",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "path": detail.path,
            "size_bytes": detail.size_bytes,
            "used_starter_template": used_starter,
            "valid": detail.validation.valid,
            "plays_count": detail.validation.plays_count,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return detail


@router.post(
    "/validate",
    response_model=PlaybookValidationResult,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
    },
    summary="Validate Ansible playbook YAML syntax and structure (Viewer+)",
)
async def validate_playbook_endpoint(
    project_id: uuid.UUID,
    body: PlaybookValidateRequest,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlaybookValidationResult:
    await _get_project_and_root(db, project_id, settings)
    return await anyio.to_thread.run_sync(
        partial(validate_playbook_yaml, body.content, max_bytes=settings.project_file_max_bytes)
    )


@router.get(
    "/{playbook_path:path}",
    response_model=PlaybookDetailResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
    },
    summary="Read a playbook YAML file and validation diagnostics (Viewer+)",
)
async def get_playbook_endpoint(
    project_id: uuid.UUID,
    playbook_path: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlaybookDetailResponse:
    _project, project_root = await _get_project_and_root(db, project_id, settings)
    return await anyio.to_thread.run_sync(
        partial(
            read_playbook,
            project_root,
            playbook_path,
            max_bytes=settings.project_file_max_bytes,
        )
    )


@router.put(
    "/{playbook_path:path}",
    response_model=PlaybookDetailResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": PlaybookYamlErrorResponse},
    },
    summary="Update an existing playbook YAML file (Operator+)",
)
async def update_playbook_endpoint(
    project_id: uuid.UUID,
    playbook_path: str,
    body: PlaybookUpdateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlaybookDetailResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    detail = await anyio.to_thread.run_sync(
        partial(
            update_playbook,
            project_root,
            playbook_path,
            content=body.content,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="playbook.update",
        resource_type="playbook",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "path": detail.path,
            "size_bytes": detail.size_bytes,
            "valid": detail.validation.valid,
            "plays_count": detail.validation.plays_count,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return detail


@router.delete(
    "/{playbook_path:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Delete an existing playbook YAML file (Operator+)",
)
async def delete_playbook_endpoint(
    project_id: uuid.UUID,
    playbook_path: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    deleted_path = await anyio.to_thread.run_sync(
        partial(delete_playbook, project_root, playbook_path)
    )
    record_audit_log(
        db,
        action="playbook.delete",
        resource_type="playbook",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "path": deleted_path,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
