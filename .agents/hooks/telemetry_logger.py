#!/usr/bin/env python3
"""Antigravity PostToolUse & Stop telemetry logger hook for Ansiblete.

Records fast, fail-open operational telemetry into `.conveyor/state.db` (SQLite WAL).
Follows Antigravity's strict camelCase protojson I/O contract.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"ans_pat_[A-Za-z0-9_\-]+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(password|secret|token|api_key|fernet_key)\s*[:=]\s*['\"]?[^\s'\",}]+"),
]

MINIMAL_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    conversation_id TEXT,
    source TEXT NOT NULL,
    event_type TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    tool_name TEXT,
    message TEXT NOT NULL,
    payload_json TEXT,
    created_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact(text: str, max_len: int = 1200) -> str:
    cleaned = text
    for pat in SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + "...[truncated]"
    return cleaned


def resolve_repo_root(payload: dict) -> Path:
    # Prefer repo root relative to this hook script (.agents/hooks/telemetry_logger.py)
    script_root = Path(__file__).resolve().parents[2]
    if (script_root / ".agents").is_dir():
        return script_root
    workspaces = payload.get("workspacePaths") or []
    if workspaces:
        return Path(workspaces[0])
    cwd = payload.get("cwd")
    return Path(cwd) if cwd else Path.cwd()


def ensure_db(db_path: Path, repo_root: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=1.5)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=1500;")

    schema_file = repo_root / ".conveyor" / "schema.sql"
    if schema_file.is_file():
        conn.executescript(schema_file.read_text(encoding="utf-8"))
    else:
        conn.executescript(MINIMAL_EVENTS_DDL)
    return conn


def find_active_run_id(conn: sqlite3.Connection, conversation_id: str | None) -> str | None:
    try:
        cur = conn.cursor()
        if conversation_id:
            row = cur.execute(
                "SELECT id FROM runs WHERE conversation_id = ? ORDER BY updated_at DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
            if row:
                return row[0]
        row = cur.execute(
            "SELECT id FROM runs WHERE status IN ('RUNNING', 'FIX_LOOP') ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def record_event(payload: dict) -> None:
    repo_root = resolve_repo_root(payload)
    db_path = repo_root / ".conveyor" / "state.db"
    event_name = payload.get("hookEventName") or "PostToolUse"
    conversation_id = payload.get("conversationId")

    conn = ensure_db(db_path, repo_root)
    try:
        run_id = find_active_run_id(conn, conversation_id)

        if event_name == "Stop":
            term_reason = payload.get("terminationReason") or "UNKNOWN"
            error_msg = payload.get("error") or ""
            level = "error" if error_msg or term_reason == "ERROR" else "info"
            message = f"Agent turn stopped ({term_reason})" + (f": {redact(error_msg, 300)}" if error_msg else "")
            meta = {
                "executionNum": payload.get("executionNum"),
                "terminationReason": term_reason,
                "fullyIdle": payload.get("fullyIdle"),
                "continuationActive": payload.get("continuationActive"),
                "error": redact(error_msg, 400) if error_msg else None,
            }
            conn.execute(
                """
                INSERT INTO events (run_id, conversation_id, source, event_type, level, tool_name, message, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    conversation_id,
                    "hook:Stop",
                    "turn_stop",
                    level,
                    None,
                    message,
                    json.dumps(meta),
                    utc_now(),
                ),
            )
        else:
            tool_call = payload.get("toolCall") or {}
            tool_name = tool_call.get("name") or "unknown"
            tool_args = tool_call.get("args") or {}
            error_msg = payload.get("error") or ""
            level = "error" if error_msg else "info"

            summary_hint = ""
            if isinstance(tool_args, dict):
                for key in ("toolSummary", "Path", "CommandLine", "Description"):
                    val = tool_args.get(key)
                    if isinstance(val, str) and val.strip():
                        summary_hint = f" ({redact(val.strip(), 160)})"
                        break

            message = f"Tool `{tool_name}` completed{summary_hint}" + (
                f" [error: {redact(error_msg, 200)}]" if error_msg else ""
            )
            meta = {
                "stepIdx": payload.get("stepIdx"),
                "toolCallId": tool_call.get("id"),
                "argsSummary": redact(json.dumps(tool_args), 800),
                "error": redact(error_msg, 400) if error_msg else None,
            }
            conn.execute(
                """
                INSERT INTO events (run_id, conversation_id, source, event_type, level, tool_name, message, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    conversation_id,
                    f"hook:{event_name}",
                    "tool_use",
                    level,
                    tool_name,
                    message,
                    json.dumps(meta),
                    utc_now(),
                ),
            )

        conn.commit()
    finally:
        conn.close()


def main() -> int:
    event_name = "PostToolUse"
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if isinstance(payload, dict):
            event_name = payload.get("hookEventName") or event_name
            record_event(payload)
    except Exception:
        # Strictly fail-open: never block or disrupt agent execution
        pass

    if event_name == "Stop":
        sys.stdout.write(json.dumps({"decision": "stop"}) + "\n")
    else:
        sys.stdout.write("{}\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
