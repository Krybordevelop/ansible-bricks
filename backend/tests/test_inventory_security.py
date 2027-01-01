"""Security, RBAC, symlink-escape, identifier validation, and audit tests for inventory."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.db.models import AuditLog
from app.services.inventory import validate_group_name, validate_host_name
from app.services.project_files import DEFAULT_MAX_WALK_DEPTH, assert_no_symlinks_in_tree
from tests.conftest import SeededUsers, auth_headers_for


async def _create_seeded_inventory_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    *,
    slug: str = "inv-sec",
) -> tuple[str, Path]:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": f"Security Project {slug}",
            "default_inventory": "inventory/hosts.yml",
        },
    )
    assert resp.status_code == 201
    project_id = resp.json()["id"]
    project_root = Path(test_settings.projects_dir) / slug
    (project_root / "inventory" / "hosts.yml").write_text(
        """---
all:
  children:
    web:
      hosts:
        web01:
          ansible_host: 10.0.0.1
""",
        encoding="utf-8",
    )
    (project_root / "group_vars" / "web.yml").write_text("---\nport: 80\n", encoding="utf-8")
    (project_root / "host_vars" / "web01.yml").write_text("---\ntls: true\n", encoding="utf-8")
    return project_id, project_root


@pytest.mark.anyio
async def test_inventory_path_traversal_and_invalid_identifiers_rejected(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, _ = await _create_seeded_inventory_project(client, seeded_users, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    # Path traversal via inventory_path query param
    for bad_path, expected_status, expected_code in (
        ("../../etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("/etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("inventory/../../etc/hosts", 403, ErrorCode.PROJECT_PATH_TRAVERSAL.value),
        ("inventory\\hosts.yml", 400, ErrorCode.PROJECT_PATH_INVALID.value),
    ):
        resp = await client.get(
            f"/api/v1/projects/{project_id}/inventory",
            params={"inventory_path": bad_path},
            headers=op_headers,
        )
        assert resp.status_code == expected_status, f"Failed for {bad_path}: {resp.text}"
        assert resp.json()["error_code"] == expected_code

    # Invalid identifiers in single-segment path params -> 400 INVENTORY_INVALID_IDENTIFIER
    bad_path_identifiers = [
        "-oProxyCommand",
        "a..b",
        "_meta",
        ".hidden",
        "trailing.",
        "foo:bar",
        "foo\\bar",
        "has space",
    ]
    for bad in bad_path_identifiers:
        r_host = await client.get(
            f"/api/v1/projects/{project_id}/inventory/hosts/{bad}/vars",
            headers=op_headers,
        )
        assert r_host.status_code == 400, f"Host vars accepted {bad}: {r_host.status_code}"
        assert r_host.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

        r_grp = await client.get(
            f"/api/v1/projects/{project_id}/inventory/groups/{bad}/vars",
            headers=op_headers,
        )
        assert r_grp.status_code == 400, f"Group vars accepted {bad}: {r_grp.status_code}"
        assert r_grp.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

        r_gv = await client.get(
            f"/api/v1/projects/{project_id}/inventory/group-vars/{bad}",
            headers=op_headers,
        )
        assert r_gv.status_code == 400, f"group-vars accepted {bad}: {r_gv.status_code}"
        assert r_gv.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

        r_hv = await client.get(
            f"/api/v1/projects/{project_id}/inventory/host-vars/{bad}",
            headers=op_headers,
        )
        assert r_hv.status_code == 400, f"host-vars accepted {bad}: {r_hv.status_code}"
        assert r_hv.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

    # Slash-bearing traversal identifiers in query params and service validators
    for bad_slash in ("../evil", "foo/bar", "foo\\bar", "bad\x00name", "-oProxyCommand"):
        with pytest.raises(AppError) as grp_exc:
            validate_group_name(bad_slash)
        assert grp_exc.value.status_code == 400
        assert grp_exc.value.error_code == ErrorCode.INVENTORY_INVALID_IDENTIFIER

        with pytest.raises(AppError) as host_exc:
            validate_host_name(bad_slash)
        assert host_exc.value.status_code == 400
        assert host_exc.value.error_code == ErrorCode.INVENTORY_INVALID_IDENTIFIER

    # Invalid group query parameter on DELETE /hosts/{host}?group=...
    for bad_q in ("../evil", "foo/bar", "-oProxyCommand", "_meta"):
        bad_del_q = await client.delete(
            f"/api/v1/projects/{project_id}/inventory/hosts/web01",
            params={"group": bad_q},
            headers=op_headers,
        )
        assert bad_del_q.status_code == 400
        assert bad_del_q.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

    # Encoded slash in URL path is rejected by router/validator (never succeeds)
    for encoded_slash in ("..%2Fevil", "foo%2Fbar"):
        r_enc = await client.get(
            f"/api/v1/projects/{project_id}/inventory/hosts/{encoded_slash}/vars",
            headers=op_headers,
        )
        assert r_enc.status_code in (400, 404)

    # Invalid identifiers in JSON body -> 422 VALIDATION_ERROR
    for bad_body_name in ("../evil", "-oProxyCommand", "foo/bar", "foo\\bar", "a..b", "_meta"):
        r_body_grp = await client.post(
            f"/api/v1/projects/{project_id}/inventory/groups",
            headers=op_headers,
            json={"name": bad_body_name},
        )
        assert r_body_grp.status_code == 422
        assert r_body_grp.json()["error_code"] == ErrorCode.VALIDATION_ERROR.value

        r_body_host = await client.post(
            f"/api/v1/projects/{project_id}/inventory/hosts",
            headers=op_headers,
            json={"name": bad_body_name, "group": "web"},
        )
        assert r_body_host.status_code == 422
        assert r_body_host.json()["error_code"] == ErrorCode.VALIDATION_ERROR.value


@pytest.mark.anyio
async def test_symlink_escapes_blocked_across_inventory_and_vars(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    project_id, project_root = await _create_seeded_inventory_project(
        client,
        seeded_users,
        test_settings,
        slug="inv-symlink",
    )
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    outside_secret = tmp_path / "outside_secret.yml"
    outside_secret.write_text("---\nleaked: secret_value\n", encoding="utf-8")

    # 1. Symlinked inventory file
    symlink_inv = project_root / "inventory" / "escape.yml"
    symlink_inv.symlink_to(outside_secret)
    resp_inv = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/escape.yml"},
        headers=op_headers,
    )
    assert resp_inv.status_code == 403
    assert resp_inv.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    symlink_inv.unlink()

    # 2. Symlink in group_vars/ blocks both vars CRUD and ansible-inventory execution
    symlink_gv = project_root / "group_vars" / "evil.yml"
    symlink_gv.symlink_to(outside_secret)

    for method, url, payload in (
        ("GET", f"/api/v1/projects/{project_id}/inventory", None),
        ("GET", f"/api/v1/projects/{project_id}/inventory/hosts/web01/vars", None),
        ("GET", f"/api/v1/projects/{project_id}/inventory/group-vars/evil", None),
        ("PUT", f"/api/v1/projects/{project_id}/inventory/group-vars/evil", {"vars": {"a": 1}}),
        ("DELETE", f"/api/v1/projects/{project_id}/inventory/group-vars/evil", None),
    ):
        resp = await client.request(method, url, headers=op_headers, json=payload)
        assert resp.status_code == 403, f"Symlink not blocked on {method} {url}: {resp.text}"
        assert resp.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    symlink_gv.unlink()

    # 3. Symlink nested inside directory-based group_vars/dirgrp/
    dirgrp = project_root / "group_vars" / "dirgrp"
    dirgrp.mkdir(parents=True)
    (dirgrp / "01_escape.yml").symlink_to(outside_secret)
    resp_dir = await client.get(
        f"/api/v1/projects/{project_id}/inventory/group-vars/dirgrp",
        headers=op_headers,
    )
    assert resp_dir.status_code == 403
    assert resp_dir.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    (dirgrp / "01_escape.yml").unlink()
    dirgrp.rmdir()

    # 4. Symlink in host_vars/
    symlink_hv = project_root / "host_vars" / "evilhost.yml"
    symlink_hv.symlink_to(outside_secret)
    resp_hv = await client.get(
        f"/api/v1/projects/{project_id}/inventory/host-vars/evilhost",
        headers=op_headers,
    )
    assert resp_hv.status_code == 403
    assert resp_hv.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value


@pytest.mark.anyio
async def test_inventory_rbac_and_sanitized_audit_logs(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id, _ = await _create_seeded_inventory_project(
        client,
        seeded_users,
        test_settings,
        slug="inv-rbac",
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    read_urls = [
        f"/api/v1/projects/{project_id}/inventory",
        f"/api/v1/projects/{project_id}/inventory/hosts/web01/vars",
        f"/api/v1/projects/{project_id}/inventory/groups/web/vars",
        f"/api/v1/projects/{project_id}/inventory/group-vars/web",
        f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
    ]
    mutating_calls: list[tuple[str, str, dict[str, object] | None]] = [
        ("POST", f"/api/v1/projects/{project_id}/inventory/groups", {"name": "api"}),
        ("DELETE", f"/api/v1/projects/{project_id}/inventory/groups/web", None),
        (
            "POST",
            f"/api/v1/projects/{project_id}/inventory/hosts",
            {"name": "api01", "group": "web"},
        ),
        ("DELETE", f"/api/v1/projects/{project_id}/inventory/hosts/web01", None),
        (
            "PUT",
            f"/api/v1/projects/{project_id}/inventory/group-vars/web",
            {"vars": {"port": 8080}},
        ),
        ("DELETE", f"/api/v1/projects/{project_id}/inventory/group-vars/web", None),
        (
            "PUT",
            f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
            {"vars": {"tls": False}},
        ),
        ("DELETE", f"/api/v1/projects/{project_id}/inventory/host-vars/web01", None),
    ]

    # 1. Unauthenticated -> 401 AUTH_TOKEN_MISSING on all endpoints
    for url in read_urls:
        r = await client.get(url)
        assert r.status_code == 401
        assert r.json()["error_code"] == ErrorCode.AUTH_TOKEN_MISSING.value
    for method, url, payload in mutating_calls:
        r = await client.request(method, url, json=payload)
        assert r.status_code == 401
        assert r.json()["error_code"] == ErrorCode.AUTH_TOKEN_MISSING.value

    # 2. Viewer -> 200 on all GETs, 403 AUTH_INSUFFICIENT_ROLE on all mutations
    for url in read_urls:
        r = await client.get(url, headers=viewer_headers)
        assert r.status_code == 200, f"Viewer blocked on GET {url}: {r.text}"
    for method, url, payload in mutating_calls:
        r = await client.request(method, url, headers=viewer_headers, json=payload)
        assert r.status_code == 403, f"Viewer allowed on {method} {url}: {r.status_code}"
        assert r.json()["error_code"] == ErrorCode.AUTH_INSUFFICIENT_ROLE.value

    # 3. Unknown project_id -> 404 PROJECT_NOT_FOUND
    unknown_resp = await client.get(
        f"/api/v1/projects/{uuid.uuid4()}/inventory",
        headers=viewer_headers,
    )
    assert unknown_resp.status_code == 404
    assert unknown_resp.json()["error_code"] == ErrorCode.PROJECT_NOT_FOUND.value

    # 4. Operator mutations succeed and audit_logs record var_keys ONLY (never secret values!)
    secret_marker = "SuperSecretInventoryValue_DoNotLog_998877!"

    assert (
        await client.post(
            f"/api/v1/projects/{project_id}/inventory/groups",
            headers=op_headers,
            json={"name": "api", "vars": {"api_secret": secret_marker}},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/projects/{project_id}/inventory/hosts",
            headers=op_headers,
            json={"name": "api01", "group": "api", "vars": {"db_pass": secret_marker}},
        )
    ).status_code == 200
    assert (
        await client.put(
            f"/api/v1/projects/{project_id}/inventory/group-vars/api",
            headers=op_headers,
            json={"vars": {"token_secret": secret_marker}},
        )
    ).status_code == 200
    assert (
        await client.put(
            f"/api/v1/projects/{project_id}/inventory/host-vars/api01",
            headers=op_headers,
            json={"vars": {"host_secret": secret_marker}},
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/v1/projects/{project_id}/inventory/host-vars/api01",
            headers=op_headers,
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/projects/{project_id}/inventory/group-vars/api",
            headers=op_headers,
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/projects/{project_id}/inventory/hosts/api01",
            headers=op_headers,
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/projects/{project_id}/inventory/groups/api",
            headers=op_headers,
        )
    ).status_code == 204

    async with session_factory() as session:
        logs = list(
            (
                await session.scalars(select(AuditLog).where(AuditLog.action.like("inventory.%")))
            ).all()
        )

    actions = {entry.action for entry in logs}
    assert actions == {
        "inventory.group.upsert",
        "inventory.group.delete",
        "inventory.host.upsert",
        "inventory.host.delete",
        "inventory.group_vars.write",
        "inventory.group_vars.delete",
        "inventory.host_vars.write",
        "inventory.host_vars.delete",
    }

    for entry in logs:
        serialized = json.dumps(entry.metadata_json)
        assert secret_marker not in serialized
        if entry.action.endswith((".upsert", ".write")):
            assert entry.metadata_json is not None
            assert isinstance(entry.metadata_json.get("var_keys"), list)
            assert len(entry.metadata_json["var_keys"]) == 1


@pytest.mark.anyio
async def test_inventory_traversal_group_and_host_names_blocked_yaml_ini_and_dir(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    """SEC-001: Block host/group path traversal before ansible-inventory loads host_group_vars."""
    project_id, project_root = await _create_seeded_inventory_project(
        client,
        seeded_users,
        test_settings,
        slug="inv-trav-names",
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Secret YAML file outside project_root (sibling under projects_dir)
    secret_marker = "TOP_SECRET_OTHER_PROJECT_LEAK_12345"
    outside_secret = Path(test_settings.projects_dir) / "other_project_secret.yml"
    outside_secret.write_text(f"---\nleaked_secret: {secret_marker}\n", encoding="utf-8")

    # 1. YAML inventory with traversal group name
    (project_root / "inventory" / "trav_group.yml").write_text(
        """---
