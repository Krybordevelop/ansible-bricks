"""Authentication, refresh token rotation/reuse detection, logout, and OpenAPI tests."""

from __future__ import annotations

from datetime import timedelta

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import JWT_ALGORITHM, hash_token, utcnow
from app.db.models import AuditLog, RefreshToken
from tests.conftest import SeededUsers, auth_headers_for


@pytest.mark.anyio
async def test_login_by_username_and_email_sets_cookie_and_audit(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    res = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.admin.username, "password": seeded_users.password},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == test_settings.jwt_access_ttl_minutes * 60
    assert body["user"]["username"] == seeded_users.admin.username
    assert body["user"]["role"] == "admin"

    set_cookie = res.headers.get("set-cookie", "")
    assert f"{test_settings.refresh_cookie_name}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie.replace("SameSite=Lax", "SameSite=lax")
    assert "Path=/api/v1/auth" in set_cookie

    # Login by email (case-insensitive)
    res_email = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "ADMIN@EXAMPLE.COM", "password": seeded_users.password},
    )
    assert res_email.status_code == 200
    assert res_email.json()["user"]["id"] == str(seeded_users.admin.id)

    async with session_factory() as session:
        logs = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.action == "auth.login.success")
                )
            ).all()
        )
        assert len(logs) == 2
        for log in logs:
            assert seeded_users.password not in str(log.metadata_json)


@pytest.mark.anyio
async def test_login_invalid_credentials_and_inactive_user(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    bad_user = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "nonexistent_user", "password": "WrongPassword123!"},
    )
    assert bad_user.status_code == 401
    assert bad_user.json()["error_code"] == "AUTH_INVALID_CREDENTIALS"

    bad_pw = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.viewer.username, "password": "WrongPassword123!"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error_code"] == "AUTH_INVALID_CREDENTIALS"

    inactive_res = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.inactive.username, "password": seeded_users.password},
    )
    assert inactive_res.status_code == 401
    assert inactive_res.json()["error_code"] == "AUTH_USER_INACTIVE"

    async with session_factory() as session:
        failed_logs = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.action == "auth.login.failed")
                )
            ).all()
        )
        assert len(failed_logs) == 3


@pytest.mark.anyio
async def test_me_jwt_validation_states(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    # Missing token
    missing = await client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert missing.json()["error_code"] == "AUTH_TOKEN_MISSING"

    # Invalid JWT
    invalid = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error_code"] == "AUTH_TOKEN_INVALID"

    # Expired JWT
    expired_payload = {
        "sub": str(seeded_users.viewer.id),
        "role": "viewer",
        "type": "access",
        "jti": "expired-jti",
        "iat": int((utcnow() - timedelta(hours=2)).timestamp()),
        "exp": int((utcnow() - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(
        expired_payload,
        test_settings.jwt_secret_key,
        algorithm=JWT_ALGORITHM,
    )
    expired = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired.status_code == 401
    assert expired.json()["error_code"] == "AUTH_TOKEN_EXPIRED"

    # Inactive user JWT rejected
    inactive = await client.get(
        "/api/v1/auth/me",
        headers=auth_headers_for(seeded_users.inactive, test_settings),
    )
    assert inactive.status_code == 401
    assert inactive.json()["error_code"] == "AUTH_USER_INACTIVE"

    # Valid JWT
    valid = await client.get(
        "/api/v1/auth/me",
        headers=auth_headers_for(seeded_users.operator, test_settings),
    )
    assert valid.status_code == 200
    data = valid.json()
    assert data["username"] == seeded_users.operator.username
    assert data["role"] == "operator"
    assert data["auth_method"] == "jwt"


@pytest.mark.anyio
async def test_refresh_rotation_and_reuse_detection_revokes_family(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    cookie_name = test_settings.refresh_cookie_name

    # Missing cookie
    missing = await client.post("/api/v1/auth/refresh")
    assert missing.status_code == 401
    assert missing.json()["error_code"] == "AUTH_REFRESH_MISSING"

    # Invalid cookie
    invalid = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}=invalid-refresh-token"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["error_code"] == "AUTH_REFRESH_INVALID"

    # Login to obtain initial refresh token (token 1)
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.viewer.username, "password": seeded_users.password},
    )
    assert login_res.status_code == 200
    token_1 = login_res.cookies.get(cookie_name)
    assert token_1 is not None

    # Rotate token 1 -> token 2
    refresh_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}={token_1}"},
    )
    assert refresh_res.status_code == 200
    token_2 = refresh_res.cookies.get(cookie_name)
    assert token_2 is not None
    assert token_2 != token_1

    # Verify DB rotation linkage
    async with session_factory() as session:
        t1_row = await session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_token(token_1, test_settings.effective_token_pepper)
            )
        )
        t2_row = await session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_token(token_2, test_settings.effective_token_pepper)
            )
        )
        assert t1_row is not None and t2_row is not None
        assert t1_row.family_id == t2_row.family_id
        assert t1_row.revoked_at is not None
        assert t1_row.replaced_by_id == t2_row.id
        assert t2_row.revoked_at is None

    # Replay revoked token 1 -> must detect reuse, revoke entire family, and clear cookie
    replay_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}={token_1}"},
    )
    assert replay_res.status_code == 401
    assert replay_res.json()["error_code"] == "AUTH_REFRESH_REUSED"
    assert f"{cookie_name}=" in replay_res.headers.get("set-cookie", "")

    # Now even token 2 must be revoked because the family was revoked!
    after_reuse = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}={token_2}"},
    )
    assert after_reuse.status_code == 401
    assert after_reuse.json()["error_code"] == "AUTH_REFRESH_REUSED"

    async with session_factory() as session:
        reuse_logs = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.action == "auth.refresh.reuse_detected")
                )
            ).all()
        )
        assert len(reuse_logs) >= 1


