"""Safe ansible-inventory parser, effective vars precedence engine, and YAML CRUD service."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import shutil
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import anyio
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError

from app.core.errors import AppError, ErrorCode
from app.schemas.inventory import (
    EffectiveVarsResponse,
    InventoryEdge,
    InventoryGroupMutationResponse,
    InventoryGroupNode,
    InventoryHostMutationResponse,
    InventoryHostNode,
    InventoryTopologyResponse,
    InventoryVarsFileResponse,
    VariableProvenanceEntry,
    VarOverrideEntry,
    VarSourceLayer,
    validate_group_name_value,
    validate_host_name_value,
)
from app.services.project_files import (
    assert_no_symlinks_in_tree,
    delete_project_file,
    inspect_project_path,
    list_project_files,
    read_project_file,
    resolve_project_path,
    write_project_file,
)

logger = logging.getLogger(__name__)

DEFAULT_INVENTORY_PATH = "inventory/hosts.yml"
_ALLOWED_DIR_VAR_SUFFIXES: frozenset[str] = frozenset({"", ".yml", ".yaml", ".json"})

_MINIMAL_ANSIBLE_CFG_NO_VARS = """[defaults]
vars_plugins_enabled =
force_valid_group_names = never

[inventory]
enable_plugins = yaml, ini
"""

_MINIMAL_ANSIBLE_CFG_WITH_VARS = """[defaults]
vars_plugins_enabled = host_group_vars
force_valid_group_names = never

[inventory]
enable_plugins = yaml, ini
"""

_TRAVERSAL_MARKERS: tuple[str, ...] = ("..", "/", "\\", "\x00")


@dataclass(frozen=True, slots=True)
class ResolvedInventoryTarget:
    relative_path: str
    resolved_path: Path
    kind: Literal["file", "directory"]


@dataclass(slots=True)
class _VarWinner:
    value: Any
    source_layer: VarSourceLayer
    source_path: str
    source_entity: str | None


@dataclass(slots=True)
class _GroupRef:
    name: str
    parent_group: str | None
    container: CommentedMap


def validate_group_name(name: str) -> str:
    """Validate a group identifier for path/query parameters (400 on failure)."""
    try:
        return validate_group_name_value(name)
    except ValueError as exc:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_IDENTIFIER,
            detail=str(exc),
        ) from None


def validate_host_name(name: str) -> str:
    """Validate a host identifier for path/query parameters (400 on failure)."""
    try:
        return validate_host_name_value(name)
    except ValueError as exc:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_IDENTIFIER,
            detail=str(exc),
        ) from None


def _make_yaml(*, explicit_start: bool = False) -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.width = 4096
    yaml.explicit_start = explicit_start
    return yaml


def _to_plain_python(value: Any) -> Any:
    """Recursively convert ruamel.yaml types into JSON-serializable built-in Python values."""
    if value is None:
        return None
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if isinstance(value, str):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _to_plain_python(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_plain_python(item) for item in value]
    return str(value)


def _to_plain_dict(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively convert a mapping into a plain JSON-serializable dict."""
    return {str(k): _to_plain_python(v) for k, v in mapping.items()}


def _dict_to_commented_map(data: Mapping[str, Any]) -> CommentedMap:
    cmap = CommentedMap()
    for key, value in data.items():
        if isinstance(value, Mapping):
            cmap[str(key)] = _dict_to_commented_map(value)
        elif isinstance(value, list):
            cmap[str(key)] = [
                _dict_to_commented_map(item) if isinstance(item, Mapping) else item
                for item in value
            ]
        else:
            cmap[str(key)] = value
    return cmap


def _sync_commented_map(
    target: CommentedMap,
    updates: Mapping[str, Any],
    *,
    replace: bool,
) -> None:
    """Mutate a ruamel.yaml CommentedMap in place so existing inline comments survive updates."""
    if replace:
        new_keys = {str(k) for k in updates}
        for existing_key in list(target.keys()):
            if str(existing_key) not in new_keys:
                del target[existing_key]

    for raw_key, value in updates.items():
        key = str(raw_key)
        if key in target and isinstance(target[key], CommentedMap) and isinstance(value, Mapping):
            _sync_commented_map(target[key], value, replace=True)
        elif isinstance(value, Mapping):
            target[key] = _dict_to_commented_map(value)
        elif isinstance(value, list):
            target[key] = [
                _dict_to_commented_map(item) if isinstance(item, Mapping) else item
                for item in value
            ]
        else:
            target[key] = value


def _dump_commented_yaml(
    doc: CommentedMap,
    *,
    original_text: str | None = None,
    was_empty_document: bool = False,
) -> str:
    """Serialize a CommentedMap while preserving document start markers and leading comments."""
    if original_text is None:
        yaml = _make_yaml(explicit_start=True)
        buf = io.StringIO()
        yaml.dump(doc, buf)
        return buf.getvalue()

    has_explicit_start = original_text.lstrip().startswith("---")
    if was_empty_document:
        preserved_comments = [
            line for line in original_text.splitlines() if line.strip().startswith("#")
        ]
        yaml = _make_yaml(explicit_start=False)
        buf = io.StringIO()
        yaml.dump(doc, buf)
        body = buf.getvalue()
        parts: list[str] = []
        if has_explicit_start:
            parts.append("---")
        parts.extend(preserved_comments)
        header = "\n".join(parts)
        if header:
            return f"{header}\n{body}"
        return body

    yaml = _make_yaml(explicit_start=has_explicit_start)
    buf = io.StringIO()
    yaml.dump(doc, buf)
    return buf.getvalue()


def _parse_yaml_mapping(content: str, *, source_label: str) -> tuple[CommentedMap, bool]:
    """Parse YAML content expecting a mapping or empty/comment-only document."""
    yaml = _make_yaml()
    try:
        loaded = yaml.load(content)
    except YAMLError:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_YAML,
            detail=f"Invalid YAML syntax in '{source_label}'.",
        ) from None

    if loaded is None:
        return CommentedMap(), True
    if not isinstance(loaded, CommentedMap):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_YAML,
            detail=f"YAML document '{source_label}' must have a mapping at its root.",
        )
    return loaded, False


def resolve_inventory_target(
    project_root: Path,
    inventory_path: str | None,
    default_inventory: str | None,
) -> ResolvedInventoryTarget:
    """Resolve and symlink-audit an inventory path strictly inside project_root."""
    candidate = (inventory_path or "").strip()
    if not candidate:
        candidate = (default_inventory or "").strip() or DEFAULT_INVENTORY_PATH

    resolved = resolve_project_path(project_root, candidate, allow_root=False)
    root_resolved = project_root.resolve(strict=False)
    normalized_rel = resolved.relative_to(root_resolved).as_posix()

    kind = inspect_project_path(project_root, normalized_rel)
    if kind == "missing":
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_NOT_FOUND,
            detail=f"Inventory path '{normalized_rel}' was not found.",
        )

    # Pre-flight symlink audit on the inventory target and all Ansible vars/config locations.
    assert_no_symlinks_in_tree(project_root, normalized_rel)
    assert_no_symlinks_in_tree(project_root, "group_vars")
    assert_no_symlinks_in_tree(project_root, "host_vars")
    inspect_project_path(project_root, "ansible.cfg")

    parent_rel = Path(normalized_rel).parent.as_posix()
    if parent_rel and parent_rel != ".":
        assert_no_symlinks_in_tree(project_root, f"{parent_rel}/group_vars")
        assert_no_symlinks_in_tree(project_root, f"{parent_rel}/host_vars")

    return ResolvedInventoryTarget(
        relative_path=normalized_rel,
        resolved_path=resolved,
        kind=kind,
    )


