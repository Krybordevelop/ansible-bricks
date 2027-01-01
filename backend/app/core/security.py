"""Cryptographic and authentication primitives: Argon2id, JWT, refresh tokens, and PATs."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

PAT_PREFIX = "ans_pat_"
PAT_LOOKUP_PREFIX_LEN = 16
JWT_ALGORITHM = "HS256"

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Ephemeral Argon2id hash generated at startup for constant-time user-not-found login checks.
_DUMMY_PASSWORD_HASH: str = _password_hasher.hash(secrets.token_urlsafe(32))


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize naive datetimes (e.g. from SQLite) to timezone-aware UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return bool(_password_hasher.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Run Argon2id verification against a dummy hash to mitigate user-enumeration timing."""
    verify_password(_DUMMY_PASSWORD_HASH, password)


def password_needs_rehash(password_hash: str) -> bool:
    """Check whether an existing Argon2id hash should be upgraded."""
    try:
        return bool(_password_hasher.check_needs_rehash(password_hash))
    except InvalidHashError:
        return False


@dataclass(frozen=True, slots=True)
class AccessTokenPayload:
    user_id: uuid.UUID
    role: str
    jti: str
    iat: int
    exp: int


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    settings: Settings,
) -> tuple[str, int]:
    """Create a short-lived HS256 JWT access token and return (token, expires_in_seconds)."""
    now = utcnow()
    expires_in = settings.jwt_access_ttl_minutes * 60
    exp_dt = now + timedelta(seconds=expires_in)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(exp_dt.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=JWT_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str, settings: Settings) -> AccessTokenPayload:
    """Validate and decode an HS256 JWT access token."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "role", "type", "jti", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_EXPIRED,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_INVALID,
            detail="Access token is invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_INVALID,
            detail="Access token type is invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        role = str(payload["role"])
        jti = str(payload["jti"])
        iat = int(payload["iat"])
        exp = int(payload["exp"])
    except (ValueError, TypeError, KeyError) as exc:
        raise AppError(
            status_code=401,
            error_code=ErrorCode.AUTH_TOKEN_INVALID,
            detail="Access token claims are malformed.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AccessTokenPayload(
        user_id=user_id,
        role=role,
        jti=jti,
        iat=iat,
        exp=exp,
    )


def generate_refresh_token() -> str:
    """Generate a cryptographically secure opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str, pepper: str) -> str:
    """Compute a keyed HMAC-SHA256 hex digest for opaque tokens (refresh tokens and PATs)."""
    return hmac.new(
        pepper.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_token_hash(raw_token: str, expected_hash: str, pepper: str) -> bool:
    """Compare raw token hash against stored digest in constant time."""
    computed = hash_token(raw_token, pepper)
    return hmac.compare_digest(computed, expected_hash)


def generate_pat() -> tuple[str, str]:
    """Generate a Personal Access Token (ans_pat_...) and its indexed lookup prefix."""
    raw = f"{PAT_PREFIX}{secrets.token_urlsafe(36)}"
    prefix = raw[:PAT_LOOKUP_PREFIX_LEN]
    return raw, prefix
