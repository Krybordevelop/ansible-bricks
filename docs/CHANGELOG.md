# Changelog

All notable changes to **Ansiblete** and its Agent Factory will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Epic 3 (`E3-T1`) — Playbook File API, Local Roles Discovery & Dynamic Ansible Module Catalog:**
  - Implemented Playbook File & Validation API (`/api/v1/projects/{project_id}/playbooks` — list, read, create with atomic `O_EXCL`, update, delete, validate) strictly scoped to `.yml`/`.yaml` under `playbooks/` via `ProjectFileService` `O_NOFOLLOW` guards, with YAML alias/node/depth DoS protection and 1-indexed structural diagnostics.
  - Implemented Local Project Roles Discovery (`GET /api/v1/projects/{project_id}/roles`) scanning `roles/` with symlink guards and safe extraction of `meta/main.yml` descriptions and `defaults/main.yml` keys.
  - Implemented Dynamic Ansible Module Catalog (`/api/v1/modules`, `/api/v1/modules/{fqcn}`, `POST /api/v1/modules/refresh`) executing `/usr/bin/ansible-doc` via `asyncio.create_subprocess_exec` with strict FQCN allowlist validation, POSIX `--` separator, isolated `ANSIBLE_CONFIG`, bounded stdout/timeout kill, curated Constructor palette categories, and `asyncio.Lock`-protected in-memory caching.
  - Expanded backend test suite to 92 passing async tests (`ruff`, `mypy` strict across 44 files clean).
- **Epic 2 (`E2-T3`) — Projects, SSH Credentials & Inventory Visualizer Frontend:**
  - Wired real top-bar **Project Switcher** (`ProjectContext`) and added **Credentials** sidebar navigation & Dashboard quick actions.
  - Built **Projects Dashboard** (`/projects`) with directory layout status badges, Inventory/Credentials links, and Admin-only Create/Edit/Delete (with `delete_files` warning) modals.
  - Built **SSH Credentials Manager** (`/credentials`) with project/kind filters (`ssh_key`, `ssh_password`, `become_password`, `vault_password`), metadata-only encrypted indicators, and Admin-only masked Create/Rotate/Delete modals.
  - Built **Inventory Visualizer** (`/inventory`, `/projects/:projectId/inventory`) featuring an interactive **React Flow + `dagre` Group↔Host Topology Graph** (`@xyflow/react`, `@dagrejs/dagre`), filterable **Hosts & Groups Table View**, **Effective Variables Inspector Drawer** (6-layer color-coded provenance badges & expandable overridden values), and `Operator`+ Add/Delete Group/Host modals + inline `group_vars`/`host_vars` YAML editor validated with `eemeli/yaml`.
  - Added strict English `react-i18next` bundles (`projects.json`, `credentials.json`, `inventory.json`, updated `common.json` & `errors.json`) with zero hardcoded UI strings; expanded suite to 27 Vitest tests & 11 Playwright E2E tests (11 desktop screenshots captured).
- **Root Documentation (`README.md`):**
  - Added [`README.md`](../README.md) covering Ansiblete's architecture, tech stack, Docker/Podman Compose setup, local dev run guide, Conveyor Debug UI launcher, testing commands, and `PR → dev` workflow.
- **Epic 2 (`E2-T2`) — Inventory Parser, Effective Variables Precedence Engine & Inventory YAML CRUD:**
  - Implemented safe async `ansible-inventory --list` topology parser (`GET /api/v1/projects/{project_id}/inventory`) using `asyncio.create_subprocess_exec`, isolated minimal `ANSIBLE_CONFIG`, `ANSIBLE_INVENTORY_ENABLED=yaml,ini`, and two-phase preflight identifier validation before enabling `host_group_vars`.
  - Implemented 6-layer Effective Variables Precedence & Provenance Engine (`GET /api/v1/projects/{project_id}/inventory/hosts/{host}/vars` and `.../groups/{group}/vars`) tracing `group_vars/all` → inline `all` → `group_vars/<group>` (parent-to-child) → inline `<group>` → inline `<host>` → `host_vars/<host>` with full override chains.
  - Implemented comment-preserving `ruamel.yaml` Inventory/GroupVars/HostVars CRUD routes strictly routed through `ProjectFileService` `O_NOFOLLOW` guards, RBAC (`Viewer`+ read, `Operator`+ write), and key-only sanitized audit logging.
  - Expanded backend test suite to 76 passing async tests (`ruff`, `mypy` strict across 37 files clean).
- **Epic 2 (`E2-T1`) — Multi-Project CRUD, Path-Traversal Guarded File Service & Fernet-Encrypted SSH Credentials:**
  - Implemented strict slug validation and Multi-Project CRUD API (`/api/v1/projects`) initializing standard Ansible directories (`inventory/`, `group_vars/`, `host_vars/`, `playbooks/`, `roles/`, `ansible.cfg`, starter `inventory/hosts.yml` & `group_vars/all.yml`) under `ANSIBLETE_PROJECTS_DIR/<slug>`.
  - Implemented `ProjectFileService` with canonical path resolution and fd-based `O_DIRECTORY|O_NOFOLLOW` traversal/write/delete guards blocking `..`, absolute escapes, null bytes, and symlink/TOCTOU races, plus guarded `/api/v1/projects/{project_id}/files*` endpoints.
  - Implemented Fernet encryption service (`backend/app/services/crypto.py`) with `0600` ephemeral secret file context manager and metadata-only Credentials CRUD API (`/api/v1/credentials`) supporting `ssh_key`, `ssh_password`, `become_password`, and `vault_password` with zero secret leakage.
  - Enforced server-side RBAC (`Admin` mutations, `Operator`+ project file writes, `Viewer`+ non-secret reads), recursive audit log secret scrubbing, and expanded backend test suite to 65 passing async tests.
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
