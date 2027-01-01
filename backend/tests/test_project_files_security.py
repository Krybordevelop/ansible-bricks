"""Security and filesystem unit tests for the path-traversal-guarded project file service."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.errors import AppError, ErrorCode
from app.services.project_files import (
    STANDARD_PROJECT_DIRS,
    _open_dir_chain_nofollow,
    delete_project_file,
    initialize_project_layout,
    inspect_project_layout,
    list_project_files,
    read_project_file,
    remove_project_directory,
    resolve_project_path,
    resolve_project_root,
    validate_project_slug,
    verify_project_root_containment,
    write_project_file,
)


@pytest.mark.parametrize("valid_slug", ["a", "a1", "prod", "prod-eu-west-1", "a" * 64])
def test_validate_project_slug_accepts_valid(valid_slug: str) -> None:
    assert validate_project_slug(valid_slug) == valid_slug


@pytest.mark.parametrize(
    "invalid_slug",
    [
        "",
        ".",
        "..",
        "../evil",
        "foo/bar",
        "foo\\bar",
        "UpperCase",
        "with space",
        "-leading",
        "trailing-",
        "under_score",
        "null\x00byte",
        "trailing-newline\n",
        "a" * 65,
    ],
)
def test_validate_project_slug_rejects_invalid(invalid_slug: str) -> None:
    with pytest.raises(AppError) as exc_info:
        validate_project_slug(invalid_slug)
    assert exc_info.value.status_code == 422
    assert exc_info.value.error_code == ErrorCode.PROJECT_INVALID_SLUG


def test_initialize_project_layout_creates_standard_dirs_and_preserves_existing(
    tmp_path: Path,
) -> None:
    projects_dir = tmp_path / "projects"
    root = initialize_project_layout(projects_dir, "infra-core")

    assert root == (projects_dir / "infra-core").resolve()
    for subdir in STANDARD_PROJECT_DIRS:
        assert (root / subdir).is_dir()
    assert (root / "ansible.cfg").is_file()
    assert (root / "inventory" / "hosts.yml").is_file()
    assert (root / "group_vars" / "all.yml").is_file()

    layout = inspect_project_layout(root)
    assert layout.root_exists is True
    assert layout.ansible_cfg is True
    assert layout.inventory is True
    assert layout.group_vars is True
    assert layout.host_vars is True
    assert layout.playbooks is True
    assert layout.roles is True

    # Re-initializing must not overwrite existing custom files.
    custom_cfg = "[defaults]\ninventory = inventory/custom.yml\n"
    (root / "ansible.cfg").write_text(custom_cfg, encoding="utf-8")
    initialize_project_layout(projects_dir, "infra-core")
    assert (root / "ansible.cfg").read_text(encoding="utf-8") == custom_cfg


@pytest.mark.parametrize(
    ("bad_path", "expected_status", "expected_code"),
    [
        ("../outside.txt", 403, ErrorCode.PROJECT_PATH_TRAVERSAL),
        ("inventory/../../etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL),
        ("/etc/passwd", 403, ErrorCode.PROJECT_PATH_TRAVERSAL),
        ("playbooks/site.yml\x00.txt", 400, ErrorCode.PROJECT_PATH_INVALID),
        ("playbooks\\site.yml", 400, ErrorCode.PROJECT_PATH_INVALID),
        ("playbooks/", 400, ErrorCode.PROJECT_PATH_INVALID),
        ("", 400, ErrorCode.PROJECT_PATH_INVALID),
        (".", 400, ErrorCode.PROJECT_PATH_INVALID),
    ],
)
def test_resolve_project_path_rejects_traversal_and_malformed_paths(
    tmp_path: Path,
    bad_path: str,
    expected_status: int,
    expected_code: ErrorCode,
) -> None:
    root = initialize_project_layout(tmp_path / "projects", "sec-demo")

    with pytest.raises(AppError) as exc_info:
        resolve_project_path(root, bad_path)
    assert exc_info.value.status_code == expected_status
    assert exc_info.value.error_code == expected_code


def test_symlink_file_and_directory_escapes_are_blocked(tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_secret = outside_dir / "secret.txt"
    outside_secret.write_text("TOP_SECRET_DATA", encoding="utf-8")

    root = initialize_project_layout(projects_dir, "symlink-test")

    # 1. File symlink escaping project root
    file_symlink = root / "playbooks" / "escape.yml"
    file_symlink.symlink_to(outside_secret)

    # 2. Directory symlink escaping project root
    dir_symlink = root / "linked_outside"
    dir_symlink.symlink_to(outside_dir)

    # 3. Internal symlink (also rejected by O_NOFOLLOW)
    internal_symlink = root / "playbooks" / "internal_link.cfg"
    internal_symlink.symlink_to(root / "ansible.cfg")

    for path_under_test in (
        "playbooks/escape.yml",
        "linked_outside/secret.txt",
        "playbooks/internal_link.cfg",
    ):
        with pytest.raises(AppError) as resolve_exc:
            resolve_project_path(root, path_under_test)
        assert resolve_exc.value.status_code == 403
        assert resolve_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

        with pytest.raises(AppError) as read_exc:
            read_project_file(root, path_under_test)
        assert read_exc.value.status_code == 403
        assert read_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

        with pytest.raises(AppError) as write_exc:
            write_project_file(root, path_under_test, "overwritten")
        assert write_exc.value.status_code == 403
        assert write_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

        with pytest.raises(AppError) as del_exc:
            delete_project_file(root, path_under_test)
        assert del_exc.value.status_code == 403
        assert del_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Directory symlink cannot be listed either
    with pytest.raises(AppError) as list_exc:
        list_project_files(root, "linked_outside")
    assert list_exc.value.status_code == 403
    assert list_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Recursive listing from root omits all symlinks and never leaks outside files
    listing = list_project_files(root, "", recursive=True)
    listed_paths = {item.path for item in listing.items}
    assert "linked_outside" not in listed_paths
    assert "playbooks/escape.yml" not in listed_paths
    assert "playbooks/internal_link.cfg" not in listed_paths
    assert "ansible.cfg" in listed_paths
    assert "inventory/hosts.yml" in listed_paths

    # Outside file remains completely untouched
    assert outside_secret.read_text(encoding="utf-8") == "TOP_SECRET_DATA"


def test_file_size_cap_encoding_and_conflict_guards(tmp_path: Path) -> None:
    root = initialize_project_layout(tmp_path / "projects", "limits-test")

    # Write size cap
    with pytest.raises(AppError) as write_large_exc:
        write_project_file(root, "playbooks/huge.yml", "x" * 2048, max_bytes=1024)
    assert write_large_exc.value.status_code == 413
    assert write_large_exc.value.error_code == ErrorCode.PROJECT_FILE_TOO_LARGE

    # Read size cap
    (root / "playbooks" / "big.yml").write_text("y" * 2048, encoding="utf-8")
    with pytest.raises(AppError) as read_large_exc:
        read_project_file(root, "playbooks/big.yml", max_bytes=1024)
    assert read_large_exc.value.status_code == 413
    assert read_large_exc.value.error_code == ErrorCode.PROJECT_FILE_TOO_LARGE

    # Invalid UTF-8 encoding
    (root / "playbooks" / "binary.dat").write_bytes(b"\xff\xfe\x00\x80")
    with pytest.raises(AppError) as encoding_exc:
        read_project_file(root, "playbooks/binary.dat")
    assert encoding_exc.value.status_code == 400
    assert encoding_exc.value.error_code == ErrorCode.PROJECT_FILE_INVALID_ENCODING

    # Overwriting a directory with a file -> 409 conflict
    with pytest.raises(AppError) as write_dir_exc:
        write_project_file(root, "playbooks", "not a dir")
    assert write_dir_exc.value.status_code == 409
    assert write_dir_exc.value.error_code == ErrorCode.PROJECT_FILE_CONFLICT

    # Deleting a directory -> 409 conflict
    with pytest.raises(AppError) as del_dir_exc:
        delete_project_file(root, "playbooks")
    assert del_dir_exc.value.status_code == 409
    assert del_dir_exc.value.error_code == ErrorCode.PROJECT_FILE_CONFLICT


def test_project_root_containment_and_safe_removal(tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    outside_dir = tmp_path / "outside-target"
    outside_dir.mkdir()
    (outside_dir / "keep.txt").write_text("keep", encoding="utf-8")

    # Root pointing outside projects_dir is rejected
    with pytest.raises(AppError) as outside_exc:
        verify_project_root_containment(projects_dir, outside_dir)
    assert outside_exc.value.status_code == 403
    assert outside_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Root pointing to projects_dir itself is rejected
    projects_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(AppError) as base_exc:
        verify_project_root_containment(projects_dir, projects_dir)
    assert base_exc.value.status_code == 403
    assert base_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Symlinked project root is rejected for both resolve and removal
    symlink_root = projects_dir / "sneaky-proj"
    symlink_root.symlink_to(outside_dir)
    with pytest.raises(AppError) as sym_root_exc:
        resolve_project_root(projects_dir, "sneaky-proj")
    assert sym_root_exc.value.status_code == 403
    assert sym_root_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    with pytest.raises(AppError) as rm_sym_exc:
        remove_project_directory(projects_dir, symlink_root)
    assert rm_sym_exc.value.status_code == 403
    assert rm_sym_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL
    assert (outside_dir / "keep.txt").exists()

    # Legitimate project directory can be removed cleanly
    real_root = initialize_project_layout(projects_dir, "removable")
    assert real_root.is_dir()
    assert remove_project_directory(projects_dir, real_root) is True
    assert not real_root.exists()


def test_file_operations_reject_symlinked_project_root(tmp_path: Path) -> None:
    """All file helpers and O_NOFOLLOW opener must reject a symlinked project_root."""
    outside_dir = tmp_path / "outside-root"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.yml"
    outside_file.write_text("secret: intact\n", encoding="utf-8")

    symlink_root = tmp_path / "projects" / "symlinked-root"
    symlink_root.parent.mkdir(parents=True, exist_ok=True)
    symlink_root.symlink_to(outside_dir)

    with pytest.raises(AppError) as list_exc:
        list_project_files(symlink_root, "")
    assert list_exc.value.status_code == 403
    assert list_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    with pytest.raises(AppError) as read_exc:
        read_project_file(symlink_root, "secret.yml")
    assert read_exc.value.status_code == 403
    assert read_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    with pytest.raises(AppError) as write_exc:
        write_project_file(symlink_root, "secret.yml", "tampered: true\n")
    assert write_exc.value.status_code == 403
    assert write_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    with pytest.raises(AppError) as delete_exc:
        delete_project_file(symlink_root, "secret.yml")
    assert delete_exc.value.status_code == 403
    assert delete_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Also assert atomic O_DIRECTORY | O_NOFOLLOW guard directly (protects against TOCTOU swaps)
    with pytest.raises(AppError) as open_exc:
        _open_dir_chain_nofollow(symlink_root, [], create_missing=False)
    assert open_exc.value.status_code == 403
    assert open_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    real_root = initialize_project_layout(tmp_path / "projects", "real-root")
    (real_root / "linked_sub").symlink_to(outside_dir)
    with pytest.raises(AppError) as sub_open_exc:
        _open_dir_chain_nofollow(real_root, ["linked_sub"], create_missing=False)
    assert sub_open_exc.value.status_code == 403
    assert sub_open_exc.value.error_code == ErrorCode.PROJECT_PATH_TRAVERSAL

    # Outside file must remain completely untouched
    assert outside_file.exists()
    assert outside_file.read_text(encoding="utf-8") == "secret: intact\n"
