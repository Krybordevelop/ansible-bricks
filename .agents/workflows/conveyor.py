"""Deterministic Antigravity Conveyor Workflow for Ansiblete.

Executed via `run_workflow(ScriptPath="/home/kby/ansiblete/.agents/workflows/conveyor.py", Args={...})`.

Expected `args` keys:
  - task_id (str): Backlog task ID (e.g. "E1-T2") or custom ID.
  - task_description (str): Task summary and acceptance criteria.
  - branch_name (str): Active feature/fix branch name (never main/master).
  - scope (str): "backend" | "frontend" | "both".
  - max_fix_iterations (int, optional): Auto-fix cap (default 3).
  - guidance (str, optional): Human guidance injected when retrying an escalated run.
  - max_tokens (int, optional): Token budget cap (default 12_000_000; includes cache_read_tokens).
  - max_agents (int, optional): Distinct agent cap (default 30).
  - max_seconds (int, optional): Wall-clock timeout in seconds (default 3600).
"""

import json
import mimetypes
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Workspace & SQLite State Store (self-contained; run_workflow forbids local imports)
# ---------------------------------------------------------------------------

REPO_ROOT = (
    Path.cwd()
    if (Path.cwd() / ".agents").is_dir()
    else (Path(WORKSPACES[0]) if WORKSPACES else Path.cwd())
)
CONVEYOR_DIR = REPO_ROOT / ".conveyor"
DB_PATH = CONVEYOR_DIR / "state.db"
ARTIFACTS_ROOT = CONVEYOR_DIR / "artifacts"
SCHEMA_PATH = CONVEYOR_DIR / "schema.sql"

FALLBACK_SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    task_description TEXT NOT NULL,
    branch_name TEXT NOT NULL,
    scope TEXT NOT NULL,
    status TEXT NOT NULL,
    current_phase TEXT,
    iteration INTEGER NOT NULL DEFAULT 0,
    max_iterations INTEGER NOT NULL DEFAULT 3,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    contract_json TEXT,
    pr_title TEXT,
    pr_body TEXT,
    pr_url TEXT,
    escalation_reason TEXT,
    conversation_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    phase_name TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    iteration INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    agent_role TEXT,
    agent_conversation_id TEXT,
    output_json TEXT,
    summary TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT
);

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

CREATE TABLE IF NOT EXISTS gate_verdicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    iteration INTEGER NOT NULL DEFAULT 0,
    gate_name TEXT NOT NULL,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    blockers_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    artifacts_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    gate_name TEXT,
    kind TEXT NOT NULL DEFAULT 'screenshot',
    label TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'human',
    guidance TEXT,
    previous_status TEXT,
    new_status TEXT,
    created_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_connect() -> sqlite3.Connection:
    CONVEYOR_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    if SCHEMA_PATH.is_file():
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    else:
        conn.executescript(FALLBACK_SCHEMA_SQL)
    return conn


