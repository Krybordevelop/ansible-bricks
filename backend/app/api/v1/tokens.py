"""Personal Access Token (PAT) CRUD endpoints."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_client_ip, require_viewer
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import generate_pat, hash_token, utcnow
from app.db.models import ApiToken, UserRole
from app.db.session import get_db
from app.schemas.errors import ErrorResponse
from app.schemas.tokens import PatCreateRequest, PatCreateResponse, PatListResponse, PatResponse
from app.services.audit import record_audit_log

router = APIRouter(prefix="/tokens", tags=["tokens"])


@router.post(
    "",
    response_model=PatCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorResponse}},
    summary="Create a Personal Access Token (plaintext returned once)",
)
async def create_token(
    body: PatCreateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PatCreateResponse:
    raw_token, token_prefix = generate_pat()
    token_hash = hash_token(raw_token, settings.effective_token_pepper)
    now = utcnow()
    expires_at = (
        now + timedelta(days=body.expires_in_days) if body.expires_in_days is not None else None
    )

    api_token = ApiToken(
        user_id=auth.user.id,
        name=body.name,
        token_prefix=token_prefix,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.add(api_token)
    await db.flush()

    record_audit_log(
        db,
        action="pat.create",
        resource_type="api_token",
        resource_id=str(api_token.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "name": api_token.name,
            "token_prefix": api_token.token_prefix,
            "expires_at": expires_at.isoformat() if expires_at is not None else None,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(api_token)

    base = PatResponse.model_validate(api_token)
    return PatCreateResponse(**base.model_dump(), token=raw_token)


@router.get(
    "",
    response_model=PatListResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List Personal Access Tokens (never returns plaintext or hash)",
)
async def list_tokens(
    auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: Annotated[uuid.UUID | None, Query()] = None,
) -> PatListResponse:
    if user_id is None:
        target_user_id = auth.user.id
    elif user_id != auth.user.id and UserRole(auth.user.role) != UserRole.ADMIN:
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PAT_FORBIDDEN,
            detail="You do not have permission to list another user's tokens.",
        )
    else:
        target_user_id = user_id

    rows = list(
        (
            await db.scalars(
                select(ApiToken)
                .where(ApiToken.user_id == target_user_id)
                .order_by(ApiToken.created_at.desc(), ApiToken.id.asc())
            )
        ).all()
    )
    return PatListResponse(
        items=[PatResponse.model_validate(row) for row in rows],
        total=len(rows),
    )


@router.delete(
    "/{token_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Revoke a Personal Access Token (owner or Admin)",
)
async def revoke_token(
    token_id: uuid.UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_viewer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Response:
    api_token = await db.get(ApiToken, token_id)
    if api_token is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PAT_NOT_FOUND,
            detail="Personal access token not found.",
        )

    if api_token.user_id != auth.user.id and UserRole(auth.user.role) != UserRole.ADMIN:
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PAT_FORBIDDEN,
            detail="You do not have permission to revoke this token.",
        )

    if api_token.revoked_at is None:
        api_token.revoked_at = utcnow()

    record_audit_log(
        db,
        action="pat.revoke",
        resource_type="api_token",
        resource_id=str(api_token.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "name": api_token.name,
            "token_prefix": api_token.token_prefix,
            "owner_user_id": str(api_token.user_id),
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
