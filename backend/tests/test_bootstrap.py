"""Bootstrap administrator startup hook and CLI utility tests."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cli import main as cli_main
from app.core.config import Settings
from app.core.security import verify_password
from app.db.base import Base
from app.db.models import AuditLog, User, UserRole
from app.db.session import create_engine_from_url
from app.services.bootstrap import ensure_bootstrap_admin


@pytest.mark.anyio
async def test_bootstrap_admin_creation_idempotency_and_no_password_log(
    session_factory: async_sessionmaker[AsyncSession],
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_pw = "SuperSecretBootstrapPass99!"
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        bootstrap_admin_username="root_admin",
        bootstrap_admin_email="root@ansiblete.local",
        bootstrap_admin_password=secret_pw,
    )

    with caplog.at_level(logging.DEBUG):
        async with session_factory() as session:
            created = await ensure_bootstrap_admin(session, settings)

        assert created is not None
        assert created.username == "root_admin"
        assert created.email == "root@ansiblete.local"
        assert created.role == UserRole.ADMIN.value
        assert created.is_active is True
        assert verify_password(created.password_hash, secret_pw)

        # Idempotent second call must be a no-op
        async with session_factory() as session:
            second = await ensure_bootstrap_admin(session, settings)
            assert second is None
            user_count = await session.scalar(select(func.count(User.id)))
            assert user_count == 1

            audit_entry = await session.scalar(
                select(AuditLog).where(AuditLog.action == "user.bootstrap_admin")
            )
            assert audit_entry is not None
            assert secret_pw not in str(audit_entry.metadata_json)

    for record in caplog.records:
        assert secret_pw not in record.getMessage()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad_password",
    [None, "", "   ", "CHANGE_ME_INITIAL_ADMIN_PASSWORD", "change_me_anything"],
)
async def test_bootstrap_skips_missing_or_placeholder_password(
    session_factory: async_sessionmaker[AsyncSession],
    bad_password: str | None,
) -> None:
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        bootstrap_admin_username="admin",
        bootstrap_admin_email="admin@ansiblete.local",
        bootstrap_admin_password=bad_password,
    )
    async with session_factory() as session:
        result = await ensure_bootstrap_admin(session, settings)
        assert result is None
        count = await session.scalar(select(func.count(User.id)))
        assert count == 0


def test_cli_bootstrap_admin_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import asyncio

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'cli_bootstrap.db'}"

    async def _init_db() -> None:
        engine = create_engine_from_url(db_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_init_db())

    # Placeholder password fails with exit code 1 when DB is empty
    placeholder_settings = Settings(
        database_url=db_url,
        bootstrap_admin_password="CHANGE_ME_INITIAL_ADMIN_PASSWORD",
    )
    rc_bad = cli_main(["bootstrap-admin"], settings=placeholder_settings)
    assert rc_bad == 1
    captured_bad = capsys.readouterr()
    assert "CHANGE_ME_INITIAL_ADMIN_PASSWORD" not in captured_bad.err

    # Valid password succeeds with exit code 0 and does not print password
    cli_pw = "CliBootstrapPassword77!"
    valid_settings = Settings(
        database_url=db_url,
        bootstrap_admin_username="cli_admin",
        bootstrap_admin_email="cli@ansiblete.local",
        bootstrap_admin_password=cli_pw,
    )
    rc_ok = cli_main(["bootstrap-admin"], settings=valid_settings)
    assert rc_ok == 0
    captured_ok = capsys.readouterr()
    assert "cli_admin" in captured_ok.out
    assert cli_pw not in captured_ok.out
    assert cli_pw not in captured_ok.err

    # Second run is idempotent (exit code 0)
    rc_again = cli_main(["bootstrap-admin"], settings=valid_settings)
    assert rc_again == 0


@pytest.mark.anyio
async def test_lifespan_startup_bootstraps_admin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings
    from app.db.session import dispose_engine
    from app.main import create_app, lifespan

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'lifespan_bootstrap.db'}"
    engine = create_engine_from_url(db_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()

    await dispose_engine()
    get_settings.cache_clear()
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("BOOTSTRAP_ADMIN_USERNAME", "lifespan_admin")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "lifespan@ansiblete.local")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "LifespanSecretPass88!")
    monkeypatch.setenv("BOOTSTRAP_ON_STARTUP", "true")

    try:
        application = create_app()
        async with lifespan(application):
            verify_engine = create_engine_from_url(db_url)
            try:
                sf = async_sessionmaker(
                    bind=verify_engine,
                    class_=AsyncSession,
                    expire_on_commit=False,
                )
                async with sf() as session:
                    user = await session.scalar(
                        select(User).where(User.username == "lifespan_admin")
                    )
                    assert user is not None
                    assert user.role == UserRole.ADMIN.value
            finally:
                await verify_engine.dispose()
    finally:
        await dispose_engine()
        get_settings.cache_clear()
