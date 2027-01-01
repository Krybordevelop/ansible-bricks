# Changelog

All notable changes to **Ansiblete** and its Agent Factory will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Phase 0 — Agent Factory ("Conveyor") & Workspace Initialization:**
  - Added Orchestrator rules ([`AGENTS.md`](../AGENTS.md)), living architecture spec ([`docs/CONTEXT.md`](./CONTEXT.md)), Conveyor-ready backlog ([`docs/BACKLOG.md`](./BACKLOG.md)), ADR 0001 ([`docs/adr/0001-agent-factory-and-stack.md`](./adr/0001-agent-factory-and-stack.md)), PR template, and `.gitignore`.
  - Added Antigravity user slash commands (`/conveyor`, `/devops`, `/conveyor-ui`, `/review`, `/status`) and specialist builder/gate skills (`subagent-backend`, `subagent-frontend`, `gate-code-review`, `gate-security`, `gate-ui-review`) under `.agents/skills/`.
  - Implemented deterministic `run_workflow` conveyor pipeline (`.agents/workflows/conveyor.py`) with 3-iteration auto-fix loop, SQLite WAL state persistence (`.conveyor/state.db`), and human escalation.
  - Configured Antigravity lifecycle hooks (`.agents/hooks.json`): `PreToolUse` safety guard (`safety_guard.py`) blocking pushes to `main`/`master` and destructive commands, plus fail-open `PostToolUse`/`Stop` telemetry logger (`telemetry_logger.py`).
  - Built isolated **Conveyor Debug Web UI** (`tools/conveyor-ui/`, port `8765`) with FastAPI REST + SSE backend and dark-mode React + TypeScript + Tailwind dashboard (runs list, stage graph, live event stream, quality gate verdicts & screenshot viewer, human escalation inbox).
