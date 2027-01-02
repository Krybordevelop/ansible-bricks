"""Path-traversal-guarded filesystem service for Ansiblete projects."""

from __future__ import annotations

import errno
import os
import re
import shutil
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from app.core.errors import AppError, ErrorCode

PROJECT_SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$"
_PROJECT_SLUG_RE = re.compile(r"\A[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\Z")

STANDARD_PROJECT_DIRS: tuple[str, ...] = (
    "inventory",
    "group_vars",
    "host_vars",
    "playbooks",
    "roles",
)

STARTER_ANSIBLE_CFG = """[defaults]
inventory = inventory/hosts.yml
roles_path = roles
host_key_checking = True
retry_files_enabled = False
stdout_callback = default
"""

STARTER_HOSTS_YML = """---
all:
  children:
    ungrouped:
      hosts: {}
"""

STARTER_GROUP_VARS_ALL_YML = """---
# Global variables applied to all hosts in this project.
"""

STARTER_FILES: tuple[tuple[str, str], ...] = (
    ("ansible.cfg", STARTER_ANSIBLE_CFG),
    ("inventory/hosts.yml", STARTER_HOSTS_YML),
    ("group_vars/all.yml", STARTER_GROUP_VARS_ALL_YML),
)

DEFAULT_MAX_LIST_ENTRIES = 1000
DEFAULT_MAX_WALK_DEPTH = 32

_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_OPEN_DIR_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC


@dataclass(frozen=True, slots=True)
class ProjectLayoutData:
    root_exists: bool
    ansible_cfg: bool
    inventory: bool
    group_vars: bool
    host_vars: bool
    playbooks: bool
    roles: bool


@dataclass(frozen=True, slots=True)
class ProjectFileEntryData:
    path: str
    name: str
    kind: Literal["file", "directory"]
    size_bytes: int | None
    modified_at: datetime | None


@dataclass(frozen=True, slots=True)
class ProjectFileListData:
    path: str
    items: list[ProjectFileEntryData]
    total: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class ProjectFileContentData:
    path: str
    content: str
    size_bytes: int
    modified_at: datetime


@dataclass(frozen=True, slots=True)
class ProjectFileWriteData:
    path: str
    size_bytes: int
    modified_at: datetime
    created: bool


def validate_project_slug(slug: str) -> str:
    """Strictly validate a project slug (lowercase alphanumeric and internal hyphens only)."""
    if "\x00" in slug or not _PROJECT_SLUG_RE.fullmatch(slug):
        raise AppError(
            status_code=422,
            error_code=ErrorCode.PROJECT_INVALID_SLUG,
            detail=(
                "Project slug must be 1-64 lowercase alphanumeric characters or internal hyphens."
            ),
        )
    return slug


def resolve_project_root(projects_dir: str | Path, slug: str) -> Path:
    """Resolve and validate the canonical directory path for a project slug."""
    validated_slug = validate_project_slug(slug)
    if "\x00" in str(projects_dir):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Projects base directory must not contain null bytes.",
        )

    base_dir = Path(projects_dir).resolve(strict=False)
    candidate = base_dir / validated_slug
    if candidate.is_symlink():
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Project root must not be a symbolic link.",
        )

    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(base_dir) or resolved == base_dir or resolved.parent != base_dir:
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Project root escapes the configured projects directory.",
        )
    return resolved


def verify_project_root_containment(projects_dir: str | Path, root_path: str | Path) -> Path:
    """Verify that a stored project root path is contained within projects_dir and not a symlink."""
    if "\x00" in str(projects_dir) or "\x00" in str(root_path):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Project path must not contain null bytes.",
        )

    base_dir = Path(projects_dir).resolve(strict=False)
    raw_root = Path(root_path)
    if raw_root.is_symlink():
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Project root must not be a symbolic link.",
        )

    # Check intermediate components between base_dir and raw_root for symlinks if nested.
    try:
        rel_parts = raw_root.relative_to(base_dir).parts
    except ValueError:
        rel_parts = ()
    current = base_dir
    for part in rel_parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Project root contains path traversal segments.",
            )
        current = current / part
        if current.is_symlink():
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Project root contains a symbolic link component.",
            )

    resolved = raw_root.resolve(strict=False)
    if not resolved.is_relative_to(base_dir) or resolved == base_dir:
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Project root escapes the configured projects directory.",
        )
    return resolved


