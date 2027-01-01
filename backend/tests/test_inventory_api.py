"""Async API tests for inventory parsing, effective vars provenance, and YAML CRUD."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import Settings
from app.core.errors import ErrorCode
from tests.conftest import SeededUsers, auth_headers_for


async def _create_project(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    *,
    slug: str = "inv-demo",
) -> tuple[str, Path]:
    admin_headers = auth_headers_for(seeded_users.admin, test_settings)
    resp = await client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={
            "slug": slug,
            "name": f"Project {slug}",
            "default_inventory": "inventory/hosts.yml",
        },
    )
    assert resp.status_code == 201
    project_id = resp.json()["id"]
    return project_id, Path(test_settings.projects_dir) / slug


@pytest.mark.anyio
async def test_ansible_inventory_topology_parsing_yaml_and_ini(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(client, seeded_users, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    (project_root / "inventory" / "hosts.yml").write_text(
        """---
# Primary YAML inventory
all:
  vars:
    env: prod
  children:
    web:
      vars:
        http_port: 80
      hosts:
        web01:
          ansible_host: 10.0.1.10
      children:
        web_eu:
          vars:
            region: eu-west
          hosts:
            web_eu_01:
              ansible_host: 10.0.2.10
    db:
      hosts:
        db01:
          ansible_host: 10.0.3.10
""",
        encoding="utf-8",
    )
    (project_root / "group_vars" / "all.yml").write_text(
        "---\norg: ansiblete\n",
        encoding="utf-8",
    )
    (project_root / "host_vars" / "web01.yml").write_text(
        "---\nhttp_port: 8443\n",
        encoding="utf-8",
    )

    resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        headers=viewer_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["inventory_path"] == "inventory/hosts.yml"

    groups_by_name = {g["name"]: g for g in data["groups"]}
    assert {"all", "web", "web_eu", "db"}.issubset(groups_by_name.keys())
    assert "web" in groups_by_name["all"]["children"]
    assert "db" in groups_by_name["all"]["children"]
    assert groups_by_name["web"]["children"] == ["web_eu"]
    assert groups_by_name["web"]["hosts"] == ["web01"]
    assert groups_by_name["web"]["parent_groups"] == ["all"]
    assert groups_by_name["web"]["vars"]["http_port"] == 80
    assert groups_by_name["web_eu"]["parent_groups"] == ["web"]
    assert groups_by_name["web_eu"]["vars"]["region"] == "eu-west"
    assert groups_by_name["all"]["vars"]["env"] == "prod"
    assert groups_by_name["all"]["vars"]["org"] == "ansiblete"

    hosts_by_name = {h["name"]: h for h in data["hosts"]}
    assert set(hosts_by_name.keys()) == {"web01", "web_eu_01", "db01"}
    assert hosts_by_name["web01"]["groups"] == ["web"]
    assert hosts_by_name["web01"]["vars"]["ansible_host"] == "10.0.1.10"
    assert hosts_by_name["web01"]["vars"]["http_port"] == 8443
    assert hosts_by_name["web01"]["vars"]["org"] == "ansiblete"
    assert hosts_by_name["web_eu_01"]["groups"] == ["web_eu"]

    edges = {(e["source"], e["target"], e["kind"]) for e in data["edges"]}
    assert ("all", "web", "group_child") in edges
    assert ("web", "web_eu", "group_child") in edges
    assert ("web", "web01", "group_host") in edges
    assert ("web_eu", "web_eu_01", "group_host") in edges
    assert ("db", "db01", "group_host") in edges

    # INI inventory via explicit ?inventory_path=
    (project_root / "inventory" / "staging.ini").write_text(
        """[app]
app01 ansible_host=10.1.0.10

[app:vars]
tier=staging

