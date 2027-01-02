"""Async unit, security, RBAC, and real ansible-doc integration tests for Module Catalog."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.db.models import AuditLog
from app.schemas.modules import MODULE_CATEGORIES
from app.services.module_catalog import (
    ModuleCatalogService,
    get_module_catalog_service,
    validate_module_fqcn,
)
from tests.conftest import SeededUsers, auth_headers_for

pytestmark = pytest.mark.anyio

_MOCK_CATALOG_PAYLOAD: dict[str, str] = {
    "ansible.builtin.apt": "Manages apt-packages",
    "ansible.builtin.copy": "Copy files to remote locations",
    "ansible.builtin.debug": "Print statements during execution",
    "ansible.builtin.service": "Manage services",
    "ansible.builtin.shell": "Execute shell commands on targets",
    "ansible.builtin.uri": "Interacts with webservices",
    "ansible.builtin.user": "Manage user accounts",
    "community.general.ufw": "Manage firewall with UFW",
    "community.general.slack": "Send Slack notifications",
}

_MOCK_COPY_DETAIL: dict[str, Any] = {
    "ansible.builtin.copy": {
        "doc": {
            "plugin_name": "ansible.builtin.copy",
            "collection": "ansible.builtin",
            "module": "copy",
            "short_description": "Copy files to remote locations",
            "description": [
                "The copy module copies a file from the local machine to a remote location."
            ],
            "options": {
                "dest": {
                    "type": "path",
                    "required": True,
                    "description": ["Remote absolute path where the file should be copied to."],
                },
                "src": {
                    "type": "path",
                    "required": False,
                    "description": ["Local path to a file to copy to the remote server."],
                    "aliases": ["source"],
                },
                "backup": {
                    "type": "bool",
                    "default": False,
                    "description": ["Create a backup file including the timestamp information."],
                },
                "mode": {
                    "type": "raw",
                    "choices": ["preserve", "0644", "0600"],
                    "description": ["The permissions of the destination file or directory."],
                },
                "nested_cfg": {
                    "type": "dict",
                    "description": "Nested configuration example",
                    "suboptions": {
                        "enabled": {
                            "type": "bool",
                            "default": True,
                            "description": ["Enable nested setting."],
                        },
                        "items": {
                            "type": "list",
                            "elements": "str",
                            "description": ["List of string items."],
                        },
                    },
                },
            },
        },
        "examples": (
            "- name: Copy file\n  ansible.builtin.copy:\n    src: /srv/a\n    dest: /etc/a\n"
        ),
    }
}


async def test_modules_list_filter_search_cache_and_refresh(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    service = ModuleCatalogService()
    mock_runner = AsyncMock(return_value=_MOCK_CATALOG_PAYLOAD)
    service._run_ansible_doc = mock_runner  # type: ignore[method-assign]
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service

    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)
    op_headers = auth_headers_for(seeded_users.operator, test_settings)

    # First call: cold load (cached=False)
    resp1 = await client.get("/api/v1/modules", headers=viewer_headers)
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["cached"] is False
    assert body1["total"] == len(_MOCK_CATALOG_PAYLOAD)
    assert body1["curated_count"] == 7
    assert body1["categories"] == list(MODULE_CATEGORIES)
    assert mock_runner.await_count == 1
    # Curated modules come before non-curated ones
    curated_flags = [item["is_curated"] for item in body1["items"]]
    assert curated_flags[:7] == [True] * 7
    assert curated_flags[7:] == [False, False]

    # Second call: warm cache hit (cached=True, no extra subprocess call)
    resp2 = await client.get(
        "/api/v1/modules",
        params={"curated_only": "true", "category": "files"},
        headers=viewer_headers,
    )
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["cached"] is True
    assert body2["total"] == 1
    assert body2["curated_count"] == 1
    assert body2["items"][0]["fqcn"] == "ansible.builtin.copy"
    assert mock_runner.await_count == 1

    # Search + pagination
    search_resp = await client.get(
        "/api/v1/modules",
        params={"search": "ufw"},
        headers=viewer_headers,
    )
    assert search_resp.status_code == 200
    search_body = search_resp.json()
    assert search_body["total"] == 1
    assert search_body["items"][0]["fqcn"] == "community.general.ufw"
    assert search_body["items"][0]["category"] == "network"
    assert search_body["items"][0]["is_curated"] is False

    page_resp = await client.get(
        "/api/v1/modules",
        params={"limit": 2, "offset": 2},
        headers=viewer_headers,
    )
    assert page_resp.status_code == 200
    assert len(page_resp.json()["items"]) == 2
    assert page_resp.json()["total"] == len(_MOCK_CATALOG_PAYLOAD)

    # Refresh by Operator clears & reloads cache and records audit log
    updated_payload = {
        **_MOCK_CATALOG_PAYLOAD,
        "ansible.builtin.template": "Template a file out to a target host",
    }
    mock_runner.return_value = updated_payload

    refresh_resp = await client.post("/api/v1/modules/refresh", headers=op_headers)
    assert refresh_resp.status_code == 200
    refresh_body = refresh_resp.json()
    assert refresh_body["refreshed"] is True
    assert refresh_body["total"] == len(updated_payload)
    assert refresh_body["curated_count"] == 8
    assert refresh_body["refreshed_at"]
    assert mock_runner.await_count == 2

    # Subsequent GET serves newly refreshed catalog from cache
    after_refresh = await client.get(
        "/api/v1/modules",
        params={"search": "template"},
        headers=viewer_headers,
    )
    assert after_refresh.status_code == 200
    assert after_refresh.json()["cached"] is True
    assert after_refresh.json()["total"] == 1
    assert after_refresh.json()["items"][0]["fqcn"] == "ansible.builtin.template"

    # Verify audit log written
    async with session_factory() as session:
        logs = list(
            (
                await session.scalars(
                    select(AuditLog).where(AuditLog.action == "module_catalog.refresh")
                )
            ).all()
        )
    assert len(logs) == 1
    assert logs[0].metadata_json is not None
    assert logs[0].metadata_json["total"] == len(updated_payload)


async def test_module_detail_schema_suboptions_caching_and_errors(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    service = ModuleCatalogService()
    mock_runner = AsyncMock(return_value=_MOCK_COPY_DETAIL)
    service._run_ansible_doc = mock_runner  # type: ignore[method-assign]
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service

    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # First detail request fetches via ansible-doc with '--' guard
    resp = await client.get("/api/v1/modules/ansible.builtin.copy", headers=viewer_headers)
    assert resp.status_code == 200
    detail = resp.json()
    assert detail["fqcn"] == "ansible.builtin.copy"
    assert detail["short_name"] == "copy"
    assert detail["collection"] == "ansible.builtin"
    assert detail["category"] == "files"
    assert detail["is_curated"] is True
    assert detail["examples"].startswith("- name: Copy file")

    # Required options appear first
    assert detail["options"][0]["name"] == "dest"
    assert detail["options"][0]["required"] is True

    opts_by_name = {opt["name"]: opt for opt in detail["options"]}
    assert opts_by_name["src"]["aliases"] == ["source"]
    assert opts_by_name["backup"]["default"] is False
    assert opts_by_name["mode"]["choices"] == ["preserve", "0644", "0600"]
    suboptions = opts_by_name["nested_cfg"]["suboptions"]
    assert suboptions is not None
    sub_by_name = {opt["name"]: opt for opt in suboptions}
    assert sub_by_name["enabled"]["type"] == "bool"
    assert sub_by_name["items"]["type"] == "list"
    assert sub_by_name["items"]["elements"] == "str"

    # Verify '--' end-of-options separator was passed
    called_args = mock_runner.await_args_list[0].args[0]
    assert called_args == ["-t", "module", "-j", "--", "ansible.builtin.copy"]

    # Second detail request hits in-memory cache
    resp2 = await client.get("/api/v1/modules/ansible.builtin.copy", headers=viewer_headers)
    assert resp2.status_code == 200
    assert mock_runner.await_count == 1

    # Missing module ({} from ansible-doc) -> 404 MODULE_NOT_FOUND
    mock_runner.return_value = {}
    not_found = await client.get(
        "/api/v1/modules/ansible.builtin.does_not_exist",
        headers=viewer_headers,
    )
    assert not_found.status_code == 404
    assert not_found.json()["error_code"] == "MODULE_NOT_FOUND"


async def test_module_catalog_timeout_and_unavailable_handling(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = ModuleCatalogService()
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    # Simulate hung subprocess -> must kill process and return 504 MODULE_CATALOG_TIMEOUT
    killed = False

    class _SlowStream:
        async def read(self, _n: int = -1) -> bytes:
            await asyncio.sleep(10)
            return b""

    class _SlowProc:
        stdout = _SlowStream()
        stderr = _SlowStream()
        returncode: int | None = None

        def kill(self) -> None:
            nonlocal killed
            killed = True

        async def wait(self) -> int:
            self.returncode = -9
            return -9

    async def _fake_exec(*_args: Any, **_kwargs: Any) -> _SlowProc:
        return _SlowProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_exec)
    test_settings.module_catalog_timeout_seconds = 1

    timeout_resp = await client.get("/api/v1/modules", headers=viewer_headers)
    assert timeout_resp.status_code == 504
    assert timeout_resp.json()["error_code"] == "MODULE_CATALOG_TIMEOUT"
    assert killed is True

    # Simulate non-zero exit -> 503 MODULE_CATALOG_UNAVAILABLE
    class _BytesStream:
        def __init__(self, data: bytes) -> None:
            self._data = data
            self._done = False

        async def read(self, _n: int = -1) -> bytes:
            if self._done:
                return b""
            self._done = True
            return self._data

    class _FailingProc:
        stdout = _BytesStream(b"")
        stderr = _BytesStream(b"ERROR! failed to load plugins")
        returncode = 1

        def kill(self) -> None:
            pass

        async def wait(self) -> int:
            return 1

    async def _fake_fail_exec(*_args: Any, **_kwargs: Any) -> _FailingProc:
        return _FailingProc()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", _fake_fail_exec)
    fail_resp = await client.get("/api/v1/modules", headers=viewer_headers)
    assert fail_resp.status_code == 503
    assert fail_resp.json()["error_code"] == "MODULE_CATALOG_UNAVAILABLE"


async def test_module_fqcn_option_and_command_injection_rejected(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    service = ModuleCatalogService()
    mock_runner = AsyncMock(return_value={})
    service._run_ansible_doc = mock_runner  # type: ignore[method-assign]
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service

    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    invalid_fqcns = [
        "--version",
        "-t",
        "-l",
        "..%2Fevil",
        "foo/bar",
        ";id",
        "ansible.builtin.debug;whoami",
        "ansible.builtin.debug%20--version",
        "a.b.c.d.e",
        ".leading_dot",
        "trailing_dot.",
        "a" * 201,
    ]
    for bad in invalid_fqcns:
        resp = await client.get(f"/api/v1/modules/{bad}", headers=viewer_headers)
        assert resp.status_code == 400, (bad, resp.status_code, resp.text)
        assert resp.json()["error_code"] == "MODULE_INVALID_FQCN"

    # Unit check for direct validator with backslashes, newlines, and traversal
    for raw_bad in ("../evil", "a\\b", "debug\n--version", "", "-j", "a..b"):
        with pytest.raises(AppError) as exc_info:
            validate_module_fqcn(raw_bad)
        assert exc_info.value.status_code == 400
        assert exc_info.value.error_code == ErrorCode.MODULE_INVALID_FQCN

    # ansible-doc must never have been invoked for any invalid FQCN
    assert mock_runner.await_count == 0


async def test_modules_rbac(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    service = ModuleCatalogService()
    service._run_ansible_doc = AsyncMock(return_value=_MOCK_CATALOG_PAYLOAD)  # type: ignore[method-assign]
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service

    # Unauthenticated -> 401
    assert (await client.get("/api/v1/modules")).status_code == 401
    assert (await client.get("/api/v1/modules/ansible.builtin.debug")).status_code == 401
    assert (await client.post("/api/v1/modules/refresh")).status_code == 401

    # Viewer cannot refresh -> 403 AUTH_INSUFFICIENT_ROLE
    v_refresh = await client.post(
        "/api/v1/modules/refresh",
        headers=auth_headers_for(seeded_users.viewer, test_settings),
    )
    assert v_refresh.status_code == 403
    assert v_refresh.json()["error_code"] == "AUTH_INSUFFICIENT_ROLE"

    # Operator & Admin can refresh -> 200
    for user in (seeded_users.operator, seeded_users.admin):
        resp = await client.post(
            "/api/v1/modules/refresh",
            headers=auth_headers_for(user, test_settings),
        )
        assert resp.status_code == 200


async def test_real_ansible_doc_integration_debug_and_missing(
    test_app: FastAPI,
    client: AsyncClient,
    seeded_users: SeededUsers,
    test_settings: Settings,
) -> None:
    """Real integration test executing /usr/bin/ansible-doc offline in the sandbox."""
    service = ModuleCatalogService()
    test_app.dependency_overrides[get_module_catalog_service] = lambda: service
    viewer_headers = auth_headers_for(seeded_users.viewer, test_settings)

    resp = await client.get(
        "/api/v1/modules/ansible.builtin.debug",
        headers=viewer_headers,
    )
    assert resp.status_code == 200, resp.text
    detail = resp.json()
    assert detail["fqcn"] == "ansible.builtin.debug"
    assert detail["short_name"] == "debug"
    assert detail["collection"] == "ansible.builtin"
    assert detail["category"] == "control"
    assert detail["is_curated"] is True
    assert detail["short_description"]
    option_names = {opt["name"] for opt in detail["options"]}
    assert {"msg", "var", "verbosity"}.issubset(option_names)

    # Real ansible-doc returns {} for unknown module -> 404 MODULE_NOT_FOUND
    missing = await client.get(
        "/api/v1/modules/ansible.builtin.nonexistent_xyz_999",
        headers=viewer_headers,
    )
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "MODULE_NOT_FOUND"
