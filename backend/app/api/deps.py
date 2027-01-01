"""FastAPI authentication, PAT verification, and RBAC dependencies."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ErrorCode
from app.core.security import (
    PAT_LOOKUP_PREFIX_LEN,
    PAT_PREFIX,
    decode_access_token,
    ensure_utc,
    utcnow,
    verify_token_hash,
)
from app.db.models import ROLE_HIERARCHY, ApiToken, User, UserRole
from app.db.session import get_db

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="HTTPBearer",
    description="JWT Access Token or Personal Access Token (ans_pat_...)",
)


@dataclass(frozen=True, slots=True)
class AuthContext:
    user: User
    auth_method: Literal["jwt", "pat"]
    token_id: uuid.UUID | None = None


def get_client_ip(request: Request) -> str | None:
    """Return the direct client IP address from the ASGI request."""
    if request.client is None:
        return None
    return request.client.host


async def _authenticate_pat(
    raw_token: str,
    db: AsyncSession,
    settings: Settings,
) -> AuthContext:
    prefix = raw_token[:PAT_LOOKUP_PREFIX_LEN]
    result = await db.scalars(select(ApiToken).where(ApiToken.token_prefix == prefix))
    candidates = list(result.all())

    matched: ApiToken | None = None
    pepper = settings.effective_token_pepper
    for candidate in candidates:
        if verify_token_hash(raw_token, candidate.token_hash, pepper):
            matched = candidate

    if matched is None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.PAT_INVALID,
            detail="Personal access token is invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if matched.revoked_at is not None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.PAT_REVOKED,
            detail="Personal access token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now = utcnow()
    expires_at = ensure_utc(matched.expires_at)
    if expires_at is not None and expires_at <= now:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.PAT_EXPIRED,
            detail="Personal access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await db.get(User, matched.user_id)
    if user is None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.PAT_INVALID,
            detail="Personal access token owner no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_USER_INACTIVE,
            detail="User account is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    matched.last_used_at = now
    await db.commit()
    return AuthContext(user=user, auth_method="pat", token_id=matched.id)


async def _authenticate_jwt(
    raw_token: str,
    db: AsyncSession,
    settings: Settings,
) -> AuthContext:
    payload = decode_access_token(raw_token, settings)
    user = await db.get(User, payload.user_id)
    if user is None:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_INVALID,
            detail="Access token subject does not exist.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_USER_INACTIVE,
            detail="User account is inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthContext(user=user, auth_method="jwt", token_id=None)


async def get_auth_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthContext:
    """Authenticate a request via Bearer JWT or Bearer ans_pat_ Personal Access Token."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_MISSING,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw_token = credentials.credentials.strip()
    if raw_token.startswith(PAT_PREFIX):
        return await _authenticate_pat(raw_token, db, settings)

    return await _authenticate_jwt(raw_token, db, settings)


async def get_current_user(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
) -> User:
    """Return the authenticated User ORM entity."""
    return auth.user


def require_role(
    minimum_role: UserRole | Literal["admin", "operator", "viewer"],
) -> Callable[[AuthContext], Awaitable[AuthContext]]:
    """Build a FastAPI dependency enforcing minimum RBAC role hierarchy."""
    required = UserRole(minimum_role)
    required_level = ROLE_HIERARCHY[required]

    async def _dependency(
        auth: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        try:
            current_role = UserRole(auth.user.role)
        except ValueError as exc:
            raise AppError(
                status_code=403,
                error_code=ErrorCode.AUTH_INSUFFICIENT_ROLE,
                detail="User role is invalid.",
            ) from exc

        if ROLE_HIERARCHY[current_role] < required_level:
            raise AppError(
                status_code=403,
                error_code=ErrorCode.AUTH_INSUFFICIENT_ROLE,
                detail=f"This action requires at least '{required.value}' role.",
            )
        return auth

    return _dependency


require_admin = require_role(UserRole.ADMIN)
require_operator = require_role(UserRole.OPERATOR)
require_viewer = require_role(UserRole.VIEWER)