[eu:children]
app
""",
        encoding="utf-8",
    )
    ini_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/staging.ini"},
        headers=viewer_headers,
    )
    assert ini_resp.status_code == 200
    ini_data = ini_resp.json()
    assert ini_data["inventory_path"] == "inventory/staging.ini"
    ini_groups = {g["name"]: g for g in ini_data["groups"]}
    assert ini_groups["eu"]["children"] == ["app"]
    assert ini_groups["app"]["vars"]["tier"] == "staging"
    ini_hosts = {h["name"]: h for h in ini_data["hosts"]}
    assert ini_hosts["app01"]["vars"]["ansible_host"] == "10.1.0.10"
    assert ini_hosts["app01"]["vars"]["tier"] == "staging"


@pytest.mark.anyio
async def test_effective_vars_precedence_and_provenance_chains(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(
        client,
        seeded_users,
        test_settings,
        slug="vars-precedence",
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    (project_root / "inventory" / "hosts.yml").write_text(
        """---
all:
  vars:
    shared_port: 81
    all_inline_only: from_inv_all
  children:
    web:
      vars:
        shared_port: 8081
        web_tier: frontend
      children:
        web_eu:
          vars:
            shared_port: 8444
            region_tag: eu-inline
          hosts:
            web01:
              ansible_host: 10.20.0.1
              shared_port: 9000
""",
        encoding="utf-8",
    )
    (project_root / "group_vars" / "all.yml").write_text(
        "---\nshared_port: 80\nglobal_flag: true\n",
        encoding="utf-8",
    )
    (project_root / "group_vars" / "web.yml").write_text(
        "---\nshared_port: 8080\nweb_tier: base_web\n",
        encoding="utf-8",
    )
    # Directory-based group_vars for child group web_eu (.yml + .yaml)
    web_eu_dir = project_root / "group_vars" / "web_eu"
    web_eu_dir.mkdir(parents=True)
    (web_eu_dir / "01_base.yml").write_text(
        "---\nshared_port: 8440\ndir_only: base_dir\n",
        encoding="utf-8",
    )
    (web_eu_dir / "02_override.yaml").write_text(
        "---\nshared_port: 8443\ndir_only: override_dir\n",
        encoding="utf-8",
    )
    (project_root / "host_vars" / "web01.yml").write_text(
        "---\nshared_port: 9443\nhost_only: true\n",
        encoding="utf-8",
    )

    # Host Effective Variables Inspector
    host_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory/hosts/web01/vars",
        headers=viewer_headers,
    )
    assert host_resp.status_code == 200
    host_data = host_resp.json()
    assert host_data["target"] == "web01"
    assert host_data["target_type"] == "host"
    assert host_data["inventory_path"] == "inventory/hosts.yml"
    assert host_data["group_chain"] == ["all", "web", "web_eu"]
    assert host_data["effective_vars"] == {
        "all_inline_only": "from_inv_all",
        "ansible_host": "10.20.0.1",
        "dir_only": "override_dir",
        "global_flag": True,
        "host_only": True,
        "region_tag": "eu-inline",
        "shared_port": 9443,
        "web_tier": "frontend",
    }

    vars_by_key = {v["key"]: v for v in host_data["variables"]}

    # Verify exact 7-step override provenance chain for shared_port (lowest -> highest)
    sp = vars_by_key["shared_port"]
    assert sp["value"] == 9443
    assert sp["source_layer"] == "host_vars"
    assert sp["source_path"] == "host_vars/web01.yml"
    assert sp["source_entity"] == "web01"
    assert sp["overridden"] == [
        {
            "value": 80,
            "source_layer": "group_vars_all",
            "source_path": "group_vars/all.yml",
            "source_entity": "all",
        },
        {
            "value": 81,
            "source_layer": "inventory_all",
            "source_path": "inventory/hosts.yml",
            "source_entity": "all",
        },
        {
            "value": 8080,
            "source_layer": "group_vars",
            "source_path": "group_vars/web.yml",
            "source_entity": "web",
        },
        {
            "value": 8440,
            "source_layer": "group_vars",
            "source_path": "group_vars/web_eu/01_base.yml",
            "source_entity": "web_eu",
        },
        {
            "value": 8443,
            "source_layer": "group_vars",
            "source_path": "group_vars/web_eu/02_override.yaml",
            "source_entity": "web_eu",
        },
        {
            "value": 8081,
            "source_layer": "inventory_group",
            "source_path": "inventory/hosts.yml",
            "source_entity": "web",
        },
        {
            "value": 8444,
            "source_layer": "inventory_group",
            "source_path": "inventory/hosts.yml",
            "source_entity": "web_eu",
        },
        {
            "value": 9000,
            "source_layer": "inventory_host",
            "source_path": "inventory/hosts.yml",
            "source_entity": "web01",
        },
    ]

    # Verify directory-based override provenance for dir_only
    do = vars_by_key["dir_only"]
    assert do["value"] == "override_dir"
    assert do["source_path"] == "group_vars/web_eu/02_override.yaml"
    assert do["overridden"] == [
        {
            "value": "base_dir",
            "source_layer": "group_vars",
            "source_path": "group_vars/web_eu/01_base.yml",
            "source_entity": "web_eu",
        }
    ]

    # Group Effective Variables Inspector for web_eu
    grp_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory/groups/web_eu/vars",
        headers=viewer_headers,
    )
    assert grp_resp.status_code == 200
    grp_data = grp_resp.json()
    assert grp_data["target"] == "web_eu"
    assert grp_data["target_type"] == "group"
    assert grp_data["group_chain"] == ["all", "web", "web_eu"]
    assert grp_data["effective_vars"]["shared_port"] == 8444
    assert "host_only" not in grp_data["effective_vars"]
    assert "ansible_host" not in grp_data["effective_vars"]

    grp_vars_by_key = {v["key"]: v for v in grp_data["variables"]}
    assert grp_vars_by_key["shared_port"]["source_layer"] == "inventory_group"
    assert grp_vars_by_key["shared_port"]["source_entity"] == "web_eu"
    assert len(grp_vars_by_key["shared_port"]["overridden"]) == 6

    # Group 'all' effective vars
    all_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory/groups/all/vars",
        headers=viewer_headers,
    )
    assert all_resp.status_code == 200
    assert all_resp.json()["group_chain"] == ["all"]
    assert all_resp.json()["effective_vars"] == {
        "all_inline_only": "from_inv_all",
        "global_flag": True,
        "shared_port": 81,
    }

    # Missing host / group -> 404
    missing_host = await client.get(
        f"/api/v1/projects/{project_id}/inventory/hosts/nonexistent/vars",
        headers=viewer_headers,
    )
    assert missing_host.status_code == 404
    assert missing_host.json()["error_code"] == ErrorCode.INVENTORY_HOST_NOT_FOUND.value

    missing_group = await client.get(
        f"/api/v1/projects/{project_id}/inventory/groups/nonexistent/vars",
        headers=viewer_headers,
    )
    assert missing_group.status_code == 404
    assert missing_group.json()["error_code"] == ErrorCode.INVENTORY_GROUP_NOT_FOUND.value


@pytest.mark.anyio
async def test_comment_preserving_inventory_group_and_host_crud(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(
        client,
        seeded_users,
        test_settings,
        slug="yaml-crud",
    )
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    inv_file = project_root / "inventory" / "hosts.yml"
    inv_file.write_text(
        """---
