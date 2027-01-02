"""Async API, YAML resilience, symlink escape, and RBAC tests for Local Roles discovery."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.core.config import Settings
from tests.conftest import SeededUsers, auth_headers_for

pytestmark = pytest.mark.anyio


async def _create_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    slug: str = "roles-demo",
) -> tuple[str, Path]:
    resp = await client.post(
        "/api/v1/projects",
        json={"slug": slug, "name": f"Project {slug}"},
        headers=auth_headers_for(seeded_users.admin, test_settings),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"], Path(test_settings.projects_dir) / slug


async def test_discover_local_roles_full_metadata_and_defaults(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(client, seeded_users, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Empty roles directory returns empty list
    empty_resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json() == {"roles": [], "total": 0}

    # Populate a complete 'nginx' role
    nginx_dir = project_root / "roles" / "nginx"
    for subdir in ("tasks", "defaults", "handlers", "templates", "vars", "meta"):
        (nginx_dir / subdir).mkdir(parents=True, exist_ok=True)
    (nginx_dir / "meta" / "main.yml").write_text(
        "---\ngalaxy_info:\n  author: ops\n  description: Installs and configures Nginx\n",
        encoding="utf-8",
    )
    (nginx_dir / "defaults" / "main.yml").write_text(
        "---\nnginx_port: 80\nnginx_worker_processes: auto\nnginx_tls_enabled: false\n",
        encoding="utf-8",
    )
    (nginx_dir / "tasks" / "main.yml").write_text("---\n- name: noop\n  debug:\n    msg: hi\n")

    # Populate a minimal 'postgres' role using .yaml extension
    pg_dir = project_root / "roles" / "postgres"
    (pg_dir / "tasks").mkdir(parents=True)
    (pg_dir / "defaults").mkdir(parents=True)
    (pg_dir / "meta").mkdir(parents=True)
    (pg_dir / "meta" / "main.yaml").write_text(
        "---\ndescription: PostgreSQL server role\n",
        encoding="utf-8",
    )
    (pg_dir / "defaults" / "main.yaml").write_text(
        "---\npg_version: 16\npg_listen_addresses: '*'\n",
        encoding="utf-8",
    )

    # Non-directory file under roles/ should be ignored
    (project_root / "roles" / "requirements.yml").write_text("---\nroles: []\n", encoding="utf-8")

    resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    roles_by_name = {role["name"]: role for role in body["roles"]}
    assert set(roles_by_name.keys()) == {"nginx", "postgres"}

    nginx = roles_by_name["nginx"]
    assert nginx["path"] == "roles/nginx"
    assert nginx["description"] == "Installs and configures Nginx"
    assert nginx["has_tasks"] is True
    assert nginx["has_defaults"] is True
    assert nginx["has_handlers"] is True
    assert nginx["has_templates"] is True
    assert nginx["has_vars"] is True
    assert nginx["has_meta"] is True
    assert nginx["default_var_keys"] == [
        "nginx_port",
        "nginx_tls_enabled",
        "nginx_worker_processes",
    ]

    pg = roles_by_name["postgres"]
    assert pg["path"] == "roles/postgres"
    assert pg["description"] == "PostgreSQL server role"
    assert pg["has_tasks"] is True
    assert pg["has_defaults"] is True
    assert pg["has_handlers"] is False
    assert pg["has_templates"] is False
    assert pg["has_vars"] is False
    assert pg["has_meta"] is True
    assert pg["default_var_keys"] == ["pg_listen_addresses", "pg_version"]


async def test_roles_invalid_yaml_and_unsafe_tag_resilience(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(
        client, seeded_users, test_settings, slug="roles-broken"
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    broken = project_root / "roles" / "broken_role"
    (broken / "meta").mkdir(parents=True)
    (broken / "defaults").mkdir(parents=True)
    (broken / "meta" / "main.yml").write_text(
        '---\ngalaxy_info:\n  description: !!python/object/apply:os.system ["id"]\n',
        encoding="utf-8",
    )
    (broken / "defaults" / "main.yml").write_text(
        "---\nnot_valid: [unclosed\n",
        encoding="utf-8",
    )

    resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    role = body["roles"][0]
    assert role["name"] == "broken_role"
    assert role["has_meta"] is True
    assert role["has_defaults"] is True
    assert role["description"] is None
    assert role["default_var_keys"] == []

    # Deeply nested YAML (>=500 levels) in role meta/defaults must not crash GET /roles
    deep_role = project_root / "roles" / "deep_role"
    (deep_role / "meta").mkdir(parents=True)
    (deep_role / "defaults").mkdir(parents=True)
    (deep_role / "meta" / "main.yml").write_text("[" * 500 + "]" * 500, encoding="utf-8")
    (deep_role / "defaults" / "main.yml").write_text(
        "".join("  " * i + f"k{i}:\n" for i in range(500)) + "  " * 500 + "1\n",
        encoding="utf-8",
    )

    deep_resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert deep_resp.status_code == 200, deep_resp.text
    roles_by_name = {item["name"]: item for item in deep_resp.json()["roles"]}
    assert roles_by_name["deep_role"]["has_meta"] is True
    assert roles_by_name["deep_role"]["has_defaults"] is True
    assert roles_by_name["deep_role"]["description"] is None
    assert roles_by_name["deep_role"]["default_var_keys"] == []


async def test_roles_symlink_escape_guards(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    project_id, project_root = await _create_project(
        client, seeded_users, test_settings, slug="roles-sym"
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # 1. Outside role directory linked into roles/ -> must be skipped
    outside_role = tmp_path / "outside_role"
    (outside_role / "defaults").mkdir(parents=True)
    (outside_role / "defaults" / "main.yml").write_text(
        "---\nleaked_secret_key: topsecret\n",
        encoding="utf-8",
    )
    (project_root / "roles" / "escaped_role").symlink_to(outside_role)

    # 2. Real role with symlinked defaults/ dir and symlinked meta/main.yml
    guarded_role = project_root / "roles" / "guarded"
    (guarded_role / "tasks").mkdir(parents=True)
    (guarded_role / "meta").mkdir(parents=True)
    outside_meta = tmp_path / "outside_meta.yml"
    outside_meta.write_text(
        "---\ngalaxy_info:\n  description: LEAKED OUTSIDE DESCRIPTION\n",
        encoding="utf-8",
    )
    (guarded_role / "meta" / "main.yml").symlink_to(outside_meta)
    (guarded_role / "defaults").symlink_to(outside_role / "defaults")

    resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    role = body["roles"][0]
    assert role["name"] == "guarded"
    assert role["has_tasks"] is True
    assert role["has_defaults"] is False
    assert role["default_var_keys"] == []
    assert role["description"] is None

    # 3. Symlink replacing the roles/ directory itself -> 403 PROJECT_PATH_TRAVERSAL
    roles_dir = project_root / "roles"
    shutil.rmtree(roles_dir)
    roles_dir.symlink_to(outside_role)

    sym_root_resp = await client.get(
        f"/api/v1/projects/{project_id}/roles",
        headers=viewer_headers,
    )
    assert sym_root_resp.status_code == 403
    assert sym_root_resp.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"


async def test_roles_rbac_and_missing_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, _ = await _create_project(client, seeded_users, test_settings, slug="roles-rbac")

    assert (await client.get(f"/api/v1/projects/{project_id}/roles")).status_code == 401

    for user in (seeded_users.viewer, seeded_users.operator, seeded_users.admin):
        resp = await client.get(
            f"/api/v1/projects/{project_id}/roles",
            headers=auth_headers_for(user, test_settings),
        )
        assert resp.status_code == 200

    missing_resp = await client.get(
        f"/api/v1/projects/{uuid.uuid4()}/roles",
        headers=auth_headers_for(seeded_users.viewer, test_settings),
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == "PROJECT_NOT_FOUND"