def _parse_relative_parts(relative_path: str, *, allow_empty: bool = False) -> list[str]:
    """Validate and split a relative POSIX path inside a project directory."""
    if "\x00" in relative_path:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Path must not contain null bytes.",
        )
    if "\\" in relative_path:
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Path must use forward slashes only.",
        )
    if relative_path.startswith("/"):
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Absolute paths are not permitted.",
        )

    raw_segments = relative_path.split("/")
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

    if not allow_empty:
        if relative_path.endswith("/"):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="File path must not end with a slash.",
            )
        if not parts:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="File path must not be empty.",
            )

    return parts


def resolve_project_path(
    project_root: str | Path,
    relative_path: str,
    *,
    allow_root: bool = False,
) -> Path:
    """Resolve a relative path strictly inside project_root, rejecting traversal and symlinks."""
    if "\x00" in str(project_root):
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Project root must not contain null bytes.",
        )

    raw_root = Path(project_root)
    if raw_root.is_symlink():
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Project root must not be a symbolic link.",
        )
    root = raw_root.resolve(strict=False)

    parts = _parse_relative_parts(relative_path, allow_empty=allow_root)
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Symbolic links are not permitted within project paths.",
            )

    canonical = current.resolve(strict=False)
    if not canonical.is_relative_to(root) or (not allow_root and canonical == root):
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Resolved path escapes the project root.",
        )
    return canonical


def _open_dir_chain_nofollow(
    project_root: Path,
    dir_parts: list[str],
    *,
    create_missing: bool = False,
) -> int:
    """Open a directory hierarchy step-by-step using O_DIRECTORY | O_NOFOLLOW."""
    try:
        current_fd = os.open(project_root, _OPEN_DIR_FLAGS)
    except OSError as exc:
        if exc.errno == errno.ELOOP or (exc.errno == errno.ENOTDIR and project_root.is_symlink()):
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Project root must not be a symbolic link.",
            ) from None
        if exc.errno == errno.ENOENT:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.PROJECT_FILE_NOT_FOUND,
                detail="Project root directory does not exist.",
            ) from None
        if exc.errno == errno.ENOTDIR:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="Project root is not a directory.",
            ) from None
        raise AppError(
            status_code=500,
            error_code=ErrorCode.PROJECT_FS_ERROR,
            detail="Failed to open project root directory.",
        ) from None

    for part in dir_parts:
        if create_missing:
            try:
                os.mkdir(part, 0o750, dir_fd=current_fd)
            except FileExistsError:
                pass
            except OSError as exc:
                os.close(current_fd)
                if exc.errno in (errno.ENOTDIR, errno.EEXIST):
                    raise AppError(
                        status_code=409,
                        error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                        detail="Cannot create directory because a file exists at that path.",
                    ) from None
                raise AppError(
                    status_code=500,
                    error_code=ErrorCode.PROJECT_FS_ERROR,
                    detail="Failed to create project subdirectory.",
                ) from None

        try:
            next_fd = os.open(part, _OPEN_DIR_FLAGS, dir_fd=current_fd)
        except OSError as exc:
            is_symlink = False
            if exc.errno == errno.ENOTDIR:
                try:
                    is_symlink = stat.S_ISLNK(os.lstat(part, dir_fd=current_fd).st_mode)
                except OSError:
                    is_symlink = False
            os.close(current_fd)
            if exc.errno == errno.ELOOP or is_symlink:
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links are not permitted within project paths.",
                ) from None
            if exc.errno == errno.ENOENT:
                raise AppError(
                    status_code=404,
                    error_code=ErrorCode.PROJECT_FILE_NOT_FOUND,
                    detail="Requested directory does not exist.",
                ) from None
            if exc.errno == errno.ENOTDIR:
                if create_missing:
                    raise AppError(
                        status_code=409,
                        error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                        detail="Path component is not a directory.",
                    ) from None
                raise AppError(
                    status_code=400,
                    error_code=ErrorCode.PROJECT_PATH_INVALID,
                    detail="Path component is not a directory.",
                ) from None
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to traverse project directory.",
            ) from None

        os.close(current_fd)
        current_fd = next_fd

    return current_fd


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    written = 0
    total = len(data)
    while written < total:
        n = os.write(fd, view[written:])
        if n <= 0:
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Short write while saving project file.",
            )
        written += n


