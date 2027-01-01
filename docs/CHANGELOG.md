# Changelog

All notable changes to **Ansiblete** and its Agent Factory will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Epic 1 (`E1-T3`) — i18n App Shell, Auth UI, User Management & PAT Settings:**
  - Built responsive dark-mode React 19 application shell (`AppShell`) with collapsible sidebar, project switcher placeholder, user role badge, and sign-out action.
  - Configured strict `react-i18next` localization across 5 English locale bundles (`common`, `auth`, `users`, `tokens`, `errors`) with zero hardcoded UI strings and full backend `error_code` translation mapping.
  - Implemented in-memory JWT access token management with HttpOnly cookie refresh hydration (`POST /api/v1/auth/refresh`), single-flight 401 retry, protected routes, and role-aware RBAC navigation & guards (`Admin` / `Operator` / `Viewer`).
  - Built Admin User Management (`/users` — list, create, edit role/active/password, deactivate with self-protection) and Personal Access Tokens Settings (`/settings/tokens` — list, create with one-time secret copy dialog, revoke).
  - Added 16 Vitest unit/component tests and 6 Playwright E2E desktop tests (zero console/page/network errors, 6 desktop screenshots verified by `gate-ui-review`).
- **Epic 1 (`E1-T2`) — Database Models, Alembic Migrations & Auth/RBAC/PAT Backend:**
  - Added async SQLAlchemy 2 ORM models and Alembic async migration `0001_initial_schema.py` creating all 7 PostgreSQL 16 core tables (`users`, `api_tokens`, `audit_logs`, `projects`, `credentials`, `playbook_runs`, `run_events`) plus `refresh_tokens`.
  - Implemented Argon2id password hashing (`argon2-cffi`), HS256 JWT access tokens + HttpOnly `SameSite=Lax` refresh cookie rotation with family revocation on reuse (`/api/v1/auth/login`, `/refresh`, `/logout`, `/me`), and idempotent Bootstrap Admin startup hook + CLI.
  - Implemented reusable server-side RBAC dependencies (`admin` > `operator` > `viewer`), Admin User Management endpoints (`/api/v1/users`), Personal Access Token CRUD (`/api/v1/tokens`, `ans_pat_...` HMAC-SHA256 hashed, constant-time verified), structured `{error_code, detail}` error handlers, and audit logging.
  - Added 22 async `pytest` + `httpx` tests covering migrations, auth/refresh rotation, PAT lifecycle, RBAC 401/403 enforcement, and audit logs.
- **Epic 1 (`E1-T1`) — Repository Skeleton, Docker Compose & CI Pipeline:**
  - Added [`docker-compose.yml`](../docker-compose.yml) (PostgreSQL 16 with healthcheck & named volumes, non-root FastAPI backend, non-root Nginx frontend reverse-proxy), [`docker-compose.dev.yml`](../docker-compose.dev.yml) hot-reload override, [`.env.example`](../.env.example), and [`deploy/nginx/default.conf`](../deploy/nginx/default.conf).
  - Added GitHub Actions CI workflow ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) running backend (`ruff`, `mypy`, `pytest`), frontend (`tsc`, `eslint`, `vitest`, Playwright smoke), and Compose config validation.
  - Added minimal FastAPI `/api/v1/health` + OpenAPI 3.1 bootstrap (`backend/`) and React 19 + TypeScript strict + Tailwind + `react-i18next` bootstrap (`frontend/`).
- **Phase 0 — Agent Factory ("Conveyor") & Workspace Initialization:**
  - Added Orchestrator rules ([`AGENTS.md`](../AGENTS.md)), living architecture spec ([`docs/CONTEXT.md`](./CONTEXT.md)), Conveyor-ready backlog ([`docs/BACKLOG.md`](./BACKLOG.md)), ADR 0001 ([`docs/adr/0001-agent-factory-and-stack.md`](./adr/0001-agent-factory-and-stack.md)), PR template, and `.gitignore`.
  - Added Antigravity user slash commands (`/conveyor`, `/devops`, `/conveyor-ui`, `/review`, `/status`) and specialist builder/gate skills (`subagent-backend`, `subagent-frontend`, `gate-code-review`, `gate-security`, `gate-ui-review`) under `.agents/skills/`.
  - Implemented deterministic `run_workflow` conveyor pipeline (`.agents/workflows/conveyor.py`) with 3-iteration auto-fix loop, SQLite WAL state persistence (`.conveyor/state.db`), and human escalation.
  - Configured Antigravity lifecycle hooks (`.agents/hooks.json`): `PreToolUse` safety guard (`safety_guard.py`) blocking pushes to `main`/`master` and destructive commands, plus fail-open `PostToolUse`/`Stop` telemetry logger (`telemetry_logger.py`).
  - Built isolated **Conveyor Debug Web UI** (`tools/conveyor-ui/`, port `8765`) with FastAPI REST + SSE backend and dark-mode React + TypeScript + Tailwind dashboard (runs list, stage graph, live event stream, quality gate verdicts & screenshot viewer, human escalation inbox).
