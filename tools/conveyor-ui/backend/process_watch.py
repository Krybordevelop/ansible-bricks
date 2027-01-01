"""Real-time OS process and active Conveyor stage monitor for the Conveyor Debug UI.

Strictly read-only with secret redaction on command-line arguments.
Uses psutil when installed, with a graceful stdlib fallback.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover
    psutil = None

try:
    from . import db
except ImportError:  # pragma: no cover
    import db  # type: ignore[no-redef]

SECRET_REDACT_PATTERNS = [
    re.compile(r"ans_pat_[A-Za-z0-9_\-]+"),
    re.compile(r"(?i)(password|passwd|secret|token|api_key|fernet_key|authorization)\s*[:=]\s*['\"]?[^\s'\"]+"),
]

CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("conveyor", ("conveyor", "uvicorn", "8765", "safety_guard", "telemetry_logger")),
    ("agent", ("agy", "antigravity", "claude", "gemini", "codex")),
    ("browser", ("playwright", "chromium", "chrome", "firefox", "webkit")),
    ("build_test", ("pytest", "vitest", "vite", "tsc", "eslint", "ruff", "mypy", "npm", "node", "esbuild")),
    ("ansible", ("ansible", "ansible-playbook", "ansible-runner", "ansible-inventory", "ansible-doc")),
    ("git", ("git", "gh")),
]

WORKSPACE_TOOL_NAMES = {
    "python",
    "python3",
    "uvicorn",
    "pytest",
    "ruff",
    "mypy",
    "node",
    "npm",
    "npx",
    "vite",
    "vitest",
    "esbuild",
    "playwright",
    "chromium",
    "chrome",
    "git",
    "gh",
    "ansible",
    "ansible-playbook",
    "ansible-runner",
    "ansible-inventory",
    "agy",
}


def redact_cmdline(cmd: str, max_len: int = 400) -> str:
    cleaned = cmd
    for pat in SECRET_REDACT_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + "..."
    return cleaned


def classify_process(name: str, cmdline: str) -> str:
    haystack = f"{name} {cmdline}".lower()
    for category, keywords in CATEGORY_RULES:
        if any(kw in haystack for kw in keywords):
            return category
    return "other"


def is_workspace_relevant(name: str, cmdline: str, cwd: str, repo_root: str) -> bool:
    if repo_root and (repo_root in cmdline or repo_root in cwd):
        return True
    base = name.lower()
    if base in WORKSPACE_TOOL_NAMES:
        return True
    category = classify_process(name, cmdline)
    return category in ("conveyor", "agent", "ansible", "build_test", "browser", "git")


def _collect_os_processes(scope: str, search: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    repo_root = str(db.REPO_ROOT)
    now = time.time()
    q = (search or "").strip().lower()
    current_uid = os.getuid() if hasattr(os, "getuid") else None

    processes: list[dict[str, Any]] = []

    if psutil is not None:
        vm = psutil.virtual_memory()
        host_stats: dict[str, Any] = {
            "cpu_percent": round(float(psutil.cpu_percent(interval=None)), 1),
            "cpu_count": psutil.cpu_count(logical=True) or 1,
            "memory_used_mb": round((vm.total - vm.available) / (1024 * 1024), 1),
            "memory_total_mb": round(vm.total / (1024 * 1024), 1),
            "memory_percent": round(float(vm.percent), 1),
            "load_avg": [round(x, 2) for x in os.getloadavg()] if hasattr(os, "getloadavg") else [],
        }

        attrs = ["pid", "ppid", "name", "status", "cpu_percent", "memory_info", "memory_percent", "create_time", "cmdline", "uids"]
        for proc in psutil.process_iter(attrs=attrs):
            try:
                info = proc.info
                uids = info.get("uids")
                if scope != "all" and current_uid is not None and uids is not None and uids.real != current_uid:
                    continue

                name = str(info.get("name") or "")
                raw_cmd = info.get("cmdline") or []
                cmdline = redact_cmdline(" ".join(raw_cmd) if raw_cmd else name)

                try:
                    cwd = proc.cwd()
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                    cwd = ""

                if scope == "workspace" and not is_workspace_relevant(name, cmdline, cwd, repo_root):
                    continue

                if q and q not in name.lower() and q not in cmdline.lower() and q not in str(info.get("pid")):
                    continue

                mem_info = info.get("memory_info")
                mem_mb = round((mem_info.rss / (1024 * 1024)) if mem_info else 0.0, 1)
                create_time = float(info.get("create_time") or now)
                uptime_s = max(0, int(now - create_time))

                processes.append(
                    {
                        "pid": int(info["pid"]),
                        "ppid": int(info.get("ppid") or 0),
                        "name": name,
                        "status": str(info.get("status") or "unknown"),
                        "category": classify_process(name, cmdline),
                        "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
                        "memory_mb": mem_mb,
                        "memory_percent": round(float(info.get("memory_percent") or 0.0), 2),
                        "uptime_seconds": uptime_s,
                        "cwd": cwd,
                        "cmdline": cmdline,
                        "in_repo": bool(repo_root and (repo_root in cmdline or repo_root in cwd)),
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    else:
        host_stats = {
            "cpu_percent": 0.0,
            "cpu_count": os.cpu_count() or 1,
            "memory_used_mb": 0.0,
            "memory_total_mb": 0.0,
            "memory_percent": 0.0,
            "load_avg": [round(x, 2) for x in os.getloadavg()] if hasattr(os, "getloadavg") else [],
        }

    # Sort: in-repo & highest CPU/memory first
    processes.sort(key=lambda p: (not p["in_repo"], -p["cpu_percent"], -p["memory_mb"], p["pid"]))
    return processes[:150], host_stats


def _collect_conveyor_activity() -> dict[str, Any]:
    conn = db.get_connection()
    try:
        active_runs = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, task_id, branch_name, scope, status, current_phase,
                       iteration, max_iterations, total_tokens, created_at, updated_at
                FROM runs
                WHERE status IN ('RUNNING', 'FIX_LOOP', 'NEEDS_HUMAN')
                ORDER BY updated_at DESC
                LIMIT 20
                """
            ).fetchall()
        ]
        active_stages = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.id, s.run_id, r.task_id, s.phase_name, s.stage_name, s.iteration,
                       s.status, s.agent_role, s.total_tokens, s.started_at, s.finished_at
                FROM stages s
                JOIN runs r ON r.id = s.run_id
                WHERE s.status = 'RUNNING'
                ORDER BY s.started_at DESC
                LIMIT 20
                """
            ).fetchall()
        ]
        recent_tools = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, run_id, source, event_type, level, tool_name, message, created_at
                FROM events
                ORDER BY id DESC
                LIMIT 10
                """
            ).fetchall()
        ]
        return {
            "active_runs": active_runs,
            "active_stages": active_stages,
            "recent_activity": recent_tools,
        }
    finally:
        conn.close()


def get_process_snapshot(scope: str = "workspace", search: str | None = None) -> dict[str, Any]:
    normalized_scope = "all" if scope == "all" else "workspace"
    processes, host_stats = _collect_os_processes(normalized_scope, search)
    conveyor_activity = _collect_conveyor_activity()

    category_counts: dict[str, int] = {}
    for p in processes:
        cat = p["category"]
        category_counts[cat] = category_counts.get(cat, 0) + 1

    return {
        "timestamp": db.utc_now(),
        "scope": normalized_scope,
        "repo_root": str(db.REPO_ROOT),
        "host": host_stats,
        "summary": {
            "process_count": len(processes),
            "in_repo_count": sum(1 for p in processes if p["in_repo"]),
            "active_runs_count": len(conveyor_activity["active_runs"]),
            "active_stages_count": len(conveyor_activity["active_stages"]),
            "categories": category_counts,
        },
        "conveyor": conveyor_activity,
        "processes": processes,
    }