def _find_ansible_inventory_binary() -> str:
    found = shutil.which("ansible-inventory")
    if found:
        return found
    fallback = Path("/usr/bin/ansible-inventory")
    if fallback.is_file():
        return str(fallback)
    raise AppError(
        status_code=500,
        error_code=ErrorCode.INVENTORY_EXECUTION_FAILED,
        detail="ansible-inventory executable is not available on this host.",
    )


def _validate_discovered_identifier(name: str, *, kind: Literal["group", "host"]) -> None:
    """Validate an inventory group or host name discovered from an inventory source."""
    if any(marker in name for marker in _TRAVERSAL_MARKERS):
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail=f"Inventory {kind} name contains forbidden path traversal characters.",
        )
    if kind == "group":
        validate_group_name(name)
    else:
        validate_host_name(name)


def _validate_inventory_payload_identifiers(payload: Mapping[str, Any]) -> None:
    """Reject any traversal or invalid group/host identifiers before enabling vars plugins."""
    group_names: set[str] = set()
    host_names: set[str] = set()

    for key, value in payload.items():
        if key == "_meta":
            if isinstance(value, Mapping):
                hostvars = value.get("hostvars")
                if isinstance(hostvars, Mapping):
                    for host_name in hostvars:
                        host_names.add(str(host_name))
            continue

        group_names.add(str(key))
        if isinstance(value, Mapping):
            raw_children = value.get("children")
            if isinstance(raw_children, list):
                for child in raw_children:
                    group_names.add(str(child))
            raw_hosts = value.get("hosts")
            if isinstance(raw_hosts, list):
                for host in raw_hosts:
                    host_names.add(str(host))

    for group_name in sorted(group_names):
        _validate_discovered_identifier(group_name, kind="group")
    for host_name in sorted(host_names):
        _validate_discovered_identifier(host_name, kind="host")


async def _exec_ansible_inventory(
    project_root: Path,
    resolved_inventory_path: Path,
    *,
    timeout_seconds: int,
    export: bool,
    enable_vars_plugins: bool,
) -> dict[str, Any]:
    """Execute ansible-inventory --list safely without shell interpolation."""
    binary = _find_ansible_inventory_binary()
    bin_dir = str(Path(binary).parent)
    path_entries = ["/usr/local/bin", "/usr/bin", "/bin"]
    if bin_dir not in path_entries:
        path_entries.insert(0, bin_dir)

    args = [binary, "-i", str(resolved_inventory_path), "--list"]
    if export:
        args.append("--export")

    cfg_text = (
        _MINIMAL_ANSIBLE_CFG_WITH_VARS if enable_vars_plugins else _MINIMAL_ANSIBLE_CFG_NO_VARS
    )
    vars_enabled_value = "host_group_vars" if enable_vars_plugins else ""

    with tempfile.TemporaryDirectory(prefix="ansiblete_inv_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        cfg_path = tmp_path / "ansible.cfg"
        cfg_path.write_text(cfg_text, encoding="utf-8")

        env = {
            "PATH": ":".join(path_entries),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "HOME": tmp_dir,
            "ANSIBLE_HOME": str(tmp_path / "ansible_home"),
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp"),
            "ANSIBLE_CONFIG": str(cfg_path),
            "ANSIBLE_INVENTORY_ENABLED": "yaml,ini",
            "ANSIBLE_VARS_ENABLED": vars_enabled_value,
            "ANSIBLE_FORCE_VALID_GROUP_NAMES": "never",
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_NO_TARGET_SYSLOG": "1",
            "ANSIBLE_DEPRECATION_WARNINGS": "False",
            "ANSIBLE_LOCALHOST_WARNING": "False",
            "ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED": "True",
        }

        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(project_root),
                env=env,
            )
        except OSError:
            logger.exception("Failed to spawn ansible-inventory subprocess")
            raise AppError(
                status_code=500,
                error_code=ErrorCode.INVENTORY_EXECUTION_FAILED,
                detail="Failed to execute ansible-inventory.",
            ) from None

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(),
                timeout=float(timeout_seconds),
            )
        except TimeoutError:
            with suppress(ProcessLookupError):
                proc.kill()
            with suppress(Exception):
                await proc.wait()
            raise AppError(
                status_code=504,
                error_code=ErrorCode.INVENTORY_TIMEOUT,
                detail="Inventory parsing timed out.",
            ) from None

        if proc.returncode != 0:
            stderr_snippet = stderr_bytes.decode("utf-8", errors="replace").strip()[:500]
            logger.warning(
                "ansible-inventory exited with code %s: %s",
                proc.returncode,
                stderr_snippet,
            )
            raise AppError(
                status_code=422,
                error_code=ErrorCode.INVENTORY_PARSE_FAILED,
                detail="Failed to parse Ansible inventory.",
            )

        try:
            parsed = json.loads(stdout_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AppError(
                status_code=422,
                error_code=ErrorCode.INVENTORY_PARSE_FAILED,
                detail="ansible-inventory returned invalid JSON output.",
            ) from None

        if not isinstance(parsed, dict):
            raise AppError(
                status_code=422,
                error_code=ErrorCode.INVENTORY_PARSE_FAILED,
                detail="ansible-inventory output must be a JSON object.",
            )
        return parsed


async def _run_ansible_inventory(
    project_root: Path,
    resolved_inventory_path: Path,
    *,
    timeout_seconds: int,
    export: bool = False,
) -> dict[str, Any]:
    """Validate all inventory identifiers with vars plugins off before loading host/group vars."""
    preflight_payload = await _exec_ansible_inventory(
        project_root,
        resolved_inventory_path,
        timeout_seconds=timeout_seconds,
        export=export,
        enable_vars_plugins=False,
    )
    _validate_inventory_payload_identifiers(preflight_payload)

    if export:
        return preflight_payload

    full_payload = await _exec_ansible_inventory(
        project_root,
        resolved_inventory_path,
        timeout_seconds=timeout_seconds,
        export=False,
        enable_vars_plugins=True,
    )
    _validate_inventory_payload_identifiers(full_payload)
    return full_payload


def _extract_yaml_inline_vars(
    project_root: Path,
    relative_path: str,
    *,
    max_bytes: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]] | None:
    """Extract inline group and host vars directly from a YAML inventory via ProjectFileService."""
    file_data = read_project_file(project_root, relative_path, max_bytes=max_bytes)
    yaml = _make_yaml()
    try:
        loaded = yaml.load(file_data.content)
    except YAMLError:
        return None
    if loaded is None:
        return {}, {}
    if not isinstance(loaded, Mapping):
        return None

    # Ensure the document looks like an Ansible YAML inventory (mapping of group -> None|mapping).
    for value in loaded.values():
        if value is not None and not isinstance(value, Mapping):
            return None

    inline_group_vars: dict[str, dict[str, Any]] = {}
    inline_host_vars: dict[str, dict[str, Any]] = {}

    def _visit_group(group_name: str, body: Any) -> None:
        if not isinstance(body, Mapping):
            return
        raw_vars = body.get("vars")
        if isinstance(raw_vars, Mapping):
            group_bucket = inline_group_vars.setdefault(group_name, {})
            for k, v in raw_vars.items():
                group_bucket[str(k)] = _to_plain_python(v)

        raw_hosts = body.get("hosts")
        if isinstance(raw_hosts, Mapping):
            for host_name, host_body in raw_hosts.items():
                if isinstance(host_body, Mapping):
                    host_bucket = inline_host_vars.setdefault(str(host_name), {})
                    for k, v in host_body.items():
                        host_bucket[str(k)] = _to_plain_python(v)

        raw_children = body.get("children")
        if isinstance(raw_children, Mapping):
            for child_name, child_body in raw_children.items():
                _visit_group(str(child_name), child_body)

    for top_group, top_body in loaded.items():
        _visit_group(str(top_group), top_body)

    return inline_group_vars, inline_host_vars


