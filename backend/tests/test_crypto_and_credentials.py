"""Unit and async API tests for Fernet encryption, ephemeral secret files, and credentials CRUD."""

from __future__ import annotations

import stat
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.db.models import AuditLog, Credential, CredentialKind
from app.services.audit import _sanitize_metadata
from app.services.crypto import (
    decrypt_secret,
    encrypt_secret,
    ephemeral_secret_file,
    get_fernet,
)
from tests.conftest import SeededUsers, auth_headers_for


def test_fernet_round_trip_and_invalid_key_or_token_handling(test_settings: Settings) -> None:
    ssh_private_key = (
        "-----BEGIN OPENSSH PRIVATE KEY-----\n"
        "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAA\n"
        "-----END OPENSSH PRIVATE KEY-----\n"
    )
    ciphertext = encrypt_secret(ssh_private_key, test_settings)
    assert ciphertext != ssh_private_key
    assert "BEGIN OPENSSH PRIVATE KEY" not in ciphertext
    assert decrypt_secret(ciphertext, test_settings) == ssh_private_key

    # Missing, placeholder, and malformed FERNET_KEY values fail cleanly without leaking key value
    for bad_key in (None, "", "   ", "CHANGE_ME_GENERATE_WITH_FERNET", "not-a-valid-fernet-key"):
        bad_settings = test_settings.model_copy(update={"fernet_key": bad_key})
        with pytest.raises(AppError) as exc_info:
            get_fernet(bad_settings)
        assert exc_info.value.status_code == 500
        assert exc_info.value.error_code == ErrorCode.CREDENTIAL_ENCRYPTION_NOT_CONFIGURED
        if bad_key:
            assert bad_key not in exc_info.value.detail

    # Decrypting with wrong key or corrupted ciphertext fails cleanly without leaking ciphertext
    other_settings = test_settings.model_copy(
        update={"fernet_key": Fernet.generate_key().decode("ascii")}
    )
    with pytest.raises(AppError) as wrong_key_exc:
        decrypt_secret(ciphertext, other_settings)
    assert wrong_key_exc.value.status_code == 500
    assert wrong_key_exc.value.error_code == ErrorCode.CREDENTIAL_DECRYPTION_FAILED
    assert ciphertext not in wrong_key_exc.value.detail


def test_ephemeral_secret_file_permissions_and_cleanup_on_success_and_exception(
    tmp_path: Path,
) -> None:
    secret_value = "-----BEGIN PRIVATE KEY-----\nSUPER_SECRET_KEY\n-----END PRIVATE KEY-----"

    # Normal exit: 0600 permissions inside context, unlinked after exit
    captured_path: Path | None = None
    with ephemeral_secret_file(secret_value, directory=tmp_path, trailing_newline=True) as path:
        captured_path = path
        assert path.exists()
        mode = stat.S_IMODE(path.stat().st_mode)
        assert mode == 0o600
        assert path.read_text(encoding="utf-8") == secret_value + "\n"

    assert captured_path is not None
    assert not captured_path.exists()

    # Exception inside context: still unconditionally unlinked
    exc_path: Path | None = None
    with (
        pytest.raises(RuntimeError, match="boom"),
        ephemeral_secret_file("my-sudo-pass", directory=tmp_path) as path,
    ):
        exc_path = path
        assert path.exists()
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        raise RuntimeError("boom")

    assert exc_path is not None
    assert not exc_path.exists()


def test_audit_metadata_sanitizer_scrubs_credential_secrets_in_nested_structures() -> None:
    raw = {
        "name": "prod-ssh",
        "ssh_key": "PRIVATE_KEY",
        "ssh_password": "PASS",
        "become_password": "SUDO",
        "vault_password": "VAULT",
        "passphrase": "PHRASE",
        "plaintext": "PLAIN",
        "ciphertext": "CIPHER",
        "new_secret": "NEW",
        "nested": {
            "ok": True,
            "encrypted_secret": "gAAAAAB...",
        },
        "items": [
            {"label": "a", "secret": "SHOULD_DROP"},
            {"label": "b", "private_key": "SHOULD_DROP"},
        ],
    }
    sanitized = _sanitize_metadata(raw)
    assert sanitized == {
        "name": "prod-ssh",
        "nested": {"ok": True},
        "items": [{"label": "a"}, {"label": "b"}],
    }


