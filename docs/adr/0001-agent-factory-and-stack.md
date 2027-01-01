# ADR 0001: Agent Factory ("Conveyor") & Ansiblete Target Stack

- **Date:** 2027-01-01
- **Status:** Accepted
- **Deciders:** Project Owner & Orchestrator

---

## Context

Ansiblete is a full-stack self-hosted Ansible management web application combining a security-sensitive Python/Ansible execution backend with an interactive visual frontend (topology graphs, 3-pane bidirectional YAML/graph playbook constructor, and real-time execution overlays).

Before writing product code, we need:
1. A repeatable, quality-gated multi-agent delivery process that prevents direct pushes to `main`, enforces strict security/i18n/testing standards, and gives human operators full observability and escalation control.
2. A clear, cohesive product technology stack that preserves compatibility with native Ansible directories while delivering a rich, lossless visual editing experience.

---

## Decisions

### 1. Antigravity Agent Factory ("Conveyor")
- **Deterministic Workflow Engine:** Use Antigravity's `run_workflow` primitive (`.agents/workflows/conveyor.py`) to run `Plan & Contract` → `Build` (parallel backend/frontend) → `Quality Gates` (Code Review, Security Audit, UI Review in parallel) with a bounded **3-iteration auto-fix loop**.
- **Strict Directory Ownership:** Separate `backend/`, `frontend/`, DevOps configs, and `tools/conveyor-ui/` across dedicated subagent skills to eliminate cross-domain regressions.
- **Lifecycle Hooks (`.agents/hooks.json`):** Enforce branch and command safety deterministically at `PreToolUse` (`safety_guard.py`) and capture fast, fail-open telemetry at `PostToolUse` and `Stop` (`telemetry_logger.py`).
- **Isolated Conveyor Debug Web UI (`tools/conveyor-ui/`, port `8765`):** Store Conveyor state in a local gitignored SQLite WAL database (`.conveyor/state.db`) and serve a lightweight FastAPI + SSE + React dark-mode dashboard completely decoupled from Ansiblete's product stack.
- **Human-in-the-Loop Merges (`generate → PR to dev → human review → merge`):** Passing runs stop at `PR_READY` and open a GitHub PR targeting `dev` via `gh pr create --base dev`; failing runs after 3 retries halt as `NEEDS_HUMAN` with an escalation record in the Debug UI. Humans review and merge PRs into `dev` and promote `dev` → `main` for releases.

### 2. Ansiblete Target Product Stack
- **Backend:** Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2 + Alembic, PostgreSQL 16, `ansible-core`, `ansible-runner`, `ruamel.yaml`, `cryptography` (Fernet), `argon2-cffi`, `PyJWT`.
- **Hybrid Storage:** Keep Ansible artifacts in standard on-disk directory layouts (`inventory/`, `group_vars/`, `host_vars/`, `playbooks/`, `roles/`, `ansible.cfg`) guarded against path traversal, while storing multi-user state, RBAC, PATs, encrypted credentials, audit logs, and execution events in PostgreSQL 16.
- **Frontend:** React 19, TypeScript (strict), Vite, Tailwind CSS + shadcn/ui, `@xyflow/react` + `dagre` for auto-layouted graphs, CodeMirror 6 for raw YAML editing, `yaml` (`eemeli/yaml`) for lossless bidirectional AST sync, and `react-i18next` (English default, zero hardcoded UI strings).
- **Quality & Testing Tooling:** `pytest`, `httpx`, `ruff`, `mypy` (backend); `vitest`, `eslint`, `tsc`, Playwright (frontend).

---

## Consequences

### Positive
- Every product epic passes automated Code, Security, and UI/i18n/Playwright gates before human PR review.
- Conveyor Debug UI provides real-time SSE visibility, token accounting, gate blocker details, Playwright screenshot review, and escalation overrides without polluting product dependencies.
- Standard Ansible disk layout ensures zero vendor lock-in: projects remain compatible with CLI `ansible-playbook` and Git workflows.
- Lossless AST sync via `eemeli/yaml` prevents visual editing from destroying human-authored YAML comments and formatting.

### Trade-offs & Mitigations
- **Upfront Phase 0 investment:** Building the factory and Debug UI first delays Phase 1 code slightly, mitigated by keeping Phase 0 lean and self-contained.
- **SQLite concurrency between hooks and workflow:** Mitigated by enabling SQLite WAL mode (`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`) and making telemetry hooks fail-open.
- **Hardcoded UI strings drift:** Mitigated by enforcing an automated i18n check in `gate-ui-review` on every frontend PR.