def _extract_export_inline_vars(
    export_payload: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Extract inline group and host vars from `ansible-inventory --list --export` JSON."""
    inline_group_vars: dict[str, dict[str, Any]] = {}
    inline_host_vars: dict[str, dict[str, Any]] = {}

    for key, value in export_payload.items():
        if key == "_meta":
            if isinstance(value, Mapping):
                hostvars = value.get("hostvars")
                if isinstance(hostvars, Mapping):
                    for host_name, hvars in hostvars.items():
                        if isinstance(hvars, Mapping):
                            inline_host_vars[str(host_name)] = _to_plain_python(hvars)
            continue
        if isinstance(value, Mapping):
            gvars = value.get("vars")
            if isinstance(gvars, Mapping):
                inline_group_vars[str(key)] = _to_plain_python(gvars)

    return inline_group_vars, inline_host_vars


def _var_base_dirs_for_inventory(
    inventory_rel_path: str,
    vars_folder: Literal["group_vars", "host_vars"],
) -> list[str]:
    """Return ordered vars directories (inventory-adjacent first, then project root)."""
    dirs: list[str] = []
    parent_rel = Path(inventory_rel_path).parent.as_posix()
    if parent_rel and parent_rel != ".":
        dirs.append(f"{parent_rel}/{vars_folder}")
    if vars_folder not in dirs:
        dirs.append(vars_folder)
    return dirs


def _is_loadable_dir_var_file(rel_path: str, base_rel: str) -> bool:
    """Filter files inside a directory-based group_vars/<name>/ or host_vars/<name>/."""
    inner_rel = rel_path[len(base_rel) :].lstrip("/")
    if not inner_rel:
        return False
    parts = inner_rel.split("/")
    for part in parts:
        if not part or part.startswith(".") or part.endswith("~"):
            return False
    suffix = Path(parts[-1]).suffix.lower()
    return suffix in _ALLOWED_DIR_VAR_SUFFIXES


def _load_var_sources_for_base(
    project_root: Path,
    base_dir_rel: str,
    target_name: str,
    *,
    max_bytes: int,
) -> list[tuple[str, dict[str, Any]]]:
    """Load variable mappings from file or directory sources via ProjectFileService."""
    sources: list[tuple[str, dict[str, Any]]] = []

    no_ext_rel = f"{base_dir_rel}/{target_name}"
    yml_rel = f"{base_dir_rel}/{target_name}.yml"
    yaml_rel = f"{base_dir_rel}/{target_name}.yaml"

    # Inspect all candidate paths first so any symlink triggers 403 PROJECT_PATH_TRAVERSAL.
    no_ext_kind = inspect_project_path(project_root, no_ext_rel)
    yml_kind = inspect_project_path(project_root, yml_rel)
    yaml_kind = inspect_project_path(project_root, yaml_rel)

    if no_ext_kind == "file":
        file_data = read_project_file(project_root, no_ext_rel, max_bytes=max_bytes)
        parsed, _ = _parse_yaml_mapping(file_data.content, source_label=no_ext_rel)
        sources.append((no_ext_rel, _to_plain_python(parsed)))
    elif no_ext_kind == "directory":
        assert_no_symlinks_in_tree(project_root, no_ext_rel)
        listing = list_project_files(project_root, no_ext_rel, recursive=True)
        file_paths = sorted(
            entry.path
            for entry in listing.items
            if entry.kind == "file" and _is_loadable_dir_var_file(entry.path, no_ext_rel)
        )
        for file_rel in file_paths:
            file_data = read_project_file(project_root, file_rel, max_bytes=max_bytes)
            parsed, _ = _parse_yaml_mapping(file_data.content, source_label=file_rel)
            sources.append((file_rel, _to_plain_python(parsed)))

    if yml_kind == "file":
        file_data = read_project_file(project_root, yml_rel, max_bytes=max_bytes)
        parsed, _ = _parse_yaml_mapping(file_data.content, source_label=yml_rel)
        sources.append((yml_rel, _to_plain_python(parsed)))

    if yaml_kind == "file":
        file_data = read_project_file(project_root, yaml_rel, max_bytes=max_bytes)
        parsed, _ = _parse_yaml_mapping(file_data.content, source_label=yaml_rel)
        sources.append((yaml_rel, _to_plain_python(parsed)))

    return sources


def _load_all_var_sources(
    project_root: Path,
    inventory_rel_path: str,
    vars_folder: Literal["group_vars", "host_vars"],
    target_name: str,
    *,
    max_bytes: int,
) -> list[tuple[str, dict[str, Any]]]:
    """Load vars sources across inventory-adjacent and project-root vars directories."""
    all_sources: list[tuple[str, dict[str, Any]]] = []
    for base_dir in _var_base_dirs_for_inventory(inventory_rel_path, vars_folder):
        all_sources.extend(
            _load_var_sources_for_base(project_root, base_dir, target_name, max_bytes=max_bytes)
        )
    return all_sources


def _build_topology_from_raw(
    raw_payload: dict[str, Any],
    *,
    inventory_rel_path: str,
    inline_group_vars: dict[str, dict[str, Any]],
    file_group_vars: dict[str, dict[str, Any]],
) -> InventoryTopologyResponse:
    """Normalize raw `ansible-inventory --list` JSON into React Flow + dagre topology."""
    raw_meta = raw_payload.get("_meta")
    raw_hostvars: dict[str, dict[str, Any]] = {}
    if isinstance(raw_meta, Mapping):
        hostvars_obj = raw_meta.get("hostvars")
        if isinstance(hostvars_obj, Mapping):
            for host_name, hvars in hostvars_obj.items():
                raw_hostvars[str(host_name)] = (
                    _to_plain_python(hvars) if isinstance(hvars, Mapping) else {}
                )

    group_children: dict[str, set[str]] = {}
    group_hosts: dict[str, set[str]] = {}
    group_raw_vars: dict[str, dict[str, Any]] = {}
    all_group_names: set[str] = set()

    for key, value in raw_payload.items():
        if key == "_meta":
            continue
        group_name = str(key)
        all_group_names.add(group_name)
        children_set = group_children.setdefault(group_name, set())
        hosts_set = group_hosts.setdefault(group_name, set())
        if isinstance(value, Mapping):
            raw_children = value.get("children")
            if isinstance(raw_children, list):
                for child in raw_children:
                    child_name = str(child)
                    children_set.add(child_name)
                    all_group_names.add(child_name)
            raw_hosts = value.get("hosts")
            if isinstance(raw_hosts, list):
                for host in raw_hosts:
                    hosts_set.add(str(host))
            raw_vars = value.get("vars")
            if isinstance(raw_vars, Mapping):
                group_raw_vars[group_name] = _to_plain_python(raw_vars)

    for group_name in all_group_names:
        group_children.setdefault(group_name, set())
        group_hosts.setdefault(group_name, set())

    parent_map: dict[str, set[str]] = {g: set() for g in all_group_names}
    for parent_name, children_set in group_children.items():
        for child_name in children_set:
            parent_map.setdefault(child_name, set()).add(parent_name)

    host_groups_map: dict[str, set[str]] = {h: set() for h in raw_hostvars}
    for group_name, hosts_set in group_hosts.items():
        for host_name in hosts_set:
            host_groups_map.setdefault(host_name, set()).add(group_name)

    sorted_group_names = sorted(all_group_names, key=lambda g: (0 if g == "all" else 1, g))
    groups: list[InventoryGroupNode] = []
    edges: list[InventoryEdge] = []

    for group_name in sorted_group_names:
        children_sorted = sorted(group_children[group_name])
        hosts_sorted = sorted(group_hosts[group_name])
        parents_sorted = sorted(parent_map.get(group_name, set()))

        merged_vars: dict[str, Any] = {}
        merged_vars.update(file_group_vars.get(group_name, {}))
        merged_vars.update(inline_group_vars.get(group_name, {}))
        merged_vars.update(group_raw_vars.get(group_name, {}))

        groups.append(
            InventoryGroupNode(
                name=group_name,
                children=children_sorted,
                hosts=hosts_sorted,
                vars=merged_vars,
                parent_groups=parents_sorted,
            )
        )
        for child_name in children_sorted:
            edges.append(InventoryEdge(source=group_name, target=child_name, kind="group_child"))
        for host_name in hosts_sorted:
            edges.append(InventoryEdge(source=group_name, target=host_name, kind="group_host"))

    hosts: list[InventoryHostNode] = [
        InventoryHostNode(
            name=host_name,
            groups=sorted(host_groups_map.get(host_name, set())),
            vars=raw_hostvars.get(host_name, {}),
        )
        for host_name in sorted(host_groups_map)
    ]

    edges.sort(key=lambda e: (e.kind, e.source, e.target))
    return InventoryTopologyResponse(
        inventory_path=inventory_rel_path,
        groups=groups,
        hosts=hosts,
        edges=edges,
    )


async def _load_inline_vars(
    project_root: Path,
    target: ResolvedInventoryTarget,
    *,
    timeout_seconds: int,
    max_bytes: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load inline inventory vars from YAML via ProjectFileService, falling back to --export."""
    if target.kind == "file":
        yaml_inline = await anyio.to_thread.run_sync(
            lambda: _extract_yaml_inline_vars(
                project_root,
                target.relative_path,
                max_bytes=max_bytes,
            )
        )
        if yaml_inline is not None:
            return yaml_inline

    export_payload = await _run_ansible_inventory(
        project_root,
        target.resolved_path,
        timeout_seconds=timeout_seconds,
        export=True,
    )
    return _extract_export_inline_vars(export_payload)


def _load_file_group_vars_map(
    project_root: Path,
    inventory_rel_path: str,
    group_names: set[str],
    *,
    max_bytes: int,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for group_name in sorted(group_names):
        try:
            validate_group_name_value(group_name)
        except ValueError:
            continue
        sources = _load_all_var_sources(
            project_root,
            inventory_rel_path,
            "group_vars",
            group_name,
            max_bytes=max_bytes,
        )
        merged: dict[str, Any] = {}
        for _, vars_dict in sources:
            merged.update(vars_dict)
        if merged:
            result[group_name] = merged
    return result


async def parse_inventory_topology(
    project_root: Path,
    *,
    inventory_path: str | None,
    default_inventory: str | None,
    timeout_seconds: int,
    max_bytes: int,
) -> InventoryTopologyResponse:
    """Resolve, safely parse via ansible-inventory --list, and return normalized topology."""
    target = await anyio.to_thread.run_sync(
        resolve_inventory_target,
        project_root,
        inventory_path,
        default_inventory,
    )
    raw_payload = await _run_ansible_inventory(
        project_root,
        target.resolved_path,
        timeout_seconds=timeout_seconds,
        export=False,
    )
    inline_group_vars, _ = await _load_inline_vars(
        project_root,
        target,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )

    group_names: set[str] = {str(k) for k in raw_payload if k != "_meta"}
    for k, val in raw_payload.items():
        if k != "_meta" and isinstance(val, Mapping):
            children = val.get("children")
            if isinstance(children, list):
                group_names.update(str(c) for c in children)

    file_group_vars = await anyio.to_thread.run_sync(
        lambda: _load_file_group_vars_map(
            project_root,
            target.relative_path,
            group_names,
            max_bytes=max_bytes,
        )
    )

    return _build_topology_from_raw(
        raw_payload,
        inventory_rel_path=target.relative_path,
        inline_group_vars=inline_group_vars,
        file_group_vars=file_group_vars,
    )


def _compute_group_chain(
    groups_by_name: dict[str, InventoryGroupNode],
    seed_groups: list[str],
) -> list[str]:
    """Compute deterministic parent-to-child topological ordering of ancestor groups."""
    ancestors: set[str] = set()
    stack = list(seed_groups)
    while stack:
        current = stack.pop()
        if current in ancestors:
            continue
        ancestors.add(current)
        node = groups_by_name.get(current)
        if node is not None:
            for parent in node.parent_groups:
                if parent not in ancestors:
                    stack.append(parent)
    if "all" in groups_by_name or ancestors:
        ancestors.add("all")

    depths: dict[str, int] = {}

    def _depth(group_name: str, visiting: set[str]) -> int:
        if group_name == "all":
            return 0
        if group_name in depths:
            return depths[group_name]
        if group_name in visiting:
            return 1
        visiting.add(group_name)
        node = groups_by_name.get(group_name)
        parents = [p for p in (node.parent_groups if node else []) if p in ancestors]
        computed = 1 if not parents else 1 + max(_depth(p, visiting) for p in parents)
        visiting.remove(group_name)
        depths[group_name] = computed
        return computed

    for grp in ancestors:
        depths[grp] = _depth(grp, set())

    return sorted(ancestors, key=lambda g: (0 if g == "all" else 1, depths[g], g))


def _apply_var_layer(
    winners: dict[str, _VarWinner],
    overrides: dict[str, list[VarOverrideEntry]],
    vars_dict: Mapping[str, Any],
    *,
    source_layer: VarSourceLayer,
    source_path: str,
    source_entity: str | None,
) -> None:
    for raw_key, raw_value in vars_dict.items():
        key = str(raw_key)
        value = _to_plain_python(raw_value)
        previous = winners.get(key)
        if previous is not None:
            overrides.setdefault(key, []).append(
                VarOverrideEntry(
                    value=previous.value,
                    source_layer=previous.source_layer,
                    source_path=previous.source_path,
                    source_entity=previous.source_entity,
                )
            )
        winners[key] = _VarWinner(
            value=value,
            source_layer=source_layer,
            source_path=source_path,
            source_entity=source_entity,
        )


def _finalize_effective_vars(
    *,
    target: str,
    target_type: Literal["host", "group"],
    inventory_path: str,
    group_chain: list[str],
    winners: dict[str, _VarWinner],
    overrides: dict[str, list[VarOverrideEntry]],
) -> EffectiveVarsResponse:
    sorted_keys = sorted(winners)
    effective_vars = {k: winners[k].value for k in sorted_keys}
    variables = [
        VariableProvenanceEntry(
            key=k,
            value=winners[k].value,
            source_layer=winners[k].source_layer,
            source_path=winners[k].source_path,
            source_entity=winners[k].source_entity,
            overridden=overrides.get(k, []),
        )
        for k in sorted_keys
    ]
    return EffectiveVarsResponse(
        target=target,
        target_type=target_type,
        inventory_path=inventory_path,
        group_chain=group_chain,
        effective_vars=effective_vars,
        variables=variables,
    )


async def get_host_effective_vars(
    project_root: Path,
    host: str,
    *,
    inventory_path: str | None,
    default_inventory: str | None,
    timeout_seconds: int,
    max_bytes: int,
) -> EffectiveVarsResponse:
    """Compute effective vars and full precedence provenance chain for a host."""
    validated_host = validate_host_name(host)
    target = await anyio.to_thread.run_sync(
        resolve_inventory_target,
        project_root,
        inventory_path,
        default_inventory,
    )
    raw_payload = await _run_ansible_inventory(
        project_root,
        target.resolved_path,
        timeout_seconds=timeout_seconds,
        export=False,
    )
    inline_group_vars, inline_host_vars = await _load_inline_vars(
        project_root,
        target,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    topology = _build_topology_from_raw(
        raw_payload,
        inventory_rel_path=target.relative_path,
        inline_group_vars=inline_group_vars,
        file_group_vars={},
    )

    hosts_by_name = {h.name: h for h in topology.hosts}
    host_node = hosts_by_name.get(validated_host)
    if host_node is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_HOST_NOT_FOUND,
            detail=f"Host '{validated_host}' was not found in inventory '{target.relative_path}'.",
        )

    groups_by_name = {g.name: g for g in topology.groups}
    group_chain = _compute_group_chain(groups_by_name, host_node.groups)

    def _compute() -> EffectiveVarsResponse:
        winners: dict[str, _VarWinner] = {}
        overrides: dict[str, list[VarOverrideEntry]] = {}

        # 1. group_vars/all
        for src_path, src_vars in _load_all_var_sources(
            project_root, target.relative_path, "group_vars", "all", max_bytes=max_bytes
        ):
            _apply_var_layer(
                winners,
                overrides,
                src_vars,
                source_layer="group_vars_all",
                source_path=src_path,
                source_entity="all",
            )

        # 2. inventory inline all
        if "all" in inline_group_vars:
            _apply_var_layer(
                winners,
                overrides,
                inline_group_vars["all"],
                source_layer="inventory_all",
                source_path=target.relative_path,
                source_entity="all",
            )

        non_all_groups = [g for g in group_chain if g != "all"]

        # 3. group_vars/<group> in parent-to-child order
        for grp in non_all_groups:
            for src_path, src_vars in _load_all_var_sources(
                project_root, target.relative_path, "group_vars", grp, max_bytes=max_bytes
            ):
                _apply_var_layer(
                    winners,
                    overrides,
                    src_vars,
                    source_layer="group_vars",
                    source_path=src_path,
                    source_entity=grp,
                )

        # 4. inventory inline <group> in parent-to-child order
        for grp in non_all_groups:
            if grp in inline_group_vars:
                _apply_var_layer(
                    winners,
                    overrides,
                    inline_group_vars[grp],
                    source_layer="inventory_group",
                    source_path=target.relative_path,
                    source_entity=grp,
                )

        # 5. inventory inline <host>
        if validated_host in inline_host_vars:
            _apply_var_layer(
                winners,
                overrides,
                inline_host_vars[validated_host],
                source_layer="inventory_host",
                source_path=target.relative_path,
                source_entity=validated_host,
            )

        # 6. host_vars/<host>
        for src_path, src_vars in _load_all_var_sources(
            project_root, target.relative_path, "host_vars", validated_host, max_bytes=max_bytes
        ):
            _apply_var_layer(
                winners,
                overrides,
                src_vars,
                source_layer="host_vars",
                source_path=src_path,
                source_entity=validated_host,
            )

        return _finalize_effective_vars(
            target=validated_host,
            target_type="host",
            inventory_path=target.relative_path,
            group_chain=group_chain,
            winners=winners,
            overrides=overrides,
        )

    return await anyio.to_thread.run_sync(_compute)


async def get_group_effective_vars(
    project_root: Path,
    group: str,
    *,
    inventory_path: str | None,
    default_inventory: str | None,
    timeout_seconds: int,
    max_bytes: int,
) -> EffectiveVarsResponse:
    """Compute effective vars and full precedence provenance chain for a group."""
    validated_group = validate_group_name(group)
    target = await anyio.to_thread.run_sync(
        resolve_inventory_target,
        project_root,
        inventory_path,
        default_inventory,
    )
    raw_payload = await _run_ansible_inventory(
        project_root,
        target.resolved_path,
        timeout_seconds=timeout_seconds,
        export=False,
    )
    inline_group_vars, _ = await _load_inline_vars(
        project_root,
        target,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
    )
    topology = _build_topology_from_raw(
        raw_payload,
        inventory_rel_path=target.relative_path,
        inline_group_vars=inline_group_vars,
        file_group_vars={},
    )

    groups_by_name = {g.name: g for g in topology.groups}
    if validated_group not in groups_by_name:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_GROUP_NOT_FOUND,
            detail=(
                f"Group '{validated_group}' was not found in inventory '{target.relative_path}'."
            ),
        )

    group_chain = _compute_group_chain(groups_by_name, [validated_group])

    def _compute() -> EffectiveVarsResponse:
        winners: dict[str, _VarWinner] = {}
        overrides: dict[str, list[VarOverrideEntry]] = {}

        # 1. group_vars/all
        for src_path, src_vars in _load_all_var_sources(
            project_root, target.relative_path, "group_vars", "all", max_bytes=max_bytes
        ):
            _apply_var_layer(
                winners,
                overrides,
                src_vars,
                source_layer="group_vars_all",
                source_path=src_path,
                source_entity="all",
            )

        # 2. inventory inline all
        if "all" in inline_group_vars:
            _apply_var_layer(
                winners,
                overrides,
                inline_group_vars["all"],
                source_layer="inventory_all",
                source_path=target.relative_path,
                source_entity="all",
            )

        non_all_groups = [g for g in group_chain if g != "all"]

        # 3. group_vars/<group> (ancestors parent-to-child + target group)
        for grp in non_all_groups:
            for src_path, src_vars in _load_all_var_sources(
                project_root, target.relative_path, "group_vars", grp, max_bytes=max_bytes
            ):
                _apply_var_layer(
                    winners,
                    overrides,
                    src_vars,
                    source_layer="group_vars",
                    source_path=src_path,
                    source_entity=grp,
                )

        # 4. inventory inline <group> (ancestors parent-to-child + target group)
        for grp in non_all_groups:
            if grp in inline_group_vars:
                _apply_var_layer(
                    winners,
                    overrides,
                    inline_group_vars[grp],
                    source_layer="inventory_group",
                    source_path=target.relative_path,
                    source_entity=grp,
                )

        return _finalize_effective_vars(
            target=validated_group,
            target_type="group",
            inventory_path=target.relative_path,
            group_chain=group_chain,
            winners=winners,
            overrides=overrides,
        )

    return await anyio.to_thread.run_sync(_compute)


# ---------------------------------------------------------------------------
# Comment-preserving YAML Inventory CRUD (ruamel.yaml + ProjectFileService)
# ---------------------------------------------------------------------------


def _load_inventory_yaml_doc(
    project_root: Path,
    *,
    inventory_path: str | None,
    default_inventory: str | None,
    max_bytes: int,
) -> tuple[ResolvedInventoryTarget, CommentedMap, str, bool]:
    """Load an inventory YAML file via ProjectFileService in round-trip mode."""
    target = resolve_inventory_target(project_root, inventory_path, default_inventory)
    if target.kind == "directory":
        raise AppError(
            status_code=409,
            error_code=ErrorCode.PROJECT_FILE_CONFLICT,
            detail="Inventory CRUD requires a YAML inventory file, not a directory.",
        )

    file_data = read_project_file(project_root, target.relative_path, max_bytes=max_bytes)
    doc, was_empty = _parse_yaml_mapping(file_data.content, source_label=target.relative_path)
    return target, doc, file_data.content, was_empty


def _index_yaml_groups(doc: CommentedMap) -> tuple[dict[str, list[_GroupRef]], dict[str, set[str]]]:
    """Index all groups in a YAML inventory tree and their parent->child edges."""
    refs: dict[str, list[_GroupRef]] = {}
    children_graph: dict[str, set[str]] = {}

    def _walk(container: CommentedMap, parent_name: str | None) -> None:
        for raw_name in list(container.keys()):
            g_name = str(raw_name)
            refs.setdefault(g_name, []).append(
                _GroupRef(name=g_name, parent_group=parent_name, container=container)
            )
            children_graph.setdefault(g_name, set())
            if parent_name is not None:
                children_graph.setdefault(parent_name, set()).add(g_name)

            body = container[raw_name]
            if isinstance(body, CommentedMap):
                sub_children = body.get("children")
                if isinstance(sub_children, CommentedMap):
                    _walk(sub_children, g_name)

    _walk(doc, None)
    return refs, children_graph


def _ensure_group_body(ref: _GroupRef) -> CommentedMap:
    body = ref.container.get(ref.name)
    if body is None:
        new_body = CommentedMap()
        ref.container[ref.name] = new_body
        return new_body
    if not isinstance(body, CommentedMap):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_YAML,
            detail=f"Group '{ref.name}' entry in inventory YAML must be a mapping.",
        )
    return body