def _create_starter_file_if_missing(project_root: Path, relative_path: str, content: str) -> None:
    resolve_project_path(project_root, relative_path, allow_root=False)
    parts = _parse_relative_parts(relative_path, allow_empty=False)
    parent_fd = _open_dir_chain_nofollow(project_root, parts[:-1], create_missing=True)
    file_fd = -1
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_CLOEXEC
        try:
            file_fd = os.open(parts[-1], flags, 0o640, dir_fd=parent_fd)
        except FileExistsError:
            # Never overwrite existing files when initializing a project directory.
            return
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links are not permitted within project paths.",
                ) from None
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to initialize project starter file.",
            ) from None
        _write_all(file_fd, content.encode("utf-8"))
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        os.close(parent_fd)


def initialize_project_layout(projects_dir: str | Path, slug: str) -> Path:
    """Create standard Ansible project directory structure and starter files safely."""
    project_root = resolve_project_root(projects_dir, slug)
    base_dir = Path(projects_dir).resolve(strict=False)

    try:
        base_dir.mkdir(parents=True, exist_ok=True)
        if project_root.is_symlink():
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Project root must not be a symbolic link.",
            )
        project_root.mkdir(mode=0o750, exist_ok=True)
    except AppError:
        raise
    except OSError:
        raise AppError(
            status_code=500,
            error_code=ErrorCode.PROJECT_FS_ERROR,
            detail="Failed to create project root directory.",
        ) from None

    for subdir in STANDARD_PROJECT_DIRS:
        dir_fd = _open_dir_chain_nofollow(project_root, [subdir], create_missing=True)
        os.close(dir_fd)

    for rel_file, starter_content in STARTER_FILES:
        _create_starter_file_if_missing(project_root, rel_file, starter_content)

    return project_root


def inspect_project_layout(project_root: str | Path) -> ProjectLayoutData:
    """Inspect standard Ansible project layout without following symlinks."""
    raw_root = Path(project_root)
    if raw_root.is_symlink() or not raw_root.exists() or not raw_root.is_dir():
        return ProjectLayoutData(
            root_exists=False,
            ansible_cfg=False,
            inventory=False,
            group_vars=False,
            host_vars=False,
            playbooks=False,
            roles=False,
        )

    root = raw_root.resolve(strict=False)

    def _is_real_file(name: str) -> bool:
        target = root / name
        return not target.is_symlink() and target.is_file()

    def _is_real_dir(name: str) -> bool:
        target = root / name
        return not target.is_symlink() and target.is_dir()

    return ProjectLayoutData(
        root_exists=True,
        ansible_cfg=_is_real_file("ansible.cfg"),
        inventory=_is_real_dir("inventory"),
        group_vars=_is_real_dir("group_vars"),
        host_vars=_is_real_dir("host_vars"),
        playbooks=_is_real_dir("playbooks"),
        roles=_is_real_dir("roles"),
    )


