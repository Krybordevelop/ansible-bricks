"""Playbook file management, safe YAML/structural validation, and local roles discovery."""

from __future__ import annotations

import io
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.constructor import ConstructorError
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from ruamel.yaml.tokens import (
    AliasToken,
    AnchorToken,
    BlockEndToken,
    BlockMappingStartToken,
    BlockSequenceStartToken,
    FlowMappingEndToken,
    FlowMappingStartToken,
    FlowSequenceEndToken,
    FlowSequenceStartToken,
)

from app.core.errors import AppError, ErrorCode
from app.schemas.playbooks import (
    PlaybookDetailResponse,
    PlaybookDiagnostic,
    PlaybookListResponse,
    PlaybookSummary,
    PlaybookValidationResult,
    ProjectRolesResponse,
    ProjectRoleSummary,
)
from app.services.project_files import (
    delete_project_file,
    inspect_project_path,
    list_project_files,
    read_project_file,
    resolve_project_path,
    write_project_file,
)

PLAYBOOKS_DIR = "playbooks"
ROLES_DIR = "roles"
ALLOWED_YAML_SUFFIXES: frozenset[str] = frozenset({".yml", ".yaml"})

# YAML DoS protection caps (prevents billion-laughs alias expansion and deep nesting).
MAX_YAML_ANCHORS = 50
MAX_YAML_ALIASES = 50
MAX_YAML_DEPTH = 32
MAX_YAML_EXPANDED_NODES = 10_000

_COLLECTION_START_TOKENS = (
    BlockMappingStartToken,
    BlockSequenceStartToken,
    FlowMappingStartToken,
    FlowSequenceStartToken,
)
_COLLECTION_END_TOKENS = (
    BlockEndToken,
    FlowMappingEndToken,
    FlowSequenceEndToken,
)

_LIST_PLAY_SECTIONS: tuple[str, ...] = (
    "pre_tasks",
    "roles",
    "tasks",
    "post_tasks",
    "handlers",
)
_TASK_PLAY_SECTIONS: frozenset[str] = frozenset({"pre_tasks", "tasks", "post_tasks", "handlers"})
_IMPORT_PLAYBOOK_KEYS: frozenset[str] = frozenset(
    {"import_playbook", "ansible.builtin.import_playbook"}
)


@dataclass(frozen=True, slots=True)
class _SafeYamlOutcome:
    ok: bool
    node: Node | None
    data: Any
    errors: list[PlaybookDiagnostic]


def _mark_coords(mark: Any) -> tuple[int | None, int | None]:
    """Convert a 0-indexed ruamel.yaml Mark to 1-indexed (line, column)."""
    if mark is None:
        return None, None
    line = getattr(mark, "line", None)
    column = getattr(mark, "column", None)
    return (
        int(line) + 1 if isinstance(line, int) else None,
        int(column) + 1 if isinstance(column, int) else None,
    )


def _error_from_yaml_exception(exc: YAMLError, *, default_code: str) -> PlaybookDiagnostic:
    if isinstance(exc, MarkedYAMLError):
        line, column = _mark_coords(exc.problem_mark or exc.context_mark)
        problem = (exc.problem or "").strip()
        context = (exc.context or "").strip()
        if context and problem:
            message = f"{context}: {problem}"
        elif problem:
            message = problem
        else:
            message = str(exc).splitlines()[0].strip() or "Invalid YAML syntax."
        return PlaybookDiagnostic(line=line, column=column, message=message, code=default_code)
    first_line = str(exc).splitlines()[0].strip() if str(exc) else "Invalid YAML syntax."
    return PlaybookDiagnostic(line=None, column=None, message=first_line, code=default_code)