def _ensure_child_map(
    parent_body: CommentedMap,
    key: Literal["children", "hosts", "vars"],
) -> CommentedMap:
    section = parent_body.get(key)
    if section is None:
        section = CommentedMap()
        parent_body[key] = section
        return section
    if not isinstance(section, CommentedMap):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_YAML,
            detail=f"Inventory section '{key}' must be a YAML mapping.",
        )
    return section


def _is_descendant(
    children_graph: dict[str, set[str]],
    ancestor: str,
    candidate: str,
) -> bool:
    """Return True if `candidate` is reachable from `ancestor` via child edges."""
    visited: set[str] = set()
    stack = list(children_graph.get(ancestor, ()))
    while stack:
        current = stack.pop()
        if current == candidate:
            return True
        if current in visited:
            continue
        visited.add(current)
        stack.extend(children_graph.get(current, ()))
    return False


def _apply_node_vars(
    node: CommentedMap,
    vars_update: dict[str, Any] | None,
    *,
    replace_vars: bool,
) -> dict[str, Any]:
    if replace_vars:
        if vars_update:
            vars_map = _ensure_child_map(node, "vars")
            _sync_commented_map(vars_map, vars_update, replace=True)
        elif "vars" in node:
            del node["vars"]
    elif vars_update is not None and vars_update:
        vars_map = _ensure_child_map(node, "vars")
        _sync_commented_map(vars_map, vars_update, replace=False)

    current_vars = node.get("vars")
    if isinstance(current_vars, Mapping):
        return _to_plain_dict(current_vars)
    return {}