def list_project_files(
    project_root: str | Path,
    relative_path: str = "",
    *,
    recursive: bool = False,
    max_entries: int = DEFAULT_MAX_LIST_ENTRIES,
) -> ProjectFileListData:
    """Safely list directory entries inside project_root, omitting symlinks."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=True)
    parts = _parse_relative_parts(relative_path, allow_empty=True)
    normalized_base = "/".join(parts)

    items: list[ProjectFileEntryData] = []
    truncated = False

    def _walk(dir_fd: int, prefix_parts: list[str], depth: int) -> None:
        nonlocal truncated
        try:
            names = sorted(os.listdir(dir_fd))
        except OSError:
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to list project directory.",
            ) from None

        for name in names:
            try:
                st = os.lstat(name, dir_fd=dir_fd)
            except FileNotFoundError:
                continue
            except OSError:
                continue

            if stat.S_ISLNK(st.st_mode):
                # Never follow or expose symbolic links in listings.
                continue

            rel_parts = [*prefix_parts, name]
            rel_posix = "/".join(rel_parts)
            modified_at = datetime.fromtimestamp(st.st_mtime, tz=UTC)

            if stat.S_ISDIR(st.st_mode):
                if len(items) >= max_entries:
                    truncated = True
                    return
                items.append(
                    ProjectFileEntryData(
                        path=rel_posix,
                        name=name,
                        kind="directory",
                        size_bytes=None,
                        modified_at=modified_at,
                    )
                )
                if recursive and depth < DEFAULT_MAX_WALK_DEPTH:
                    try:
                        child_fd = os.open(name, _OPEN_DIR_FLAGS, dir_fd=dir_fd)
                    except OSError:
                        continue
                    try:
                        _walk(child_fd, rel_parts, depth + 1)
                    finally:
                        os.close(child_fd)
                    if truncated:
                        return
            elif stat.S_ISREG(st.st_mode):
                if len(items) >= max_entries:
                    truncated = True
                    return
                items.append(
                    ProjectFileEntryData(
                        path=rel_posix,
                        name=name,
                        kind="file",
                        size_bytes=st.st_size,
                        modified_at=modified_at,
                    )
                )

    target_fd = _open_dir_chain_nofollow(raw_root, parts, create_missing=False)
    try:
        _walk(target_fd, parts, 0)
    finally:
        os.close(target_fd)

    items.sort(key=lambda entry: (0 if entry.kind == "directory" else 1, entry.path))
    return ProjectFileListData(
        path=normalized_base,
        items=items,
        total=len(items),
        truncated=truncated,
    )


def read_project_file(
    project_root: str | Path,
    relative_path: str,
    *,
    max_bytes: int = 1_048_576,
) -> ProjectFileContentData:
    """Read a UTF-8 regular file inside project_root using O_NOFOLLOW and size caps."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=False)
    parts = _parse_relative_parts(relative_path, allow_empty=False)
    normalized_path = "/".join(parts)

    parent_fd = _open_dir_chain_nofollow(raw_root, parts[:-1], create_missing=False)
    file_fd = -1
    try:
        try:
            file_fd = os.open(
                parts[-1],
                os.O_RDONLY | _O_NOFOLLOW | _O_CLOEXEC,
                dir_fd=parent_fd,
            )
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links are not permitted within project paths.",
                ) from None
            if exc.errno == errno.ENOENT:
                raise AppError(
                    status_code=404,
                    error_code=ErrorCode.PROJECT_FILE_NOT_FOUND,
                    detail="Requested project file was not found.",
                ) from None
            if exc.errno == errno.EISDIR:
                raise AppError(
                    status_code=400,
                    error_code=ErrorCode.PROJECT_PATH_INVALID,
                    detail="Requested path refers to a directory, not a file.",
                ) from None
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to open project file.",
            ) from None

        st = os.fstat(file_fd)
        if stat.S_ISDIR(st.st_mode):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="Requested path refers to a directory, not a file.",
            )
        if not stat.S_ISREG(st.st_mode):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="Only regular files can be read.",
            )
        if st.st_size > max_bytes:
            raise AppError(
                status_code=413,
                error_code=ErrorCode.PROJECT_FILE_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max_bytes} bytes.",
            )

        chunks: list[bytes] = []
        total_read = 0
        while True:
            chunk = os.read(file_fd, min(65536, max_bytes + 1 - total_read))
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > max_bytes:
                raise AppError(
                    status_code=413,
                    error_code=ErrorCode.PROJECT_FILE_TOO_LARGE,
                    detail=f"File exceeds maximum allowed size of {max_bytes} bytes.",
                )
            chunks.append(chunk)

        raw = b"".join(chunks)
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_FILE_INVALID_ENCODING,
                detail="Project file is not valid UTF-8 text.",
            ) from None

        return ProjectFileContentData(
            path=normalized_path,
            content=content,
            size_bytes=len(raw),
            modified_at=datetime.fromtimestamp(st.st_mtime, tz=UTC),
        )
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        os.close(parent_fd)


