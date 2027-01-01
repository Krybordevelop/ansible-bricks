"""Shared pytest fixtures for Ansiblete backend async API and database tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.models import User, UserRole
from app.db.session import create_engine_from_url, get_db
from app.main import create_app


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    projects_dir = tmp_path / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        projects_dir=str(projects_dir),
        fernet_key=Fernet.generate_key().decode("ascii"),
        jwt_secret_key="test-jwt-secret-key-with-sufficient-entropy-for-hs256-tests",
        pat_hash_pepper="test-pat-hash-pepper-value-for-hmac-sha256",
        jwt_access_ttl_minutes=15,
        jwt_refresh_ttl_days=7,
        cookie_secure=False,
        cookie_samesite="lax",
        refresh_cookie_name="ansiblete_refresh_token",
        bootstrap_on_startup=False,
    )


@pytest.fixture
async def db_engine(test_settings: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_engine_from_url(test_settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
def session_factory(db_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session


@pytest.fixture
def test_app(
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> FastAPI:
    application = create_app()

    async def _override_get_db() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    application.dependency_overrides[get_db] = _override_get_db
    application.dependency_overrides[get_settings] = lambda: test_settings
    return application


@pytest.fixture
async def client(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


@dataclass(frozen=True, slots=True)
class SeededUsers:
    admin: User
    operator: User
    viewer: User
    inactive: User
    password: str


@pytest.fixture
async def seeded_users(session_factory: async_sessionmaker[AsyncSession]) -> SeededUsers:
    password = "StrongTestPassword123!"
    hashed = hash_password(password)

    admin = User(
        username="admin_user",
        email="admin@example.com",
        password_hash=hashed,
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    operator = User(
        username="operator_user",
        email="operator@example.com",
        password_hash=hashed,
        role=UserRole.OPERATOR.value,
        is_active=True,
    )
    viewer = User(
        username="viewer_user",
        email="viewer@example.com",
        password_hash=hashed,
        role=UserRole.VIEWER.value,
        is_active=True,
    )
    inactive = User(
        username="inactive_user",
        email="inactive@example.com",
        password_hash=hashed,
        role=UserRole.VIEWER.value,
        is_active=False,
    )

    async with session_factory() as session:
        session.add_all([admin, operator, viewer, inactive])
        await session.commit()
        for user in (admin, operator, viewer, inactive):
            await session.refresh(user)

    return SeededUsers(
        admin=admin,
        operator=operator,
        viewer=viewer,
        inactive=inactive,
        password=password,
    )


def auth_headers_for(user: User, settings: Settings) -> dict[str, str]:
    """Mint a Bearer Authorization header with an HS256 JWT for the given user."""
    token, _ = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {token}"}