def upsert_inventory_group(
    project_root: Path,
    *,
    name: str,
    parent_group: str | None,
    vars_update: dict[str, Any] | None,
    replace_vars: bool,
    inventory_path: str | None,
    default_inventory: str | None,
    max_bytes: int,
) -> InventoryGroupMutationResponse:
    """Create or update a group in YAML inventory while preserving comments."""
    validated_name = validate_group_name(name)
    validated_parent = validate_group_name(parent_group) if parent_group is not None else None

    target, doc, original_text, was_empty = _load_inventory_yaml_doc(
        project_root,
        inventory_path=inventory_path,
        default_inventory=default_inventory,
        max_bytes=max_bytes,
    )

    if "all" not in doc or doc["all"] is None:
        doc["all"] = CommentedMap()
    elif not isinstance(doc["all"], CommentedMap):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_INVALID_YAML,
            detail="Inventory 'all' section must be a YAML mapping.",
        )

    if validated_name == "all":
        if validated_parent is not None:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.INVENTORY_RESERVED_GROUP,
                detail="Cannot assign a parent group to reserved group 'all'.",
            )
        all_body: CommentedMap = doc["all"]
        result_vars = _apply_node_vars(all_body, vars_update, replace_vars=replace_vars)
        rendered = _dump_commented_yaml(
            doc,
            original_text=original_text,
            was_empty_document=was_empty,
        )
        write_project_file(project_root, target.relative_path, rendered, max_bytes=max_bytes)
        return InventoryGroupMutationResponse(
            inventory_path=target.relative_path,
            name="all",
            parent_group=None,
            vars=result_vars,
            created=was_empty,
        )

    refs, children_graph = _index_yaml_groups(doc)

    if validated_parent is not None:
        if validated_parent == validated_name:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.INVENTORY_CYCLE_DETECTED,
                detail="A group cannot be its own parent.",
            )
        if validated_parent not in refs:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.INVENTORY_GROUP_NOT_FOUND,
                detail=f"Parent group '{validated_parent}' was not found.",
            )
        if _is_descendant(children_graph, validated_name, validated_parent):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.INVENTORY_CYCLE_DETECTED,
                detail=(
                    f"Cannot set '{validated_parent}' as parent of '{validated_name}' "
                    "because it would create a group hierarchy cycle."
                ),
            )

    existing_refs = refs.get(validated_name, [])
    created = len(existing_refs) == 0

    if created:
        effective_parent = validated_parent or "all"
        parent_ref = refs[effective_parent][0]
        parent_body = _ensure_group_body(parent_ref)
        parent_children = _ensure_child_map(parent_body, "children")
        group_body = CommentedMap()
        parent_children[validated_name] = group_body
        resolved_parent: str | None = effective_parent
    else:
        primary_ref = existing_refs[0]
        group_body = _ensure_group_body(primary_ref)
        if validated_parent is not None:
            if primary_ref.parent_group != validated_parent:
                parent_ref = refs[validated_parent][0]
                parent_body = _ensure_group_body(parent_ref)
                parent_children = _ensure_child_map(parent_body, "children")
                del primary_ref.container[validated_name]
                parent_children[validated_name] = group_body
            resolved_parent = validated_parent
        else:
            resolved_parent = primary_ref.parent_group

    result_vars = _apply_node_vars(group_body, vars_update, replace_vars=replace_vars)
    rendered = _dump_commented_yaml(
        doc,
        original_text=original_text,
        was_empty_document=was_empty,
    )
    write_project_file(project_root, target.relative_path, rendered, max_bytes=max_bytes)

    return InventoryGroupMutationResponse(
        inventory_path=target.relative_path,
        name=validated_name,
        parent_group=resolved_parent,
        vars=result_vars,
        created=created,
    )