def _audit_yaml_node_graph(root: Node) -> PlaybookDiagnostic | None:
    """Enforce cycle detection, max nesting depth, and expanded node budget on composed YAML."""
    visiting: set[int] = set()
    expanded_nodes = 0

    def _visit(node: Node, depth: int) -> PlaybookDiagnostic | None:
        nonlocal expanded_nodes
        if depth > MAX_YAML_DEPTH:
            line, column = _mark_coords(node.start_mark)
            return PlaybookDiagnostic(
                line=line,
                column=column,
                message=f"YAML nesting depth exceeds maximum allowed limit ({MAX_YAML_DEPTH}).",
                code="YAML_DEPTH_EXCEEDED",
            )

        node_id = id(node)
        if node_id in visiting:
            line, column = _mark_coords(node.start_mark)
            return PlaybookDiagnostic(
                line=line,
                column=column,
                message="Cyclic YAML alias reference detected.",
                code="YAML_CYCLE_DETECTED",
            )

        expanded_nodes += 1
        if expanded_nodes > MAX_YAML_EXPANDED_NODES:
            line, column = _mark_coords(node.start_mark)
            return PlaybookDiagnostic(
                line=line,
                column=column,
                message=(
                    "YAML expanded node count exceeds maximum allowed limit "
                    f"({MAX_YAML_EXPANDED_NODES})."
                ),
                code="YAML_NODE_BUDGET_EXCEEDED",
            )

        if isinstance(node, SequenceNode):
            visiting.add(node_id)
            try:
                for child in node.value:
                    diag = _visit(child, depth + 1)
                    if diag is not None:
                        return diag
            finally:
                visiting.remove(node_id)
        elif isinstance(node, MappingNode):
            visiting.add(node_id)
            try:
                for key_node, val_node in node.value:
                    diag = _visit(key_node, depth + 1)
                    if diag is not None:
                        return diag
                    diag = _visit(val_node, depth + 1)
                    if diag is not None:
                        return diag
            finally:
                visiting.remove(node_id)
        return None

    return _visit(root, 1)


def _depth_exceeded_outcome(
    line: int | None = None,
    column: int | None = None,
) -> _SafeYamlOutcome:
    return _SafeYamlOutcome(
        ok=False,
        node=None,
        data=None,
        errors=[
            PlaybookDiagnostic(
                line=line,
                column=column,
                message=f"YAML nesting depth exceeds maximum allowed limit ({MAX_YAML_DEPTH}).",
                code="YAML_DEPTH_EXCEEDED",
            )
        ],
    )


def _safe_load_yaml_document(content: str, *, max_bytes: int) -> _SafeYamlOutcome:
    """Safely scan, compose, DoS-audit, and construct a single YAML document."""
    encoded = content.encode("utf-8")
    if len(encoded) > max_bytes:
        raise AppError(
            status_code=413,
            error_code=ErrorCode.PROJECT_FILE_TOO_LARGE,
            detail=f"Content exceeds maximum allowed file size of {max_bytes} bytes.",
        )

    scanner_yaml = YAML(typ="safe")
    anchors = 0
    aliases = 0
    nesting_depth = 0
    try:
        for token in scanner_yaml.scan(io.StringIO(content)):
            if isinstance(token, _COLLECTION_START_TOKENS):
                nesting_depth += 1
                if nesting_depth > MAX_YAML_DEPTH:
                    line, column = _mark_coords(token.start_mark)
                    return _depth_exceeded_outcome(line=line, column=column)
            elif isinstance(token, _COLLECTION_END_TOKENS):
                nesting_depth = max(0, nesting_depth - 1)
            elif isinstance(token, AnchorToken):
                anchors += 1
                if anchors > MAX_YAML_ANCHORS:
                    line, column = _mark_coords(token.start_mark)
                    return _SafeYamlOutcome(
                        ok=False,
                        node=None,
                        data=None,
                        errors=[
                            PlaybookDiagnostic(
                                line=line,
                                column=column,
                                message=(
                                    "YAML anchor count exceeds maximum allowed limit "
                                    f"({MAX_YAML_ANCHORS})."
                                ),
                                code="YAML_ALIAS_LIMIT_EXCEEDED",
                            )
                        ],
                    )
            elif isinstance(token, AliasToken):
                aliases += 1
                if aliases > MAX_YAML_ALIASES:
                    line, column = _mark_coords(token.start_mark)
                    return _SafeYamlOutcome(
                        ok=False,
                        node=None,
                        data=None,
                        errors=[
                            PlaybookDiagnostic(
                                line=line,
                                column=column,
                                message=(
                                    "YAML alias count exceeds maximum allowed limit "
                                    f"({MAX_YAML_ALIASES})."
                                ),
                                code="YAML_ALIAS_LIMIT_EXCEEDED",
                            )
                        ],
                    )
    except RecursionError:
        return _depth_exceeded_outcome()
    except YAMLError as exc:
        return _SafeYamlOutcome(
            ok=False,
            node=None,
            data=None,
            errors=[_error_from_yaml_exception(exc, default_code="YAML_SYNTAX_ERROR")],
        )

    parser_yaml = YAML(typ="safe")
    try:
        node = parser_yaml.compose(io.StringIO(content))
    except RecursionError:
        return _depth_exceeded_outcome()
    except YAMLError as exc:
        return _SafeYamlOutcome(
            ok=False,
            node=None,
            data=None,
            errors=[_error_from_yaml_exception(exc, default_code="YAML_SYNTAX_ERROR")],
        )

    if node is None:
        return _SafeYamlOutcome(ok=True, node=None, data=None, errors=[])

    graph_diag = _audit_yaml_node_graph(node)
    if graph_diag is not None:
        return _SafeYamlOutcome(ok=False, node=None, data=None, errors=[graph_diag])

    try:
        data = parser_yaml.constructor.construct_document(node)
    except RecursionError:
        return _depth_exceeded_outcome()
    except ConstructorError as exc:
        return _SafeYamlOutcome(
            ok=False,
            node=None,
            data=None,
            errors=[_error_from_yaml_exception(exc, default_code="YAML_UNSAFE_TAG")],
        )
    except YAMLError as exc:
        return _SafeYamlOutcome(
            ok=False,
            node=None,
            data=None,
            errors=[_error_from_yaml_exception(exc, default_code="YAML_SYNTAX_ERROR")],
        )

    return _SafeYamlOutcome(ok=True, node=node, data=data, errors=[])


