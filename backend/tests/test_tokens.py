"""Personal Access Token (PAT) lifecycle, authentication, revocation, and audit tests."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import PAT_PREFIX, utcnow
from app.db.models import ApiToken, AuditLog, User
from tests.conftest import SeededUsers, auth_headers_for


@pytest.mark.anyio
async def test_pat_create_list_auth_and_revoke_flow(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    # Create PAT
    create_res = await client.post(
        "/api/v1/tokens",
        headers=op_headers,
        json={"name": "CI Deploy Token", "expires_in_days": 30},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    raw_pat: str = created["token"]
    assert raw_pat.startswith(PAT_PREFIX)
    assert created["token_prefix"] == raw_pat[:16]
    assert created["name"] == "CI Deploy Token"
    assert created["expires_at"] is not None
    assert created["revoked_at"] is None
    assert created["last_used_at"] is None
    token_id = uuid.UUID(created["id"])

    # Verify DB stores hash, not plaintext
    async with session_factory() as session:
        stored = await session.get(ApiToken, token_id)
        assert stored is not None
        assert stored.token_hash != raw_pat
        assert stored.token_prefix == raw_pat[:16]

        create_log = await session.scalar(
            select(AuditLog).where(
                AuditLog.action == "pat.create",
                AuditLog.resource_id == str(token_id),
            )
        )
        assert create_log is not None
        assert raw_pat not in str(create_log.metadata_json)
        assert stored.token_hash not in str(create_log.metadata_json)

    # List PATs never returns plaintext or hash
    list_res = await client.get("/api/v1/tokens", headers=op_headers)
    assert list_res.status_code == 200
    list_data = list_res.json()
    assert list_data["total"] == 1
    item = list_data["items"][0]
    assert item["id"] == str(token_id)
    assert "token" not in item
    assert "token_hash" not in item

    # Authenticate via Bearer ans_pat_...
    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {raw_pat}"},
    )
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["id"] == str(seeded_users.operator.id)
    assert me_data["role"] == "operator"
    assert me_data["auth_method"] == "pat"

    # Verify last_used_at was updated
    async with session_factory() as session:
        refreshed = await session.get(ApiToken, token_id)
        assert refreshed is not None
        assert refreshed.last_used_at is not None

    # Viewer cannot list or revoke operator's PAT
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    forbidden_list = await client.get(
        f"/api/v1/tokens?user_id={seeded_users.operator.id}",
        headers=viewer_headers,
    )
    assert forbidden_list.status_code == 403
    assert forbidden_list.json()["error_code"] == "PAT_FORBIDDEN"

    forbidden_revoke = await client.delete(f"/api/v1/tokens/{token_id}", headers=viewer_headers)
    assert forbidden_revoke.status_code == 403
    assert forbidden_revoke.json()["error_code"] == "PAT_FORBIDDEN"

    # Admin can list another user's tokens
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    admin_list = await client.get(
        f"/api/v1/tokens?user_id={seeded_users.operator.id}",
        headers=admin_headers,
    )
    assert admin_list.status_code == 200
    assert admin_list.json()["total"] == 1

    # Owner revokes PAT
    revoke_res = await client.delete(f"/api/v1/tokens/{token_id}", headers=op_headers)
    assert revoke_res.status_code == 204

    # Revoked PAT is rejected
    revoked_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {raw_pat}"},
    )
    assert revoked_me.status_code == 401
    assert revoked_me.json()["error_code"] == "PAT_REVOKED"

    async with session_factory() as session:
        revoke_log = await session.scalar(
            select(AuditLog).where(
                AuditLog.action == "pat.revoke",
                AuditLog.resource_id == str(token_id),
            )
        )
        assert revoke_log is not None


@pytest.mark.anyio
async def test_pat_invalid_expired_inactive_and_admin_revoke(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    # Invalid PAT
    invalid_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer ans_pat_does_not_exist_at_all_1234567890"},
    )
    assert invalid_res.status_code == 401
    assert invalid_res.json()["error_code"] == "PAT_INVALID"

    # Unknown token_id -> 404
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    missing_del = await client.delete(f"/api/v1/tokens/{uuid.uuid4()}", headers=admin_headers)
    assert missing_del.status_code == 404
    assert missing_del.json()["error_code"] == "PAT_NOT_FOUND"

    # Create two PATs for viewer: one to expire, one to be revoked by admin
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    res_exp = await client.post(
        "/api/v1/tokens",
        headers=viewer_headers,
        json={"name": "Expiring Token", "expires_in_days": 1},
    )
    exp_token = res_exp.json()["token"]
    exp_id = uuid.UUID(res_exp.json()["id"])

    res_adm = await client.post(
        "/api/v1/tokens",
        headers=viewer_headers,
        json={"name": "Admin Revocable Token"},
    )
    adm_token = res_adm.json()["token"]
    adm_id = uuid.UUID(res_adm.json()["id"])

    # Force expiration in DB
    async with session_factory() as session:
        row = await session.get(ApiToken, exp_id)
        assert row is not None
        row.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    expired_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {exp_token}"},
    )
    assert expired_me.status_code == 401
    assert expired_me.json()["error_code"] == "PAT_EXPIRED"

    # Deactivate viewer -> active PAT rejected with AUTH_USER_INACTIVE
    async with session_factory() as session:
        viewer_db = await session.get(User, seeded_users.viewer.id)
        assert viewer_db is not None
        viewer_db.is_active = False
        await session.commit()

    inactive_pat_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert inactive_pat_me.status_code == 401
    assert inactive_pat_me.json()["error_code"] == "AUTH_USER_INACTIVE"

    # Admin revokes viewer's PAT
    admin_revoke = await client.delete(f"/api/v1/tokens/{adm_id}", headers=admin_headers)
    assert admin_revoke.status_code == 204
