"""Audit logging service with strict secret scrubbing."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog

_SENSITIVE_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "password_hash",
        "secret",
        "encrypted_secret",
        "token",
        "access_token",
        "refresh_token",
        "token_hash",
        "fernet_key",
        "jwt_secret_key",
        "private_key",
    }
)


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    if metadata is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in metadata.items():
        if key.lower() in _SENSITIVE_METADATA_KEYS:
            continue
        if isinstance(value, dict):
            sanitized[key] = _sanitize_metadata(value)
        else:
            sanitized[key] = value
    return sanitized


def record_audit_log(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_token_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Stage an AuditLog record inside the current database transaction."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        actor_token_id=actor_token_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=_sanitize_metadata(metadata),
        ip_address=ip_address,
    )
    session.add(entry)
    return entry