all:
  children:
    "../../other_project_secret":
      hosts:
        victim: {}
""",
        encoding="utf-8",
    )
    r_yaml_grp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/trav_group.yml"},
        headers=viewer_headers,
    )
    assert r_yaml_grp.status_code == 403
    assert r_yaml_grp.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_yaml_grp.text

    # Also blocked on effective vars endpoints
    r_eff = await client.get(
        f"/api/v1/projects/{project_id}/inventory/hosts/victim/vars",
        params={"inventory_path": "inventory/trav_group.yml"},
        headers=viewer_headers,
    )
    assert r_eff.status_code == 403
    assert r_eff.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_eff.text

    # 2. YAML inventory with traversal host name
    (project_root / "inventory" / "trav_host.yml").write_text(
        """---
all:
  hosts:
    "../../other_project_secret": {}
""",
        encoding="utf-8",
    )
    r_yaml_host = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/trav_host.yml"},
        headers=viewer_headers,
    )
    assert r_yaml_host.status_code == 403
    assert r_yaml_host.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_yaml_host.text

    # 3. INI inventory with traversal group name
    (project_root / "inventory" / "trav_group.ini").write_text(
        "[../../other_project_secret]\nvictim\n",
        encoding="utf-8",
    )
    r_ini_grp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/trav_group.ini"},
        headers=viewer_headers,
    )
    assert r_ini_grp.status_code == 403
    assert r_ini_grp.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_ini_grp.text

    # 4. INI inventory with traversal host name
    (project_root / "inventory" / "trav_host.ini").write_text(
        "[web]\n../../other_project_secret\n",
        encoding="utf-8",
    )
    r_ini_host = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/trav_host.ini"},
        headers=viewer_headers,
    )
    assert r_ini_host.status_code == 403
    assert r_ini_host.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_ini_host.text

    # 5. Directory inventory containing traversal group name
    dir_inv = project_root / "inventory" / "dir_trav"
    dir_inv.mkdir(parents=True)
    (dir_inv / "01_hosts.ini").write_text(
        "[../../other_project_secret]\nvictim\n",
        encoding="utf-8",
    )
    r_dir_inv = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/dir_trav"},
        headers=viewer_headers,
    )
    assert r_dir_inv.status_code == 403
    assert r_dir_inv.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
    assert secret_marker not in r_dir_inv.text

    # 6. Non-traversal invalid group/host identifiers -> 400 INVENTORY_INVALID_IDENTIFIER
    (project_root / "inventory" / "invalid_ident.yml").write_text(
        """---
