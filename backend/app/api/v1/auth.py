"""Authentication endpoints: login, refresh rotation, logout, and current user."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_client_ip, require_viewer
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import (
    create_access_token,
    decode_access_token,
    ensure_utc,
    generate_refresh_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    utcnow,
    verify_dummy_password,
    verify_password,
)
from app.db.models import RefreshToken, User
from app.db.session import get_db
from app.schemas.auth import AuthTokenResponse, CurrentUserResponse, LoginRequest
from app.schemas.errors import ErrorResponse
from app.schemas.users import UserResponse
from app.services.audit import record_audit_log

router = APIRouter(prefix="/auth", tags=["auth"])


def _cookie_path(settings: Settings) -> str:
    return f"{settings.api_v1_prefix}/auth"


def _set_refresh_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.cookie_secure,
        path=_cookie_path(settings),
        max_age=settings.jwt_refresh_ttl_days * 86400,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=_cookie_path(settings),
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.cookie_secure,
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    responses={401: {"model": ErrorResponse}},
    summary="Authenticate with username/email and password",
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthTokenResponse:
    identifier = body.identifier.strip()
    client_ip = get_client_ip(request)

    user: User | None = None
    if identifier:
        user = await db.scalar(
            select(User).where(
                or_(
                    User.username == identifier,
                    func.lower(User.email) == identifier.lower(),
                )
            )
        )

    if user is None:
        verify_dummy_password(body.password)
        record_audit_log(
            db,
            action="auth.login.failed",
            resource_type="auth",
            metadata={"reason": "invalid_credentials", "identifier": identifier},
            ip_address=client_ip,
        )
        await db.commit()
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_INVALID_CREDENTIALS,
            detail="Invalid username/email or password.",
        )

    if not verify_password(user.password_hash, body.password):
        record_audit_log(
            db,
            action="auth.login.failed",
            resource_type="auth",
            resource_id=str(user.id),
            actor_user_id=user.id,
            metadata={"reason": "invalid_credentials"},
            ip_address=client_ip,
        )
        await db.commit()
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_INVALID_CREDENTIALS,
            detail="Invalid username/email or password.",
        )

    if not user.is_active:
        record_audit_log(
            db,
            action="auth.login.failed",
            resource_type="auth",
            resource_id=str(user.id),
            actor_user_id=user.id,
            metadata={"reason": "user_inactive"},
            ip_address=client_ip,
        )
        await db.commit()
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_USER_INACTIVE,
            detail="User account is inactive.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)

    now = utcnow()
    access_token, expires_in = create_access_token(
        user_id=user.id,
        role=user.role,
        settings=settings,
    )

    raw_refresh = generate_refresh_token()
    family_id = uuid.uuid4()
    user_agent = request.headers.get("user-agent")
    refresh_row = RefreshToken(
        user_id=user.id,
        family_id=family_id,
        token_hash=hash_token(raw_refresh, settings.effective_token_pepper),
        expires_at=now + timedelta(days=settings.jwt_refresh_ttl_days),
        ip_address=client_ip,
        user_agent=user_agent[:512] if user_agent else None,
    )
    db.add(refresh_row)

    record_audit_log(
        db,
        action="auth.login.success",
        resource_type="auth",
        resource_id=str(user.id),
        actor_user_id=user.id,
        metadata={"family_id": str(family_id)},
        ip_address=client_ip,
    )
    await db.commit()

    _set_refresh_cookie(response, raw_refresh, settings)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    responses={401: {"model": ErrorResponse}},
    summary="Rotate HttpOnly refresh cookie and issue a fresh JWT access token",
)
async def refresh_session(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthTokenResponse | JSONResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_REFRESH_MISSING,
            detail="Refresh token cookie is missing.",
        )

    client_ip = get_client_ip(request)
    pepper = settings.effective_token_pepper
    token_hash = hash_token(raw_refresh, pepper)

    existing = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if existing is None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_REFRESH_INVALID,
            detail="Refresh token is invalid.",
        )

    now = utcnow()
    if existing.revoked_at is not None:
        # Replay of a revoked/rotated token: revoke the entire family immediately.
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == existing.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        record_audit_log(
            db,
            action="auth.refresh.reuse_detected",
            resource_type="auth",
            resource_id=str(existing.family_id),
            actor_user_id=existing.user_id,
            metadata={"token_id": str(existing.id)},
            ip_address=client_ip,
        )
        await db.commit()
        error_response = JSONResponse(
            status_code=401,
            content={
                "error_code": ErrorCode.AUTH_REFRESH_REUSED.value,
                "detail": "Refresh token reuse detected; session family revoked.",
            },
        )
        _clear_refresh_cookie(error_response, settings)
        return error_response

    expires_at = ensure_utc(existing.expires_at)
    if expires_at is not None and expires_at <= now:
        existing.revoked_at = now
        await db.commit()
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_REFRESH_EXPIRED,
            detail="Refresh token has expired.",
        )

    user = await db.get(User, existing.user_id)
    if user is None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_REFRESH_INVALID,
            detail="Refresh token subject does not exist.",
        )

    if not user.is_active:
        existing.revoked_at = now
        await db.commit()
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_USER_INACTIVE,
            detail="User account is inactive.",
        )

    new_raw_refresh = generate_refresh_token()
    user_agent = request.headers.get("user-agent")
    new_refresh = RefreshToken(
        user_id=user.id,
        family_id=existing.family_id,
        token_hash=hash_token(new_raw_refresh, pepper),
        expires_at=now + timedelta(days=settings.jwt_refresh_ttl_days),
        ip_address=client_ip,
        user_agent=user_agent[:512] if user_agent else None,
    )
    db.add(new_refresh)
    await db.flush()

    existing.revoked_at = now
    existing.replaced_by_id = new_refresh.id

    access_token, expires_in = create_access_token(
        user_id=user.id,
        role=user.role,
        settings=settings,
    )

    record_audit_log(
        db,
        action="auth.refresh",
        resource_type="auth",
        resource_id=str(existing.family_id),
        actor_user_id=user.id,
        metadata={"previous_token_id": str(existing.id), "new_token_id": str(new_refresh.id)},
        ip_address=client_ip,
    )
    await db.commit()

    _set_refresh_cookie(response, new_raw_refresh, settings)
    return AuthTokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke active refresh session family and clear refresh cookie",
)
async def logout(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    client_ip = get_client_ip(request)
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    actor_user_id: uuid.UUID | None = None
    family_id: uuid.UUID | None = None

    if raw_refresh:
        token_hash = hash_token(raw_refresh, settings.effective_token_pepper)
        existing = await db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        )
        if existing is not None:
            actor_user_id = existing.user_id
            family_id = existing.family_id
            now = utcnow()
            await db.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == existing.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )

    if actor_user_id is None:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            bearer_value = auth_header[7:].strip()
            try:
                payload = decode_access_token(bearer_value, settings)
                actor_user_id = payload.user_id
            except AppError:
                actor_user_id = None

    record_audit_log(
        db,
        action="auth.logout",
        resource_type="auth",
        resource_id=str(family_id) if family_id is not None else None,
        actor_user_id=actor_user_id,
        ip_address=client_ip,
    )
    await db.commit()

    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(resp, settings)
    return resp


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    responses={401: {"model": ErrorResponse}},
    summary="Return currently authenticated user profile and role",
)
async def get_me(
    auth: Annotated[AuthContext, Depends(require_viewer)],
) -> CurrentUserResponse:
    base = UserResponse.model_validate(auth.user)
    return CurrentUserResponse(
        **base.model_dump(),
        auth_method=auth.auth_method,
    )