@pytest.mark.anyio
async def test_refresh_expired_and_logout_revokes_session(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    cookie_name = test_settings.refresh_cookie_name

    # Login and manually expire refresh token in DB
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.viewer.username, "password": seeded_users.password},
    )
    raw_token = login_res.cookies.get(cookie_name)
    assert raw_token is not None

    async with session_factory() as session:
        row = await session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash
                == hash_token(raw_token, test_settings.effective_token_pepper)
            )
        )
        assert row is not None
        row.expires_at = utcnow() - timedelta(minutes=5)
        await session.commit()

    expired_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}={raw_token}"},
    )
    assert expired_res.status_code == 401
    assert expired_res.json()["error_code"] == "AUTH_REFRESH_EXPIRED"

    # Login again and test logout
    login_res_2 = await client.post(
        "/api/v1/auth/login",
        json={"identifier": seeded_users.viewer.username, "password": seeded_users.password},
    )
    raw_token_2 = login_res_2.cookies.get(cookie_name)
    assert raw_token_2 is not None

    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={"Cookie": f"{cookie_name}={raw_token_2}"},
    )
    assert logout_res.status_code == 204
    assert f"{cookie_name}=" in logout_res.headers.get("set-cookie", "")

    # Reusing logged-out cookie fails
    post_logout_refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"{cookie_name}={raw_token_2}"},
    )
    assert post_logout_refresh.status_code == 401
    assert post_logout_refresh.json()["error_code"] == "AUTH_REFRESH_REUSED"

    async with session_factory() as session:
        logout_logs = list(
            (await session.scalars(select(AuditLog).where(AuditLog.action == "auth.logout"))).all()
        )
        assert len(logout_logs) == 1
        assert logout_logs[0].actor_user_id == seeded_users.viewer.id


@pytest.mark.anyio
async def test_validation_error_envelope_and_openapi_security(client: AsyncClient) -> None:
    bad_req = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "", "password": ""},
    )
    assert bad_req.status_code == 422
    payload = bad_req.json()
    assert payload["error_code"] == "VALIDATION_ERROR"
    assert "detail" in payload
    assert isinstance(payload["errors"], list)
    assert len(payload["errors"]) >= 1
    assert "input" not in payload["errors"][0]

    schema_res = await client.get("/api/v1/openapi.json")
    assert schema_res.status_code == 200
    schema = schema_res.json()
    assert schema["openapi"].startswith("3.1")
    security_schemes = schema.get("components", {}).get("securitySchemes", {})
    assert "HTTPBearer" in security_schemes
    assert "/api/v1/auth/login" in schema["paths"]
    assert "/api/v1/users" in schema["paths"]
    assert "/api/v1/tokens" in schema["paths"]
    assert "/api/v1/audit-logs" in schema["paths"]
