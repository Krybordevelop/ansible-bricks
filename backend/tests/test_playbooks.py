"""Async API, validation, RBAC, audit, and security tests for Playbook endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.models import AuditLog
from tests.conftest import SeededUsers, auth_headers_for

pytestmark = pytest.mark.anyio


async def _create_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    slug: str = "pb-demo",
) -> tuple[str, Path]:
    resp = await client.post(
        "/api/v1/projects",
        json={"slug": slug, "name": f"Project {slug}"},
        headers=auth_headers_for(seeded_users.admin, test_settings),
    )
    assert resp.status_code == 201, resp.text
    project_id = resp.json()["id"]
    return project_id, Path(test_settings.projects_dir) / slug


async def test_playbook_crud_list_and_audit_flow(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id, project_root = await _create_project(client, seeded_users, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Empty initial list
    empty_resp = await client.get(
        f"/api/v1/projects/{project_id}/playbooks",
        headers=viewer_headers,
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json() == {"items": [], "total": 0}

    # Create with bare name (auto-appends .yml + generates starter YAML)
    create_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "site-setup"},
        headers=op_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert created["path"] == "playbooks/site-setup.yml"
    assert created["name"] == "site-setup.yml"
    assert created["validation"]["valid"] is True
    assert created["validation"]["plays_count"] == 1
    assert created["validation"]["play_names"] == ["Site Setup"]
    assert "ansible.builtin.debug" in created["content"]

    # Duplicate creation atomically rejected with 409 PLAYBOOK_ALREADY_EXISTS
    dup_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "site-setup"},
        headers=op_headers,
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error_code"] == "PLAYBOOK_ALREADY_EXISTS"

    # Create nested .yaml playbook with custom content
    custom_yaml = (
        "---\n"
        "- name: Deploy Web\n"
        "  hosts: webservers\n"
        "  vars:\n"
        "    app_port: 8080\n"
        "  tasks:\n"
        "    - name: Ensure nginx installed\n"
        "      ansible.builtin.apt:\n"
        "        name: nginx\n"
        "        state: present\n"
    )
    nested_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"path": "deploy/web.yaml", "content": custom_yaml},
        headers=op_headers,
    )
    assert nested_resp.status_code == 201, nested_resp.text
    assert nested_resp.json()["path"] == "playbooks/deploy/web.yaml"
    assert nested_resp.json()["validation"]["valid"] is True
    assert nested_resp.json()["validation"]["play_names"] == ["Deploy Web"]

    # Drop an invalid YAML file and a non-YAML file directly under playbooks/
    (project_root / "playbooks" / "broken.yml").write_text(
        "- name: Broken\n  hosts: [unclosed\n",
        encoding="utf-8",
    )
    (project_root / "playbooks" / "README.md").write_text("# ignored\n", encoding="utf-8")

    # List must return all 3 .yml/.yaml files recursively, ignore README.md,
    # and report broken.yml as valid=false without failing the list endpoint.
    list_resp = await client.get(
        f"/api/v1/projects/{project_id}/playbooks",
        headers=viewer_headers,
    )
    assert list_resp.status_code == 200
    listing = list_resp.json()
    assert listing["total"] == 3
    by_path = {item["path"]: item for item in listing["items"]}
    assert set(by_path.keys()) == {
        "playbooks/broken.yml",
        "playbooks/deploy/web.yaml",
        "playbooks/site-setup.yml",
    }
    assert by_path["playbooks/site-setup.yml"]["valid"] is True
    assert by_path["playbooks/site-setup.yml"]["error"] is None
    assert by_path["playbooks/deploy/web.yaml"]["valid"] is True
    assert by_path["playbooks/deploy/web.yaml"]["play_names"] == ["Deploy Web"]
    assert by_path["playbooks/broken.yml"]["valid"] is False
    assert by_path["playbooks/broken.yml"]["plays_count"] == 0
    assert by_path["playbooks/broken.yml"]["error"]

    # Read single playbook via both short relative path and playbooks/-prefixed path
    read_short = await client.get(
        f"/api/v1/projects/{project_id}/playbooks/deploy/web.yaml",
        headers=viewer_headers,
    )
    assert read_short.status_code == 200
    assert read_short.json()["content"] == custom_yaml

    read_full = await client.get(
        f"/api/v1/projects/{project_id}/playbooks/playbooks/deploy/web.yaml",
        headers=viewer_headers,
    )
    assert read_full.status_code == 200
    assert read_full.json()["path"] == "playbooks/deploy/web.yaml"

    # Update playbook with invalid YAML -> 422 PLAYBOOK_YAML_INVALID with line/column
    bad_update = await client.put(
        f"/api/v1/projects/{project_id}/playbooks/deploy/web.yaml",
        json={"content": "---\n- name: Bad\n  hosts: [oops\n"},
        headers=op_headers,
    )
    assert bad_update.status_code == 422
    bad_body = bad_update.json()
    assert bad_body["error_code"] == "PLAYBOOK_YAML_INVALID"
    assert len(bad_body["errors"]) >= 1
    assert bad_body["errors"][0]["line"] is not None
    assert bad_body["errors"][0]["column"] is not None
    # Original content remains untouched
    assert (project_root / "playbooks" / "deploy" / "web.yaml").read_text("utf-8") == custom_yaml

    # Update playbook with valid YAML
    updated_yaml = (
        "---\n"
        "- name: Deploy Web v2\n"
        "  hosts: webservers\n"
        "  tasks:\n"
        "    - name: Ping hosts\n"
        "      ansible.builtin.ping: {}\n"
    )
    good_update = await client.put(
        f"/api/v1/projects/{project_id}/playbooks/deploy/web.yaml",
        json={"content": updated_yaml},
        headers=op_headers,
    )
    assert good_update.status_code == 200
    assert good_update.json()["validation"]["valid"] is True
    assert good_update.json()["validation"]["play_names"] == ["Deploy Web v2"]

    # Update / delete missing playbook -> 404 PLAYBOOK_NOT_FOUND
    missing_put = await client.put(
        f"/api/v1/projects/{project_id}/playbooks/nonexistent.yml",
        json={"content": updated_yaml},
        headers=op_headers,
    )
    assert missing_put.status_code == 404
    assert missing_put.json()["error_code"] == "PLAYBOOK_NOT_FOUND"

    missing_del = await client.delete(
        f"/api/v1/projects/{project_id}/playbooks/nonexistent.yml",
        headers=op_headers,
    )
    assert missing_del.status_code == 404
    assert missing_del.json()["error_code"] == "PLAYBOOK_NOT_FOUND"

    # Delete existing playbook -> 204
    del_resp = await client.delete(
        f"/api/v1/projects/{project_id}/playbooks/deploy/web.yaml",
        headers=op_headers,
    )
    assert del_resp.status_code == 204
    assert not (project_root / "playbooks" / "deploy" / "web.yaml").exists()

    # Verify sanitized audit logs (no raw YAML content leaked into metadata)
    async with session_factory() as session:
        logs = list(
            (
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.action.in_(
                            ["playbook.create", "playbook.update", "playbook.delete"]
                        )
                    )
                )
            ).all()
        )
    actions = [log.action for log in logs]
    assert actions.count("playbook.create") == 2
    assert actions.count("playbook.update") == 1
    assert actions.count("playbook.delete") == 1
    for log in logs:
        assert log.metadata_json is not None
        assert "content" not in log.metadata_json
        assert "Deploy Web" not in str(log.metadata_json)


async def test_playbook_validation_syntax_structure_and_dos_protection(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, _ = await _create_project(client, seeded_users, test_settings, slug="pb-validate")
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    # 1. Valid comprehensive playbook including import_playbook and all play sections
    valid_pb = (
        "---\n"
        "- name: Full Play\n"
        "  hosts: [web, db]\n"
        "  vars:\n"
        "    env: prod\n"
        "  pre_tasks:\n"
        "    - name: Pre check\n"
        "      ansible.builtin.ping: {}\n"
        "  roles:\n"
        "    - nginx\n"
        "    - role: common\n"
        "  tasks:\n"
        "    - name: Main task\n"
        "      ansible.builtin.debug:\n"
        '        msg: "ok"\n'
        "  post_tasks:\n"
        "    - name: Post task\n"
        "      ansible.builtin.debug:\n"
        '        msg: "done"\n'
        "  handlers:\n"
        "    - name: Restart nginx\n"
        "      ansible.builtin.service:\n"
        "        name: nginx\n"
        "        state: restarted\n"
        "- import_playbook: other.yml\n"
    )
    resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": valid_pb},
        headers=viewer_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is True
    assert data["errors"] == []
    assert data["plays_count"] == 2
    assert data["play_names"] == ["Full Play", "import_playbook: other.yml"]

    # 2. YAML syntax error returns line & column
    syntax_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": "---\n- name: Broken\n  hosts: [web\n"},
        headers=viewer_headers,
    )
    assert syntax_resp.status_code == 200
    syntax_data = syntax_resp.json()
    assert syntax_data["valid"] is False
    assert syntax_data["errors"][0]["code"] == "YAML_SYNTAX_ERROR"
    assert syntax_data["errors"][0]["line"] is not None
    assert syntax_data["errors"][0]["column"] is not None

    # 3. Non-list root
    root_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": "---\nhosts: all\ntasks: []\n"},
        headers=viewer_headers,
    )
    assert root_resp.status_code == 200
    assert root_resp.json()["valid"] is False
    assert root_resp.json()["errors"][0]["code"] == "PLAYBOOK_ROOT_NOT_LIST"

    # 4. Missing hosts + invalid section types
    struct_pb = (
        "---\n"
        "- name: Bad Play\n"
        "  tasks: not-a-list\n"
        "  vars:\n"
        "    - not-a-mapping\n"
        "  roles:\n"
        "    - 12345\n"
    )
    struct_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": struct_pb},
        headers=viewer_headers,
    )
    assert struct_resp.status_code == 200
    struct_data = struct_resp.json()
    assert struct_data["valid"] is False
    codes = {err["code"] for err in struct_data["errors"]}
    assert "PLAY_MISSING_HOSTS" in codes
    assert "PLAY_INVALID_SECTION_TYPE" in codes
    assert "ROLE_ENTRY_INVALID" in codes

    # 5. Billion-laughs exponential alias bomb blocked before construction
    bomb_yaml = (
        "---\n"
        "a: &a [x, x, x, x, x, x, x, x, x, x]\n"
        "b: &b [*a, *a, *a, *a, *a, *a, *a, *a, *a, *a]\n"
        "c: &c [*b, *b, *b, *b, *b, *b, *b, *b, *b, *b]\n"
        "d: &d [*c, *c, *c, *c, *c, *c, *c, *c, *c, *c]\n"
        "e: &e [*d, *d, *d, *d, *d, *d, *d, *d, *d, *d]\n"
    )
    bomb_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": bomb_yaml},
        headers=viewer_headers,
    )
    assert bomb_resp.status_code == 200
    bomb_data = bomb_resp.json()
    assert bomb_data["valid"] is False
    assert bomb_data["errors"][0]["code"] in {
        "YAML_NODE_BUDGET_EXCEEDED",
        "YAML_ALIAS_LIMIT_EXCEEDED",
    }

    # Also rejected on create with 422 PLAYBOOK_YAML_INVALID
    bomb_create = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "bomb", "content": bomb_yaml},
        headers=op_headers,
    )
    assert bomb_create.status_code == 422
    assert bomb_create.json()["error_code"] == "PLAYBOOK_YAML_INVALID"

    # 6. Cyclic alias reference blocked before construction
    cycle_yaml = "---\na: &a\n  self: *a\n"
    cycle_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": cycle_yaml},
        headers=viewer_headers,
    )
    assert cycle_resp.status_code == 200
    assert cycle_resp.json()["valid"] is False
    assert cycle_resp.json()["errors"][0]["code"] == "YAML_CYCLE_DETECTED"

    # 7. Unsafe Python tag rejected
    unsafe_tag_yaml = '---\n- name: !!python/object/apply:os.system ["id"]\n  hosts: all\n'
    tag_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": unsafe_tag_yaml},
        headers=viewer_headers,
    )
    assert tag_resp.status_code == 200
    assert tag_resp.json()["valid"] is False
    assert tag_resp.json()["errors"][0]["code"] == "YAML_UNSAFE_TAG"

    tag_create = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "evil", "content": unsafe_tag_yaml},
        headers=op_headers,
    )
    assert tag_create.status_code == 422
    assert tag_create.json()["error_code"] == "PLAYBOOK_YAML_INVALID"

    # 8. Oversized payload rejected with 413
    oversized = "a" * (test_settings.project_file_max_bytes + 10)
    big_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks/validate",
        json={"content": oversized},
        headers=viewer_headers,
    )
    assert big_resp.status_code == 413
    assert big_resp.json()["error_code"] == "PROJECT_FILE_TOO_LARGE"


async def test_playbook_deep_nesting_dos_protection(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deeply nested YAML (>=500 levels) must fail cleanly without RecursionError / HTTP 500."""
    from ruamel.yaml import YAML

    from app.services.playbooks import validate_playbook_yaml

    project_id, project_root = await _create_project(
        client, seeded_users, test_settings, slug="pb-deep-nest"
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    deep_flow_seq = "[" * 500 + "]" * 500
    deep_flow_map = '{"a":' * 500 + "1" + "}" * 500
    deep_block_map = "".join("  " * i + f"k{i}:\n" for i in range(500)) + "  " * 500 + "1\n"

    for payload in (deep_flow_seq, deep_flow_map, deep_block_map):
        resp = await client.post(
            f"/api/v1/projects/{project_id}/playbooks/validate",
            json={"content": payload},
            headers=viewer_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["valid"] is False
        assert data["errors"][0]["code"] == "YAML_DEPTH_EXCEEDED"
        assert data["errors"][0]["line"] is not None
        assert data["errors"][0]["column"] is not None

    # Create endpoint rejects deeply nested YAML with 422 PLAYBOOK_YAML_INVALID
    create_resp = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "deep-bomb", "content": deep_flow_seq},
        headers=op_headers,
    )
    assert create_resp.status_code == 422
    create_body = create_resp.json()
    assert create_body["error_code"] == "PLAYBOOK_YAML_INVALID"
    assert create_body["errors"][0]["code"] == "YAML_DEPTH_EXCEEDED"

    # A deeply nested file already on disk must not crash GET /playbooks or GET /playbooks/{path}
    (project_root / "playbooks" / "deep.yml").write_text(deep_flow_seq, encoding="utf-8")
    (project_root / "playbooks" / "good.yml").write_text(
        "---\n- name: Healthy\n  hosts: all\n  tasks: []\n",
        encoding="utf-8",
    )

    list_resp = await client.get(
        f"/api/v1/projects/{project_id}/playbooks",
        headers=viewer_headers,
    )
    assert list_resp.status_code == 200, list_resp.text
    by_path = {item["path"]: item for item in list_resp.json()["items"]}
    assert by_path["playbooks/good.yml"]["valid"] is True
    assert by_path["playbooks/deep.yml"]["valid"] is False
    assert "nesting depth" in (by_path["playbooks/deep.yml"]["error"] or "").lower()

    read_resp = await client.get(
        f"/api/v1/projects/{project_id}/playbooks/deep.yml",
        headers=viewer_headers,
    )
    assert read_resp.status_code == 200, read_resp.text
    assert read_resp.json()["validation"]["valid"] is False
    assert read_resp.json()["validation"]["errors"][0]["code"] == "YAML_DEPTH_EXCEEDED"

    # Defensive RecursionError catch around compose() returns YAML_DEPTH_EXCEEDED cleanly
    def _raise_recursion(self: YAML, stream: object) -> object:
        raise RecursionError("simulated recursion overflow")

    monkeypatch.setattr(YAML, "compose", _raise_recursion)
    res = validate_playbook_yaml("---\n- hosts: all\n")
    assert res.valid is False
    assert res.errors[0].code == "YAML_DEPTH_EXCEEDED"


