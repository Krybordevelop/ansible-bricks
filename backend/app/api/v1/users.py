"""Admin-only user management endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_client_ip, require_admin
from app.core.errors import AppError, ErrorCode
from app.core.security import hash_password, utcnow
from app.db.models import ApiToken, RefreshToken, User, UserRole
from app.db.session import get_db
from app.schemas.errors import ErrorResponse
from app.schemas.users import (
    UserCreateRequest,
    UserListResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.services.audit import record_audit_log

router = APIRouter(prefix="/users", tags=["users"])


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get(
    "",
    response_model=UserListResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    summary="List users (Admin only)",
)
async def list_users(
    _auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    role: Annotated[UserRole | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> UserListResponse:
    stmt = select(User)
    count_stmt = select(func.count(User.id))

    if role is not None:
        stmt = stmt.where(User.role == role.value)
        count_stmt = count_stmt.where(User.role == role.value)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
        count_stmt = count_stmt.where(User.is_active.is_(is_active))
    if search is not None and search.strip():
        pattern = f"%{_escape_like(search.strip().lower())}%"
        search_filter = or_(
            func.lower(User.username).like(pattern, escape="\\"),
            func.lower(User.email).like(pattern, escape="\\"),
        )
        stmt = stmt.where(search_filter)
        count_stmt = count_stmt.where(search_filter)

    total = int(await db.scalar(count_stmt) or 0)
    rows = list(
        (
            await db.scalars(
                stmt.order_by(User.created_at.desc(), User.id.asc()).limit(limit).offset(offset)
            )
        ).all()
    )
    return UserListResponse(
        items=[UserResponse.model_validate(row) for row in rows],
        total=total,
    )


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Create a new user (Admin only)",
)
async def create_user(
    body: UserCreateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    normalized_email = str(body.email).strip().lower()
    existing = await db.scalar(
        select(User.id).where(
            or_(
                User.username == body.username,
                func.lower(User.email) == normalized_email,
            )
        )
    )
    if existing is not None:
        raise AppError(
            status_code=409,
            error_code=ErrorCode.USER_CONFLICT,
            detail="A user with this username or email already exists.",
        )

    user = User(
        username=body.username,
        email=normalized_email,
        password_hash=hash_password(body.password),
        role=body.role.value,
        is_active=body.is_active,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            status_code=409,
            error_code=ErrorCode.USER_CONFLICT,
            detail="A user with this username or email already exists.",
        ) from exc

    record_audit_log(
        db,
        action="user.create",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={
            "username": user.username,
            "role": user.role,
            "is_active": user.is_active,
        },
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Retrieve a user by ID (Admin only)",
)
async def get_user(
    user_id: uuid.UUID,
    _auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.USER_NOT_FOUND,
            detail="User not found.",
        )
    return UserResponse.model_validate(user)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    summary="Update a user's email, role, active state, or password (Admin only)",
)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdateRequest,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.USER_NOT_FOUND,
            detail="User not found.",
        )

    if user.id == auth.user.id:
        if body.is_active is False:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.USER_SELF_ACTION_FORBIDDEN,
                detail="Administrators cannot deactivate their own account.",
            )
        if body.role is not None and body.role != UserRole.ADMIN:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.USER_SELF_ACTION_FORBIDDEN,
                detail="Administrators cannot demote their own admin role.",
            )

    changed_fields: list[str] = []
    should_revoke_refresh = False

    if body.email is not None:
        normalized_email = str(body.email).strip().lower()
        if normalized_email != user.email.lower():
            conflict = await db.scalar(
                select(User.id).where(
                    func.lower(User.email) == normalized_email,
                    User.id != user.id,
                )
            )
            if conflict is not None:
                raise AppError(
                    status_code=409,
                    error_code=ErrorCode.USER_CONFLICT,
                    detail="A user with this email already exists.",
                )
            user.email = normalized_email
            changed_fields.append("email")

    if body.role is not None and body.role.value != user.role:
        user.role = body.role.value
        changed_fields.append("role")

    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        changed_fields.append("is_active")
        if body.is_active is False:
            should_revoke_refresh = True

    if body.password is not None:
        user.password_hash = hash_password(body.password)
        changed_fields.append("password")
        should_revoke_refresh = True

    now = utcnow()
    if changed_fields:
        user.updated_at = now

    if should_revoke_refresh:
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    record_audit_log(
        db,
        action="user.update",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={"changed_fields": changed_fields},
        ip_address=get_client_ip(request),
    )

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            status_code=409,
            error_code=ErrorCode.USER_CONFLICT,
            detail="A user with this email already exists.",
        ) from exc

    await db.refresh(user)
    return UserResponse.model_validate(user)


@router.delete(
    "/{user_id}",
    response_model=UserResponse,
    responses={
        400: {"model": ErrorResponse},
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    summary="Soft-deactivate a user and revoke active sessions and PATs (Admin only)",
)
async def deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    auth: Annotated[AuthContext, Depends(require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    user = await db.get(User, user_id)
    if user is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.USER_NOT_FOUND,
            detail="User not found.",
        )

    if user.id == auth.user.id:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.USER_SELF_ACTION_FORBIDDEN,
            detail="Administrators cannot deactivate their own account.",
        )

    now = utcnow()
    user.is_active = False
    user.updated_at = now

    await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await db.execute(
        update(ApiToken)
        .where(
            ApiToken.user_id == user.id,
            ApiToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    record_audit_log(
        db,
        action="user.deactivate",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=auth.user.id,
        actor_token_id=auth.token_id,
        metadata={"username": user.username},
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)
