"""Async API tests for multi-project CRUD, guarded project files, RBAC, and OpenAPI."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import ErrorCode
from app.db.models import AuditLog, Project
from tests.conftest import SeededUsers, auth_headers_for


@pytest.mark.anyio
async def test_project_crud_lifecycle_and_layout_initialization(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Create project
    create_resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "slug": "prod-eu",
            "name": "Production EU",
            "description": "Primary EU infrastructure",
            "default_inventory": "inventory/hosts.yml",
            "git_remote_url": "git@github.com:org/prod-eu.git",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["slug"] == "prod-eu"
    assert created["name"] == "Production EU"
    assert created["description"] == "Primary EU infrastructure"
    assert created["default_inventory"] == "inventory/hosts.yml"
    assert created["git_remote_url"] == "git@github.com:org/prod-eu.git"
    assert "root_path" not in created
    assert created["layout"] == {
        "root_exists": True,
        "ansible_cfg": True,
        "inventory": True,
        "group_vars": True,
        "host_vars": True,
        "playbooks": True,
        "roles": True,
    }

    project_id = created["id"]
    project_root = Path(test_settings.projects_dir) / "prod-eu"
    assert (project_root / "ansible.cfg").is_file()
    assert (project_root / "inventory" / "hosts.yml").is_file()
    assert (project_root / "group_vars" / "all.yml").is_file()

    # Duplicate slug -> 409 PROJECT_SLUG_CONFLICT
    dup_resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "prod-eu", "name": "Duplicate"},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error_code"] == ErrorCode.PROJECT_SLUG_CONFLICT.value

    # List projects (Viewer+) with search
    list_resp = await client.get(
        "/api/v1/projects?search=prod",
        headers=viewer_headers,
    )
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 1
    assert list_data["items"][0]["id"] == project_id
    assert "root_path" not in list_data["items"][0]

    # Get project detail (Viewer+)
    detail_resp = await client.get(f"/api/v1/projects/{project_id}", headers=viewer_headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["layout"]["ansible_cfg"] is True

    # Missing project -> 404 PROJECT_NOT_FOUND
    missing_resp = await client.get(
        f"/api/v1/projects/{uuid.uuid4()}",
        headers=viewer_headers,
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == ErrorCode.PROJECT_NOT_FOUND.value

    # Update project (Admin) including explicit null clearing
    patch_resp = await client.patch(
        f"/api/v1/projects/{project_id}",
        headers=admin_headers,
        json={
            "name": "Production EU v2",
            "description": None,
            "default_inventory": "inventory/staging.yml",
            "git_remote_url": "https://git.example.com/infra/prod-eu.git",
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["name"] == "Production EU v2"
    assert patched["description"] is None
    assert patched["default_inventory"] == "inventory/staging.yml"
    assert patched["git_remote_url"] == "https://git.example.com/infra/prod-eu.git"

    # Delete project with default delete_files=false preserves files on disk
    del_resp = await client.delete(f"/api/v1/projects/{project_id}", headers=admin_headers)
    assert del_resp.status_code == 204
    assert project_root.is_dir()

    # Create second project and delete with delete_files=true removes directory
    create2 = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "ephemeral-lab", "name": "Ephemeral Lab"},
    )
    assert create2.status_code == 201
    lab_id = create2.json()["id"]
    lab_root = Path(test_settings.projects_dir) / "ephemeral-lab"
    assert lab_root.is_dir()

    del2 = await client.delete(
        f"/api/v1/projects/{lab_id}?delete_files=true",
        headers=admin_headers,
    )
    assert del2.status_code == 204
    assert not lab_root.exists()

    # Verify audit logs recorded
    async with session_factory() as session:
        actions = list(
            (
                await session.scalars(
                    select(AuditLog.action)
                    .where(AuditLog.resource_type == "project")
                    .order_by(AuditLog.created_at.asc())
                )
            ).all()
        )
    assert "project.create" in actions
    assert "project.update" in actions
    assert "project.delete" in actions


@pytest.mark.anyio
async def test_project_validation_and_patch_security_guards(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)

    # Invalid slugs -> 422
    for bad_slug in (".", "..", "../etc", "BadSlug", "-lead", "trail-", "a/b", "a b"):
        resp = await client.post(
            "/api/v1/projects",
            headers=admin_headers,
            json={"slug": bad_slug, "name": "Bad"},
        )
        assert resp.status_code == 422

    # Unsafe git_remote_url values -> 422
    for bad_url in (
        "file:///etc/passwd",
        "--upload-pack=sh",
        "ext::sh -c id",
        "https://example.com/repo with spaces",
        "git@github.com:-evil/repo.git",
    ):
        resp = await client.post(
            "/api/v1/projects",
            headers=admin_headers,
            json={"slug": "git-test", "name": "Git Test", "git_remote_url": bad_url},
        )
        assert resp.status_code == 422

    # Create valid project
    created = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "patch-sec", "name": "Patch Security"},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]
    project_root = Path(test_settings.projects_dir) / "patch-sec"

    # Place symlink inside inventory/ escaping root
    outside_inv = tmp_path / "outside-hosts.yml"
    outside_inv.write_text("all: {}\n", encoding="utf-8")
    (project_root / "inventory" / "escaped.yml").symlink_to(outside_inv)

    # PATCH default_inventory traversal/absolute/symlink/null-byte must be rejected
    for bad_inv, expected_status, expected_code in (
        ("../outside-hosts.yml", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("/etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("inventory/escaped.yml", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("inventory/hosts.yml\x00.txt", 400, ErrorCode.PROJECT_PATH_INVALID.value),
    ):
        resp = await client.patch(
            f"/api/v1/projects/{project_id}",
            headers=admin_headers,
            json={"default_inventory": bad_inv},
        )
        assert resp.status_code == expected_status
        assert resp.json()["error_code"] == expected_code


@pytest.mark.anyio
async def test_project_files_endpoints_and_traversal_attacks(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    operator_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    create_resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "files-demo", "name": "Files Demo"},
    )
    assert create_resp.status_code == 201
    project_id = create_resp.json()["id"]
    project_root = Path(test_settings.projects_dir) / "files-demo"

    # Plant escaping symlinks on disk to simulate attack
    outside_dir = tmp_path / "external-secrets"
    outside_dir.mkdir()
    outside_file = outside_dir / "shadow.txt"
    outside_file.write_text("do-not-read-me", encoding="utf-8")
    (project_root / "playbooks" / "evil_link.yml").symlink_to(outside_file)
    (project_root / "evil_dir").symlink_to(outside_dir)

    # Viewer can list files (symlinks omitted)
    list_resp = await client.get(
        f"/api/v1/projects/{project_id}/files?recursive=true",
        headers=viewer_headers,
    )
    assert list_resp.status_code == 200
    listed_paths = {item["path"] for item in list_resp.json()["items"]}
    assert "ansible.cfg" in listed_paths
    assert "inventory/hosts.yml" in listed_paths
    assert "playbooks/evil_link.yml" not in listed_paths
    assert "evil_dir" not in listed_paths

    # Viewer can read starter file
    read_resp = await client.get(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": "ansible.cfg"},
        headers=viewer_headers,
    )
    assert read_resp.status_code == 200
    assert "inventory = inventory/hosts.yml" in read_resp.json()["content"]

    # Operator can write & update a playbook file
    playbook_content = (
        "---\n- name: Ping all\n  hosts: all\n  tasks:\n    - ansible.builtin.ping:\n"
    )
    put_resp = await client.put(
        f"/api/v1/projects/{project_id}/files/content",
        headers=operator_headers,
        json={"path": "playbooks/site.yml", "content": playbook_content},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["created"] is True
    assert put_resp.json()["path"] == "playbooks/site.yml"

    # Second write reports created=False
    put_resp2 = await client.put(
        f"/api/v1/projects/{project_id}/files/content",
        headers=operator_headers,
        json={"path": "playbooks/site.yml", "content": playbook_content + "# updated\n"},
    )
    assert put_resp2.status_code == 200
    assert put_resp2.json()["created"] is False

    # Viewer cannot write or delete files (403 AUTH_INSUFFICIENT_ROLE)
    viewer_put = await client.put(
        f"/api/v1/projects/{project_id}/files/content",
        headers=viewer_headers,
        json={"path": "playbooks/viewer.yml", "content": "---\n"},
    )
    assert viewer_put.status_code == 403
    assert viewer_put.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

    viewer_del = await client.delete(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": "playbooks/site.yml"},
        headers=viewer_headers,
    )
    assert viewer_del.status_code == 403
    assert viewer_del.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

    # Security attacks via API: ../, /etc/passwd, null byte, file symlink, directory symlink
    attack_cases = [
        ("../outside.txt", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("playbooks/../../etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("/etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("playbooks/site.yml\x00.txt", 400, ErrorCode.PROJECT_PATH_INVALID.value),
        ("playbooks/evil_link.yml", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("evil_dir/shadow.txt", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
    ]
    for attack_path, expected_status, expected_code in attack_cases:
        r_read = await client.get(
            f"/api/v1/projects/{project_id}/files/content",
            params={"path": attack_path},
            headers=viewer_headers,
        )
        assert r_read.status_code == expected_status
        assert r_read.json()["error_code"] == expected_code

        r_write = await client.put(
            f"/api/v1/projects/{project_id}/files/content",
            headers=operator_headers,
            json={"path": attack_path, "content": "pwned"},
        )
        assert r_write.status_code == expected_status
        assert r_write.json()["error_code"] == expected_code

        r_del = await client.delete(
            f"/api/v1/projects/{project_id}/files/content",
            params={"path": attack_path},
            headers=operator_headers,
        )
        assert r_del.status_code == expected_status
        assert r_del.json()["error_code"] == expected_code

    # Listing symlinked directory directly is rejected
    r_list_sym = await client.get(
        f"/api/v1/projects/{project_id}/files",
        params={"path": "evil_dir"},
        headers=viewer_headers,
    )
    assert r_list_sym.status_code == 403
    assert r_list_sym.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value

    # Operator can delete regular file
    del_resp = await client.delete(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": "playbooks/site.yml"},
        headers=operator_headers,
    )
    assert del_resp.status_code == 204
    assert not (project_root / "playbooks" / "site.yml").exists()

    # Audit log for file write never stores file content
    async with session_factory() as session:
        file_audits = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.resource_type == "project_file")
                )
            ).all()
        )
    assert any(a.action == "project_file.write" for a in file_audits)
    assert any(a.action == "project_file.delete" for a in file_audits)
    for entry in file_audits:
        assert "ansible.builtin.ping" not in str(entry.metadata_json)


@pytest.mark.anyio
async def test_projects_rbac_pat_and_delete_symlink_guard(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    operator_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Unauthenticated -> 401
    assert (await client.get("/api/v1/projects")).status_code == 401
    assert (
        await client.post("/api/v1/projects", json={"slug": "unauth", "name": "Unauth"})
    ).status_code == 401

    # Operator & Viewer cannot create projects
    for headers in (operator_headers, viewer_headers):
        resp = await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"slug": "forbidden-proj", "name": "Forbidden"},
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

    # Admin PAT can create project
    pat_resp = await client.post(
        "/api/v1/tokens",
        headers=admin_headers,
        json={"name": "ci-project-token"},
    )
    assert pat_resp.status_code == 201
    pat_headers = {"Authorization": f"Bearer {pat_resp.json()['token']}"}

    created = await client.post(
        "/api/v1/projects",
        headers=pat_headers,
        json={"slug": "pat-project", "name": "PAT Project"},
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    # Operator & Viewer cannot PATCH or DELETE project
    for headers in (operator_headers, viewer_headers):
        assert (
            await client.patch(
                f"/api/v1/projects/{project_id}",
                headers=headers,
                json={"name": "Nope"},
            )
        ).status_code == 403
        assert (
            await client.delete(f"/api/v1/projects/{project_id}", headers=headers)
        ).status_code == 403

    # If project root on disk is swapped to a symlink outside projects_dir, delete_files=true aborts
    outside = tmp_path / "protected-outside"
    outside.mkdir()
    (outside / "important.txt").write_text("safe", encoding="utf-8")

    async with session_factory() as session:
        proj = await session.get(Project, uuid.UUID(project_id))
        assert proj is not None
        proj.root_path = str(outside)
        await session.commit()

    blocked_del = await client.delete(
        f"/api/v1/projects/{project_id}?delete_files=true",
        headers=admin_headers,
    )
    assert blocked_del.status_code == 403
    assert blocked_del.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert (outside / "important.txt").exists()


@pytest.mark.anyio
async def test_project_file_long_nested_path_audit_resource_id_within_varchar_limit(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    operator_headers = auth_headers_for(seeded_users.operator, test_settings)

    create_resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"slug": "long-path-audit", "name": "Long Path Audit"},
    )
    assert create_resp.status_code == 201
    project_id = create_resp.json()["id"]

    long_path = (
        "roles/application_tier_webserver_configuration/tasks/subtasks/"
        "configure_tls_certificates_and_virtual_hosts.yml"
    )
    assert len(long_path) > 100

    put_resp = await client.put(
        f"/api/v1/projects/{project_id}/files/content",
        headers=operator_headers,
        json={
            "path": long_path,
            "content": "---\n- name: Configure TLS\n  ansible.builtin.debug:\n",
        },
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["created"] is True
    assert put_resp.json()["path"] == long_path

    del_resp = await client.delete(
        f"/api/v1/projects/{project_id}/files/content",
        params={"path": long_path},
        headers=operator_headers,
    )
    assert del_resp.status_code == 204

    async with session_factory() as session:
        file_audits = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.resource_type == "project_file")
                )
            ).all()
        )

    matching = [
        entry
        for entry in file_audits
        if entry.metadata_json and entry.metadata_json.get("path") == long_path
    ]
    assert {entry.action for entry in matching} == {
        "project_file.write",
        "project_file.delete",
    }
    for entry in matching:
        assert entry.resource_id is not None
        assert len(entry.resource_id) <= 128
        assert entry.resource_id == project_id


@pytest.mark.anyio
async def test_openapi_schema_exposes_projects_files_and_credentials_routes(
    client: AsyncClient,
) -> None:
    resp = await client.get("/api/v1/openapi.json")
    assert resp.status_code == 200
    spec = resp.json()
    assert spec["openapi"].startswith("3.1")
    paths = spec["paths"]
    assert "/api/v1/projects" in paths
    assert "/api/v1/projects/{project_id}" in paths
    assert "/api/v1/projects/{project_id}/files" in paths
    assert "/api/v1/projects/{project_id}/files/content" in paths
    assert "/api/v1/credentials" in paths
    assert "/api/v1/credentials/{credential_id}" in paths
