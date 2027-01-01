"""Admin user CRUD, RBAC hierarchy enforcement (JWT & PAT), and audit-log tests."""

from __future__ import annotations

import uuid
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import AuthContext, require_operator, require_viewer
from app.core.config import Settings
from app.db.models import ApiToken, AuditLog, RefreshToken
from tests.conftest import SeededUsers, auth_headers_for


@pytest.mark.anyio
async def test_rbac_hierarchy_with_jwt_and_pat(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    @test_app.get("/api/v1/_test/operator-only")
    async def _operator_probe(
        auth: Annotated[AuthContext, Depends(require_operator)],
    ) -> dict[str, str]:
        return {"role": auth.user.role, "method": auth.auth_method}

    @test_app.get("/api/v1/_test/viewer-only")
    async def _viewer_probe(
        auth: Annotated[AuthContext, Depends(require_viewer)],
    ) -> dict[str, str]:
        return {"role": auth.user.role, "method": auth.auth_method}

    # Create PATs for admin, operator, and viewer
    pats: dict[str, dict[str, str]] = {}
    for label, user in (
        ("admin", seeded_users.admin),
        ("operator", seeded_users.operator),
        ("viewer", seeded_users.viewer),
    ):
        res = await client.post(
            "/api/v1/tokens",
            headers=auth_headers_for(user, test_settings),
            json={"name": f"{label}-pat"},
        )
        assert res.status_code == 201
        pats[label] = {"Authorization": f"Bearer {res.json()['token']}"}

    jwts = {
        "admin": auth_headers_for(seeded_users.admin, test_settings),
        "operator": auth_headers_for(seeded_users.operator, test_settings),
        "viewer": auth_headers_for(seeded_users.viewer, test_settings),
    }

    # Unauthenticated -> 401 on all protected routes
    for path in ("/api/v1/users", "/api/v1/audit-logs", "/api/v1/_test/operator-only"):
        unauth = await client.get(path)
        assert unauth.status_code == 401
        assert unauth.json()["error_code"] == "AUTH_TOKEN_MISSING"

    # Matrix across both JWT and PAT auth headers
    for auth_set in (jwts, pats):
        # Admin-only endpoints
        for role_name in ("viewer", "operator"):
            users_res = await client.get("/api/v1/users", headers=auth_set[role_name])
            assert users_res.status_code == 403
            assert users_res.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

            audit_res = await client.get("/api/v1/audit-logs", headers=auth_set[role_name])
            assert audit_res.status_code == 403
            assert audit_res.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

        assert (await client.get("/api/v1/users", headers=auth_set["admin"])).status_code == 200
        assert (
            await client.get("/api/v1/audit-logs", headers=auth_set["admin"])
        ).status_code == 200

        # Operator+ endpoint
        viewer_op = await client.get("/api/v1/_test/operator-only", headers=auth_set["viewer"])
        assert viewer_op.status_code == 403
        assert viewer_op.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

        for role_name in ("operator", "admin"):
            ok_op = await client.get("/api/v1/_test/operator-only", headers=auth_set[role_name])
            assert ok_op.status_code == 200

        # Viewer+ endpoint
        for role_name in ("viewer", "operator", "admin"):
            ok_view = await client.get("/api/v1/_test/viewer-only", headers=auth_set[role_name])
            assert ok_view.status_code == 200


@pytest.mark.anyio
async def test_admin_user_crud_self_protection_and_session_revocation(
    client: AsyncClient,
    seeded_users: SeededUsers,
    session_factory: async_sessionmaker[AsyncSession],
    test_settings: Settings,
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)

    # Create user
    create_res = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "new.ops_1",
            "email": "New.Ops@example.com",
            "password": "InitialPassword123!",
            "role": "operator",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    new_user_id = created["id"]
    assert created["email"] == "new.ops@example.com"
    assert created["role"] == "operator"
    assert created["is_active"] is True

    # Conflict on duplicate username or email
    dup_username = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "new.ops_1",
            "email": "other@example.com",
            "password": "InitialPassword123!",
            "role": "viewer",
        },
    )
    assert dup_username.status_code == 409
    assert dup_username.json()["error_code"] == "USER_CONFLICT"

    dup_email = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "username": "other_user",
            "email": "new.ops@example.com",
            "password": "InitialPassword123!",
            "role": "viewer",
        },
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["error_code"] == "USER_CONFLICT"

    # List with filters & search
    filtered = await client.get(
        "/api/v1/users?role=operator&is_active=true&search=new.ops",
        headers=admin_headers,
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == new_user_id

    # Get by ID + 404
    get_res = await client.get(f"/api/v1/users/{new_user_id}", headers=admin_headers)
    assert get_res.status_code == 200
    assert get_res.json()["username"] == "new.ops_1"

    missing_res = await client.get(f"/api/v1/users/{uuid.uuid4()}", headers=admin_headers)
    assert missing_res.status_code == 404
    assert missing_res.json()["error_code"] == "USER_NOT_FOUND"

    # Log in as new user and create a PAT to test revocation on password reset & deactivate
    login_new = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "new.ops_1", "password": "InitialPassword123!"},
    )
    assert login_new.status_code == 200
    new_jwt = login_new.json()["access_token"]
    pat_res = await client.post(
        "/api/v1/tokens",
        headers={"Authorization": f"Bearer {new_jwt}"},
        json={"name": "ops-pat"},
    )
    assert pat_res.status_code == 201
    pat_id = uuid.UUID(pat_res.json()["id"])

    # Admin updates password & role -> revokes active refresh tokens, logs changed_fields only
    patch_res = await client.patch(
        f"/api/v1/users/{new_user_id}",
        headers=admin_headers,
        json={"role": "viewer", "password": "RotatedPassword456!"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["role"] == "viewer"

    async with session_factory() as session:
        refresh_rows = list(
            (
                await session.scalars(
                    select(RefreshToken).where(RefreshToken.user_id == uuid.UUID(new_user_id))
                )
            ).all()
        )
        assert len(refresh_rows) == 1
        assert refresh_rows[0].revoked_at is not None

        update_log = await session.scalar(
            select(AuditLog).where(
                AuditLog.action == "user.update",
                AuditLog.resource_id == new_user_id,
            )
        )
        assert update_log is not None
        assert update_log.metadata_json is not None
        assert set(update_log.metadata_json["changed_fields"]) == {"role", "password"}
        assert "RotatedPassword456!" not in str(update_log.metadata_json)

    # New password works
    login_rotated = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "new.ops_1", "password": "RotatedPassword456!"},
    )
    assert login_rotated.status_code == 200

    # Self-action protections for admin
    self_demote = await client.patch(
        f"/api/v1/users/{seeded_users.admin.id}",
        headers=admin_headers,
        json={"role": "operator"},
    )
    assert self_demote.status_code == 400
    assert self_demote.json()["error_code"] == "USER_SELF_ACTION_FORBIDDEN"

    self_patch_deactivate = await client.patch(
        f"/api/v1/users/{seeded_users.admin.id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert self_patch_deactivate.status_code == 400
    assert self_patch_deactivate.json()["error_code"] == "USER_SELF_ACTION_FORBIDDEN"

    self_delete = await client.delete(
        f"/api/v1/users/{seeded_users.admin.id}",
        headers=admin_headers,
    )
    assert self_delete.status_code == 400
    assert self_delete.json()["error_code"] == "USER_SELF_ACTION_FORBIDDEN"

    # Soft-deactivate new user -> revokes refresh tokens AND api tokens
    del_res = await client.delete(f"/api/v1/users/{new_user_id}", headers=admin_headers)
    assert del_res.status_code == 200
    assert del_res.json()["is_active"] is False

    async with session_factory() as session:
        api_token_row = await session.get(ApiToken, pat_id)
        assert api_token_row is not None
        assert api_token_row.revoked_at is not None

    # Audit logs endpoint filters cleanly
    audit_res = await client.get(
        f"/api/v1/audit-logs?action=user.deactivate&actor_user_id={seeded_users.admin.id}",
        headers=admin_headers,
    )
    assert audit_res.status_code == 200
    audit_data = audit_res.json()
    assert audit_data["total"] == 1
    assert audit_data["items"][0]["resource_id"] == new_user_id
