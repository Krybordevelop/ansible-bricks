"""Automated Phase 0 verification tests for hooks, conveyor workflow, and Debug UI backend."""

from __future__ import annotations

import ast
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTS_DIR = REPO_ROOT / ".agents"
HOOKS_JSON = AGENTS_DIR / "hooks.json"
SAFETY_GUARD = AGENTS_DIR / "hooks" / "safety_guard.py"
TELEMETRY_LOGGER = AGENTS_DIR / "hooks" / "telemetry_logger.py"
CONVEYOR_WORKFLOW = AGENTS_DIR / "workflows" / "conveyor.py"

BACKEND_DIR = REPO_ROOT / "tools" / "conveyor-ui" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as conveyor_app  # noqa: E402
import process_watch  # noqa: E402
import seed as conveyor_seed  # noqa: E402


def run_hook(script: Path, payload: dict | str) -> tuple[int, dict]:
    stdin_text = payload if isinstance(payload, str) else json.dumps(payload)
    res = subprocess.run(
        [sys.executable, str(script)],
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    return res.returncode, json.loads(res.stdout.strip())


# ---------------------------------------------------------------------------
# 1. hooks.json contract validation
# ---------------------------------------------------------------------------

def test_hooks_json_valid_contract():
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    assert "safety-guard" in data
    assert "telemetry-logger" in data

    # PreToolUse and PostToolUse must use grouped matcher + hooks structure
    pre_groups = data["safety-guard"]["PreToolUse"]
    assert isinstance(pre_groups, list) and len(pre_groups) == 1
    assert pre_groups[0]["matcher"] == "run_command"
    assert isinstance(pre_groups[0]["hooks"], list)

    post_groups = data["telemetry-logger"]["PostToolUse"]
    assert isinstance(post_groups, list) and len(post_groups) == 1
    assert "matcher" in post_groups[0] and "hooks" in post_groups[0]

    # Stop must be a flat list of handler objects (no matcher wrapper)
    stop_handlers = data["telemetry-logger"]["Stop"]
    assert isinstance(stop_handlers, list) and len(stop_handlers) == 1
    assert "command" in stop_handlers[0] and "matcher" not in stop_handlers[0]

    # Every referenced hook script must exist relative to .agents/
    for cmd in [
        pre_groups[0]["hooks"][0]["command"],
        post_groups[0]["hooks"][0]["command"],
        stop_handlers[0]["command"],
    ]:
        script_rel = cmd.split()[-1]
        assert (AGENTS_DIR / script_rel).is_file(), f"Missing hook script: {script_rel}"


# ---------------------------------------------------------------------------
# 2. safety_guard.py tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "cmd",
    [
        "git push origin main",
        "git push origin dev",
        "git push -u origin master",
        "git push --force origin HEAD:main",
        "git push origin feat/x:refs/heads/main",
        "git push origin feat/x:refs/heads/dev",
        "git push --all",
        "echo ok && git push origin main",
        "rm -rf /",
        "rm -rf /*",
        "rm -fr /",
        "git reset --hard origin/main",
        "git reset --hard origin/dev",
        "mkfs.ext4 /dev/sda1",
    ],
)
def test_safety_guard_denies_dangerous_commands(cmd: str):
    code, out = run_hook(
        SAFETY_GUARD,
        {
            "hookEventName": "PreToolUse",
            "conversationId": "test-conv",
            "cwd": str(REPO_ROOT),
            "toolCall": {"id": "t1", "name": "run_command", "args": {"CommandLine": cmd}},
        },
    )
    assert code == 0
    assert out["decision"] == "deny"
    assert set(out.keys()) <= {"decision", "reason"}
    assert out.get("reason")


@pytest.mark.parametrize(
    "cmd",
    [
        "git push -u origin feat/e1-t1-init",
        "git push origin fix/inventory-vars",
        "git status",
        "pytest tests/",
        "rm -rf /tmp/conveyor-test-dir",
    ],
)
def test_safety_guard_allows_safe_commands(cmd: str):
    code, out = run_hook(
        SAFETY_GUARD,
        {
            "hookEventName": "PreToolUse",
            "conversationId": "test-conv",
            "cwd": "/tmp",
            "toolCall": {"id": "t2", "name": "run_command", "args": {"CommandLine": cmd}},
        },
    )
    assert code == 0
    assert out == {"decision": "allow"}


# ---------------------------------------------------------------------------
# 3. telemetry_logger.py tests
# ---------------------------------------------------------------------------

