"""Fernet-encrypted SSH credentials CRUD endpoints (metadata-only responses)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_client_ip, require_admin, require_viewer
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import utcnow
from app.db.models import Credential, CredentialKind, Project
from app.db.session import get_db
from app.schemas.credentials import (
    CredentialCreateRequest,
    CredentialListResponse,
    CredentialResponse,
    CredentialUpdateRequest,
)
from app.schemas.errors import ErrorResponse
from app.services.audit import record_audit_log
from app.services.crypto import encrypt_secret

router = APIRouter(prefix="/credentials", tags=["credentials"])


async def _get_credential_or_404(db: AsyncSession, credential_id: uuid.UUID) -> Credential:
    credential = await db.get(Credential, credential_id)
    if credential is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.CREDENTIAL_NOT_FOUND,
            detail="Credential not found.",
        )
    return credential


async def _ensure_project_exists(db: AsyncSession, project_id: uuid.UUID) -> None:
    exists = await db.scalar(select(Project.id).where(Project.id == project_id))
    if exists is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PROJECT_NOT_FOUND,
            detail="Referenced project not found.",
        )


@router.get(
    "",
    response_model=CredentialListResponse,
    responses={401: {"model": ErrorResponse}},
    summary="List credentials metadata only (Viewer+)",
)
async def list_credentials(
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    global_only: Annotated[bool, Query()] = False,
    kind: Annotated[CredentialKind | None, Query()] = None,
) -> CredentialListResponse:
    stmt = select(Credential)
    count_stmt = select(func.count(Credential.id))

    if global_only:
        stmt = stmt.where(Credential.project_id.is_(None))
        count_stmt = count_stmt.where(Credential.project_id.is_(None))
    if project_id is not None:
        stmt = stmt.where(Credential.project_id == project_id)
        count_stmt = count_stmt.where(Credential.project_id == project_id)
    if kind is not None:
        stmt = stmt.where(Credential.kind == kind.value)
        count_stmt = count_stmt.where(Credential.kind == kind.value)

    total = int(await db.scalar(count_stmt) or 0)
    rows = list(
        (
            await db.scalars(
                stmt.order_by(Credential.created_at.desc(), Credential.id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    return CredentialListResponse(
        items=[CredentialResponse.from_orm_credential(row) for row in rows],
        total=total,
    )


@router.post(
    "",
    response_model=CredentialResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Create a Fernet-encrypted credential (Admin only)",
)
async def create_credential(
    body: CredentialCreateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CredentialResponse:
    if body.project_id is not None:
        await _ensure_project_exists(db, body.project_id)

    ciphertext = encrypt_secret(body.secret, settings)

    credential = Credential(
        project_id=body.project_id,
        name=body.name,
        kind=body.kind.value,
        username=body.username,
        encrypted_secret=ciphertext,
        created_by=auth.user.id,
    )
    db.add(credential)
    await db.flush()

    record_audit_log(
        db,
        action="credential.create",
        resource_type="credential",
        resource_id=str(credential.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "name": credential.name,
            "kind": credential.kind,
            "project_id": str(credential.project_id) if credential.project_id else None,
            "username": credential.username,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(credential)
    return CredentialResponse.from_orm_credential(credential)


@router.get(
    "/{credential_id}",
    response_model=CredentialResponse,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Retrieve credential metadata only (Viewer+)",
)
async def get_credential(
    credential_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CredentialResponse:
    credential = await _get_credential_or_404(db, credential_id)
    return CredentialResponse.from_orm_credential(credential)


@router.patch(
    "/{credential_id}",
    response_model=CredentialResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
    summary="Update credential metadata or rotate encrypted secret (Admin only)",
)
async def update_credential(
    credential_id: uuid.UUID,
    body: CredentialUpdateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CredentialResponse:
    credential = await _get_credential_or_404(db, credential_id)

    changed_fields: list[str] = []
    secret_rotated = False
    fields_set = body.model_fields_set

    if "project_id" in fields_set:
        if body.project_id is not None:
            await _ensure_project_exists(db, body.project_id)
        if body.project_id != credential.project_id:
            credential.project_id = body.project_id
            changed_fields.append("project_id")

    if "name" in fields_set and body.name is not None and body.name != credential.name:
        credential.name = body.name
        changed_fields.append("name")

    if "username" in fields_set and body.username != credential.username:
        credential.username = body.username
        changed_fields.append("username")

    if "secret" in fields_set and body.secret is not None:
        credential.encrypted_secret = encrypt_secret(body.secret, settings)
        secret_rotated = True
        changed_fields.append("secret")

    if changed_fields:
        credential.updated_at = utcnow()

    record_audit_log(
        db,
        action="credential.update",
        resource_type="credential",
        resource_id=str(credential.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "name": credential.name,
            "kind": credential.kind,
            "changed_fields": changed_fields,
            "secret_rotated": secret_rotated,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(credential)
    return CredentialResponse.from_orm_credential(credential)


@router.delete(
    "/{credential_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Delete a credential (Admin only)",
)
async def delete_credential(
    credential_id: uuid.UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    credential = await _get_credential_or_404(db, credential_id)
    name = credential.name
    kind = credential.kind
    project_id = credential.project_id

    await db.delete(credential)
    record_audit_log(
        db,
        action="credential.delete",
        resource_type="credential",
        resource_id=str(credential_id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "name": name,
            "kind": kind,
            "project_id": str(project_id) if project_id else None,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