def _extract_mapping_node_index(node: MappingNode) -> dict[str, tuple[Node, Node]]:
    """Map stringified keys of a MappingNode to their (key_node, value_node) pairs."""
    index: dict[str, tuple[Node, Node]] = {}
    for key_node, val_node in node.value:
        if isinstance(key_node, ScalarNode):
            index[str(key_node.value)] = (key_node, val_node)
    return index


def _is_valid_hosts_value(value: Any) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list) and len(value) > 0:
        return all(isinstance(item, str) and bool(item.strip()) for item in value)
    return False


def _validate_playbook_structure(
    outcome: _SafeYamlOutcome,
) -> PlaybookValidationResult:
    """Validate Ansible playbook structure on a safely parsed YAML document."""
    if not outcome.ok:
        return PlaybookValidationResult(
            valid=False,
            errors=list(outcome.errors),
            warnings=[],
            plays_count=0,
            play_names=[],
        )

    errors: list[PlaybookDiagnostic] = []
    warnings: list[PlaybookDiagnostic] = []
    plays_count = 0
    play_names: list[str] = []

    if outcome.node is None or outcome.data is None:
        errors.append(
            PlaybookDiagnostic(
                line=1,
                column=1,
                message="Playbook YAML is empty; expected a list of plays.",
                code="PLAYBOOK_EMPTY",
            )
        )
        return PlaybookValidationResult(
            valid=False,
            errors=errors,
            warnings=warnings,
            plays_count=0,
            play_names=[],
        )

    if not isinstance(outcome.node, SequenceNode) or not isinstance(outcome.data, list):
        line, column = _mark_coords(outcome.node.start_mark)
        errors.append(
            PlaybookDiagnostic(
                line=line,
                column=column,
                message="Playbook root must be a YAML list of plays.",
                code="PLAYBOOK_ROOT_NOT_LIST",
            )
        )
        return PlaybookValidationResult(
            valid=False,
            errors=errors,
            warnings=warnings,
            plays_count=0,
            play_names=[],
        )

    if len(outcome.data) == 0:
        line, column = _mark_coords(outcome.node.start_mark)
        errors.append(
            PlaybookDiagnostic(
                line=line,
                column=column,
                message="Playbook must contain at least one play.",
                code="PLAYBOOK_EMPTY",
            )
        )
        return PlaybookValidationResult(
            valid=False,
            errors=errors,
            warnings=warnings,
            plays_count=0,
            play_names=[],
        )

    for idx, (item_node, item_data) in enumerate(
        zip(outcome.node.value, outcome.data, strict=False)
    ):
        play_num = idx + 1
        item_line, item_col = _mark_coords(item_node.start_mark)

        if not isinstance(item_node, MappingNode) or not isinstance(item_data, Mapping):
            errors.append(
                PlaybookDiagnostic(
                    line=item_line,
                    column=item_col,
                    message=f"Play #{play_num} must be a YAML mapping.",
                    code="PLAY_NOT_MAPPING",
                )
            )
            continue

        node_index = _extract_mapping_node_index(item_node)
        import_key = next((key for key in _IMPORT_PLAYBOOK_KEYS if key in item_data), None)
        if import_key is not None:
            plays_count += 1
            import_val = item_data.get(import_key)
            val_node = node_index.get(import_key, (item_node, item_node))[1]
            val_line, val_col = _mark_coords(val_node.start_mark)
            if not isinstance(import_val, str) or not import_val.strip():
                errors.append(
                    PlaybookDiagnostic(
                        line=val_line,
                        column=val_col,
                        message=f"Play #{play_num} '{import_key}' must be a non-empty string.",
                        code="PLAY_INVALID_IMPORT",
                    )
                )
            raw_name = item_data.get("name")
            if isinstance(raw_name, str) and raw_name.strip():
                play_names.append(raw_name.strip())
            elif isinstance(import_val, str) and import_val.strip():
                play_names.append(f"import_playbook: {import_val.strip()}")
            else:
                play_names.append(f"Play {play_num}")
            continue

        plays_count += 1

        # Play name tracking (optional, warns when omitted or non-string).
        raw_name = item_data.get("name")
        if "name" not in item_data:
            warnings.append(
                PlaybookDiagnostic(
                    line=item_line,
                    column=item_col,
                    message=f"Play #{play_num} has no 'name' attribute.",
                    code="PLAY_MISSING_NAME",
                )
            )
            raw_hosts_for_label = item_data.get("hosts")
            if isinstance(raw_hosts_for_label, str) and raw_hosts_for_label.strip():
                play_names.append(raw_hosts_for_label.strip())
            else:
                play_names.append(f"Play {play_num}")
        elif not isinstance(raw_name, str) or not raw_name.strip():
            name_node = node_index.get("name", (item_node, item_node))[1]
            name_line, name_col = _mark_coords(name_node.start_mark)
            warnings.append(
                PlaybookDiagnostic(
                    line=name_line,
                    column=name_col,
                    message=f"Play #{play_num} 'name' should be a non-empty string.",
                    code="PLAY_INVALID_NAME",
                )
            )
            play_names.append(f"Play {play_num}")
        else:
            play_names.append(raw_name.strip())

        # Required 'hosts' check.
        if "hosts" not in item_data:
            errors.append(
                PlaybookDiagnostic(
                    line=item_line,
                    column=item_col,
                    message=f"Play #{play_num} is missing required 'hosts' field.",
                    code="PLAY_MISSING_HOSTS",
                )
            )
        elif not _is_valid_hosts_value(item_data.get("hosts")):
            hosts_node = node_index.get("hosts", (item_node, item_node))[1]
            hosts_line, hosts_col = _mark_coords(hosts_node.start_mark)
            errors.append(
                PlaybookDiagnostic(
                    line=hosts_line,
                    column=hosts_col,
                    message=(
                        f"Play #{play_num} 'hosts' must be a non-empty string "
                        "or list of host patterns."
                    ),
                    code="PLAY_INVALID_HOSTS",
                )
            )

        # Validate list sections: pre_tasks, roles, tasks, post_tasks, handlers.
        has_any_action = False
        for section in _LIST_PLAY_SECTIONS:
            if section not in item_data:
                continue
            sec_val = item_data.get(section)
            sec_node = node_index.get(section, (item_node, item_node))[1]
            sec_line, sec_col = _mark_coords(sec_node.start_mark)

            if sec_val is None:
                warnings.append(
                    PlaybookDiagnostic(
                        line=sec_line,
                        column=sec_col,
                        message=f"Play #{play_num} section '{section}' is empty (null).",
                        code="PLAY_EMPTY_SECTION",
                    )
                )
                continue

            if not isinstance(sec_val, list) or not isinstance(sec_node, SequenceNode):
                errors.append(
                    PlaybookDiagnostic(
                        line=sec_line,
                        column=sec_col,
                        message=f"Play #{play_num} '{section}' must be a YAML list.",
                        code="PLAY_INVALID_SECTION_TYPE",
                    )
                )
                continue

            if len(sec_val) > 0:
                has_any_action = True

            if section in _TASK_PLAY_SECTIONS:
                for task_idx, (task_node, task_data) in enumerate(
                    zip(sec_node.value, sec_val, strict=False)
                ):
                    if not isinstance(task_data, Mapping):
                        t_line, t_col = _mark_coords(task_node.start_mark)
                        errors.append(
                            PlaybookDiagnostic(
                                line=t_line,
                                column=t_col,
                                message=(
                                    f"Play #{play_num} '{section}' item #{task_idx + 1} "
                                    "must be a YAML mapping."
                                ),
                                code="TASK_NOT_MAPPING",
                            )
                        )
            elif section == "roles":
                for role_idx, (role_node, role_data) in enumerate(
                    zip(sec_node.value, sec_val, strict=False)
                ):
                    is_valid_role_str = isinstance(role_data, str) and bool(role_data.strip())
                    is_valid_role_map = isinstance(role_data, Mapping) and (
                        (
                            isinstance(role_data.get("role"), str)
                            and bool(str(role_data.get("role")).strip())
                        )
                        or (
                            isinstance(role_data.get("name"), str)
                            and bool(str(role_data.get("name")).strip())
                        )
                    )
                    if not (is_valid_role_str or is_valid_role_map):
                        r_line, r_col = _mark_coords(role_node.start_mark)
                        errors.append(
                            PlaybookDiagnostic(
                                line=r_line,
                                column=r_col,
                                message=(
                                    f"Play #{play_num} 'roles' item #{role_idx + 1} must be a "
                                    "role name string or mapping with 'role'/'name'."
                                ),
                                code="ROLE_ENTRY_INVALID",
                            )
                        )

        # Validate 'vars' mapping section.
        if "vars" in item_data:
            vars_val = item_data.get("vars")
            vars_node = node_index.get("vars", (item_node, item_node))[1]
            vars_line, vars_col = _mark_coords(vars_node.start_mark)
            if vars_val is None:
                warnings.append(
                    PlaybookDiagnostic(
                        line=vars_line,
                        column=vars_col,
                        message=f"Play #{play_num} section 'vars' is empty (null).",
                        code="PLAY_EMPTY_SECTION",
                    )
                )
            elif not isinstance(vars_val, Mapping):
                errors.append(
                    PlaybookDiagnostic(
                        line=vars_line,
                        column=vars_col,
                        message=f"Play #{play_num} 'vars' must be a YAML mapping.",
                        code="PLAY_INVALID_SECTION_TYPE",
                    )
                )

        if not has_any_action:
            warnings.append(
                PlaybookDiagnostic(
                    line=item_line,
                    column=item_col,
                    message=f"Play #{play_num} has no tasks or roles defined.",
                    code="PLAY_NO_TASKS",
                )
            )

    return PlaybookValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        plays_count=plays_count,
        play_names=play_names,
    )