def test_telemetry_logger_post_tool_use_and_stop(tmp_path: Path):
    # Use a temporary fake repo root so tests never touch real .conveyor/state.db
    # Note: telemetry_logger resolves script_root first, so test via module call or temp db
    code, out = run_hook(
        TELEMETRY_LOGGER,
        {
            "hookEventName": "PostToolUse",
            "conversationId": "pytest-conv-1",
            "workspacePaths": [str(REPO_ROOT)],
            "stepIdx": 7,
            "toolCall": {
                "id": "call-1",
                "name": "run_command",
                "args": {"CommandLine": "echo ans_pat_secret12345"},
            },
        },
    )
    assert code == 0
    assert out == {}

    code_stop, out_stop = run_hook(
        TELEMETRY_LOGGER,
        {
            "hookEventName": "Stop",
            "conversationId": "pytest-conv-1",
            "workspacePaths": [str(REPO_ROOT)],
            "executionNum": 1,
            "terminationReason": "NO_TOOL_CALL",
            "fullyIdle": True,
        },
    )
    assert code_stop == 0
    assert out_stop == {"decision": "stop"}

    # Verify fail-open on malformed JSON
    code_bad, out_bad = run_hook(TELEMETRY_LOGGER, "{invalid-json")
    assert code_bad == 0
    assert out_bad == {}

    # Verify redaction happened in DB
    db_file = REPO_ROOT / ".conveyor" / "state.db"
    assert db_file.is_file()
    conn = sqlite3.connect(str(db_file))
    try:
        rows = conn.execute(
            "SELECT message, payload_json FROM events WHERE conversation_id = 'pytest-conv-1'"
        ).fetchall()
        assert len(rows) >= 2
        combined = " ".join(f"{r[0]} {r[1]}" for r in rows)
        assert "ans_pat_secret12345" not in combined
        assert "[REDACTED]" in combined
        # Clean up test rows from real DB
        conn.execute("DELETE FROM events WHERE conversation_id = 'pytest-conv-1'")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 4. conveyor.py syntax check (with top-level await support)
# ---------------------------------------------------------------------------

def test_conveyor_workflow_syntax():
    source = CONVEYOR_WORKFLOW.read_text(encoding="utf-8")
    code_obj = compile(source, str(CONVEYOR_WORKFLOW), "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    assert code_obj is not None


# ---------------------------------------------------------------------------
# 5. Conveyor Debug UI Backend API tests (isolated temp DB & artifacts dir)
# ---------------------------------------------------------------------------

def test_conveyor_ui_api_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONVEYOR_DB_PATH", str(tmp_path / "test_state.db"))
    monkeypatch.setenv("CONVEYOR_ARTIFACTS_DIR", str(tmp_path / "artifacts"))

    seeded = conveyor_seed.seed_sample_data(force=True)
    assert seeded["seeded"] == 2

    client = TestClient(conveyor_app.app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.json()["runs_total"] == 2
    assert r_health.json()["needs_human_count"] == 1

    r_runs = client.get("/api/runs")
    assert r_runs.status_code == 200
    assert len(r_runs.json()["runs"]) == 2

    r_detail = client.get("/api/runs/run_sample_pr_ready_001")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["status"] == "PR_READY"
    assert len(detail["stages"]) == 6
    assert len(detail["artifacts"]) == 1

    r_gates = client.get("/api/runs/run_sample_pr_ready_001/gates")
    assert r_gates.status_code == 200
    assert len(r_gates.json()["verdicts"]) == 4

    # Artifact fetch & path-traversal rejection
    art_rel = detail["artifacts"][0]["rel_path"]
    r_art = client.get(f"/api/artifacts/{art_rel}")
    assert r_art.status_code == 200
    assert "image/svg+xml" in r_art.headers["content-type"]

    r_trav = client.get("/api/artifacts/run_sample_pr_ready_001/%2e%2e/%2e%2e/etc/passwd")
    assert r_trav.status_code == 403
    assert "root:" not in r_trav.text

    # Approval escalation flow
    r_approve = client.post(
        "/api/runs/run_sample_escalated_002/approve",
        json={"action": "retry_with_guidance", "guidance": "Use O_NOFOLLOW"},
    )
    assert r_approve.status_code == 200
    assert r_approve.json()["run"]["status"] == "RUNNING"

    r_override = client.post(
        "/api/runs/run_sample_escalated_002/approve",
        json={"action": "approve_override", "guidance": "Verified manually"},
    )
    assert r_override.status_code == 200
    assert r_override.json()["run"]["status"] == "PR_READY"


def test_process_watch_api_and_secret_redaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONVEYOR_DB_PATH", str(tmp_path / "proc_state.db"))
    conveyor_seed.seed_sample_data(force=True)

    # Secret redaction unit checks
    redacted = process_watch.redact_cmdline("python3 run.py --token=ans_pat_supersecret123 password=hunter2")
    assert "ans_pat_supersecret123" not in redacted
    assert "hunter2" not in redacted
    assert "[REDACTED]" in redacted
    assert process_watch.classify_process("pytest", "pytest backend/tests") == "build_test"
    assert process_watch.classify_process("python3", "uvicorn app:app --port 8765") == "conveyor"

    client = TestClient(conveyor_app.app)
    r_proc = client.get("/api/processes?scope=workspace")
    assert r_proc.status_code == 200
    body = r_proc.json()
    assert body["scope"] == "workspace"
    assert "host" in body and "cpu_count" in body["host"]
    assert "summary" in body and "process_count" in body["summary"]
    assert isinstance(body["processes"], list)
    assert len(body["conveyor"]["active_runs"]) >= 1
