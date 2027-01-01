"""Alembic migration upgrade/downgrade and schema integrity tests."""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import hash_password
from app.db.models import Credential, PlaybookRun, Project, RunEvent, User
from app.db.session import create_engine_from_url

EXPECTED_TABLES = {
    "users",
    "refresh_tokens",
    "api_tokens",
    "audit_logs",
    "projects",
    "credentials",
    "playbook_runs",
    "run_events",
}


def _make_alembic_config(database_url: str) -> Config:
    backend_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


@pytest.mark.anyio
async def test_alembic_upgrade_and_downgrade_schema(tmp_path: Path) -> None:
    db_file = tmp_path / "migration_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = _make_alembic_config(db_url)
    engine = create_engine_from_url(db_url)

    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: (
                    cfg.attributes.__setitem__("connection", sync_conn),
                    command.upgrade(cfg, "head"),
                )
            )

        async with engine.connect() as conn:
            table_names = set(
                await conn.run_sync(lambda sync_conn: sa.inspect(sync_conn).get_table_names())
            )
            assert EXPECTED_TABLES.issubset(table_names)

            users_cols = {
                col["name"]
                for col in await conn.run_sync(
                    lambda sync_conn: sa.inspect(sync_conn).get_columns("users")
                )
            }
            assert {
                "id",
                "username",
                "email",
                "password_hash",
                "role",
                "is_active",
                "created_at",
                "updated_at",
            }.issubset(users_cols)

            run_events_cols = {
                col["name"]
                for col in await conn.run_sync(
                    lambda sync_conn: sa.inspect(sync_conn).get_columns("run_events")
                )
            }
            assert {
                "id",
                "run_id",
                "counter",
                "event_type",
                "host",
                "play",
                "task",
                "status",
                "stdout",
                "diff_json",
                "payload_json",
                "created_at",
            }.issubset(run_events_cols)

        # Verify constraints and cascades work on the migrated schema.
        session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with session_factory() as session:
            user = User(
                username="schema_admin",
                email="schema@example.com",
                password_hash=hash_password("ValidPass123!"),
                role="admin",
            )
            session.add(user)
            await session.flush()

            project = Project(
                slug="demo-infra",
                name="Demo Infra",
                root_path="/var/lib/ansiblete/projects/demo-infra",
                created_by=user.id,
            )
            session.add(project)
            await session.flush()

            cred = Credential(
                project_id=project.id,
                name="prod-ssh",
                kind="ssh_key",
                username="ansible",
                encrypted_secret="gAAAAAB-placeholder-fernet-ciphertext",
                created_by=user.id,
            )
            session.add(cred)
            await session.flush()

            run = PlaybookRun(
                project_id=project.id,
                playbook_path="playbooks/site.yml",
                inventory_path="inventory/hosts.yml",
                credential_id=cred.id,
                triggered_by=user.id,
                status="running",
                flags_json={"check": True, "diff": True},
            )
            session.add(run)
            await session.flush()

            ev1 = RunEvent(
                run_id=run.id,
                counter=1,
                event_type="runner_on_ok",
                host="web-01",
                play="Deploy",
                task="Install nginx",
                status="ok",
                stdout="ok: [web-01]",
                diff_json={"before": "", "after": "server {}"},
                payload_json={"changed": False},
            )
            session.add(ev1)
            await session.commit()

            # Duplicate (run_id, counter) must fail unique constraint.
            session.add(
                RunEvent(
                    run_id=run.id,
                    counter=1,
                    event_type="runner_on_ok",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Invalid role must fail check constraint.
            session.add(
                User(
                    username="bad_role_user",
                    email="badrole@example.com",
                    password_hash="hash",
                    role="superadmin",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

        # Downgrade to base and verify all product tables are dropped.
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: (
                    cfg.attributes.__setitem__("connection", sync_conn),
                    command.downgrade(cfg, "base"),
                )
            )

        async with engine.connect() as conn:
            remaining_tables = set(
                await conn.run_sync(lambda sync_conn: sa.inspect(sync_conn).get_table_names())
            )
            assert EXPECTED_TABLES.isdisjoint(remaining_tables)

        # Re-upgrade cleanly to head.
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: (
                    cfg.attributes.__setitem__("connection", sync_conn),
                    command.upgrade(cfg, "head"),
                )
            )

        async with engine.connect() as conn:
            recreated_tables = set(
                await conn.run_sync(lambda sync_conn: sa.inspect(sync_conn).get_table_names())
            )
            assert EXPECTED_TABLES.issubset(recreated_tables)
    finally:
        await engine.dispose()


def test_alembic_async_env_runner_upgrade_and_downgrade(tmp_path: Path) -> None:
    """Exercise alembic/env.py's asyncio.run(run_async_migrations()) path directly."""
    db_file = tmp_path / "env_runner_test.db"
    cfg = _make_alembic_config(f"sqlite+aiosqlite:///{db_file}")

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    sync_engine = sa.create_engine(f"sqlite:///{db_file}")
    try:
        tables = set(sa.inspect(sync_engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
    finally:
        sync_engine.dispose()
