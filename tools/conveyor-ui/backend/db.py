"""SQLite WAL database layer for the isolated Conveyor Debug Web UI."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]


def get_db_path() -> Path:
    override = os.environ.get("CONVEYOR_DB_PATH")
    if override:
        return Path(override)
    return REPO_ROOT / ".conveyor" / "state.db"


def get_artifacts_root() -> Path:
    override = os.environ.get("CONVEYOR_ARTIFACTS_DIR")
    if override:
        return Path(override)
    return REPO_ROOT / ".conveyor" / "artifacts"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json(raw: str | None, default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def get_connection() -> sqlite3.Connection:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    schema_path = REPO_ROOT / ".conveyor" / "schema.sql"
    conn = get_connection()
    try:
        if schema_path.is_file():
            conn.executescript(schema_path.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def serialize_run(row: sqlite3.Row, gate_summary: dict[str, str] | None = None) -> dict[str, Any]:
    d = dict(row)
    d["contract"] = _parse_json(d.pop("contract_json", None), None)
    if gate_summary is not None:
        d["gate_summary"] = gate_summary
    return d


def serialize_stage(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["output"] = _parse_json(d.pop("output_json", None), None)
    return d


def serialize_event(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["payload"] = _parse_json(d.pop("payload_json", None), None)
    return d


def serialize_verdict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["blockers"] = _parse_json(d.pop("blockers_json", "[]"), [])
    d["warnings"] = _parse_json(d.pop("warnings_json", "[]"), [])
    d["artifacts"] = _parse_json(d.pop("artifacts_json", "[]"), [])
    return d


def list_runs(status: str | None = None, search: str | None = None, limit: int = 100) -> dict[str, Any]:
    conn = get_connection()
    try:
        counts_rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM runs GROUP BY status").fetchall()
        counts = {r["status"]: r["cnt"] for r in counts_rows}

        clauses: list[str] = []
        params: list[Any] = []
        if status and status.upper() != "ALL":
            clauses.append("status = ?")
            params.append(status.upper())
        if search:
            clauses.append("(id LIKE ? OR task_id LIKE ? OR task_description LIKE ? OR branch_name LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"SELECT * FROM runs {where_sql} ORDER BY updated_at DESC, created_at DESC LIMIT ?",
            [*params, limit],
        ).fetchall()

        run_ids = [r["id"] for r in rows]
        summaries: dict[str, dict[str, str]] = {rid: {} for rid in run_ids}
        if run_ids:
            placeholders = ",".join("?" for _ in run_ids)
            v_rows = conn.execute(
                f"""
                SELECT run_id, gate_name, status
                FROM gate_verdicts
                WHERE run_id IN ({placeholders})
                ORDER BY iteration ASC, id ASC
                """,
                run_ids,
            ).fetchall()
            for vr in v_rows:
                summaries[vr["run_id"]][vr["gate_name"]] = vr["status"]

        return {
            "runs": [serialize_run(r, summaries.get(r["id"], {})) for r in rows],
            "counts": counts,
            "total": sum(counts.values()),
        }
    finally:
        conn.close()


def get_run_detail(run_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None

        stages = [
            serialize_stage(r)
            for r in conn.execute("SELECT * FROM stages WHERE run_id = ? ORDER BY id ASC", (run_id,)).fetchall()
        ]
        verdicts = [
            serialize_verdict(r)
            for r in conn.execute(
                "SELECT * FROM gate_verdicts WHERE run_id = ? ORDER BY iteration ASC, id ASC",
                (run_id,),
            ).fetchall()
        ]
        artifacts = [
            dict(r)
            for r in conn.execute("SELECT * FROM artifacts WHERE run_id = ? ORDER BY id ASC", (run_id,)).fetchall()
        ]
        approvals = [
            dict(r)
            for r in conn.execute("SELECT * FROM approvals WHERE run_id = ? ORDER BY id DESC", (run_id,)).fetchall()
        ]

        latest_verdicts: dict[str, dict[str, Any]] = {}
        gate_summary: dict[str, str] = {}
        for v in verdicts:
            latest_verdicts[v["gate_name"]] = v
            gate_summary[v["gate_name"]] = v["status"]

        run_dict = serialize_run(row, gate_summary)
        run_dict["stages"] = stages
        run_dict["gate_verdicts"] = verdicts
        run_dict["latest_verdicts"] = latest_verdicts
        run_dict["artifacts"] = artifacts
        run_dict["approvals"] = approvals
        return run_dict
    finally:
        conn.close()


def get_events(
    run_id: str | None = None,
    after_id: int = 0,
    level: str | None = None,
    source: str | None = None,
    search: str | None = None,
    limit: int = 300,
) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        clauses = ["id > ?"]
        params: list[Any] = [after_id]
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        if level and level.lower() != "all":
            clauses.append("level = ?")
            params.append(level.lower())
        if source and source.lower() != "all":
            clauses.append("source LIKE ?")
            params.append(f"{source}%")
        if search:
            clauses.append("(message LIKE ? OR tool_name LIKE ? OR event_type LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])

        where_sql = " AND ".join(clauses)
        rows = conn.execute(
            f"SELECT * FROM events WHERE {where_sql} ORDER BY id ASC LIMIT ?",
            [*params, limit],
        ).fetchall()
        return [serialize_event(r) for r in rows]
    finally:
        conn.close()


def get_run_gates(run_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        exists = conn.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not exists:
            return None
        verdicts = [
            serialize_verdict(r)
            for r in conn.execute(
                "SELECT * FROM gate_verdicts WHERE run_id = ? ORDER BY iteration ASC, id ASC",
                (run_id,),
            ).fetchall()
        ]
        artifacts = [
            dict(r)
            for r in conn.execute("SELECT * FROM artifacts WHERE run_id = ? ORDER BY id ASC", (run_id,)).fetchall()
        ]
        return {"run_id": run_id, "verdicts": verdicts, "artifacts": artifacts}
    finally:
        conn.close()


def record_approval(
    run_id: str,
    action: str,
    guidance: str | None = None,
    actor: str = "human",
) -> dict[str, Any] | None:
    status_map = {
        "approve_override": "PR_READY",
        "retry_with_guidance": "RUNNING",
        "abort_run": "ABORTED",
    }
    if action not in status_map:
        raise ValueError(f"Unsupported approval action: {action}")

    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            return None

        prev_status = row["status"]
        new_status = status_map[action]
        now = utc_now()

        finished_at = now if new_status in ("PR_READY", "ABORTED") else None
        current_phase = {
            "approve_override": "Human Override (PR Ready)",
            "retry_with_guidance": "Queued for Retry",
            "abort_run": "Aborted by Human",
        }[action]

        conn.execute(
            """
            UPDATE runs
            SET status = ?,
                current_phase = ?,
                escalation_reason = CASE WHEN ? = 'retry_with_guidance' THEN NULL ELSE escalation_reason END,
                finished_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (new_status, current_phase, action, finished_at, now, run_id),
        )
        conn.execute(
            """
            INSERT INTO approvals (run_id, action, actor, guidance, previous_status, new_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, action, actor, guidance, prev_status, new_status, now),
        )

        msg = f"Human action `{action}` transitioned run {prev_status} -> {new_status}"
        if guidance:
            msg += f" | guidance: {guidance}"
        conn.execute(
            """
            INSERT INTO events (run_id, conversation_id, source, event_type, level, tool_name, message, payload_json, created_at)
            VALUES (?, ?, 'human', 'approval', ?, NULL, ?, ?, ?)
            """,
            (
                run_id,
                row["conversation_id"],
                "warn" if action == "abort_run" else "info",
                msg,
                json.dumps({"action": action, "actor": actor, "guidance": guidance, "new_status": new_status}),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_run_detail(run_id)
