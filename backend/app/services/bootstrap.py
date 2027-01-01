"""Idempotent bootstrap administrator creation service."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import hash_password
from app.db.models import User, UserRole
from app.services.audit import record_audit_log

logger = logging.getLogger(__name__)


def is_valid_bootstrap_password(password: str | None) -> bool:
    """Return True if a bootstrap password is present and not a placeholder."""
    if password is None:
        return False
    stripped = password.strip()
    if not stripped:
        return False
    return not stripped.upper().startswith("CHANGE_ME")


async def ensure_bootstrap_admin(
    session: AsyncSession,
    settings: Settings,
) -> User | None:
    """Create the initial admin user idempotently when the users table is empty.

    Never logs the plaintext password.
    """
    existing = await session.scalar(select(User.id).limit(1))
    if existing is not None:
        logger.debug("Users table is already populated; skipping bootstrap admin creation.")
        return None

    password = settings.bootstrap_admin_password
    if not is_valid_bootstrap_password(password):
        logger.warning(
            "Skipping bootstrap admin creation because BOOTSTRAP_ADMIN_PASSWORD "
            "is unset or uses a placeholder value."
        )
        return None

    assert password is not None
    username = settings.bootstrap_admin_username.strip()
    email = settings.bootstrap_admin_email.strip().lower()
    if not username or not email or "@" not in email:
        logger.warning(
            "Skipping bootstrap admin creation because BOOTSTRAP_ADMIN_USERNAME "
            "or BOOTSTRAP_ADMIN_EMAIL is invalid."
        )
        return None

    admin_user = User(
        username=username,
        email=email,
        password_hash=hash_password(password),
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    session.add(admin_user)
    try:
        await session.flush()
        record_audit_log(
            session,
            action="user.bootstrap_admin",
            resource_type="user",
            resource_id=str(admin_user.id),
            actor_user_id=admin_user.id,
            metadata={"username": admin_user.username, "role": admin_user.role},
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        logger.info("Bootstrap admin already created concurrently; skipping.")
        return None

    logger.info("Created bootstrap admin user '%s'.", admin_user.username)
    return admin_user
