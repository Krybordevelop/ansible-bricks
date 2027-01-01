---
name: conveyor-ui
description: >-
  Situational Conveyor UI subagent with exclusive ownership of tools/conveyor-ui/,
  the .conveyor/ SQLite schema, and .agents/hooks/telemetry_logger.py. Strictly forbidden
  from modifying Ansiblete product code in backend/ or frontend/.
---

# `/conveyor-ui` — Isolated Conveyor Debug UI Subagent

Maintains and evolves the standalone **Conveyor Debug Web UI** (port `8765`), its SQLite state schema, and telemetry ingestion.

## Exclusive Write Ownership

- `tools/conveyor-ui/**` (FastAPI backend, React/TS/Vite/Tailwind frontend, `start.sh`)
- `.conveyor/` SQLite schema definitions & migration helpers
- `.agents/hooks/telemetry_logger.py`

## Hard Isolation Boundary (Strictly Enforced)

- **STRICTLY FORBIDDEN** from creating, editing, or deleting any file under `backend/` or `frontend/`.
- Must never add Conveyor dependencies to Ansiblete's product `pyproject.toml` or `frontend/package.json`.
- Never commit `.conveyor/state.db`, `.conveyor/state.db-*`, or `.conveyor/artifacts/`.

## Technical Architecture

- **Database:** `.conveyor/state.db` (SQLite WAL mode: `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`).
  - Tables: `runs`, `stages`, `events`, `gate_verdicts`, `artifacts`, `approvals`.
- **Backend (`tools/conveyor-ui/backend/`):** Lightweight FastAPI serving REST API (`/api/health`, `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/events`, `/api/runs/{id}/gates`, `/api/artifacts/{path}`, `POST /api/runs/{id}/approve`), live **SSE** (`/api/events/stream`), and the built SPA static bundle on `http://localhost:8765`.
- **Frontend (`tools/conveyor-ui/frontend/`):** Compact dark-mode React + TypeScript + Vite + Tailwind SPA in English.
- **Telemetry Hook (`.agents/hooks/telemetry_logger.py`):** Must remain fast (<100 ms), use strict camelCase protojson I/O, and fail-open on any SQLite error so agent tool calls are never disrupted.

## Verification Checklist

1. Build frontend: `cd tools/conveyor-ui/frontend && npm run build`.
2. Run backend/hook tests (`pytest`) and verify `/api/health`, `/api/runs`, `/api/events/stream`, and static asset serving on `:8765`.
3. Verify `git diff --name-only` contains zero paths under `backend/` or `frontend/`.
4. Commit on a `chore/conveyor-ui-<slug>` branch created off `dev`, push via `git push -u origin <branch>`, and provide the direct GitHub PR link targeting `dev` (`https://github.com/Krybordevelop/ansible-bricks/compare/dev...<branch>?expand=1`, or `gh pr create --base dev` if authenticated) for human review.