# Top-level inventory header comment
all:
  # Global inline vars comment
  vars:
    env: prod  # production marker
  children:
    # Core web group comment
    web:
      vars:
        http_port: 80  # default web port
      hosts:
        web01:  # primary web node
          ansible_host: 10.0.0.1  # private IP
""",
        encoding="utf-8",
    )

    # 1. Create a nested child group under web
    create_grp = await client.post(
        f"/api/v1/projects/{project_id}/inventory/groups",
        headers=op_headers,
        json={"name": "web_canary", "parent_group": "web", "vars": {"canary": True}},
    )
    assert create_grp.status_code == 200
    assert create_grp.json() == {
        "inventory_path": "inventory/hosts.yml",
        "name": "web_canary",
        "parent_group": "web",
        "vars": {"canary": True},
        "created": True,
    }

    # 2. Update existing group 'web' vars (in-place merge preserves comments)
    upd_grp = await client.post(
        f"/api/v1/projects/{project_id}/inventory/groups",
        headers=op_headers,
        json={"name": "web", "vars": {"http_port": 8080, "tls": True}},
    )
    assert upd_grp.status_code == 200
    assert upd_grp.json()["created"] is False
    assert upd_grp.json()["vars"] == {"http_port": 8080, "tls": True}

    # 3. Add a new host under web_canary & update existing host web01
    add_host = await client.post(
        f"/api/v1/projects/{project_id}/inventory/hosts",
        headers=op_headers,
        json={
            "name": "canary01",
            "group": "web_canary",
            "vars": {"ansible_host": "10.0.0.99"},
        },
    )
    assert add_host.status_code == 200
    assert add_host.json()["created"] is True

    upd_host = await client.post(
        f"/api/v1/projects/{project_id}/inventory/hosts",
        headers=op_headers,
        json={
            "name": "web01",
            "group": "web",
            "vars": {"ansible_host": "10.0.0.11", "role": "primary"},
        },
    )
    assert upd_host.status_code == 200
    assert upd_host.json()["created"] is False
    assert upd_host.json()["vars"] == {"ansible_host": "10.0.0.11", "role": "primary"}

    # Verify ALL original comments survived the mutations intact!
    raw_after_edits = inv_file.read_text(encoding="utf-8")
    assert "# Top-level inventory header comment" in raw_after_edits
    assert "# Global inline vars comment" in raw_after_edits
    assert "# production marker" in raw_after_edits
    assert "# Core web group comment" in raw_after_edits
    assert "# default web port" in raw_after_edits
    assert "# primary web node" in raw_after_edits
    assert "# private IP" in raw_after_edits
    assert "http_port: 8080" in raw_after_edits
    assert "ansible_host: 10.0.0.11" in raw_after_edits

    # 4. Reject cycle detection & reserved 'all' rules
    self_cycle = await client.post(
        f"/api/v1/projects/{project_id}/inventory/groups",
        headers=op_headers,
        json={"name": "web", "parent_group": "web"},
    )
    assert self_cycle.status_code == 400
    assert self_cycle.json()["error_code"] == ErrorCode.INVENTORY_CYCLE_DETECTED.value

    desc_cycle = await client.post(
        f"/api/v1/projects/{project_id}/inventory/groups",
        headers=op_headers,
        json={"name": "web", "parent_group": "web_canary"},
    )
    assert desc_cycle.status_code == 400
    assert desc_cycle.json()["error_code"] == ErrorCode.INVENTORY_CYCLE_DETECTED.value

    parent_all = await client.post(
        f"/api/v1/projects/{project_id}/inventory/groups",
        headers=op_headers,
        json={"name": "all", "parent_group": "web"},
    )
    assert parent_all.status_code == 400
    assert parent_all.json()["error_code"] == ErrorCode.INVENTORY_RESERVED_GROUP.value

    del_all = await client.delete(
        f"/api/v1/projects/{project_id}/inventory/groups/all",
        headers=op_headers,
    )
    assert del_all.status_code == 400
    assert del_all.json()["error_code"] == ErrorCode.INVENTORY_RESERVED_GROUP.value

    # 5. Delete host and group while preserving remaining comments
    del_host = await client.delete(
        f"/api/v1/projects/{project_id}/inventory/hosts/canary01",
        params={"group": "web_canary"},
        headers=op_headers,
    )
    assert del_host.status_code == 204

    del_grp = await client.delete(
        f"/api/v1/projects/{project_id}/inventory/groups/web_canary",
        headers=op_headers,
    )
    assert del_grp.status_code == 204

    raw_final = inv_file.read_text(encoding="utf-8")
    assert "# Top-level inventory header comment" in raw_final
    assert "# default web port" in raw_final
    assert "# private IP" in raw_final
    assert "web_canary" not in raw_final
    assert "canary01" not in raw_final


@pytest.mark.anyio
async def test_comment_preserving_group_vars_and_host_vars_crud(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(
        client,
        seeded_users,
        test_settings,
        slug="vars-crud",
    )
    op_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # 1. Starter group_vars/all.yml is comment-only; updating it preserves the header comment
    put_all = await client.put(
        f"/api/v1/projects/{project_id}/inventory/group-vars/all",
        headers=op_headers,
        json={"vars": {"timezone": "UTC", "ntp_enabled": True}},
    )
    assert put_all.status_code == 200
    put_all_data = put_all.json()
    assert put_all_data["created"] is False
    assert put_all_data["path"] == "group_vars/all.yml"
    assert "# Global variables applied to all hosts in this project." in put_all_data["raw_yaml"]

    # 2. Group vars with inline comments survive in-place updates
    web_gv = project_root / "group_vars" / "web.yml"
    web_gv.write_text(
        """---
