"""Multi-project CRUD and path-guarded project file endpoints."""

from __future__ import annotations

import uuid
from functools import partial
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_client_ip,
    require_admin,
    require_operator,
    require_viewer,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import utcnow
from app.db.models import Project
from app.db.session import get_db
from app.schemas.errors import ErrorResponse
from app.schemas.projects import (
    ProjectCreateRequest,
    ProjectDetailResponse,
    ProjectFileContentResponse,
    ProjectFileEntry,
    ProjectFileListResponse,
    ProjectFileWriteRequest,
    ProjectFileWriteResponse,
    ProjectLayoutStatus,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdateRequest,
)
from app.services.audit import record_audit_log
from app.services.project_files import (
    delete_project_file,
    initialize_project_layout,
    inspect_project_layout,
    list_project_files,
    read_project_file,
    remove_project_directory,
    resolve_project_path,
    resolve_project_root,
    verify_project_root_containment,
    write_project_file,
)

router = APIRouter(prefix="/projects", tags=["projects"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _get_project_or_404(db: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await db.get(Project, project_id)
    if project is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PROJECT_NOT_FOUND,
            detail="Project not found.",
        )
    return project


async def _build_project_detail(project: Project, project_root: Path) -> ProjectDetailResponse:
    layout_data = await anyio.to_thread.run_sync(inspect_project_layout, project_root)
    base = ProjectResponse.model_validate(project)
    return ProjectDetailResponse(
        **base.model_dump(),
        layout=ProjectLayoutStatus.model_validate(layout_data),
    )


@router.get(
    "",
    response_model=ProjectListResponse,
    responses={401: {"model": ErrorResponse}},
    summary="List projects (Viewer+)",
)
async def list_projects(
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> ProjectListResponse:
    stmt = select(Project)
    count_stmt = select(func.count(Project.id))

    if search is not None and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        search_filter = or_(
            func.lower(Project.slug).like(pattern, escape="\\"),
            func.lower(Project.name).like(pattern, escape="\\"),
            func.lower(func.coalesce(Project.description, "")).like(pattern, escape="\\"),
        )
        stmt = stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total = int(await db.scalar(count_stmt) or 0)
    rows = list(
        (
            await db.scalars(
                stmt.order_by(Project.created_at.desc(), Project.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return ProjectListResponse(
        items=[ProjectResponse.model_validate(row) for row in rows],
        total=total,
    )


@router.post(
    "",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Create a project and initialize its Ansible directory layout (Admin only)",
)
async def create_project(
    body: ProjectCreateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectDetailResponse:
    existing = await db.scalar(select(Project.id).where(Project.slug == body.slug))
    if existing is not None:
        raise AppError(
            status_code=409,
            error_code=ErrorCode.PROJECT_SLUG_CONFLICT,
            detail="A project with this slug already exists.",
        )

    project_root = resolve_project_root(settings.projects_dir, body.slug)

    normalized_inventory: str | None = None
    if body.default_inventory is not None:
        resolved_inventory = await anyio.to_thread.run_sync(
            partial(resolve_project_path, project_root, body.default_inventory, allow_root=False)
        )
        normalized_inventory = resolved_inventory.relative_to(project_root).as_posix()

    initialized_root = await anyio.to_thread.run_sync(
        initialize_project_layout,
        settings.projects_dir,
        body.slug,
    )

    project = Project(
        slug=body.slug,
        name=body.name,
        description=body.description,
        root_path=str(initialized_root),
        default_inventory=normalized_inventory,
        git_remote_url=body.git_remote_url,
        created_by=auth.user.id,
    )
    db.add(project)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            status_code=409,
            error_code=ErrorCode.PROJECT_SLUG_CONFLICT,
            detail="A project with this slug already exists.",
        ) from exc

    record_audit_log(
        db,
        action="project.create",
        resource_type="project",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "slug": project.slug,
            "name": project.name,
            "default_inventory": project.default_inventory,
            "git_remote_url": project.git_remote_url,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(project)
    return await _build_project_detail(project, initialized_root)


@router.get(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Retrieve project metadata and directory layout status (Viewer+)",
)
async def get_project(
    project_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectDetailResponse:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    return await _build_project_detail(project, project_root)


@router.patch(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update project metadata (Admin only)",
)
async def update_project(
    project_id: uuid.UUID,
    body: ProjectUpdateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectDetailResponse:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)

    changed_fields: list[str] = []
    fields_set = body.model_fields_set

    if "name" in fields_set and body.name is not None and body.name != project.name:
        project.name = body.name
        changed_fields.append("name")

    if "description" in fields_set and body.description != project.description:
        project.description = body.description
        changed_fields.append("description")

    if "default_inventory" in fields_set:
        if body.default_inventory is not None:
            resolved_inv = await anyio.to_thread.run_sync(
                partial(
                    resolve_project_path,
                    project_root,
                    body.default_inventory,
                    allow_root=False,
                )
            )
            normalized_inv: str | None = resolved_inv.relative_to(project_root).as_posix()
        else:
            normalized_inv = None
        if normalized_inv != project.default_inventory:
            project.default_inventory = normalized_inv
            changed_fields.append("default_inventory")

    if "git_remote_url" in fields_set and body.git_remote_url != project.git_remote_url:
        project.git_remote_url = body.git_remote_url
        changed_fields.append("git_remote_url")

    if changed_fields:
        project.updated_at = utcnow()

    record_audit_log(
        db,
        action="project.update",
        resource_type="project",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "slug": project.slug,
            "changed_fields": changed_fields,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(project)
    return await _build_project_detail(project, project_root)


@router.delete(
    "/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Delete a project record and optionally remove its on-disk files (Admin only)",
)
async def delete_project(
    project_id: uuid.UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    delete_files: Annotated[bool, Query()] = False,
) -> Response:
    project = await _get_project_or_404(db, project_id)
    slug = project.slug
    root_path = project.root_path

    if delete_files:
        # Validate strict containment and non-symlink state before removing DB record.
        verify_project_root_containment(settings.projects_dir, root_path)

    await db.delete(project)
    record_audit_log(
        db,
        action="project.delete",
        resource_type="project",
        resource_id=str(project_id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "slug": slug,
            "delete_files": delete_files,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()

    if delete_files:
        await anyio.to_thread.run_sync(remove_project_directory, settings.projects_dir, root_path)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{project_id}/files",
    response_model=ProjectFileListResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="List files and directories inside a project root (Viewer+)",
)
async def list_project_files_endpoint(
    project_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    path: Annotated[str, Query(max_length=512)] = "",
    recursive: Annotated[bool, Query()] = False,
) -> ProjectFileListResponse:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    listing = await anyio.to_thread.run_sync(
        partial(list_project_files, project_root, path, recursive=recursive)
    )
    return ProjectFileListResponse(
        path=listing.path,
        items=[ProjectFileEntry.model_validate(item) for item in listing.items],
        total=listing.total,
        truncated=listing.truncated,
    )


@router.get(
    "/{project_id}/files/content",
    response_model=ProjectFileContentResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
    },
    summary="Read a UTF-8 file inside a project root (Viewer+)",
)
async def read_project_file_endpoint(
    project_id: uuid.UUID,
    path: Annotated[str, Query(min_length=1, max_length=512)],
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectFileContentResponse:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    file_data = await anyio.to_thread.run_sync(
        partial(
            read_project_file,
            project_root,
            path,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    return ProjectFileContentResponse.model_validate(file_data)


@router.put(
    "/{project_id}/files/content",
    response_model=ProjectFileWriteResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
    },
    summary="Create or update a UTF-8 file inside a project root (Operator+)",
)
async def write_project_file_endpoint(
    project_id: uuid.UUID,
    body: ProjectFileWriteRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProjectFileWriteResponse:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    write_result = await anyio.to_thread.run_sync(
        partial(
            write_project_file,
            project_root,
            body.path,
            body.content,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="project_file.write",
        resource_type="project_file",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "path": write_result.path,
            "size_bytes": write_result.size_bytes,
            "created": write_result.created,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return ProjectFileWriteResponse.model_validate(write_result)


@router.delete(
    "/{project_id}/files/content",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Delete a regular file inside a project root (Operator+)",
)
async def delete_project_file_endpoint(
    project_id: uuid.UUID,
    path: Annotated[str, Query(min_length=1, max_length=512)],
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    project = await _get_project_or_404(db, project_id)
    project_root = verify_project_root_containment(settings.projects_dir, project.root_path)
    normalized_path = await anyio.to_thread.run_sync(delete_project_file, project_root, path)

    record_audit_log(
        db,
        action="project_file.delete",
        resource_type="project_file",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "path": normalized_path,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