def validate_playbook_yaml(
    content: str,
    *,
    max_bytes: int = 1_048_576,
) -> PlaybookValidationResult:
    """Validate playbook YAML syntax, DoS limits, and Ansible playbook structure."""
    outcome = _safe_load_yaml_document(content, max_bytes=max_bytes)
    return _validate_playbook_structure(outcome)


def _validate_yaml_syntax_for_write(
    content: str,
    *,
    max_bytes: int,
) -> PlaybookValidationResult:
    """Reject YAML syntax/DoS/unsafe-tag errors with 422 PLAYBOOK_YAML_INVALID before write."""
    outcome = _safe_load_yaml_document(content, max_bytes=max_bytes)
    if not outcome.ok:
        first_msg = outcome.errors[0].message if outcome.errors else "Invalid YAML content."
        raise AppError(
            status_code=422,
            error_code=ErrorCode.PLAYBOOK_YAML_INVALID,
            detail=f"Invalid playbook YAML: {first_msg}",
            extra={"errors": [diag.model_dump() for diag in outcome.errors]},
        )
    return _validate_playbook_structure(outcome)


def normalize_playbook_path(
    project_root: Path,
    raw_path: str,
    *,
    append_default_extension: bool = False,
) -> str:
    """Normalize and strictly scope a playbook path under playbooks/ with .yml/.yaml extension."""
    if not raw_path or not raw_path.strip():
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must not be empty.",
        )

    candidate = raw_path.strip()
    if "\x00" in candidate:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must not contain null bytes.",
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in candidate):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must not contain control characters.",
        )
    if "\\" in candidate:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must use forward slashes only.",
        )
    if candidate.startswith("/"):
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Absolute playbook paths are not permitted.",
        )
    if candidate.endswith("/"):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must refer to a YAML file, not a directory.",
        )

    raw_segments = candidate.split("/")
    parts: list[str] = []
    for segment in raw_segments:
        if segment == "..":
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Path traversal segments ('..') are not permitted.",
            )
        if segment in ("", "."):
            continue
        parts.append(segment)

    if not parts:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook path must not be empty.",
        )

    if parts[0] == PLAYBOOKS_DIR:
        parts = parts[1:]
        if not parts:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
                detail="Playbook path must specify a YAML filename under playbooks/.",
            )

    filename = parts[-1]
    if filename.startswith("."):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook filename must not start with '.'.",
        )

    suffix = Path(filename).suffix.lower()
    if not suffix and append_default_extension:
        filename = f"{filename}.yml"
        parts[-1] = filename
        suffix = ".yml"

    if suffix not in ALLOWED_YAML_SUFFIXES:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook files must use a .yml or .yaml extension.",
        )

    if not Path(filename).stem:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook filename must have a non-empty name before the extension.",
        )

    normalized_rel = "/".join([PLAYBOOKS_DIR, *parts])
    resolved = resolve_project_path(project_root, normalized_rel, allow_root=False)
    playbooks_root = resolve_project_path(project_root, PLAYBOOKS_DIR, allow_root=False)
    if not resolved.is_relative_to(playbooks_root) or resolved == playbooks_root:
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Playbook path escapes the playbooks/ directory.",
        )
    return normalized_rel


