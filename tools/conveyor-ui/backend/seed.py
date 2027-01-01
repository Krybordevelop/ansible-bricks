#!/usr/bin/env python3
"""Seed `.conveyor/state.db` with realistic Phase 0 sample runs and visual artifacts."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import db  # noqa: E402


SAMPLE_PLAYWRIGHT_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#1e293b"/>
    </linearGradient>
  </defs>
  <rect width="960" height="540" fill="url(#bg)"/>
  <rect x="0" y="0" width="960" height="48" fill="#020617"/>
  <circle cx="24" cy="24" r="6" fill="#ef4444"/>
  <circle cx="44" cy="24" r="6" fill="#f59e0b"/>
  <circle cx="64" cy="24" r="6" fill="#22c55e"/>
  <text x="92" y="29" fill="#94a3b8" font-family="monospace" font-size="13">Playwright E2E Capture — Ansiblete Preview (1440x900)</text>
  <rect x="28" y="76" width="210" height="436" rx="10" fill="#111827" stroke="#334155"/>
  <text x="48" y="108" fill="#38bdf8" font-family="sans-serif" font-size="16" font-weight="bold">Ansiblete</text>
  <rect x="44" y="128" width="178" height="32" rx="6" fill="#1e293b"/>
  <text x="56" y="149" fill="#e2e8f0" font-family="sans-serif" font-size="13">Projects &amp; Inventory</text>
  <rect x="44" y="170" width="178" height="32" rx="6" fill="#0f172a"/>
  <text x="56" y="191" fill="#94a3b8" font-family="sans-serif" font-size="13">Playbook Constructor</text>
  <rect x="44" y="212" width="178" height="32" rx="6" fill="#0f172a"/>
  <text x="56" y="233" fill="#94a3b8" font-family="sans-serif" font-size="13">Execution Runs</text>
  <rect x="256" y="76" width="676" height="436" rx="10" fill="#0b1120" stroke="#334155"/>
  <text x="280" y="114" fill="#f8fafc" font-family="sans-serif" font-size="20" font-weight="bold">Conveyor Phase 0 Verification Artifact</text>
  <text x="280" y="140" fill="#94a3b8" font-family="sans-serif" font-size="13">0 console errors • 0 failed network requests • react-i18next audit: PASS</text>
  <rect x="280" y="170" width="196" height="92" rx="8" fill="#1e293b" stroke="#22c55e"/>
  <text x="298" y="200" fill="#86efac" font-family="monospace" font-size="12">CODE REVIEW</text>
  <text x="298" y="232" fill="#f8fafc" font-family="sans-serif" font-size="22" font-weight="bold">PASS</text>
  <rect x="494" y="170" width="196" height="92" rx="8" fill="#1e293b" stroke="#22c55e"/>
  <text x="512" y="200" fill="#86efac" font-family="monospace" font-size="12">SECURITY AUDIT</text>
  <text x="512" y="232" fill="#f8fafc" font-family="sans-serif" font-size="22" font-weight="bold">PASS</text>
  <rect x="708" y="170" width="200" height="92" rx="8" fill="#1e293b" stroke="#22c55e"/>
  <text x="726" y="200" fill="#86efac" font-family="monospace" font-size="12">UI &amp; i18n REVIEW</text>
  <text x="726" y="232" fill="#f8fafc" font-family="sans-serif" font-size="22" font-weight="bold">PASS</text>
  <rect x="280" y="290" width="628" height="196" rx="8" fill="#020617" stroke="#1e293b"/>
  <text x="300" y="324" fill="#38bdf8" font-family="monospace" font-size="13">$ pytest &amp;&amp; npx tsc --noEmit &amp;&amp; npx playwright test</text>
  <text x="300" y="356" fill="#4ade80" font-family="monospace" font-size="13">✓ 18 backend tests passed (Argon2id, JWT, PAT, RBAC)</text>
  <text x="300" y="384" fill="#4ade80" font-family="monospace" font-size="13">✓ 0 hardcoded UI strings detected across frontend/src</text>
  <text x="300" y="412" fill="#4ade80" font-family="monospace" font-size="13">✓ Playwright desktop capture saved to .conveyor/artifacts/</text>
  <text x="300" y="446" fill="#94a3b8" font-family="monospace" font-size="12">Seeded sample artifact generated during Phase 0 verification.</text>
</svg>
"""


