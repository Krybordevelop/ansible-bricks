"""Dynamic Ansible Module Catalog backed by safe ansible-doc subprocess execution."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import tempfile
from collections import OrderedDict
from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.core.security import utcnow
from app.schemas.modules import (
    MODULE_CATEGORIES,
    ModuleCatalogItem,
    ModuleCatalogListResponse,
    ModuleCatalogRefreshResponse,
    ModuleCategory,
    ModuleDetailResponse,
    ModuleOptionSchema,
)

logger = logging.getLogger(__name__)

FQCN_MAX_LENGTH = 200
_FQCN_RE = re.compile(r"\A[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+){0,3}\Z")

MAX_CATALOG_STDOUT_BYTES = 16 * 1024 * 1024  # 16 MiB
MAX_DETAIL_STDOUT_BYTES = 4 * 1024 * 1024  # 4 MiB
MAX_STDERR_CAPTURE_BYTES = 64 * 1024  # 64 KiB
MAX_DETAIL_CACHE_ENTRIES = 256
MAX_OPTION_DEPTH = 8

_MINIMAL_ANSIBLE_DOC_CFG = """[defaults]
nocows = True
deprecation_warnings = False
"""

# Curated core Ansible modules mapped to clean Constructor palette categories.
CURATED_MODULES: dict[str, ModuleCategory] = {
    # packages
    "ansible.builtin.apt": "packages",
    "ansible.builtin.apt_key": "packages",
    "ansible.builtin.apt_repository": "packages",
    "ansible.builtin.debconf": "packages",
    "ansible.builtin.dnf": "packages",
    "ansible.builtin.dnf5": "packages",
    "ansible.builtin.package": "packages",
    "ansible.builtin.pip": "packages",
    "ansible.builtin.rpm_key": "packages",
    "ansible.builtin.yum": "packages",
    "ansible.builtin.yum_repository": "packages",
    # services
    "ansible.builtin.service": "services",
    "ansible.builtin.service_facts": "services",
    "ansible.builtin.systemd": "services",
    "ansible.builtin.systemd_service": "services",
    "ansible.builtin.sysvinit": "services",
    # files
    "ansible.builtin.assemble": "files",
    "ansible.builtin.blockinfile": "files",
    "ansible.builtin.copy": "files",
    "ansible.builtin.fetch": "files",
    "ansible.builtin.file": "files",
    "ansible.builtin.find": "files",
    "ansible.builtin.lineinfile": "files",
    "ansible.builtin.replace": "files",
    "ansible.builtin.slurp": "files",
    "ansible.builtin.stat": "files",
    "ansible.builtin.tempfile": "files",
    "ansible.builtin.template": "files",
    "ansible.builtin.unarchive": "files",
    # system
    "ansible.builtin.cron": "system",
    "ansible.builtin.gather_facts": "system",
    "ansible.builtin.group": "system",
    "ansible.builtin.hostname": "system",
    "ansible.builtin.known_hosts": "system",
    "ansible.builtin.mount_facts": "system",
    "ansible.builtin.package_facts": "system",
    "ansible.builtin.reboot": "system",
    "ansible.builtin.setup": "system",
    "ansible.builtin.user": "system",
    # commands
    "ansible.builtin.command": "commands",
    "ansible.builtin.expect": "commands",
    "ansible.builtin.raw": "commands",
    "ansible.builtin.script": "commands",
    "ansible.builtin.shell": "commands",
    # control
    "ansible.builtin.add_host": "control",
    "ansible.builtin.assert": "control",
    "ansible.builtin.debug": "control",
    "ansible.builtin.fail": "control",
    "ansible.builtin.group_by": "control",
    "ansible.builtin.import_role": "control",
    "ansible.builtin.import_tasks": "control",
    "ansible.builtin.include_role": "control",
    "ansible.builtin.include_tasks": "control",
    "ansible.builtin.include_vars": "control",
    "ansible.builtin.meta": "control",
    "ansible.builtin.pause": "control",
    "ansible.builtin.ping": "control",
    "ansible.builtin.set_fact": "control",
    "ansible.builtin.wait_for": "control",
    "ansible.builtin.wait_for_connection": "control",
    # network
    "ansible.builtin.get_url": "network",
    "ansible.builtin.git": "network",
    "ansible.builtin.iptables": "network",
    "ansible.builtin.uri": "network",
}

_CATEGORY_KEYWORDS: tuple[tuple[ModuleCategory, tuple[str, ...]], ...] = (
    (
        "packages",
        (
            "apt",
            "yum",
            "dnf",
            "pkg",
            "package",
            "pip",
            "gem",
            "npm",
            "pacman",
            "apk",
            "brew",
            "rpm",
            "deb",
            "zypper",
            "flatpak",
            "snap",
        ),
    ),
    ("services", ("service", "systemd", "sysvinit", "supervisor", "runit", "monit")),
    (
        "files",
        (
            "file",
            "copy",
            "template",
            "archive",
            "stat",
            "fetch",
            "find",
            "slurp",
            "ini_file",
            "xml",
            "acl",
            "patch",
            "synchronize",
        ),
    ),
    (
        "system",
        (
            "user",
            "group",
            "cron",
            "hostname",
            "reboot",
            "sysctl",
            "timezone",
            "locale",
            "selinux",
            "mount",
            "filesystem",
            "lvg",
            "lvol",
            "parted",
            "facts",
        ),
    ),
    ("commands", ("command", "shell", "script", "expect", "raw")),
    (
        "control",
        (
            "debug",
            "set_fact",
            "fail",
            "assert",
            "meta",
            "pause",
            "wait_for",
            "include_",
            "import_",
            "ping",
        ),
    ),
    (
        "network",
        (
            "uri",
            "url",
            "http",
            "git",
            "firewall",
            "ufw",
            "iptables",
            "nftables",
            "dns",
            "route",
            "vlan",
            "bgp",
            "ospf",
            "interface",
            "net_",
        ),
    ),
)

_NETWORK_COLLECTIONS: tuple[str, ...] = (
    "ansible.netcommon",
    "cisco.",
    "arista.",
    "junipernetworks.",
    "vyos.",
    "frr.",
    "f5networks.",
    "fortinet.",
)


def validate_module_fqcn(fqcn: str) -> str:
    """Strictly validate an Ansible module FQCN or short name against option/command injection."""
    if not fqcn or len(fqcn) > FQCN_MAX_LENGTH or not _FQCN_RE.fullmatch(fqcn):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.MODULE_INVALID_FQCN,
            detail=(
                "Module FQCN must contain 1 to 4 dot-separated alphanumeric/underscore segments."
            ),
        )
    return fqcn


def _split_fqcn(fqcn: str) -> tuple[str, str]:
    """Return (collection, short_name) for a module FQCN or short name."""
    if "." not in fqcn:
        return "ansible.builtin", fqcn
    collection, short_name = fqcn.rsplit(".", 1)
    return collection, short_name


def _canonical_curated_key(fqcn: str) -> str:
    if "." not in fqcn:
        return f"ansible.builtin.{fqcn}"
    return fqcn


def classify_module(fqcn: str) -> tuple[ModuleCategory, bool]:
    """Return (category, is_curated) for a module FQCN."""
    curated_key = _canonical_curated_key(fqcn)
    if curated_key in CURATED_MODULES:
        return CURATED_MODULES[curated_key], True

    collection, short_name = _split_fqcn(fqcn)
    lower_collection = collection.lower()
    lower_short = short_name.lower()

    if any(lower_collection.startswith(prefix) for prefix in _NETWORK_COLLECTIONS):
        return "network", False

    tokens = {part for part in lower_short.split("_") if part}
    for category, keywords in _CATEGORY_KEYWORDS:
        for kw in keywords:
            if kw in tokens or lower_short == kw or lower_short.startswith(kw):
                return category, False
    return "other", False


def _find_ansible_doc_binary() -> str:
    preferred = Path("/usr/bin/ansible-doc")
    if preferred.is_file():
        return str(preferred)
    found = shutil.which("ansible-doc")
    if found:
        return found
    raise AppError(
        status_code=503,
        error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
        detail="ansible-doc executable is not available on this host.",
    )


class _StreamLimitExceededError(Exception):
    """Internal signal raised when subprocess stdout exceeds its byte cap."""


async def _read_stream_bounded(
    stream: asyncio.StreamReader | None,
    *,
    max_bytes: int,
    discard_overflow: bool,
) -> bytes:
    """Read from an asyncio StreamReader incrementally with strict memory bounds."""
    if stream is None:
        return b""

    chunks: list[bytes] = []
    captured = 0
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            break
        if captured + len(chunk) > max_bytes:
            if discard_overflow:
                remaining = max_bytes - captured
                if remaining > 0:
                    chunks.append(chunk[:remaining])
                    captured = max_bytes
                # Keep draining so the subprocess never deadlocks on a full pipe.
                continue
            raise _StreamLimitExceededError()
        chunks.append(chunk)
        captured += len(chunk)
    return b"".join(chunks)


def _normalize_description_lines(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip()
        return [stripped] if stripped else []
    if isinstance(raw, list):
        return [str(item) for item in raw if item is not None and str(item).strip()]
    return [str(raw)]


def _normalize_options(
    raw_options: Any,
    *,
    depth: int = 0,
) -> list[ModuleOptionSchema]:
    if not isinstance(raw_options, Mapping) or depth >= MAX_OPTION_DEPTH:
        return []

    parsed: list[ModuleOptionSchema] = []
    for opt_name, raw_spec in raw_options.items():
        if not isinstance(raw_spec, Mapping):
            continue

        raw_type = raw_spec.get("type")
        opt_type = str(raw_type) if raw_type is not None else "str"
        raw_elements = raw_spec.get("elements")
        elements = str(raw_elements) if raw_elements is not None else None
        required = bool(raw_spec.get("required", False))
        default = raw_spec.get("default", None)

        raw_choices = raw_spec.get("choices")
        choices = list(raw_choices) if isinstance(raw_choices, list) else None

        description = _normalize_description_lines(raw_spec.get("description"))

        raw_aliases = raw_spec.get("aliases")
        aliases = [str(a) for a in raw_aliases] if isinstance(raw_aliases, list) else []

        raw_suboptions = raw_spec.get("suboptions")
        suboptions: list[ModuleOptionSchema] | None = None
        if isinstance(raw_suboptions, Mapping) and raw_suboptions:
            nested = _normalize_options(raw_suboptions, depth=depth + 1)
            suboptions = nested or None

        parsed.append(
            ModuleOptionSchema(
                name=str(opt_name),
                type=opt_type,
                elements=elements,
                required=required,
                default=default,
                choices=choices,
                description=description,
                aliases=aliases,
                suboptions=suboptions,
            )
        )

    parsed.sort(key=lambda item: (0 if item.required else 1, item.name))
    return parsed


def _normalize_examples(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw.strip() or None
    if isinstance(raw, list):
        joined = "\n".join(str(item) for item in raw if item is not None).strip()
        return joined or None
    return str(raw).strip() or None


class ModuleCatalogService:
    """In-memory cached Ansible module catalog and per-module option schema provider."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._catalog_cache: list[ModuleCatalogItem] | None = None
        self._detail_cache: OrderedDict[str, ModuleDetailResponse] = OrderedDict()
        self._refreshed_at: datetime | None = None

    async def _run_ansible_doc(
        self,
        args: list[str],
        *,
        timeout_seconds: int,
        max_stdout_bytes: int,
    ) -> dict[str, Any]:
        """Execute ansible-doc with explicit argv list, isolated ANSIBLE_CONFIG, and strict caps."""
        binary = _find_ansible_doc_binary()
        bin_dir = str(Path(binary).parent)
        path_entries = ["/usr/local/bin", "/usr/bin", "/bin"]
        if bin_dir not in path_entries:
            path_entries.insert(0, bin_dir)

        argv = [binary, *args]

        with tempfile.TemporaryDirectory(prefix="ansiblete_doc_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            cfg_path = tmp_path / "ansible.cfg"
            cfg_path.write_text(_MINIMAL_ANSIBLE_DOC_CFG, encoding="utf-8")

            env = {
                "PATH": ":".join(path_entries),
                "LANG": "C.UTF-8",
                "LC_ALL": "C.UTF-8",
                "HOME": tmp_dir,
                "ANSIBLE_HOME": str(tmp_path / "ansible_home"),
                "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp"),
                "ANSIBLE_CONFIG": str(cfg_path),
                "ANSIBLE_NOCOLOR": "1",
                "ANSIBLE_NO_TARGET_SYSLOG": "1",
                "ANSIBLE_DEPRECATION_WARNINGS": "False",
                "ANSIBLE_ACTION_WARNINGS": "False",
                "ANSIBLE_COMMAND_WARNINGS": "False",
            }

            try:
                proc = await asyncio.create_subprocess_exec(
                    *argv,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=tmp_dir,
                    env=env,
                )
            except OSError:
                logger.exception("Failed to spawn ansible-doc subprocess")
                raise AppError(
                    status_code=503,
                    error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
                    detail="Failed to execute ansible-doc.",
                ) from None

            async def _collect_output() -> tuple[bytes, bytes, int]:
                stdout_bytes, stderr_bytes = await asyncio.gather(
                    _read_stream_bounded(
                        proc.stdout,
                        max_bytes=max_stdout_bytes,
                        discard_overflow=False,
                    ),
                    _read_stream_bounded(
                        proc.stderr,
                        max_bytes=MAX_STDERR_CAPTURE_BYTES,
                        discard_overflow=True,
                    ),
                )
                returncode = await proc.wait()
                return stdout_bytes, stderr_bytes, returncode

            try:
                stdout_bytes, stderr_bytes, returncode = await asyncio.wait_for(
                    _collect_output(),
                    timeout=float(timeout_seconds),
                )
            except TimeoutError:
                with suppress(ProcessLookupError):
                    proc.kill()
                with suppress(Exception):
                    await proc.wait()
                raise AppError(
                    status_code=504,
                    error_code=ErrorCode.MODULE_CATALOG_TIMEOUT,
                    detail="ansible-doc execution timed out.",
                ) from None
            except _StreamLimitExceededError:
                with suppress(ProcessLookupError):
                    proc.kill()
                with suppress(Exception):
                    await proc.wait()
                raise AppError(
                    status_code=503,
                    error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
                    detail="ansible-doc output exceeded maximum allowed size.",
                ) from None

            if returncode != 0:
                stderr_snippet = stderr_bytes.decode("utf-8", errors="replace").strip()[:500]
                logger.warning(
                    "ansible-doc exited with code %s: %s",
                    returncode,
                    stderr_snippet,
                )
                raise AppError(
                    status_code=503,
                    error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
                    detail="ansible-doc failed to retrieve module metadata.",
                )

            try:
                parsed = json.loads(stdout_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise AppError(
                    status_code=503,
                    error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
                    detail="ansible-doc returned invalid JSON output.",
                ) from None

            if not isinstance(parsed, dict):
                raise AppError(
                    status_code=503,
                    error_code=ErrorCode.MODULE_CATALOG_UNAVAILABLE,
                    detail="ansible-doc output must be a JSON object.",
                )
            return parsed

    def _build_catalog_items(self, raw_catalog: Mapping[str, Any]) -> list[ModuleCatalogItem]:
        items: list[ModuleCatalogItem] = []
        for raw_fqcn, raw_desc in raw_catalog.items():
            fqcn = str(raw_fqcn).strip()
            if not fqcn or not _FQCN_RE.fullmatch(fqcn):
                continue
            collection, short_name = _split_fqcn(fqcn)
            category, is_curated = classify_module(fqcn)
            short_description = (
                raw_desc.strip() if isinstance(raw_desc, str) else str(raw_desc or "").strip()
            )
            items.append(
                ModuleCatalogItem(
                    fqcn=fqcn,
                    short_name=short_name,
                    collection=collection,
                    short_description=short_description,
                    category=category,
                    is_curated=is_curated,
                )
            )

        # Curated modules surface first for the Constructor palette, then sorted by FQCN.
        items.sort(key=lambda item: (0 if item.is_curated else 1, item.fqcn))
        return items

    async def _ensure_catalog_loaded(
        self,
        *,
        timeout_seconds: int,
    ) -> tuple[list[ModuleCatalogItem], bool]:
        if self._catalog_cache is not None:
            return self._catalog_cache, True

        async with self._lock:
            if self._catalog_cache is not None:
                return self._catalog_cache, True
            raw = await self._run_ansible_doc(
                ["-t", "module", "-l", "-j"],
                timeout_seconds=timeout_seconds,
                max_stdout_bytes=MAX_CATALOG_STDOUT_BYTES,
            )
            self._catalog_cache = self._build_catalog_items(raw)
            self._refreshed_at = utcnow()
            return self._catalog_cache, False

    async def list_modules(
        self,
        *,
        search: str | None = None,
        category: ModuleCategory | None = None,
        curated_only: bool = False,
        limit: int = 50,
        offset: int = 0,
        timeout_seconds: int = 30,
    ) -> ModuleCatalogListResponse:
        """List and filter Ansible modules from the cached ansible-doc catalog."""
        catalog, cached = await self._ensure_catalog_loaded(timeout_seconds=timeout_seconds)

        filtered = catalog
        if curated_only:
            filtered = [item for item in filtered if item.is_curated]
        if category is not None:
            filtered = [item for item in filtered if item.category == category]

        needle = search.strip().lower() if search and search.strip() else None
        if needle is not None:
            matched: list[ModuleCatalogItem] = []
            for item in filtered:
                if (
                    needle in item.fqcn.lower()
                    or needle in item.short_name.lower()
                    or needle in item.short_description.lower()
                    or needle in item.collection.lower()
                ):
                    matched.append(item)

            def _search_rank(item: ModuleCatalogItem) -> tuple[int, int, str]:
                lower_short = item.short_name.lower()
                lower_fqcn = item.fqcn.lower()
                if lower_short == needle or lower_fqcn == needle:
                    rank = 0
                elif lower_short.startswith(needle) or lower_fqcn.startswith(needle):
                    rank = 1
                elif needle in lower_short:
                    rank = 2
                else:
                    rank = 3
                return (rank, 0 if item.is_curated else 1, item.fqcn)

            matched.sort(key=_search_rank)
            filtered = matched

        total = len(filtered)
        curated_count = sum(1 for item in filtered if item.is_curated)
        page_items = filtered[offset : offset + limit]

        return ModuleCatalogListResponse(
            items=page_items,
            total=total,
            curated_count=curated_count,
            categories=list(MODULE_CATEGORIES),
            cached=cached,
        )

    def _parse_module_detail(
        self,
        requested_fqcn: str,
        raw_payload: Mapping[str, Any],
    ) -> ModuleDetailResponse:
        if not raw_payload:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.MODULE_NOT_FOUND,
                detail=f"Ansible module '{requested_fqcn}' was not found.",
            )

        entry = raw_payload.get(requested_fqcn)
        if not isinstance(entry, Mapping):
            # Fall back to the first mapping entry if ansible-doc keyed by canonical FQCN.
            first_entry = next(
                (val for val in raw_payload.values() if isinstance(val, Mapping)),
                None,
            )
            if first_entry is None:
                raise AppError(
                    status_code=404,
                    error_code=ErrorCode.MODULE_NOT_FOUND,
                    detail=f"Ansible module '{requested_fqcn}' was not found.",
                )
            entry = first_entry

        raw_doc = entry.get("doc")
        if not isinstance(raw_doc, Mapping):
            raise AppError(
                status_code=404,
                error_code=ErrorCode.MODULE_NOT_FOUND,
                detail=f"Documentation metadata for module '{requested_fqcn}' is unavailable.",
            )

        plugin_name = raw_doc.get("plugin_name")
        canonical_fqcn = (
            str(plugin_name).strip()
            if isinstance(plugin_name, str) and plugin_name.strip()
            else requested_fqcn
        )
        collection_from_fqcn, short_from_fqcn = _split_fqcn(canonical_fqcn)

        raw_collection = raw_doc.get("collection")
        collection = (
            str(raw_collection).strip()
            if isinstance(raw_collection, str) and raw_collection.strip()
            else collection_from_fqcn
        )
        raw_module = raw_doc.get("module")
        short_name = (
            str(raw_module).strip()
            if isinstance(raw_module, str) and raw_module.strip()
            else short_from_fqcn
        )

        raw_short_desc = raw_doc.get("short_description")
        short_description = str(raw_short_desc).strip() if raw_short_desc is not None else ""
        description = _normalize_description_lines(raw_doc.get("description"))
        category, is_curated = classify_module(canonical_fqcn)
        options = _normalize_options(raw_doc.get("options"))
        examples = _normalize_examples(entry.get("examples"))

        return ModuleDetailResponse(
            fqcn=canonical_fqcn,
            short_name=short_name,
            collection=collection,
            short_description=short_description,
            description=description,
            category=category,
            is_curated=is_curated,
            options=options,
            examples=examples,
        )

    def _put_detail_cache(self, cache_key: str, detail: ModuleDetailResponse) -> None:
        self._detail_cache[cache_key] = detail
        self._detail_cache.move_to_end(cache_key)
        while len(self._detail_cache) > MAX_DETAIL_CACHE_ENTRIES:
            self._detail_cache.popitem(last=False)

    async def get_module_detail(
        self,
        fqcn: str,
        *,
        timeout_seconds: int = 30,
    ) -> ModuleDetailResponse:
        """Fetch and cache normalized metadata and option schemas for a single Ansible module."""
        validated_fqcn = validate_module_fqcn(fqcn)

        async with self._lock:
            cached = self._detail_cache.get(validated_fqcn)
            if cached is not None:
                self._detail_cache.move_to_end(validated_fqcn)
                return cached

            raw = await self._run_ansible_doc(
                ["-t", "module", "-j", "--", validated_fqcn],
                timeout_seconds=timeout_seconds,
                max_stdout_bytes=MAX_DETAIL_STDOUT_BYTES,
            )
            detail = self._parse_module_detail(validated_fqcn, raw)
            self._put_detail_cache(validated_fqcn, detail)
            if detail.fqcn != validated_fqcn:
                self._put_detail_cache(detail.fqcn, detail)
            return detail

    async def refresh(
        self,
        *,
        timeout_seconds: int = 30,
    ) -> ModuleCatalogRefreshResponse:
        """Clear catalog & schema caches and reload module list from ansible-doc."""
        async with self._lock:
            self._catalog_cache = None
            self._detail_cache.clear()
            raw = await self._run_ansible_doc(
                ["-t", "module", "-l", "-j"],
                timeout_seconds=timeout_seconds,
                max_stdout_bytes=MAX_CATALOG_STDOUT_BYTES,
            )
            items = self._build_catalog_items(raw)
            refreshed_at = utcnow()
            self._catalog_cache = items
            self._refreshed_at = refreshed_at
            curated_count = sum(1 for item in items if item.is_curated)
            return ModuleCatalogRefreshResponse(
                refreshed=True,
                total=len(items),
                curated_count=curated_count,
                refreshed_at=refreshed_at,
            )

    def clear_cache(self) -> None:
        """Clear in-memory caches synchronously (primarily for test isolation)."""
        self._catalog_cache = None
        self._detail_cache.clear()
        self._refreshed_at = None


_module_catalog_service = ModuleCatalogService()


def get_module_catalog_service() -> ModuleCatalogService:
    """FastAPI dependency returning the process-wide ModuleCatalogService."""
    return _module_catalog_service