def write_project_file(
    project_root: str | Path,
    relative_path: str,
    content: str,
    *,
    max_bytes: int = 1_048_576,
    create_only: bool = False,
) -> ProjectFileWriteData:
    """Write a UTF-8 file inside project_root using O_NOFOLLOW to prevent symlink TOCTOU races."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=False)
    parts = _parse_relative_parts(relative_path, allow_empty=False)
    normalized_path = "/".join(parts)

    encoded = content.encode("utf-8")
    if len(encoded) > max_bytes:
        raise AppError(
            status_code=413,
            error_code=ErrorCode.PROJECT_FILE_TOO_LARGE,
            detail=f"Content exceeds maximum allowed file size of {max_bytes} bytes.",
        )

    parent_fd = _open_dir_chain_nofollow(raw_root, parts[:-1], create_missing=True)
    file_fd = -1
    try:
        filename = parts[-1]
        created = False
        try:
            existing_st = os.lstat(filename, dir_fd=parent_fd)
        except FileNotFoundError:
            created = True
        else:
            if stat.S_ISLNK(existing_st.st_mode):
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links cannot be written.",
                )
            if stat.S_ISDIR(existing_st.st_mode):
                raise AppError(
                    status_code=409,
                    error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                    detail="Cannot overwrite a directory with a file.",
                )
            if not stat.S_ISREG(existing_st.st_mode):
                raise AppError(
                    status_code=400,
                    error_code=ErrorCode.PROJECT_PATH_INVALID,
                    detail="Only regular files can be written.",
                )
            if create_only:
                raise AppError(
                    status_code=409,
                    error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                    detail="Project file already exists.",
                )

        open_flags = os.O_WRONLY | os.O_CREAT | _O_NOFOLLOW | _O_CLOEXEC
        if create_only:
            open_flags |= os.O_EXCL

        try:
            file_fd = os.open(
                filename,
                open_flags,
                0o640,
                dir_fd=parent_fd,
            )
        except FileExistsError:
            raise AppError(
                status_code=409,
                error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                detail="Project file already exists.",
            ) from None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links cannot be written.",
                ) from None
            if exc.errno == errno.EISDIR:
                raise AppError(
                    status_code=409,
                    error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                    detail="Cannot overwrite a directory with a file.",
                ) from None
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to open project file for writing.",
            ) from None

        if create_only:
            created = True

        st_opened = os.fstat(file_fd)
        if not stat.S_ISREG(st_opened.st_mode):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="Only regular files can be written.",
            )

        os.ftruncate(file_fd, 0)
        _write_all(file_fd, encoded)
        st_final = os.fstat(file_fd)
        return ProjectFileWriteData(
            path=normalized_path,
            size_bytes=len(encoded),
            modified_at=datetime.fromtimestamp(st_final.st_mtime, tz=UTC),
            created=created,
        )
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        os.close(parent_fd)


def delete_project_file(project_root: str | Path, relative_path: str) -> str:
    """Delete a regular file inside project_root without following symlinks."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=False)
    parts = _parse_relative_parts(relative_path, allow_empty=False)
    normalized_path = "/".join(parts)

    parent_fd = _open_dir_chain_nofollow(raw_root, parts[:-1], create_missing=False)
    try:
        filename = parts[-1]
        try:
            st = os.lstat(filename, dir_fd=parent_fd)
        except FileNotFoundError:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.PROJECT_FILE_NOT_FOUND,
                detail="Requested project file was not found.",
            ) from None

        if stat.S_ISLNK(st.st_mode):
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Symbolic links cannot be deleted through project file operations.",
            )
        if stat.S_ISDIR(st.st_mode):
            raise AppError(
                status_code=409,
                error_code=ErrorCode.PROJECT_FILE_CONFLICT,
                detail="Only regular files can be deleted.",
            )
        if not stat.S_ISREG(st.st_mode):
            raise AppError(
                status_code=400,
                error_code=ErrorCode.PROJECT_PATH_INVALID,
                detail="Only regular files can be deleted.",
            )

        try:
            os.unlink(filename, dir_fd=parent_fd)
        except FileNotFoundError:
            raise AppError(
                status_code=404,
                error_code=ErrorCode.PROJECT_FILE_NOT_FOUND,
                detail="Requested project file was not found.",
            ) from None
        except OSError:
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to delete project file.",
            ) from None
        return normalized_path
    finally:
        os.close(parent_fd)


def remove_project_directory(projects_dir: str | Path, root_path: str | Path) -> bool:
    """Safely remove a project directory after verifying containment and non-symlink state."""
    resolved_root = verify_project_root_containment(projects_dir, root_path)
    raw_root = Path(root_path)
    if raw_root.is_symlink() or resolved_root.is_symlink():
        raise AppError(
            status_code=403,
            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
            detail="Refusing to remove a symbolic link project root.",
        )

    if not resolved_root.exists():
        return False
    if not resolved_root.is_dir():
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Project root is not a directory.",
        )

    try:
        shutil.rmtree(resolved_root)
    except OSError:
        raise AppError(
            status_code=500,
            error_code=ErrorCode.PROJECT_FS_ERROR,
            detail="Failed to remove project directory.",
        ) from None
    return True