def delete_inventory_group(
    project_root: Path,
    *,
    group: str,
    inventory_path: str | None,
    default_inventory: str | None,
    max_bytes: int,
) -> str:
    """Remove a group from YAML inventory while preserving comments."""
    validated_group = validate_group_name(group)
    if validated_group == "all":
        raise AppError(
            status_code=400,
            error_code=ErrorCode.INVENTORY_RESERVED_GROUP,
            detail="Cannot delete reserved group 'all'.",
        )

    target, doc, original_text, was_empty = _load_inventory_yaml_doc(
        project_root,
        inventory_path=inventory_path,
        default_inventory=default_inventory,
        max_bytes=max_bytes,
    )

    removed = False

    def _remove_from(container: CommentedMap) -> None:
        nonlocal removed
        if validated_group in container:
            del container[validated_group]
            removed = True
        for key in list(container.keys()):
            body = container[key]
            if isinstance(body, CommentedMap):
                sub_children = body.get("children")
                if isinstance(sub_children, CommentedMap):
                    _remove_from(sub_children)

    _remove_from(doc)
    if not removed:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_GROUP_NOT_FOUND,
            detail=(
                f"Group '{validated_group}' was not found in inventory '{target.relative_path}'."
            ),
        )

    rendered = _dump_commented_yaml(
        doc,
        original_text=original_text,
        was_empty_document=was_empty,
    )
    write_project_file(project_root, target.relative_path, rendered, max_bytes=max_bytes)
    return target.relative_path