def normalize_create_playbook_path(
    project_root: Path,
    *,
    path: str | None,
    name: str | None,
) -> str:
    """Resolve creation target under playbooks/ from either relative path or bare name."""
    if path is not None:
        return normalize_playbook_path(project_root, path, append_default_extension=False)

    assert name is not None
    if "\x00" in name:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook name must not contain null bytes.",
        )
    if ".." in name.split("/") or ".." in name.split("\\") or name.startswith("/"):
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Playbook name contains forbidden path traversal characters.",
        )
    if "/" in name or "\\" in name:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Playbook 'name' must be a filename without directory separators; use 'path'.",
        )
    return normalize_playbook_path(project_root, name, append_default_extension=True)


def generate_starter_playbook_yaml(normalized_path: str) -> str:
    """Generate a clean, structurally valid starter Ansible playbook YAML."""
    stem = Path(normalized_path).stem
    title = stem.replace("-", " ").replace("_", " ").strip().title() or "New Playbook"
    return (
        "---\n"
        f"- name: {title}\n"
        "  hosts: all\n"
        "  gather_facts: true\n"
        "  tasks:\n"
        "    - name: Verify host connectivity\n"
        "      ansible.builtin.debug:\n"
        '        msg: "Playbook ready"\n'
    )


def list_playbooks(
    project_root: Path,
    *,
    max_bytes: int = 1_048_576,
) -> PlaybookListResponse:
    """Recursively list all .yml/.yaml playbooks under playbooks/ with per-file validation."""
    playbooks_kind = inspect_project_path(project_root, PLAYBOOKS_DIR)
    if playbooks_kind == "missing":
        return PlaybookListResponse(items=[], total=0)
    if playbooks_kind != "directory":
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail="Project 'playbooks' entry is not a directory.",
        )

    listing = list_project_files(project_root, PLAYBOOKS_DIR, recursive=True)
    summaries: list[PlaybookSummary] = []

    for entry in listing.items:
        if entry.kind != "file":
            continue
        if Path(entry.name).suffix.lower() not in ALLOWED_YAML_SUFFIXES:
            continue

        updated_at = entry.modified_at or datetime.now(tz=UTC)
        size_bytes = entry.size_bytes if entry.size_bytes is not None else 0

        try:
            file_data = read_project_file(project_root, entry.path, max_bytes=max_bytes)
            validation = validate_playbook_yaml(file_data.content, max_bytes=max_bytes)
            first_error = validation.errors[0].message if validation.errors else None
            summaries.append(
                PlaybookSummary(
                    path=file_data.path,
                    name=Path(file_data.path).name,
                    size_bytes=file_data.size_bytes,
                    updated_at=file_data.modified_at,
                    valid=validation.valid,
                    plays_count=validation.plays_count,
                    play_names=validation.play_names,
                    error=first_error,
                )
            )
        except AppError as exc:
            # Never fail the entire list because of one invalid/oversized/unreadable playbook.
            summaries.append(
                PlaybookSummary(
                    path=entry.path,
                    name=entry.name,
                    size_bytes=size_bytes,
                    updated_at=updated_at,
                    valid=False,
                    plays_count=0,
                    play_names=[],
                    error=exc.detail,
                )
            )

    summaries.sort(key=lambda item: item.path)
    return PlaybookListResponse(items=summaries, total=len(summaries))