@pytest.mark.anyio
async def test_credentials_crud_encryption_zero_leakage_and_filtering(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Create a project to test project-scoped credentials
    proj_resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "cred-proj", "name": "Credentials Project"},
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    # Non-existent project_id -> 404 PROJECT_NOT_FOUND
    bad_proj_resp = await client.post(
        "/api/v1/credentials",
        headers=admin_headers,
        json={
            "project_id": str(uuid.uuid4()),
            "name": "Orphan Key",
            "kind": "ssh_key",
            "secret": "dummy-secret",
        },
    )
    assert bad_proj_resp.status_code == 404
    assert bad_proj_resp.json()["error_code"] == ErrorCode.PROJECT_NOT_FOUND.value

    # Create all 4 credential kinds (mix of global and project-scoped)
    secrets_by_kind = {
        CredentialKind.SSH_KEY: (
            "-----BEGIN OPENSSH PRIVATE KEY-----\n"
            "SECRET_SSH_KEY_123\n"
            "-----END OPENSSH PRIVATE KEY-----"
        ),
        CredentialKind.SSH_PASSWORD: "super-secret-ssh-password-456",
        CredentialKind.BECOME_PASSWORD: "super-secret-sudo-password-789",
        CredentialKind.VAULT_PASSWORD: "super-secret-vault-password-012",
    }

    created_ids: dict[CredentialKind, str] = {}
    for idx, (kind, plaintext) in enumerate(secrets_by_kind.items()):
        username = (
            "ansible" if kind in (CredentialKind.SSH_KEY, CredentialKind.SSH_PASSWORD) else None
        )
        resp = await client.post(
            "/api/v1/credentials",
            headers=admin_headers,
            json={
                "project_id": project_id if idx % 2 == 0 else None,
                "name": f"Cred {kind.value}",
                "kind": kind.value,
                "username": username,
                "secret": plaintext,
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["has_secret"] is True
        assert body["kind"] == kind.value
        assert "encrypted_secret" not in body
        assert "secret" not in body
        assert plaintext not in resp.text
        created_ids[kind] = body["id"]

    # Verify DB stores ciphertext != plaintext and decrypts accurately
    ciphertexts: list[str] = []
    async with session_factory() as session:
        for kind, cred_id in created_ids.items():
            db_cred = await session.get(Credential, uuid.UUID(cred_id))
            assert db_cred is not None
            assert db_cred.encrypted_secret != secrets_by_kind[kind]
            assert secrets_by_kind[kind] not in db_cred.encrypted_secret
            assert decrypt_secret(db_cred.encrypted_secret, test_settings) == secrets_by_kind[kind]
            ciphertexts.append(db_cred.encrypted_secret)

    # Viewer can list & filter credentials (metadata only, zero leakage)
    all_resp = await client.get("/api/v1/credentials", headers=viewer_headers)
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 4
    for plaintext in secrets_by_kind.values():
        assert plaintext not in all_resp.text
    for cipher in ciphertexts:
        assert cipher not in all_resp.text
    for item in all_resp.json()["items"]:
        assert item["has_secret"] is True
        assert "encrypted_secret" not in item

    proj_filtered = await client.get(
        f"/api/v1/credentials?project_id={project_id}",
        headers=viewer_headers,
    )
    assert proj_filtered.status_code == 200
    assert proj_filtered.json()["total"] == 2

    global_filtered = await client.get(
        "/api/v1/credentials?global_only=true",
        headers=viewer_headers,
    )
    assert global_filtered.status_code == 200
    assert global_filtered.json()["total"] == 2

    kind_filtered = await client.get(
        "/api/v1/credentials?kind=vault_password",
        headers=viewer_headers,
    )
    assert kind_filtered.status_code == 200
    assert kind_filtered.json()["total"] == 1
    assert kind_filtered.json()["items"][0]["kind"] == "vault_password"

    # GET single credential (Viewer+)
    ssh_key_id = created_ids[CredentialKind.SSH_KEY]
    get_resp = await client.get(f"/api/v1/credentials/{ssh_key_id}", headers=viewer_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["has_secret"] is True
    assert "encrypted_secret" not in get_resp.json()

    # PATCH credential: rotate secret, update username, promote to global (project_id=null)
    rotated_secret = (
        "-----BEGIN OPENSSH PRIVATE KEY-----\nROTATED_KEY_999\n-----END OPENSSH PRIVATE KEY-----"
    )
    async with session_factory() as session:
        before_cred = await session.get(Credential, uuid.UUID(ssh_key_id))
        assert before_cred is not None
        old_ciphertext = before_cred.encrypted_secret

    patch_resp = await client.patch(
        f"/api/v1/credentials/{ssh_key_id}",
        headers=admin_headers,
        json={
            "name": "Cred ssh_key rotated",
            "username": "deploy",
            "project_id": None,
            "secret": rotated_secret,
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["name"] == "Cred ssh_key rotated"
    assert patched["username"] == "deploy"
    assert patched["project_id"] is None
    assert patched["has_secret"] is True
    assert rotated_secret not in patch_resp.text
    assert "encrypted_secret" not in patched

    async with session_factory() as session:
        after_cred = await session.get(Credential, uuid.UUID(ssh_key_id))
        assert after_cred is not None
        assert after_cred.encrypted_secret != old_ciphertext
        assert decrypt_secret(after_cred.encrypted_secret, test_settings) == rotated_secret
        new_ciphertext = after_cred.encrypted_secret

    # DELETE credential
    del_resp = await client.delete(f"/api/v1/credentials/{ssh_key_id}", headers=admin_headers)
    assert del_resp.status_code == 204
    missing = await client.get(f"/api/v1/credentials/{ssh_key_id}", headers=viewer_headers)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == ErrorCode.CREDENTIAL_NOT_FOUND.value

    # Verify audit_logs recorded CRUD events and NEVER leaked plaintext or ciphertext
    async with session_factory() as session:
        audits = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.resource_type == "credential")
                )
            ).all()
        )
    actions = {a.action for a in audits}
    assert {"credential.create", "credential.update", "credential.delete"}.issubset(actions)
    update_audit = next(a for a in audits if a.action == "credential.update")
    assert update_audit.metadata_json is not None
    assert update_audit.metadata_json["secret_rotated"] is True

    all_audit_text = " ".join(str(a.metadata_json) for a in audits)
    for plaintext in [*secrets_by_kind.values(), rotated_secret]:
        assert plaintext not in all_audit_text
    for cipher in [*ciphertexts, new_ciphertext]:
        assert cipher not in all_audit_text


@pytest.mark.anyio
async def test_credentials_rbac_enforcement(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    operator_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Unauthenticated -> 401
    assert (await client.get("/api/v1/credentials")).status_code == 401
    assert (
        await client.post(
            "/api/v1/credentials",
            json={"name": "NoAuth", "kind": "ssh_password", "secret": "x"},
        )
    ).status_code == 401

    # Admin creates one credential
    created = await client.post(
        "/api/v1/credentials",
        headers=admin_headers,
        json={"name": "Admin Cred", "kind": "ssh_password", "secret": "admin-secret"},
    )
    assert created.status_code == 201
    cred_id = created.json()["id"]

    # Operator & Viewer can read metadata, but get 403 AUTH_INSUFFICIENT_ROLE on mutations
    for headers in (operator_headers, viewer_headers):
        assert (await client.get("/api/v1/credentials", headers=headers)).status_code == 200
        assert (
            await client.get(f"/api/v1/credentials/{cred_id}", headers=headers)
        ).status_code == 200

        r_create = await client.post(
            "/api/v1/credentials",
            headers=headers,
            json={"name": "Blocked", "kind": "ssh_password", "secret": "nope"},
        )
        assert r_create.status_code == 403
        assert r_create.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

        r_patch = await client.patch(
            f"/api/v1/credentials/{cred_id}",
            headers=headers,
            json={"name": "Blocked Update"},
        )
        assert r_patch.status_code == 403
        assert r_patch.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

        r_del = await client.delete(f"/api/v1/credentials/{cred_id}", headers=headers)
        assert r_del.status_code == 403
        assert r_del.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value
