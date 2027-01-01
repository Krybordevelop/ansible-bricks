"""Inventory topology, effective variables inspector, and YAML CRUD API endpoints."""

from __future__ import annotations

import uuid
from functools import partial
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Query, Request, Response, status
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
from app.schemas.inventory import (
    EffectiveVarsResponse,
    InventoryGroupMutationResponse,
    InventoryGroupUpsertRequest,
    InventoryHostMutationResponse,
    InventoryHostUpsertRequest,
    InventoryTopologyResponse,
    InventoryVarsFileResponse,
    InventoryVarsFileWriteRequest,
)
from app.services.audit import record_audit_log
from app.services.inventory import (
    delete_inventory_group,
    delete_inventory_host,
    delete_vars_file,
    get_group_effective_vars,
    get_host_effective_vars,
    parse_inventory_topology,
    read_vars_file,
    upsert_inventory_group,
    upsert_inventory_host,
    write_vars_file,
)
from app.services.project_files import verify_project_root_containment

router = APIRouter(prefix="/projects/{project_id}/inventory", tags=["inventory"])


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
    response_model=InventoryTopologyResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Parse inventory topology via ansible-inventory --list (Viewer+)",
)
async def get_inventory_topology(
    project_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> InventoryTopologyResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    return await parse_inventory_topology(
        project_root,
        inventory_path=inventory_path,
        default_inventory=project.default_inventory,
        timeout_seconds=settings.inventory_command_timeout_seconds,
        max_bytes=settings.project_file_max_bytes,
    )


@router.get(
    "/hosts/{host}/vars",
    response_model=EffectiveVarsResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Inspect effective variables and provenance chain for a host (Viewer+)",
)
async def get_host_vars_inspector(
    project_id: uuid.UUID,
    host: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> EffectiveVarsResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    return await get_host_effective_vars(
        project_root,
        host,
        inventory_path=inventory_path,
        default_inventory=project.default_inventory,
        timeout_seconds=settings.inventory_command_timeout_seconds,
        max_bytes=settings.project_file_max_bytes,
    )


@router.get(
    "/groups/{group}/vars",
    response_model=EffectiveVarsResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
    summary="Inspect effective variables and provenance chain for a group (Viewer+)",
)
async def get_group_vars_inspector(
    project_id: uuid.UUID,
    group: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> EffectiveVarsResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    return await get_group_effective_vars(
        project_root,
        group,
        inventory_path=inventory_path,
        default_inventory=project.default_inventory,
        timeout_seconds=settings.inventory_command_timeout_seconds,
        max_bytes=settings.project_file_max_bytes,
    )


@router.post(
    "/groups",
    response_model=InventoryGroupMutationResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
    },
    summary="Create or update a group in YAML inventory preserving comments (Operator+)",
)
async def upsert_group_endpoint(
    project_id: uuid.UUID,
    body: InventoryGroupUpsertRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> InventoryGroupMutationResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    result = await anyio.to_thread.run_sync(
        partial(
            upsert_inventory_group,
            project_root,
            name=body.name,
            parent_group=body.parent_group,
            vars_update=body.vars,
            replace_vars=body.replace_vars,
            inventory_path=inventory_path,
            default_inventory=project.default_inventory,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.group.upsert",
        resource_type="inventory_group",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "inventory_path": result.inventory_path,
            "group": result.name,
            "parent_group": result.parent_group,
            "var_keys": sorted((body.vars or {}).keys()),
            "created": result.created,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return result


@router.delete(
    "/groups/{group}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Delete a group from YAML inventory preserving comments (Operator+)",
)
async def delete_group_endpoint(
    project_id: uuid.UUID,
    group: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> Response:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    resolved_inv_path = await anyio.to_thread.run_sync(
        partial(
            delete_inventory_group,
            project_root,
            group=group,
            inventory_path=inventory_path,
            default_inventory=project.default_inventory,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.group.delete",
        resource_type="inventory_group",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "inventory_path": resolved_inv_path,
            "group": group,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/hosts",
    response_model=InventoryHostMutationResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
    },
    summary="Add or update a host in YAML inventory preserving comments (Operator+)",
)
async def upsert_host_endpoint(
    project_id: uuid.UUID,
    body: InventoryHostUpsertRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> InventoryHostMutationResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    result = await anyio.to_thread.run_sync(
        partial(
            upsert_inventory_host,
            project_root,
            name=body.name,
            group=body.group,
            vars_update=body.vars,
            replace_vars=body.replace_vars,
            inventory_path=inventory_path,
            default_inventory=project.default_inventory,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.host.upsert",
        resource_type="inventory_host",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "inventory_path": result.inventory_path,
            "host": result.name,
            "group": result.group,
            "var_keys": sorted((body.vars or {}).keys()),
            "created": result.created,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return result


@router.delete(
    "/hosts/{host}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Delete a host from YAML inventory preserving comments (Operator+)",
)
async def delete_host_endpoint(
    project_id: uuid.UUID,
    host: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    group: Annotated[str | None, Query(max_length=128)] = None,
    inventory_path: Annotated[str | None, Query(max_length=512)] = None,
) -> Response:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    resolved_inv_path, removed_from_groups = await anyio.to_thread.run_sync(
        partial(
            delete_inventory_host,
            project_root,
            host=host,
            group=group,
            inventory_path=inventory_path,
            default_inventory=project.default_inventory,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.host.delete",
        resource_type="inventory_host",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "inventory_path": resolved_inv_path,
            "host": host,
            "group": group,
            "removed_from_groups": removed_from_groups,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/group-vars/{group}",
    response_model=InventoryVarsFileResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Read group_vars/<group> YAML file or directory (Viewer+)",
)
async def get_group_vars_file_endpoint(
    project_id: uuid.UUID,
    group: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryVarsFileResponse:
    _project, project_root = await _get_project_and_root(db, project_id, settings)
    return await anyio.to_thread.run_sync(
        partial(
            read_vars_file,
            project_root,
            scope="group",
            target=group,
            max_bytes=settings.project_file_max_bytes,
        )
    )


@router.put(
    "/group-vars/{group}",
    response_model=InventoryVarsFileResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
    },
    summary="Create or update group_vars/<group>.yml preserving comments (Operator+)",
)
async def put_group_vars_file_endpoint(
    project_id: uuid.UUID,
    group: str,
    body: InventoryVarsFileWriteRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryVarsFileResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    result = await anyio.to_thread.run_sync(
        partial(
            write_vars_file,
            project_root,
            scope="group",
            target=group,
            vars_payload=body.vars,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.group_vars.write",
        resource_type="inventory_group_vars",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "target": result.target,
            "path": result.path,
            "var_keys": sorted(body.vars.keys()),
            "created": result.created,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return result


@router.delete(
    "/group-vars/{group}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Delete group_vars/<group>.yml (Operator+)",
)
async def delete_group_vars_file_endpoint(
    project_id: uuid.UUID,
    group: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    deleted_path = await anyio.to_thread.run_sync(
        partial(delete_vars_file, project_root, scope="group", target=group)
    )
    record_audit_log(
        db,
        action="inventory.group_vars.delete",
        resource_type="inventory_group_vars",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "target": group,
            "path": deleted_path,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/host-vars/{host}",
    response_model=InventoryVarsFileResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Read host_vars/<host> YAML file or directory (Viewer+)",
)
async def get_host_vars_file_endpoint(
    project_id: uuid.UUID,
    host: str,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryVarsFileResponse:
    _project, project_root = await _get_project_and_root(db, project_id, settings)
    return await anyio.to_thread.run_sync(
        partial(
            read_vars_file,
            project_root,
            scope="host",
            target=host,
            max_bytes=settings.project_file_max_bytes,
        )
    )


@router.put(
    "/host-vars/{host}",
    response_model=InventoryVarsFileResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        422: {"model": ValidationErrorResponse},
    },
    summary="Create or update host_vars/<host>.yml preserving comments (Operator+)",
)
async def put_host_vars_file_endpoint(
    project_id: uuid.UUID,
    host: str,
    body: InventoryVarsFileWriteRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InventoryVarsFileResponse:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    result = await anyio.to_thread.run_sync(
        partial(
            write_vars_file,
            project_root,
            scope="host",
            target=host,
            vars_payload=body.vars,
            max_bytes=settings.project_file_max_bytes,
        )
    )
    record_audit_log(
        db,
        action="inventory.host_vars.write",
        resource_type="inventory_host_vars",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "target": result.target,
            "path": result.path,
            "var_keys": sorted(body.vars.keys()),
            "created": result.created,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return result


@router.delete(
    "/host-vars/{host}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Delete host_vars/<host>.yml (Operator+)",
)
async def delete_host_vars_file_endpoint(
    project_id: uuid.UUID,
    host: str,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_operator)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    project, project_root = await _get_project_and_root(db, project_id, settings)
    deleted_path = await anyio.to_thread.run_sync(
        partial(delete_vars_file, project_root, scope="host", target=host)
    )
    record_audit_log(
        db,
        action="inventory.host_vars.delete",
        resource_type="inventory_host_vars",
        resource_id=str(project.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "project_id": str(project.id),
            "slug": project.slug,
            "target": host,
            "path": deleted_path,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