def read_playbook(
    project_root: Path,
    playbook_path: str,
    *,
    max_bytes: int = 1_048_576,
) -> PlaybookDetailResponse:
    """Read a playbook YAML file under playbooks/ and return structured validation diagnostics."""
    normalized_path = normalize_playbook_path(project_root, playbook_path)
    try:
        file_data = read_project_file(project_root, normalized_path, max_bytes=max_bytes)
    except AppError as exc:
        if exc.error_code == ErrorCode.PROJECT_FILE_NOT_FOUND:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.PLAYBOOK_NOT_FOUND,
                detail=f"Playbook '{normalized_path}' was not found.",
            ) from None
        raise

    validation = validate_playbook_yaml(file_data.content, max_bytes=max_bytes)
    return PlaybookDetailResponse(
        path=file_data.path,
        name=Path(file_data.path).name,
        content=file_data.content,
        size_bytes=file_data.size_bytes,
        updated_at=file_data.modified_at,
        validation=validation,
    )


def create_playbook(
    project_root: Path,
    *,
    path: str | None,
    name: str | None,
    content: str | None,
    max_bytes: int = 1_048_576,
) -> tuple[PlaybookDetailResponse, bool]:
    """Create a new playbook atomically under playbooks/, returning (detail, used_starter)."""
    normalized_path = normalize_create_playbook_path(project_root, path=path, name=name)
    used_starter = content is None
    final_content = generate_starter_playbook_yaml(normalized_path) if content is None else content

    validation = _validate_yaml_syntax_for_write(final_content, max_bytes=max_bytes)

    try:
        write_data = write_project_file(
            project_root,
            normalized_path,
            final_content,
            max_bytes=max_bytes,
            create_only=True,
        )
    except AppError as exc:
        if exc.error_code == ErrorCode.PROJECT_FILE_CONFLICT:
            raise AppError(
                status_code=409,
                error_code=ErrorCode.PLAYBOOK_ALREADY_EXISTS,
                detail=f"Playbook '{normalized_path}' already exists.",
            ) from None
        raise

    detail = PlaybookDetailResponse(
        path=write_data.path,
        name=Path(write_data.path).name,
        content=final_content,
        size_bytes=write_data.size_bytes,
        updated_at=write_data.modified_at,
        validation=validation,
    )
    return detail, used_starter