# Web group settings
nginx:
  port: 80  # listen port
  workers: 4  # worker count
app_env: prod  # deployment tier
""",
        encoding="utf-8",
    )
    put_web = await client.put(
        f"/api/v1/projects/{project_id}/inventory/group-vars/web",
        headers=op_headers,
        json={"vars": {"nginx": {"port": 443, "workers": 8}, "app_env": "staging"}},
    )
    assert put_web.status_code == 200
    updated_raw = web_gv.read_text(encoding="utf-8")
    assert "# Web group settings" in updated_raw
    assert "# listen port" in updated_raw
    assert "# worker count" in updated_raw
    assert "# deployment tier" in updated_raw
    assert "port: 443" in updated_raw
    assert "app_env: staging" in updated_raw

    # 3. Host vars create -> read -> update (preserving comment) -> delete -> 404
    create_hv = await client.put(
        f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
        headers=op_headers,
        json={"vars": {"ansible_host": "10.0.0.10", "max_conns": 100}},
    )
    assert create_hv.status_code == 200
    assert create_hv.json()["created"] is True
    assert create_hv.json()["path"] == "host_vars/web01.yml"

    get_hv = await client.get(
        f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
        headers=viewer_headers,
    )
    assert get_hv.status_code == 200
    assert get_hv.json()["vars"] == {"ansible_host": "10.0.0.10", "max_conns": 100}

    del_hv = await client.delete(
        f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
        headers=op_headers,
    )
    assert del_hv.status_code == 204

    missing_hv = await client.get(
        f"/api/v1/projects/{project_id}/inventory/host-vars/web01",
        headers=viewer_headers,
    )
    assert missing_hv.status_code == 404
    assert missing_hv.json()["error_code"] == ErrorCode.INVENTORY_VARS_NOT_FOUND.value

    # 4. Directory-based group_vars: GET works; PUT/DELETE return 409 PROJECT_FILE_CONFLICT
    dir_gv = project_root / "group_vars" / "dirgroup"
    dir_gv.mkdir(parents=True)
    (dir_gv / "01.yml").write_text("---\na: 1\nb: 2\n", encoding="utf-8")
    (dir_gv / "02.yaml").write_text("---\nb: 20\nc: 3\n", encoding="utf-8")

    get_dir_gv = await client.get(
        f"/api/v1/projects/{project_id}/inventory/group-vars/dirgroup",
        headers=viewer_headers,
    )
    assert get_dir_gv.status_code == 200
    dir_data = get_dir_gv.json()
    assert dir_data["is_directory"] is True
    assert dir_data["raw_yaml"] is None
    assert dir_data["vars"] == {"a": 1, "b": 20, "c": 3}
    assert dir_data["source_paths"] == [
        "group_vars/dirgroup/01.yml",
        "group_vars/dirgroup/02.yaml",
    ]

    put_dir_gv = await client.put(
        f"/api/v1/projects/{project_id}/inventory/group-vars/dirgroup",
        headers=op_headers,
        json={"vars": {"a": 2}},
    )
    assert put_dir_gv.status_code == 409
    assert put_dir_gv.json()["error_code"] == ErrorCode.PROJECT_FILE_CONFLICT.value

    del_dir_gv = await client.delete(
        f"/api/v1/projects/{project_id}/inventory/group-vars/dirgroup",
        headers=op_headers,
    )
    assert del_dir_gv.status_code == 409
    assert del_dir_gv.json()["error_code"] == ErrorCode.PROJECT_FILE_CONFLICT.value


@pytest.mark.anyio
async def test_inventory_parse_failure_and_timeout_handling(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, project_root = await _create_project(
        client,
        seeded_users,
        test_settings,
        slug="inv-errors",
    )
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Malformed YAML -> 422 INVENTORY_PARSE_FAILED
    (project_root / "inventory" / "broken.yml").write_text(
        "all: [unclosed\n",
        encoding="utf-8",
    )
    bad_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/broken.yml"},
        headers=viewer_headers,
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error_code"] == ErrorCode.INVENTORY_PARSE_FAILED.value

    # Missing inventory file -> 404 INVENTORY_NOT_FOUND
    missing_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        params={"inventory_path": "inventory/does-not-exist.yml"},
        headers=viewer_headers,
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == ErrorCode.INVENTORY_NOT_FOUND.value

    # Timeout -> 504 INVENTORY_TIMEOUT with subprocess kill cleanup
    killed = False

    class _HangingProc:
        returncode: int | None = None

        async def communicate(self) -> tuple[bytes, bytes]:
            await asyncio.sleep(5)
            return b"{}", b""

        def kill(self) -> None:
            nonlocal killed
            killed = True
            self.returncode = -9

        async def wait(self) -> int:
            return -9

    async def _fake_exec(*_args: Any, **_kwargs: Any) -> _HangingProc:
        return _HangingProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)
    monkeypatch.setattr(test_settings, "inventory_command_timeout_seconds", 1)

    timeout_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory",
        headers=viewer_headers,
    )
    assert timeout_resp.status_code == 504
    assert timeout_resp.json()["error_code"] == ErrorCode.INVENTORY_TIMEOUT.value
    assert killed is True


@pytest.mark.anyio
async def test_ini_effective_vars_yaml_extension_and_openapi_routes(
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    project_id, project_root = await _create_project(
        client,
        seeded_users,
        test_settings,
        slug="ini-and-yaml",
    )
    op_headers = auth_headers_for(seeded_users.operator, test_settings)
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    (project_root / "inventory" / "hosts.ini").write_text(
        """[app]