def upsert_inventory_host(
    project_root: Path,
    *,
    name: str,
    group: str,
    vars_update: dict[str, Any] | None,
    replace_vars: bool,
    inventory_path: str | None,
    default_inventory: str | None,
    max_bytes: int,
) -> InventoryHostMutationResponse:
    """Add or update a host under a target group in YAML inventory while preserving comments."""
    validated_host = validate_host_name(name)
    validated_group = validate_group_name(group)

    target, doc, original_text, was_empty = _load_inventory_yaml_doc(
        project_root,
        inventory_path=inventory_path,
        default_inventory=default_inventory,
        max_bytes=max_bytes,
    )

    if validated_group == "all" and "all" not in doc:
        doc["all"] = CommentedMap()

    refs, _ = _index_yaml_groups(doc)
    if validated_group not in refs:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_GROUP_NOT_FOUND,
            detail=(
                f"Group '{validated_group}' was not found in inventory '{target.relative_path}'."
            ),
        )

    group_body = _ensure_group_body(refs[validated_group][0])
    hosts_map = _ensure_child_map(group_body, "hosts")
    created = validated_host not in hosts_map

    if created:
        if vars_update:
            hosts_map[validated_host] = _dict_to_commented_map(vars_update)
        else:
            hosts_map[validated_host] = CommentedMap()
    else:
        existing_host_val = hosts_map[validated_host]
        if existing_host_val is None:
            host_vars_map = CommentedMap()
            hosts_map[validated_host] = host_vars_map
        elif isinstance(existing_host_val, CommentedMap):
            host_vars_map = existing_host_val
        else:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.INVENTORY_INVALID_YAML,
                detail=f"Host '{validated_host}' entry in inventory YAML must be a mapping.",
            )

        if replace_vars:
            if vars_update:
                _sync_commented_map(host_vars_map, vars_update, replace=True)
            else:
                host_vars_map.clear()
        elif vars_update is not None and vars_update:
            _sync_commented_map(host_vars_map, vars_update, replace=False)

    final_host_val = hosts_map[validated_host]
    result_vars = _to_plain_dict(final_host_val) if isinstance(final_host_val, Mapping) else {}

    rendered = _dump_commented_yaml(
        doc,
        original_text=original_text,
        was_empty_document=was_empty,
    )
    write_project_file(project_root, target.relative_path, rendered, max_bytes=max_bytes)

    return InventoryHostMutationResponse(
        inventory_path=target.relative_path,
        name=validated_host,
        group=validated_group,
        vars=result_vars,
        created=created,
    )


def delete_inventory_host(
    project_root: Path,
    *,
    host: str,
    group: str | None,
    inventory_path: str | None,
    default_inventory: str | None,
    max_bytes: int,
) -> tuple[str, list[str]]:
    """Remove a host from a specific group or all groups in YAML inventory preserving comments."""
    validated_host = validate_host_name(host)
    validated_group = validate_group_name(group) if group is not None else None

    target, doc, original_text, was_empty = _load_inventory_yaml_doc(
        project_root,
        inventory_path=inventory_path,
        default_inventory=default_inventory,
        max_bytes=max_bytes,
    )

    refs, _ = _index_yaml_groups(doc)
    removed_from_groups: list[str] = []

    if validated_group is not None:
        if validated_group not in refs:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.INVENTORY_GROUP_NOT_FOUND,
                detail=(
                    f"Group '{validated_group}' was not found in "
                    f"inventory '{target.relative_path}'."
                ),
            )
        for ref in refs[validated_group]:
            body = ref.container.get(ref.name)
            if isinstance(body, CommentedMap):
                hosts_map = body.get("hosts")
                if isinstance(hosts_map, CommentedMap) and validated_host in hosts_map:
                    del hosts_map[validated_host]
                    if validated_group not in removed_from_groups:
                        removed_from_groups.append(validated_group)
        if not removed_from_groups:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.INVENTORY_HOST_NOT_FOUND,
                detail=(f"Host '{validated_host}' was not found in group '{validated_group}'."),
            )
    else:
        for group_name, group_refs in refs.items():
            for ref in group_refs:
                body = ref.container.get(ref.name)
                if isinstance(body, CommentedMap):
                    hosts_map = body.get("hosts")
                    if isinstance(hosts_map, CommentedMap) and validated_host in hosts_map:
                        del hosts_map[validated_host]
                        if group_name not in removed_from_groups:
                            removed_from_groups.append(group_name)
        if not removed_from_groups:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.INVENTORY_HOST_NOT_FOUND,
                detail=(
                    f"Host '{validated_host}' was not found in inventory '{target.relative_path}'."
                ),
            )

    rendered = _dump_commented_yaml(
        doc,
        original_text=original_text,
        was_empty_document=was_empty,
    )
    write_project_file(project_root, target.relative_path, rendered, max_bytes=max_bytes)
    return target.relative_path, sorted(removed_from_groups)


