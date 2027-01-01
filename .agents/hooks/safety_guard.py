#!/usr/bin/env python3
"""Antigravity PreToolUse safety guard hook for Ansiblete.

Blocks direct `git push` to protected branches (`main`/`master`/`dev`) and destructive
shell commands (`rm -rf /`, `git reset --hard` on `main`/`master`/`dev`, etc.).
Follows Antigravity's strict camelCase protojson I/O contract.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

PROTECTED_BRANCHES = {"main", "master", "dev"}


def emit(decision: str, reason: str | None = None) -> None:
    payload: dict[str, str] = {"decision": decision}
    if reason:
        payload["reason"] = reason
    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()


def get_current_git_branch(cwd: str | None) -> str | None:
    if not cwd:
        return None
    target = Path(cwd)
    if not target.exists():
        return None
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(target),
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if res.returncode == 0:
            branch = res.stdout.strip()
            return branch if branch and branch != "HEAD" else None
    except Exception:
        return None
    return None


def split_shell_segments(cmd: str) -> list[str]:
    """Split a shell command string on top-level command separators."""
    return [seg.strip() for seg in re.split(r"(?:&&|\|\||;|\||\n)", cmd) if seg.strip()]


def is_protected_ref(ref: str) -> bool:
    cleaned = ref.lstrip("+").strip()
    if ":" in cleaned:
        _, dest = cleaned.rsplit(":", 1)
        cleaned = dest.strip()
    for prefix in ("refs/heads/", "refs/remotes/origin/", "origin/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned in PROTECTED_BRANCHES


def check_destructive_rm(segment: str, tokens: list[str]) -> str | None:
    if not tokens or tokens[0] != "rm":
        return None
    flags = [t for t in tokens[1:] if t.startswith("-")]
    targets = [t for t in tokens[1:] if not t.startswith("-")]
    has_recursive = any(
        t in ("-r", "-R", "--recursive") or (t.startswith("-") and not t.startswith("--") and ("r" in t or "R" in t))
        for t in flags
    )
    has_force = any(
        t in ("-f", "--force") or (t.startswith("-") and not t.startswith("--") and "f" in t)
        for t in flags
    )
    if not (has_recursive and has_force):
        if "--no-preserve-root" in flags:
            return "Blocked destructive rm command with --no-preserve-root."
        return None

    dangerous_targets = {"/", "/*", "~", "~/", "$HOME", "${HOME}", "/home", "/etc", "/usr", "/var"}
    for tgt in targets:
        normalized = tgt.rstrip("/") or "/"
        if tgt in dangerous_targets or normalized == "/" or re.fullmatch(r"/+\*?", tgt):
            return f"Blocked destructive command targeting protected path: {segment}"
    return None


def check_git_push(tokens: list[str], cwd: str | None) -> str | None:
    if len(tokens) < 2 or tokens[0] != "git":
        return None

    # Skip global git flags like -C <dir>, --git-dir=...
    idx = 1
    effective_cwd = cwd
    while idx < len(tokens) and tokens[idx].startswith("-"):
        if tokens[idx] == "-C" and idx + 1 < len(tokens):
            effective_cwd = tokens[idx + 1]
            idx += 2
        else:
            idx += 1

    if idx >= len(tokens) or tokens[idx] != "push":
        return None

    push_args = tokens[idx + 1 :]
    if "--all" in push_args or "--mirror" in push_args:
        return "Blocked `git push --all/--mirror`: pushes to protected branches (main/master/dev) are prohibited. Push a feature branch and open a PR into `dev`."

    # Collect positional args (skip flags and flags taking values)
    flags_with_values = {"-o", "--push-option", "--repo", "--receive-pack", "--exec", "--force-with-lease"}
    positionals: list[str] = []
    i = 0
    while i < len(push_args):
        arg = push_args[i]
        if arg in flags_with_values:
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        positionals.append(arg)
        i += 1

    # Check explicit refspecs (everything after remote, or any positional matching protected ref)
    if len(positionals) >= 2:
        for ref in positionals[1:]:
            if is_protected_ref(ref):
                return (
                    f"Blocked direct `git push` to protected branch `{ref}`. "
                    "Use a feature/fix branch and open a Pull Request via `gh pr create --base dev`."
                )
        return None

    # Bare `git push` or `git push origin`: check current branch
    current_branch = get_current_git_branch(effective_cwd)
    if current_branch in PROTECTED_BRANCHES:
        return (
            f"Blocked bare `git push` while checked out on protected branch `{current_branch}`. "
            "Switch to a feature/fix branch before pushing."
        )
    return None


def check_git_reset_hard(tokens: list[str], cwd: str | None) -> str | None:
    if len(tokens) < 2 or tokens[0] != "git":
        return None

    idx = 1
    effective_cwd = cwd
    while idx < len(tokens) and tokens[idx].startswith("-"):
        if tokens[idx] == "-C" and idx + 1 < len(tokens):
            effective_cwd = tokens[idx + 1]
            idx += 2
        else:
            idx += 1

    if idx >= len(tokens) or tokens[idx] != "reset":
        return None

    reset_args = tokens[idx + 1 :]
    if "--hard" not in reset_args:
        return None

    # Block if targeting main/master explicitly or if currently on main/master
    for arg in reset_args:
        if not arg.startswith("-") and is_protected_ref(arg):
            return f"Blocked `git reset --hard` targeting protected branch `{arg}`."

    current_branch = get_current_git_branch(effective_cwd)
    if current_branch in PROTECTED_BRANCHES:
        return f"Blocked `git reset --hard` on protected branch `{current_branch}`."
    return None


def evaluate_command(command: str, cwd: str | None = None) -> tuple[str, str | None]:
    if not command or not command.strip():
        return ("allow", None)

    # Check raw patterns that shlex may struggle with (e.g., fork bombs, raw disk writes)
    raw_checks = [
        (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:", "Blocked fork bomb command."),
        (r"\bmkfs\.[a-z0-9]+\b", "Blocked filesystem format command (`mkfs`)."),
        (r"\bdd\b[^\n]*\bof=/dev/(?:sd|nvme|vd|hd|disk)", "Blocked raw block device write (`dd of=/dev/...`)."),
    ]
    for pattern, msg in raw_checks:
        if re.search(pattern, command):
            return ("deny", msg)

    for segment in split_shell_segments(command):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        if not tokens:
            continue

        # Strip leading env var assignments and `sudo`
        while tokens and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", tokens[0]) or tokens[0] == "sudo"):
            tokens.pop(0)
        if not tokens:
            continue

        for checker in (
            lambda: check_destructive_rm(segment, tokens),
            lambda: check_git_push(tokens, cwd),
            lambda: check_git_reset_hard(tokens, cwd),
        ):
            reason = checker()
            if reason:
                return ("deny", reason)

    return ("allow", None)


def main() -> int:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        emit("allow")
        return 0

    tool_call = data.get("toolCall") or {}
    tool_name = tool_call.get("name", "")
    args = tool_call.get("args") or {}
    cwd = data.get("cwd")

    if tool_name != "run_command":
        emit("allow")
        return 0

    command = args.get("CommandLine") or args.get("commandLine") or ""
    decision, reason = evaluate_command(command, cwd=cwd)
    emit(decision, reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