def db_log_event(
    run_id: str,
    event_type: str,
    message: str,
    level: str = "info",
    payload: dict | None = None,
) -> None:
    conn = db_connect()
    try:
        conn.execute(
            """
            INSERT INTO events (run_id, conversation_id, source, event_type, level, tool_name, message, payload_json, created_at)
            VALUES (?, ?, 'workflow', ?, ?, NULL, ?, ?, ?)
            """,
            (
                run_id,
                CONVERSATION_ID,
                event_type,
                level,
                message,
                json.dumps(payload) if payload is not None else None,
                utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def db_update_run(run_id: str, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = utc_now()
    usage = tokens_used()
    fields.setdefault("input_tokens", usage.get("input_tokens", 0))
    fields.setdefault("output_tokens", usage.get("output_tokens", 0))
    fields.setdefault("cache_read_tokens", usage.get("cache_read_tokens", 0))
    fields.setdefault("total_tokens", usage.get("total_tokens", 0))

    cols = ", ".join(f"{k} = ?" for k in fields)
    vals = list(fields.values()) + [run_id]
    conn = db_connect()
    try:
        conn.execute(f"UPDATE runs SET {cols} WHERE id = ?", vals)
        conn.commit()
    finally:
        conn.close()


def db_start_stage(run_id: str, phase_name: str, stage_name: str, iteration: int, role: str) -> int:
    conn = db_connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO stages (run_id, phase_name, stage_name, iteration, status, agent_role, started_at)
            VALUES (?, ?, ?, ?, 'RUNNING', ?, ?)
            """,
            (run_id, phase_name, stage_name, iteration, role, utc_now()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def db_finish_stage(
    stage_id: int,
    status: str,
    agent_handle,
    output_obj: dict | None,
    summary: str,
) -> None:
    usage = tokens_used(agent_handle) if agent_handle is not None else {}
    conv_id = getattr(agent_handle, "conversation_id", None)
    conn = db_connect()
    try:
        conn.execute(
            """
            UPDATE stages
            SET status = ?,
                agent_conversation_id = ?,
                output_json = ?,
                summary = ?,
                input_tokens = ?,
                output_tokens = ?,
                cache_read_tokens = ?,
                total_tokens = ?,
                finished_at = ?
            WHERE id = ?
            """,
            (
                status,
                conv_id,
                json.dumps(output_obj) if output_obj is not None else None,
                summary,
                usage.get("input_tokens", 0),
                usage.get("output_tokens", 0),
                usage.get("cache_read_tokens", 0),
                usage.get("total_tokens", 0),
                utc_now(),
                stage_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def db_record_verdict(run_id: str, iteration: int, gate_name: str, verdict: dict) -> None:
    conn = db_connect()
    try:
        conn.execute(
            """
            INSERT INTO gate_verdicts (run_id, iteration, gate_name, status, summary, blockers_json, warnings_json, artifacts_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                iteration,
                gate_name,
                verdict.get("status", "FAIL"),
                verdict.get("summary", ""),
                json.dumps(verdict.get("blockers", [])),
                json.dumps(verdict.get("warnings", [])),
                json.dumps(verdict.get("artifacts", [])),
                utc_now(),
            ),
        )
        for art in verdict.get("artifacts", []):
            art_path = Path(art)
            if not art_path.is_absolute():
                art_path = (REPO_ROOT / art).resolve()
            try:
                rel = art_path.relative_to(ARTIFACTS_ROOT.resolve()).as_posix()
            except ValueError:
                rel = f"{run_id}/{art_path.name}"
            size = art_path.stat().st_size if art_path.is_file() else 0
            mime, _ = mimetypes.guess_type(str(art_path))
            kind = "screenshot" if (mime or "").startswith("image/") else "report"
            conn.execute(
                """
                INSERT INTO artifacts (run_id, gate_name, kind, label, rel_path, mime_type, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    gate_name,
                    kind,
                    art_path.name,
                    rel,
                    mime or "application/octet-stream",
                    size,
                    utc_now(),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def db_create_escalation(run_id: str, reason: str, previous_status: str) -> None:
    conn = db_connect()
    try:
        conn.execute(
            """
            INSERT INTO approvals (run_id, action, actor, guidance, previous_status, new_status, created_at)
            VALUES (?, 'escalation_created', 'conveyor', ?, ?, 'NEEDS_HUMAN', ?)
            """,
            (run_id, reason, previous_status, utc_now()),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Strict JSON Output Schemas for Subagents
# ---------------------------------------------------------------------------

CONTRACT_SCHEMA = {
    "type": "object",
    "required": [
        "summary",
        "pr_title",
        "api_contracts",
        "backend_tasks",
        "frontend_tasks",
        "acceptance_criteria",
    ],
    "properties": {
        "summary": {"type": "string"},
        "pr_title": {"type": "string"},
        "api_contracts": {"type": "array", "items": {"type": "string"}},
        "backend_tasks": {"type": "array", "items": {"type": "string"}},
        "frontend_tasks": {"type": "array", "items": {"type": "string"}},
        "i18n_keys": {"type": "array", "items": {"type": "string"}},
        "acceptance_criteria": {"type": "array", "items": {"type": "string"}},
    },
}

BUILD_RESULT_SCHEMA = {
    "type": "object",
    "required": ["status", "summary", "files_changed", "checks_run"],
    "properties": {
        "status": {"type": "string", "enum": ["DONE", "BLOCKED"]},
        "summary": {"type": "string"},
        "files_changed": {"type": "array", "items": {"type": "string"}},
        "checks_run": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "string"},
    },
}

GATE_VERDICT_SCHEMA = {
    "type": "object",
    "required": ["status", "summary", "blockers", "warnings", "artifacts"],
    "properties": {
        "status": {"type": "string", "enum": ["PASS", "FAIL"]},
        "summary": {"type": "string"},
        "blockers": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "file", "title", "details", "owner"],
                "properties": {
                    "id": {"type": "string"},
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "title": {"type": "string"},
                    "details": {"type": "string"},
                    "owner": {"type": "string", "enum": ["backend", "frontend", "devops"]},
                },
            },
        },
        "warnings": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["file", "message"],
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "message": {"type": "string"},
                },
            },
        },
        "artifacts": {"type": "array", "items": {"type": "string"}},
    },
}


# ---------------------------------------------------------------------------
# Stage Helpers
# ---------------------------------------------------------------------------

async def run_builder(
    run_id: str,
    phase_name: str,
    builder_kind: str,
    iteration: int,
    task_id: str,
    task_description: str,
    contract: dict,
    blockers: list[dict] | None = None,
    guidance: str | None = None,
) -> dict:
    skill_path = (
        ".agents/skills/subagent-backend/SKILL.md"
        if builder_kind == "backend"
        else ".agents/skills/subagent-frontend/SKILL.md"
    )
    role = f"{'Fix ' if blockers else ''}Builder ({builder_kind})"
    stage_name = f"{'fix-' if blockers else 'build-'}{builder_kind}"
    stage_id = db_start_stage(run_id, phase_name, stage_name, iteration, role)
    db_log_event(run_id, "stage_started", f"Started {role} (iteration {iteration})")

    fix_section = ""
    if blockers:
        fix_section = (
            "\n## Quality Gate Blockers To Fix\n"
            "Resolve EVERY blocker below completely and re-run your local verification checks:\n"
            f"```json\n{json.dumps(blockers, indent=2)}\n```\n"
        )
    guidance_section = f"\n## Human Guidance\n{guidance}\n" if guidance else ""

    prompt = f"""You are the Ansiblete {builder_kind.upper()} Builder Subagent.
First read `AGENTS.md`, `docs/CONTEXT.md`, and `{skill_path}` and strictly obey your directory ownership (`{builder_kind}/` ONLY).

## Task ({task_id})
{task_description}

## Shared Implementation Contract
```json
{json.dumps(contract, indent=2)}
```
{fix_section}{guidance_section}
Implement all assigned `{builder_kind}` work cleanly, run all required lint/type/test commands, and return your structured build result via `finish`.
"""
    handle = agent(prompt, schema=BUILD_RESULT_SCHEMA, role=role)
    try:
        result = await handle
        db_finish_stage(stage_id, "COMPLETED", handle, result, result.get("summary", ""))
        db_log_event(run_id, "stage_completed", f"Completed {role}: {result.get('summary', '')}")
        return result
    except Exception as exc:
        db_finish_stage(stage_id, "FAILED", handle, {"error": str(exc)}, str(exc))
        db_log_event(run_id, "error", f"{role} failed: {exc}", level="error")
        raise


async def run_gate(
    run_id: str,
    gate_name: str,
    iteration: int,
    task_id: str,
    task_description: str,
    contract: dict,
) -> tuple[str, dict]:
    skill_map = {
        "code-review": ".agents/skills/gate-code-review/SKILL.md",
        "security": ".agents/skills/gate-security/SKILL.md",
        "ui-review": ".agents/skills/gate-ui-review/SKILL.md",
    }
    role_map = {
        "code-review": "Gate: Code Review",
        "security": "Gate: Security Audit",
        "ui-review": "Gate: UI & i18n Review",
    }
    artifact_dir = ARTIFACTS_ROOT / run_id
    artifact_dir.mkdir(parents=True, exist_ok=True)

    role = role_map[gate_name]
    stage_id = db_start_stage(run_id, "Quality Gates", f"gate-{gate_name}", iteration, role)
    db_log_event(run_id, "stage_started", f"Running {role} (iteration {iteration})")

    prompt = f"""You are the Ansiblete Quality Gate `{gate_name}`.
First read `AGENTS.md` and `{skill_map[gate_name]}` and follow every item in its checklist.
You are strictly READ-ONLY on source files. If you save screenshots or audit reports, write them ONLY inside `.conveyor/artifacts/{run_id}/`.

## Task ({task_id})
{task_description}

## Shared Contract
```json
{json.dumps(contract, indent=2)}
```

Inspect the current git diff (`git status`, `git diff dev...HEAD`, `git diff`) and run the verification commands specified in your skill.
Return your verdict strictly matching the JSON schema via `finish`.
"""
    handle = agent(prompt, schema=GATE_VERDICT_SCHEMA, role=role)
    try:
        verdict = await handle
        db_record_verdict(run_id, iteration, gate_name, verdict)
        db_finish_stage(stage_id, "COMPLETED", handle, verdict, verdict.get("summary", ""))
        level = "info" if verdict.get("status") == "PASS" else "warn"
        db_log_event(
            run_id,
            "gate_verdict",
            f"{role}: {verdict.get('status')} ({len(verdict.get('blockers', []))} blockers, {len(verdict.get('warnings', []))} warnings)",
            level=level,
            payload={"gate": gate_name, "iteration": iteration, "status": verdict.get("status")},
        )
        return (gate_name, verdict)
    except Exception as exc:
        db_finish_stage(stage_id, "FAILED", handle, {"error": str(exc)}, str(exc))
        db_log_event(run_id, "error", f"{role} crashed: {exc}", level="error")
        raise


def build_pr_body(
    run_id: str,
    task_id: str,
    scope: str,
    contract: dict,
    verdicts: dict[str, dict],
    iterations_used: int,
) -> str:
    gate_rows = []
    for key, label in [
        ("code-review", "Code Review (`gate-code-review`)"),
        ("security", "Security Audit (`gate-security`)"),
        ("ui-review", "UI & i18n Review (`gate-ui-review`)"),
    ]:
        if key in verdicts:
            v = verdicts[key]
            gate_rows.append(
                f"| {label} | `{v.get('status')}` | {len(v.get('blockers', []))} | {len(v.get('warnings', []))} | {v.get('summary', '')} |"
            )
        else:
            gate_rows.append(f"| {label} | `N/A` | 0 | 0 | Scope did not touch frontend |")

    criteria_md = "\n".join(f"- [x] {c}" for c in contract.get("acceptance_criteria", []))
    table = "\n".join(gate_rows)
    return (
        f"## Summary\n\n"
        f"- **Task ID:** `{task_id}`\n"
        f"- **Conveyor Run ID:** `{run_id}`\n"
        f"- **Scope:** `{scope}`\n"
        f"- **Auto-Fix Iterations:** `{iterations_used}`\n\n"
        f"{contract.get('summary', '')}\n\n"
        f"### Acceptance Criteria\n{criteria_md}\n\n"
        f"## Quality Gates Summary\n\n"
        f"| Gate | Status | Blockers | Warnings | Notes |\n"
        f"| :--- | :---: | :---: | :---: | :--- |\n"
        f"{table}\n"
    )


# ---------------------------------------------------------------------------
# Main Conveyor Pipeline
# ---------------------------------------------------------------------------

async def execute_conveyor(scope_budget) -> dict:
    task_id = str(args.get("task_id") or "ADHOC")
    task_description = str(args.get("task_description") or "").strip()
    branch_name = str(args.get("branch_name") or "").strip()
    scope = str(args.get("scope") or "both").strip().lower()
    max_fix_iterations = int(args.get("max_fix_iterations", 3))
    guidance = args.get("guidance")

    if not task_description:
        raise ValueError("args.task_description is required")
    if branch_name in ("main", "master", "dev", ""):
        raise ValueError(f"Invalid branch_name '{branch_name}': Conveyor must run on a feature/fix branch off `dev`.")
    if scope not in ("backend", "frontend", "both"):
        raise ValueError(f"Invalid scope '{scope}': expected 'backend', 'frontend', or 'both'.")

    run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    now = utc_now()
    conn = db_connect()
    try:
        conn.execute(
            """
            INSERT INTO runs (
                id, task_id, task_description, branch_name, scope, status, current_phase,
                iteration, max_iterations, conversation_id, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'RUNNING', 'Plan & Contract', 0, ?, ?, ?, ?)
            """,
            (run_id, task_id, task_description, branch_name, scope, max_fix_iterations, CONVERSATION_ID, now, now),
        )
        conn.commit()
    finally:
        conn.close()

    db_log_event(run_id, "run_started", f"Conveyor run {run_id} started for {task_id} on {branch_name} (scope={scope})")
    log(f"Started Conveyor run {run_id} | task={task_id} | branch={branch_name} | scope={scope}")

    # Phase 1: Plan & Contract
    phase("Plan & Contract")
    db_update_run(run_id, current_phase="Plan & Contract", status="RUNNING")
    plan_stage_id = db_start_stage(run_id, "Plan & Contract", "plan-contract", 0, "Orchestrator Planner")
    planner_prompt = f"""You are the Ansiblete Architecture & Contract Planner.
Read `AGENTS.md`, `docs/CONTEXT.md`, and `docs/BACKLOG.md`.
Inspect existing code in `backend/` and `frontend/` (if present) and produce a concrete shared implementation contract for this task.

## Task ({task_id}) | Scope: {scope} | Branch: {branch_name}
{task_description}
{f'## Human Guidance{chr(10)}{guidance}' if guidance else ''}

Define exact API endpoints, Pydantic/TypeScript payload shapes, RBAC rules, i18n keys (if frontend), and atomic backend/frontend checklists.
Do NOT modify source files during planning. Return the contract JSON via `finish`.
"""
    planner = agent(planner_prompt, schema=CONTRACT_SCHEMA, role="Orchestrator Planner")
    contract = await planner
    db_finish_stage(plan_stage_id, "COMPLETED", planner, contract, contract.get("summary", ""))
    db_update_run(run_id, contract_json=json.dumps(contract))
    db_log_event(run_id, "phase_completed", f"Contract finalized: {contract.get('pr_title', task_id)}")

    # Phase 2: Build
    phase("Build")
    db_update_run(run_id, current_phase="Build")
    builders = ["backend", "frontend"] if scope == "both" else [scope]
    if len(builders) == 2:
        await parallel(
            builders,
            lambda b: run_builder(run_id, "Build", b, 0, task_id, task_description, contract, guidance=guidance),
        )
    else:
        await run_builder(run_id, "Build", builders[0], 0, task_id, task_description, contract, guidance=guidance)

    # Phase 3: Quality Gates + Auto-Fix Loop
    gates_for_scope = ["code-review", "security"] + (["ui-review"] if scope in ("frontend", "both") else [])
    iteration = 0
    latest_verdicts: dict[str, dict] = {}

    while True:
        phase_label = "Quality Gates" if iteration == 0 else f"Quality Gates (Fix {iteration}/{max_fix_iterations})"
        phase(phase_label)
        db_update_run(run_id, current_phase=phase_label, iteration=iteration)

        gate_results = await parallel(
            gates_for_scope,
            lambda g: run_gate(run_id, g, iteration, task_id, task_description, contract),
        )
        for g_name, verdict in gate_results:
            latest_verdicts[g_name] = verdict

        failing_gates = {g: v for g, v in latest_verdicts.items() if v.get("status") != "PASS"}
        if not failing_gates:
            break

        all_blockers: list[dict] = []
        for g_name, v in failing_gates.items():
            for blk in v.get("blockers", []):
                enriched = dict(blk)
                enriched["gate"] = g_name
                all_blockers.append(enriched)

        if iteration >= max_fix_iterations:
            reason = (
                f"Quality gates still failing after {max_fix_iterations}/{max_fix_iterations} auto-fix iterations: "
                + ", ".join(f"{g} ({len(v.get('blockers', []))} blockers)" for g, v in failing_gates.items())
            )
            db_update_run(
                run_id,
                status="NEEDS_HUMAN",
                current_phase="Escalated",
                escalation_reason=reason,
                finished_at=utc_now(),
            )
            db_create_escalation(run_id, reason, "FIX_LOOP")
            db_log_event(run_id, "escalation", reason, level="error", payload={"blockers": all_blockers})
            log(f"ESCALATED {run_id}: {reason}")
            return {
                "run_id": run_id,
                "status": "NEEDS_HUMAN",
                "branch_name": branch_name,
                "iterations_used": iteration,
                "escalation_reason": reason,
                "verdicts": latest_verdicts,
                "debug_ui_url": f"http://localhost:8765/#/runs/{run_id}",
                "tokens": tokens_used(scope_budget),
            }

        # Enter Auto-Fix iteration
        iteration += 1
        fix_phase = f"Auto-Fix ({iteration}/{max_fix_iterations})"
        phase(fix_phase)
        db_update_run(run_id, status="FIX_LOOP", current_phase=fix_phase, iteration=iteration)
        db_log_event(run_id, "fix_loop_started", f"Entering auto-fix iteration {iteration}/{max_fix_iterations}", level="warn")

        backend_blockers = [b for b in all_blockers if b.get("owner") == "backend"]
        frontend_blockers = [b for b in all_blockers if b.get("owner") == "frontend"]

        # Route ambiguous/devops blockers to active scope builders
        unassigned = [b for b in all_blockers if b.get("owner") not in ("backend", "frontend")]
        if unassigned:
            if scope in ("backend", "both"):
                backend_blockers.extend(unassigned)
            if scope in ("frontend", "both"):
                frontend_blockers.extend(unassigned)
        if not backend_blockers and not frontend_blockers:
            if scope in ("backend", "both"):
                backend_blockers = all_blockers or [{"id": "GEN-001", "file": "backend/", "title": "Resolve failing gate", "details": json.dumps(failing_gates), "owner": "backend"}]
            if scope in ("frontend", "both"):
                frontend_blockers = all_blockers or [{"id": "GEN-002", "file": "frontend/", "title": "Resolve failing gate", "details": json.dumps(failing_gates), "owner": "frontend"}]

        fix_targets = []
        if backend_blockers and scope in ("backend", "both"):
            fix_targets.append(("backend", backend_blockers))
        if frontend_blockers and scope in ("frontend", "both"):
            fix_targets.append(("frontend", frontend_blockers))

        if len(fix_targets) == 2:
            await parallel(
                fix_targets,
                lambda item: run_builder(
                    run_id, fix_phase, item[0], iteration, task_id, task_description, contract, blockers=item[1]
                ),
            )
        elif len(fix_targets) == 1:
            b_kind, b_list = fix_targets[0]
            await run_builder(run_id, fix_phase, b_kind, iteration, task_id, task_description, contract, blockers=b_list)

        # Re-run affected gates (always code-review + security; ui-review if frontend touched or failed)
        gates_for_scope = ["code-review", "security"]
        if any(t[0] == "frontend" for t in fix_targets) or "ui-review" in failing_gates:
            if scope in ("frontend", "both"):
                gates_for_scope.append("ui-review")

    # All Gates PASSED -> PR_READY
    pr_title = contract.get("pr_title") or f"feat({scope}): {task_id}"
    pr_body = build_pr_body(run_id, task_id, scope, contract, latest_verdicts, iteration)
    db_update_run(
        run_id,
        status="PR_READY",
        current_phase="Complete",
        pr_title=pr_title,
        pr_body=pr_body,
        finished_at=utc_now(),
    )
    db_log_event(run_id, "pr_ready", f"All quality gates passed. Run {run_id} is PR_READY.")
    log(f"Run {run_id} is PR_READY ({tokens_used(scope_budget).get('total_tokens', 0)} total tokens)")
    return {
        "run_id": run_id,
        "status": "PR_READY",
        "branch_name": branch_name,
        "iterations_used": iteration,
        "pr_title": pr_title,
        "pr_body": pr_body,
        "verdicts": latest_verdicts,
        "tokens": tokens_used(scope_budget),
    }


max_tokens_cap = int(args.get("max_tokens", 12_000_000))
max_agents_cap = int(args.get("max_agents", 30))
max_seconds_cap = int(args.get("max_seconds", 3600))

try:
    final_result = await with_budget(
        execute_conveyor,
        max_tokens=max_tokens_cap,
        max_agents=max_agents_cap,
        max_seconds=max_seconds_cap,
    )
    print(json.dumps(final_result, indent=2))
except BudgetExceeded as budget_err:
    log(f"Conveyor stopped by budget limit: {budget_err}")
    print(json.dumps({"status": "FAILED", "error": f"BudgetExceeded: {budget_err}"}, indent=2))