app01 ansible_host=10.5.0.1 app_port=8081

[app:vars]
app_port=8080
tier=backend
""",
        encoding="utf-8",
    )
    # Existing .yaml file (when .yml is absent) is read and updated in place
    yaml_gv = project_root / "group_vars" / "app.yaml"
    yaml_gv.write_text("---\n# App yaml comment\napp_port: 8000  # base\n", encoding="utf-8")

    eff_resp = await client.get(
        f"/api/v1/projects/{project_id}/inventory/hosts/app01/vars",
        params={"inventory_path": "inventory/hosts.ini"},
        headers=viewer_headers,
    )
    assert eff_resp.status_code == 200
    eff_data = eff_resp.json()
    assert eff_data["effective_vars"]["app_port"] == 8081
    assert eff_data["effective_vars"]["tier"] == "backend"
    vars_by_key = {v["key"]: v for v in eff_data["variables"]}
    assert vars_by_key["app_port"]["source_layer"] == "inventory_host"
    assert [o["source_layer"] for o in vars_by_key["app_port"]["overridden"]] == [
        "group_vars",
        "inventory_group",
    ]

    put_yaml = await client.put(
        f"/api/v1/projects/{project_id}/inventory/group-vars/app",
        headers=op_headers,
        json={"vars": {"app_port": 8001}},
    )
    assert put_yaml.status_code == 200
    assert put_yaml.json()["path"] == "group_vars/app.yaml"
    assert put_yaml.json()["created"] is False
    assert "# App yaml comment" in yaml_gv.read_text(encoding="utf-8")
    assert "# base" in yaml_gv.read_text(encoding="utf-8")

    # OpenAPI schema includes all inventory endpoints
    openapi_resp = await client.get("/api/v1/openapi.json")
    assert openapi_resp.status_code == 200
    paths = openapi_resp.json()["paths"]
    assert "/api/v1/projects/{project_id}/inventory" in paths
    assert "/api/v1/projects/{project_id}/inventory/hosts/{host}/vars" in paths
    assert "/api/v1/projects/{project_id}/inventory/groups/{group}/vars" in paths
    assert "/api/v1/projects/{project_id}/inventory/groups" in paths
    assert "/api/v1/projects/{project_id}/inventory/groups/{group}" in paths
    assert "/api/v1/projects/{project_id}/inventory/hosts" in paths
    assert "/api/v1/projects/{project_id}/inventory/hosts/{host}" in paths
    assert "/api/v1/projects/{project_id}/inventory/group-vars/{group}" in paths
    assert "/api/v1/projects/{project_id}/inventory/host-vars/{host}" in paths