all:
  children:
    "-oProxyCommand":
      hosts:
        ok01: {}
""",
        encoding="utf-8",
    )
    r_bad_grp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/invalid_ident.yml"},
        headers=viewer_headers,
    )
    assert r_bad_grp.status_code == 400
    assert r_bad_grp.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value

    (project_root / "inventory" / "invalid_host.ini").write_text(
        "[web]\n-badhost\n",
        encoding="utf-8",
    )
    r_bad_host = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/invalid_host.ini"},
        headers=viewer_headers,
    )
    assert r_bad_host.status_code == 400
    assert r_bad_host.json()["error_code"] == ErrorCode.INVENTORY_INVALID_IDENTIFIER.value


@pytest.mark.anyio
async def test_deep_nested_directory_and_symlink_bypass_fail_closed(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    """SEC-002: assert_no_symlinks_in_tree must fail closed when directory depth > max_depth."""
    project_id, project_root = await _create_seeded_inventory_project(
        client,
        seeded_users,
        test_settings,
        slug="inv-deep-tree",
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Remove starter group_vars/all.yml so group_vars/all/ can be a directory
    starter_all = project_root / "group_vars" / "all.yml"
    if starter_all.exists():
        starter_all.unlink()

    outside_secret = tmp_path / "deep_outside_secret.yml"
    secret_marker = "DEEP_NESTED_SYMLINK_SECRET_999"
    outside_secret.write_text(f"---\ndeep_leak: {secret_marker}\n", encoding="utf-8")

    # Build nesting deeper than DEFAULT_MAX_WALK_DEPTH (depth 34)
    deep_dir = project_root / "group_vars" / "all"
    for idx in range(DEFAULT_MAX_WALK_DEPTH + 2):
        deep_dir = deep_dir / f"d{idx}"
    deep_dir.mkdir(parents=True)

    # First verify fail-closed even WITHOUT a symlink present
    with pytest.raises(AppError) as exc_no_link:
        assert_no_symlinks_in_tree(project_root, "group_vars")
    assert exc_no_link.value.status_code == 403
    assert exc_no_link.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Now place symlink at depth > DEFAULT_MAX_WALK_DEPTH and verify all endpoints reject it
    (deep_dir / "escape.yml").symlink_to(outside_secret)

    for url in (
        f"/api/v1/projects/{project_id}/inventory",
        f"/api/v1/projects/{project_id}/inventory/hosts/web01/vars",
        f"/api/v1/projects/{project_id}/inventory/group-vars/all",
    ):
        resp = await client.get(url, headers=viewer_headers)
        assert resp.status_code == 403, f"Deep symlink not blocked on {url}: {resp.text}"
        assert resp.json()["error_code"] == ErrorCode.PROJECT_PATH_TRAVERSAL.value
        assert secret_marker not in resp.text