# ---------------------------------------------------------------------------
# Comment-preserving group_vars / host_vars CRUD via ProjectFileService
# ---------------------------------------------------------------------------


def _validate_vars_target(scope: Literal["group", "host"], target: str) -> tuple[str, str]:
    if scope == "group":
        return validate_group_name(target), "group_vars"
    return validate_host_name(target), "host_vars"


def read_vars_file(
    project_root: Path,
    *,
    scope: Literal["group", "host"],
    target: str,
    max_bytes: int,
) -> InventoryVarsFileResponse:
    """Read group_vars/<target> or host_vars/<target> (.yml, .yaml, or directory)."""
    validated_target, base_dir = _validate_vars_target(scope, target)
    yml_rel = f"{base_dir}/{validated_target}.yml"
    yaml_rel = f"{base_dir}/{validated_target}.yaml"
    bare_rel = f"{base_dir}/{validated_target}"

    # Inspect all candidate paths first so any symlink raises 403 PROJECT_PATH_TRAVERSAL.
    yml_kind = inspect_project_path(project_root, yml_rel)
    yaml_kind = inspect_project_path(project_root, yaml_rel)
    bare_kind = inspect_project_path(project_root, bare_rel)

    if bare_kind == "directory":
        assert_no_symlinks_in_tree(project_root, bare_rel)
        listing = list_project_files(project_root, bare_rel, recursive=True)
        file_paths = sorted(
            entry.path
            for entry in listing.items
            if entry.kind == "file" and _is_loadable_dir_var_file(entry.path, bare_rel)
        )
        merged_vars: dict[str, Any] = {}
        for file_rel in file_paths:
            file_data = read_project_file(project_root, file_rel, max_bytes=max_bytes)
            parsed, _ = _parse_yaml_mapping(file_data.content, source_label=file_rel)
            merged_vars.update(_to_plain_python(parsed))
        return InventoryVarsFileResponse(
            target=validated_target,
            scope=scope,
            path=bare_rel,
            vars=merged_vars,
            raw_yaml=None,
            is_directory=True,
            source_paths=file_paths,
            created=None,
        )

    selected_path: str | None = None
    if yml_kind == "file":
        selected_path = yml_rel
    elif yaml_kind == "file":
        selected_path = yaml_rel
    elif bare_kind == "file":
        selected_path = bare_rel

    if selected_path is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_VARS_NOT_FOUND,
            detail=f"No {base_dir} file or directory found for '{validated_target}'.",
        )

    file_data = read_project_file(project_root, selected_path, max_bytes=max_bytes)
    parsed, _ = _parse_yaml_mapping(file_data.content, source_label=selected_path)
    return InventoryVarsFileResponse(
        target=validated_target,
        scope=scope,
        path=selected_path,
        vars=_to_plain_python(parsed),
        raw_yaml=file_data.content,
        is_directory=False,
        source_paths=[selected_path],
        created=None,
    )


def write_vars_file(
    project_root: Path,
    *,
    scope: Literal["group", "host"],
    target: str,
    vars_payload: dict[str, Any],
    max_bytes: int,
) -> InventoryVarsFileResponse:
    """Create or update group_vars/<target>.yml or host_vars/<target>.yml preserving comments."""
    validated_target, base_dir = _validate_vars_target(scope, target)
    yml_rel = f"{base_dir}/{validated_target}.yml"
    yaml_rel = f"{base_dir}/{validated_target}.yaml"
    bare_rel = f"{base_dir}/{validated_target}"

    yml_kind = inspect_project_path(project_root, yml_rel)
    yaml_kind = inspect_project_path(project_root, yaml_rel)
    bare_kind = inspect_project_path(project_root, bare_rel)

    if bare_kind == "directory" or yml_kind == "directory" or yaml_kind == "directory":
        raise AppError(
            status_code=409,
            error_code=ErrorCode.PROJECT_FILE_CONFLICT,
            detail=(
                f"Cannot write single YAML vars file because '{base_dir}/{validated_target}' "
                "is a directory."
            ),
        )

    if yml_kind == "file":
        target_path = yml_rel
        created = False
    elif yaml_kind == "file":
        target_path = yaml_rel
        created = False
    else:
        target_path = yml_rel
        created = True

    if created:
        doc = _dict_to_commented_map(vars_payload)
        rendered = _dump_commented_yaml(doc, original_text=None)
    else:
        existing = read_project_file(project_root, target_path, max_bytes=max_bytes)
        doc, was_empty = _parse_yaml_mapping(existing.content, source_label=target_path)
        _sync_commented_map(doc, vars_payload, replace=True)
        rendered = _dump_commented_yaml(
            doc,
            original_text=existing.content,
            was_empty_document=was_empty,
        )

    write_project_file(project_root, target_path, rendered, max_bytes=max_bytes)
    return InventoryVarsFileResponse(
        target=validated_target,
        scope=scope,
        path=target_path,
        vars=_to_plain_dict(vars_payload),
        raw_yaml=rendered,
        is_directory=False,
        source_paths=[target_path],
        created=created,
    )


def delete_vars_file(
    project_root: Path,
    *,
    scope: Literal["group", "host"],
    target: str,
) -> str:
    """Delete group_vars/<target>.yml (or .yaml) via ProjectFileService."""
    validated_target, base_dir = _validate_vars_target(scope, target)
    yml_rel = f"{base_dir}/{validated_target}.yml"
    yaml_rel = f"{base_dir}/{validated_target}.yaml"
    bare_rel = f"{base_dir}/{validated_target}"

    yml_kind = inspect_project_path(project_root, yml_rel)
    yaml_kind = inspect_project_path(project_root, yaml_rel)
    bare_kind = inspect_project_path(project_root, bare_rel)

    if bare_kind == "directory" or yml_kind == "directory" or yaml_kind == "directory":
        raise AppError(
            status_code=409,
            error_code=ErrorCode.PROJECT_FILE_CONFLICT,
            detail=(
                f"Cannot delete directory-based vars target '{base_dir}/{validated_target}' "
                "via single-file delete."
            ),
        )

    selected_path: str | None = None
    if yml_kind == "file":
        selected_path = yml_rel
    elif yaml_kind == "file":
        selected_path = yaml_rel
    elif bare_kind == "file":
        selected_path = bare_rel

    if selected_path is None:
        raise AppError(
            status_code=404,
            error_code=ErrorCode.INVENTORY_VARS_NOT_FOUND,
            detail=f"No {base_dir} file found for '{validated_target}'.",
        )

    return delete_project_file(project_root, selected_path)