async def test_playbook_path_traversal_symlink_and_extension_security(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    project_id, project_root = await _create_project(
        client, seeded_users, test_settings, slug="sec"
    )
    op_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Path traversal attempts via create
    for bad_path in (
        "../inventory/hosts.yml",
        "playbooks/../inventory/hosts.yml",
        "/etc/passwd.yml",
        "../../outside.yml",
    ):
        resp = await client.post(
            f"/api/v1/projects/{project_id}/playbooks",
            json={"path": bad_path},
            headers=op_headers,
        )
        assert resp.status_code == 403, (bad_path, resp.status_code, resp.text)
        assert resp.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"

    # URL-encoded traversal via GET/PUT/DELETE
    for url_path in (
        "playbooks/..%2Finventory%2Fhosts.yml",
        "..%2Finventory%2Fhosts.yml",
    ):
        get_resp = await client.get(
            f"/api/v1/projects/{project_id}/playbooks/{url_path}",
            headers=viewer_headers,
        )
        assert get_resp.status_code == 403
        assert get_resp.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"

    # Non-YAML extensions and invalid names rejected with 400 PLAYBOOK_PATH_INVALID
    for invalid_path in ("evil.txt", "script.sh", "data.json", ".yml", "sub\\file.yml"):
        resp = await client.post(
            f"/api/v1/projects/{project_id}/playbooks",
            json={"path": invalid_path},
            headers=op_headers,
        )
        assert resp.status_code == 400, (invalid_path, resp.status_code, resp.text)
        assert resp.json()["error_code"] == "PLAYBOOK_PATH_INVALID"

    # Symlink escaping project_root under playbooks/
    outside_secret = tmp_path / "secret.yml"
    outside_secret.write_text("---\n- name: Secret\n  hosts: all\n", encoding="utf-8")
    symlink_path = project_root / "playbooks" / "escape.yml"
    symlink_path.symlink_to(outside_secret)

    # Listing omits symlink silently
    list_resp = await client.get(
        f"/api/v1/projects/{project_id}/playbooks",
        headers=viewer_headers,
    )
    assert list_resp.status_code == 200
    assert all(item["path"] != "playbooks/escape.yml" for item in list_resp.json()["items"])

    # Direct read/update/delete on symlink rejected with 403 PROJECT_PATH_TRAVERSAL
    sym_get = await client.get(
        f"/api/v1/projects/{project_id}/playbooks/escape.yml",
        headers=viewer_headers,
    )
    assert sym_get.status_code == 403
    assert sym_get.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"

    sym_put = await client.put(
        f"/api/v1/projects/{project_id}/playbooks/escape.yml",
        json={"content": "---\n- hosts: all\n"},
        headers=op_headers,
    )
    assert sym_put.status_code == 403
    assert sym_put.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"

    sym_del = await client.delete(
        f"/api/v1/projects/{project_id}/playbooks/escape.yml",
        headers=op_headers,
    )
    assert sym_del.status_code == 403
    assert sym_del.json()["error_code"] == "PROJECT_PATH_TRAVERSAL"
    assert outside_secret.exists()


async def test_playbook_rbac_and_missing_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, _ = await _create_project(client, seeded_users, test_settings, slug="pb-rbac")
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    # Unauthenticated -> 401
    assert (await client.get(f"/api/v1/projects/{project_id}/playbooks")).status_code == 401
    assert (
        await client.post(f"/api/v1/projects/{project_id}/playbooks", json={"name": "a"})
    ).status_code == 401
    assert (
        await client.post(
            f"/api/v1/projects/{project_id}/playbooks/validate",
            json={"content": "---\n- hosts: all\n"},
        )
    ).status_code == 401

    # Viewer cannot create, update, or delete -> 403 AUTH_INSUFFICIENT_ROLE
    v_create = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"name": "site"},
        headers=viewer_headers,
    )
    assert v_create.status_code == 403
    assert v_create.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

    # Operator creates so Viewer can read/validate but not update/delete
    assert (
        await client.post(
            f"/api/v1/projects/{project_id}/playbooks",
            json={"name": "site"},
            headers=op_headers,
        )
    ).status_code == 201

    assert (
        await client.get(
            f"/api/v1/projects/{project_id}/playbooks/site.yml",
            headers=viewer_headers,
        )
    ).status_code == 200

    v_put = await client.put(
        f"/api/v1/projects/{project_id}/playbooks/site.yml",
        json={"content": "---\n- hosts: all\n"},
        headers=viewer_headers,
    )
    assert v_put.status_code == 403
    assert v_put.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

    v_del = await client.delete(
        f"/api/v1/projects/{project_id}/playbooks/site.yml",
        headers=viewer_headers,
    )
    assert v_del.status_code == 403
    assert v_del.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

    # Missing project -> 404 PROJECT_NOT_FOUND
    missing_id = str(uuid.uuid4())
    missing_resp = await client.get(
        f"/api/v1/projects/{missing_id}/playbooks",
        headers=viewer_headers,
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == "PROJECT_NOT_FOUND"

    # Validation request missing both name and path -> 422 VALIDATION_ERROR
    bad_req = await client.post(
        f"/api/v1/projects/{project_id}/playbooks",
        json={"content": "---\n- hosts: all\n"},
        headers=op_headers,
    )
    assert bad_req.status_code == 422
    assert bad_req.json()["error_code"] == "VALIDATION_ERROR"


async def test_openapi_exposes_playbooks_roles_and_modules_routes(
    client: AsyncClient,
) -> None:
    resp = await client.get("/api/v1/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    paths = schema["paths"]
    assert "/api/v1/projects/{project_id}/playbooks" in paths
    assert "/api/v1/projects/{project_id}/playbooks/validate" in paths
    assert "/api/v1/projects/{project_id}/playbooks/{playbook_path}" in paths
    assert "/api/v1/projects/{project_id}/roles" in paths
    assert "/api/v1/modules" in paths
    assert "/api/v1/modules/refresh" in paths
    assert "/api/v1/modules/{fqcn}" in paths