def update_playbook(
    project_root: Path,
    playbook_path: str,
    *,
    content: str,
    max_bytes: int = 1_048_576,
) -> PlaybookDetailResponse:
    """Update an existing playbook YAML file under playbooks/ after syntax/DoS validation."""
    normalized_path = normalize_playbook_path(project_root, playbook_path)
    existing_kind = inspect_project_path(project_root, normalized_path)
    if existing_kind == "missing":
        raise AppError(
            status_code=404,
            error_code=ErrorCode.PLAYBOOK_NOT_FOUND,
            detail=f"Playbook '{normalized_path}' was not found.",
        )
    if existing_kind != "file":
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PLAYBOOK_PATH_INVALID,
            detail=f"Path '{normalized_path}' is not a regular playbook file.",
        )

    validation = _validate_yaml_syntax_for_write(content, max_bytes=max_bytes)
    write_data = write_project_file(
        project_root,
        normalized_path,
        content,
        max_bytes=max_bytes,
    )
    return PlaybookDetailResponse(
        path=write_data.path,
        name=Path(write_data.path).name,
        content=content,
        size_bytes=write_data.size_bytes,
        updated_at=write_data.modified_at,
        validation=validation,
    )


def delete_playbook(project_root: Path, playbook_path: str) -> str:
    """Delete an existing playbook file under playbooks/."""
    normalized_path = normalize_playbook_path(project_root, playbook_path)
    try:
        return delete_project_file(project_root, normalized_path)
    except AppError as exc:
        if exc.error_code == ErrorCode.PROJECT_FILE_NOT_FOUND:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.PLAYBOOK_NOT_FOUND,
                detail=f"Playbook '{normalized_path}' was not found.",
            ) from None
        raise


