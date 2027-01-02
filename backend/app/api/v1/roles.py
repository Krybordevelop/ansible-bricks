"""Local Ansible project roles discovery API endpoint."""

from __future__ import annotations

import uuid
from functools import partial
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_viewer
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.db.models import Project
from app.db.session import get_db
from app.schemas.errors import ErrorResponse
from app.schemas.playbooks import ProjectRolesResponse
from app.services.playbooks import discover_project_roles
from app.services.project_files import verify_project_root_containment

router = APIRouter(prefix="/projects/{project_id}/roles", tags=["roles"])


@router.get(
    "",
    response_model=ProjectRolesResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Discover local Ansible roles under project roles/ directory (Viewer+)",
)
async def list_project_roles_endpoint(
    project_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectRolesResponse:
    project = await db.get(Project, project_id)
    if project is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PROJECT_NOT_FOUND,
            detail="Project not found.",
        )
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    return await anyio.to_thread.run_sync(
        partial(discover_project_roles, project_root, max_bytes=settings.project_file_max_bytes)
    )