def seed_sample_data(force: bool = False) -> dict[str, int]:
    db.init_db()
    conn = db.get_connection()
    try:
        existing = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        if existing > 0 and not force:
            return {"seeded": 0, "existing": existing}

        now = datetime.now(timezone.utc)
        t_minus_45m = (now - timedelta(minutes=45)).isoformat()
        t_minus_38m = (now - timedelta(minutes=38)).isoformat()
        t_minus_20m = (now - timedelta(minutes=20)).isoformat()
        t_minus_12m = (now - timedelta(minutes=12)).isoformat()
        t_minus_5m = (now - timedelta(minutes=5)).isoformat()
        t_now = now.isoformat()

        run_pass_id = "run_sample_pr_ready_001"
        run_escalated_id = "run_sample_escalated_002"

        # Save sample visual artifact
        art_dir = db.get_artifacts_root() / run_pass_id
        art_dir.mkdir(parents=True, exist_ok=True)
        art_file = art_dir / "e2e-app-shell-preview.svg"
        art_file.write_text(SAMPLE_PLAYWRIGHT_SVG, encoding="utf-8")
        art_rel = f"{run_pass_id}/e2e-app-shell-preview.svg"

        # 1. Sample PR_READY run (1 fix iteration, all gates passed)
        conn.execute(
            """
            INSERT OR REPLACE INTO runs (
                id, task_id, task_description, branch_name, scope, status, current_phase,
                iteration, max_iterations, input_tokens, output_tokens, cache_read_tokens, total_tokens,
                contract_json, pr_title, pr_body, pr_url, escalation_reason, conversation_id,
                created_at, updated_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_pass_id,
                "E1-SAMPLE",
                "[Phase 0 Sample] Verify Conveyor pipeline: Auth health endpoint + i18n app shell preview",
                "feat/e1-sample-conveyor-demo",
                "both",
                "PR_READY",
                "Complete",
                1,
                3,
                42800,
                14200,
                186500,
                243500,
                json.dumps(
                    {
                        "summary": "Sample full-stack contract demonstrating Plan -> Build -> Gates -> Auto-Fix -> PR_READY.",
                        "pr_title": "feat(auth): sample auth health endpoint and i18n shell",
                        "api_contracts": ["GET /api/v1/health -> 200 {status: 'ok'}"],
                        "backend_tasks": ["Add health router", "Add pytest async check"],
                        "frontend_tasks": ["Add i18n app shell", "Add Playwright smoke test"],
                        "acceptance_criteria": [
                            "All 3 quality gates return PASS",
                            "Zero hardcoded UI strings",
                            "Playwright capture recorded",
                        ],
                    }
                ),
                "feat(auth): sample auth health endpoint and i18n shell",
                "## Summary\nSample seeded PR body generated by Phase 0 Conveyor verification.",
                None,
                None,
                "conv-sample-001",
                t_minus_45m,
                t_minus_38m,
                t_minus_38m,
            ),
        )

        stages_pass = [
            (run_pass_id, "Plan & Contract", "plan-contract", 0, "COMPLETED", "Orchestrator Planner", "Contract defined with 2 backend tasks & 2 frontend tasks.", 8200, 2900, 24000, 35100, t_minus_45m, t_minus_45m),
            (run_pass_id, "Build", "build-backend", 0, "COMPLETED", "Builder (backend)", "Implemented health router & pytest suite (18 passed).", 11400, 4100, 48000, 63500, t_minus_45m, t_minus_38m),
            (run_pass_id, "Build", "build-frontend", 0, "COMPLETED", "Builder (frontend)", "Implemented i18n shell & locales/en/common.json.", 10900, 3900, 46500, 61300, t_minus_45m, t_minus_38m),
            (run_pass_id, "Quality Gates", "gate-code-review", 0, "COMPLETED", "Gate: Code Review", "Contract alignment verified; ruff/mypy/pytest/vitest passing.", 4100, 1100, 22000, 27200, t_minus_38m, t_minus_38m),
            (run_pass_id, "Quality Gates", "gate-security", 0, "COMPLETED", "Gate: Security Audit", "No injection, traversal, or secret leakage detected.", 3800, 950, 21000, 25750, t_minus_38m, t_minus_38m),
            (run_pass_id, "Quality Gates", "gate-ui-review", 0, "COMPLETED", "Gate: UI & i18n Review", "Found 1 hardcoded aria-label in initial pass; resolved on iteration 1.", 4400, 1250, 25000, 30650, t_minus_38m, t_minus_38m),
        ]
        conn.executemany(
            """
            INSERT INTO stages (
                run_id, phase_name, stage_name, iteration, status, agent_role, summary,
                input_tokens, output_tokens, cache_read_tokens, total_tokens, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            stages_pass,
        )

        verdicts_pass = [
            (
                run_pass_id, 0, "ui-review", "FAIL",
                "1 hardcoded aria-label string detected in Sidebar.tsx.",
                json.dumps([{"id": "UI-001", "file": "frontend/src/components/Sidebar.tsx", "line": 24, "title": "Hardcoded aria-label", "details": "Replace 'Toggle navigation' with t('nav.toggle').", "owner": "frontend"}]),
                json.dumps([]),
                json.dumps([]),
                t_minus_38m,
            ),
            (
                run_pass_id, 1, "code-review", "PASS",
                "All contract requirements satisfied; tests, ruff, mypy, tsc, and eslint passed.",
                json.dumps([]),
                json.dumps([{"file": "backend/app/main.py", "line": 18, "message": "Consider adding request ID middleware in Epic 1."}]),
                json.dumps([]),
                t_minus_38m,
            ),
            (
                run_pass_id, 1, "security", "PASS",
                "OWASP Top 10, RBAC dependencies, and secret scan passed with 0 blockers.",
                json.dumps([]),
                json.dumps([]),
                json.dumps([]),
                t_minus_38m,
            ),
            (
                run_pass_id, 1, "ui-review", "PASS",
                "Playwright smoke test passed (0 console errors, 0 failed requests) and i18n audit clean.",
                json.dumps([]),
                json.dumps([]),
                json.dumps([f".conveyor/artifacts/{art_rel}"]),
                t_minus_38m,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO gate_verdicts (
                run_id, iteration, gate_name, status, summary, blockers_json, warnings_json, artifacts_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            verdicts_pass,
        )

        conn.execute(
            """
            INSERT INTO artifacts (run_id, gate_name, kind, label, rel_path, mime_type, size_bytes, created_at)
            VALUES (?, 'ui-review', 'screenshot', 'e2e-app-shell-preview.svg', ?, 'image/svg+xml', ?, ?)
            """,
            (run_pass_id, art_rel, art_file.stat().st_size, t_minus_38m),
        )

        # 2. Sample NEEDS_HUMAN escalated run (3/3 fix iterations exhausted)
        conn.execute(
            """
            INSERT OR REPLACE INTO runs (
                id, task_id, task_description, branch_name, scope, status, current_phase,
                iteration, max_iterations, input_tokens, output_tokens, cache_read_tokens, total_tokens,
                contract_json, pr_title, pr_body, pr_url, escalation_reason, conversation_id,
                created_at, updated_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_escalated_id,
                "E2-SAMPLE",
                "[Phase 0 Sample] Escalation demo: Inventory YAML write with symlink edge case",
                "feat/e2-sample-escalation-demo",
                "backend",
                "NEEDS_HUMAN",
                "Escalated",
                3,
                3,
                61200,
                19400,
                298000,
                378600,
                json.dumps(
                    {
                        "summary": "Sample escalated run showing the Conveyor Debug UI Escalation Inbox at 3/3 fix attempts.",
                        "pr_title": "feat(inventory): symlink-safe group_vars writer",
                        "api_contracts": ["PUT /api/v1/projects/{id}/inventory/group-vars/{group}"],
                        "backend_tasks": ["Guard symlinked group_vars paths"],
                        "frontend_tasks": [],
                        "acceptance_criteria": ["Reject symlink escape outside project root"],
                    }
                ),
                None,
                None,
                None,
                "Quality gates still failing after 3/3 auto-fix iterations: security (1 blocker)",
                "conv-sample-002",
                t_minus_20m,
                t_minus_5m,
                t_minus_5m,
            ),
        )

        conn.executemany(
            """
            INSERT INTO stages (
                run_id, phase_name, stage_name, iteration, status, agent_role, summary,
                input_tokens, output_tokens, cache_read_tokens, total_tokens, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (run_escalated_id, "Plan & Contract", "plan-contract", 0, "COMPLETED", "Orchestrator Planner", "Planned group_vars YAML endpoint with path guard.", 9000, 3100, 32000, 44100, t_minus_20m, t_minus_20m),
                (run_escalated_id, "Build", "build-backend", 0, "COMPLETED", "Builder (backend)", "Implemented initial group_vars writer.", 14200, 4800, 70000, 89000, t_minus_20m, t_minus_12m),
                (run_escalated_id, "Auto-Fix (3/3)", "fix-backend", 3, "COMPLETED", "Fix Builder (backend)", "Added canonical check, but symlink parent creation edge case remains.", 19500, 6200, 110000, 135700, t_minus_12m, t_minus_5m),
            ],
        )

        conn.executemany(
            """
            INSERT INTO gate_verdicts (
                run_id, iteration, gate_name, status, summary, blockers_json, warnings_json, artifacts_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_escalated_id, 3, "code-review", "PASS",
                    "Code style, typing, and unit tests passed.",
                    json.dumps([]),
                    json.dumps([]),
                    json.dumps([]),
                    t_minus_5m,
                ),
                (
                    run_escalated_id, 3, "security", "FAIL",
                    "TOCTOU symlink check missing O_NOFOLLOW when opening target file for write.",
                    json.dumps([
                        {
                            "id": "SEC-001",
                            "file": "backend/app/services/project_files.py",
                            "line": 74,
                            "title": "Symlink race condition on write",
                            "details": "Open target file with os.O_NOFOLLOW after validating resolved parent directory containment.",
                            "owner": "backend",
                        }
                    ]),
                    json.dumps([{"file": "backend/app/services/project_files.py", "line": 31, "message": "Add explicit file-size cap (5 MB) for YAML uploads."}]),
                    json.dumps([]),
                    t_minus_5m,
                ),
            ],
        )

        conn.execute(
            """
            INSERT INTO approvals (run_id, action, actor, guidance, previous_status, new_status, created_at)
            VALUES (?, 'escalation_created', 'conveyor', ?, 'FIX_LOOP', 'NEEDS_HUMAN', ?)
            """,
            (run_escalated_id, "Quality gates still failing after 3/3 auto-fix iterations: security (1 blocker)", t_minus_5m),
        )

        # Seed timeline events for both runs
        events = [
            (run_pass_id, "conv-sample-001", "workflow", "run_started", "info", None, f"Conveyor run {run_pass_id} started for E1-SAMPLE (scope=both)", None, t_minus_45m),
            (run_pass_id, "conv-sample-001", "workflow", "gate_verdict", "warn", None, "Gate: UI & i18n Review: FAIL (1 blockers, 0 warnings)", json.dumps({"gate": "ui-review", "iteration": 0}), t_minus_38m),
            (run_pass_id, "conv-sample-001", "workflow", "fix_loop_started", "warn", None, "Entering auto-fix iteration 1/3", None, t_minus_38m),
            (run_pass_id, "conv-sample-001", "workflow", "pr_ready", "info", None, f"All quality gates passed. Run {run_pass_id} is PR_READY.", None, t_minus_38m),
            (run_escalated_id, "conv-sample-002", "workflow", "run_started", "info", None, f"Conveyor run {run_escalated_id} started for E2-SAMPLE (scope=backend)", None, t_minus_20m),
            (run_escalated_id, "conv-sample-002", "hook:PostToolUse", "tool_use", "info", "run_command", "Tool `run_command` completed (pytest backend/tests/test_project_files.py)", None, t_minus_12m),
            (run_escalated_id, "conv-sample-002", "workflow", "escalation", "error", None, "Escalated after 3/3 auto-fix iterations: security (1 blocker)", None, t_minus_5m),
            (None, "conv-phase0", "hook:Stop", "turn_stop", "info", None, "Phase 0 Conveyor Debug UI seeded and ready on :8765", None, t_now),
        ]
        conn.executemany(
            """
            INSERT INTO events (run_id, conversation_id, source, event_type, level, tool_name, message, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            events,
        )
        conn.commit()
        return {"seeded": 2, "existing": existing}
    finally:
        conn.close()


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    result = seed_sample_data(force=force_flag)
    print(json.dumps(result))