def _is_safe_real_subdir(project_root: Path, relative_path: str) -> bool:
    """Check whether a role subdirectory exists as a real non-symlink directory."""
    try:
        return inspect_project_path(project_root, relative_path) == "directory"
    except AppError as exc:
        if exc.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL:
            return False
        return False


def _read_role_yaml_mapping(
    project_root: Path,
    role_path: str,
    subdir: str,
    *,
    max_bytes: int,
) -> Mapping[str, Any] | None:
    """Safely read and parse roles/<name>/<subdir>/main.yml or main.yaml."""
    for filename in ("main.yml", "main.yaml"):
        candidate = f"{role_path}/{subdir}/{filename}"
        try:
            kind = inspect_project_path(project_root, candidate)
        except AppError:
            continue
        if kind != "file":
            continue
        try:
            file_data = read_project_file(project_root, candidate, max_bytes=max_bytes)
            outcome = _safe_load_yaml_document(file_data.content, max_bytes=max_bytes)
        except AppError:
            return None
        if outcome.ok and isinstance(outcome.data, Mapping):
            return outcome.data
        return None
    return None


def discover_project_roles(
    project_root: Path,
    *,
    max_bytes: int = 1_048_576,
) -> ProjectRolesResponse:
    """Safely discover local Ansible roles under roles/ via ProjectFileService."""
    roles_kind = inspect_project_path(project_root, ROLES_DIR)
    if roles_kind == "missing":
        return ProjectRolesResponse(roles=[], total=0)
    if roles_kind != "directory":
        return ProjectRolesResponse(roles=[], total=0)

    listing = list_project_files(project_root, ROLES_DIR, recursive=False)
    discovered: list[ProjectRoleSummary] = []

    for entry in listing.items:
        if entry.kind != "directory":
            continue
        role_path = entry.path
        has_tasks = _is_safe_real_subdir(project_root, f"{role_path}/tasks")
        has_defaults = _is_safe_real_subdir(project_root, f"{role_path}/defaults")
        has_handlers = _is_safe_real_subdir(project_root, f"{role_path}/handlers")
        has_templates = _is_safe_real_subdir(project_root, f"{role_path}/templates")
        has_vars = _is_safe_real_subdir(project_root, f"{role_path}/vars")
        has_meta = _is_safe_real_subdir(project_root, f"{role_path}/meta")

        description: str | None = None
        if has_meta:
            meta_mapping = _read_role_yaml_mapping(
                project_root,
                role_path,
                "meta",
                max_bytes=max_bytes,
            )
            if meta_mapping is not None:
                galaxy_info = meta_mapping.get("galaxy_info")
                if isinstance(galaxy_info, Mapping):
                    raw_desc = galaxy_info.get("description")
                    if isinstance(raw_desc, str) and raw_desc.strip():
                        description = raw_desc.strip()
                if description is None:
                    top_desc = meta_mapping.get("description")
                    if isinstance(top_desc, str) and top_desc.strip():
                        description = top_desc.strip()

        default_var_keys: list[str] = []
        if has_defaults:
            defaults_mapping = _read_role_yaml_mapping(
                project_root,
                role_path,
                "defaults",
                max_bytes=max_bytes,
            )
            if defaults_mapping is not None:
                default_var_keys = sorted(str(key) for key in defaults_mapping)

        discovered.append(
            ProjectRoleSummary(
                name=entry.name,
                path=role_path,
                description=description,
                has_tasks=has_tasks,
                has_defaults=has_defaults,
                has_handlers=has_handlers,
                has_templates=has_templates,
                has_vars=has_vars,
                has_meta=has_meta,
                default_var_keys=default_var_keys,
            )
        )

    discovered.sort(key=lambda item: item.name)
    return ProjectRolesResponse(roles=discovered, total=len(discovered))
