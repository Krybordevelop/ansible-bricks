"""CLI utilities for Ansiblete backend operations."""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import create_engine_from_url
from app.services.bootstrap import ensure_bootstrap_admin, is_valid_bootstrap_password


async def _run_bootstrap_admin(settings: Settings) -> int:
    engine = create_engine_from_url(settings.database_url)
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    try:
        async with session_factory() as session:
            existing = await session.scalar(select(User.id).limit(1))
            if existing is not None:
                print("Users table is already populated; skipping bootstrap admin creation.")
                return 0

            if not is_valid_bootstrap_password(settings.bootstrap_admin_password):
                print(
                    "Error: BOOTSTRAP_ADMIN_PASSWORD is unset or uses a placeholder value.",
                    file=sys.stderr,
                )
                return 1

            user = await ensure_bootstrap_admin(session, settings)
            if user is None:
                print("Users table is already populated; skipping bootstrap admin creation.")
                return 0

            print(f"Created bootstrap admin user '{user.username}'.")
            return 0
    finally:
        await engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ansiblete-cli", description="Ansiblete backend CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "bootstrap-admin",
        help="Create the initial admin account when the users table is empty.",
    )
    return parser


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    effective_settings = settings if settings is not None else get_settings()

    if args.command == "bootstrap-admin":
        return asyncio.run(_run_bootstrap_admin(effective_settings))

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