def inspect_project_path(
    project_root: str | Path,
    relative_path: str,
) -> Literal["missing", "file", "directory"]:
    """Safely inspect a relative path inside project_root without following symlinks."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=False)
    parts = _parse_relative_parts(relative_path, allow_empty=False)

    try:
        parent_fd = _open_dir_chain_nofollow(raw_root, parts[:-1], create_missing=False)
    except AppError as exc:
        if exc.error_code in (ErrorCode.PROJECT_FILE_NOT_FOUND, ErrorCode.PROJECT_PATH_INVALID):
            return "missing"
        raise

    try:
        try:
            st = os.lstat(parts[-1], dir_fd=parent_fd)
        except FileNotFoundError:
            return "missing"
        except OSError:
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to inspect project path.",
            ) from None

        if stat.S_ISLNK(st.st_mode):
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail="Symbolic links are not permitted within project paths.",
            )
        if stat.S_ISDIR(st.st_mode):
            return "directory"
        if stat.S_ISREG(st.st_mode):
            return "file"
        raise AppError(
            status_code=400,
            error_code=ErrorCode.PROJECT_PATH_INVALID,
            detail="Unsupported filesystem entry type.",
        )
    finally:
        os.close(parent_fd)


def assert_no_symlinks_in_tree(
    project_root: str | Path,
    relative_path: str = "",
    *,
    max_depth: int = DEFAULT_MAX_WALK_DEPTH,
) -> None:
    """Verify that a path (and all descendants if a directory) contains no symbolic links."""
    raw_root = Path(project_root)
    resolve_project_path(raw_root, relative_path, allow_root=True)
    parts = _parse_relative_parts(relative_path, allow_empty=True)

    if parts:
        kind = inspect_project_path(raw_root, "/".join(parts))
        if kind != "directory":
            return

    try:
        target_fd = _open_dir_chain_nofollow(raw_root, parts, create_missing=False)
    except AppError as exc:
        if exc.error_code == ErrorCode.PROJECT_FILE_NOT_FOUND:
            return
        raise

    def _scan_dir(dir_fd: int, depth: int) -> None:
        if depth > max_depth:
            raise AppError(
                status_code=403,
                error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                detail=(f"Directory nesting depth exceeds maximum allowed limit ({max_depth})."),
            )
        try:
            names = os.listdir(dir_fd)
        except OSError:
            raise AppError(
                status_code=500,
                error_code=ErrorCode.PROJECT_FS_ERROR,
                detail="Failed to scan project directory.",
            ) from None

        for name in names:
            try:
                st = os.lstat(name, dir_fd=dir_fd)
            except FileNotFoundError:
                continue
            except OSError:
                raise AppError(
                    status_code=500,
                    error_code=ErrorCode.PROJECT_FS_ERROR,
                    detail="Failed to inspect project directory entry.",
                ) from None

            if stat.S_ISLNK(st.st_mode):
                raise AppError(
                    status_code=403,
                    error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                    detail="Symbolic links are not permitted within project paths.",
                )
            if stat.S_ISDIR(st.st_mode):
                try:
                    child_fd = os.open(name, _OPEN_DIR_FLAGS, dir_fd=dir_fd)
                except OSError as exc:
                    if exc.errno == errno.ELOOP:
                        raise AppError(
                            status_code=403,
                            error_code=ErrorCode.PROJECT_PATH_TRAVERSAL,
                            detail="Symbolic links are not permitted within project paths.",
                        ) from None
                    if exc.errno == errno.ENOENT:
                        continue
                    raise AppError(
                        status_code=500,
                        error_code=ErrorCode.PROJECT_FS_ERROR,
                        detail="Failed to open project subdirectory.",
                    ) from None
                try:
                    _scan_dir(child_fd, depth + 1)
                finally:
                    os.close(child_fd)

    try:
        _scan_dir(target_fd, 0)
    finally:
        os.close(target_fd)
