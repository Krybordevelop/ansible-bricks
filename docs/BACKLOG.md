# Ansiblete — Conveyor-Ready Backlog

> Use `/conveyor <TASK-ID>` (or `/devops` for `devops` scope) to execute tasks through the Agent Factory.
> Status values: `TODO` | `IN_PROGRESS` | `PR_OPEN` | `DONE`

---

## Phase 0 — Agent Factory & Conveyor Debug UI

| ID | Task | Scope | Status |
| :--- | :--- | :--- | :--- |
| `P0-T1` | Initialize workspace docs, Antigravity skills, deterministic conveyor workflow, hooks, and isolated Conveyor Debug UI (`:8765`) | `conveyor` | `DONE` |

---

## Phase 1 — MVP (Epics 1–4)

### Epic 1: Foundation, DevOps & Auth/RBAC

#### `E1-T1` — Repository Skeleton, Docker Compose & CI Pipeline
- **Scope:** `devops`
- **Dependencies:** `P0-T1`
- **Status:** `DONE`
- **Acceptance Criteria:**
  - `docker-compose.yml` orchestrates `postgres` (PostgreSQL 16 with healthcheck & named volume), `backend` (FastAPI Python 3.12), and `frontend` (React 19 Vite dev / Nginx prod).
  - `.env.example` documents all required env vars (`DATABASE_URL`, `JWT_SECRET_KEY`, `FERNET_KEY`, `ANSIBLETE_PROJECTS_DIR`, `BOOTSTRAP_ADMIN_*`).
  - Minimal FastAPI `/api/v1/health` and React Vite + Tailwind + `react-i18next` bootstrap verify container builds.
  - `.github/workflows/ci.yml` runs backend (`ruff`, `mypy`, `pytest`) and frontend (`tsc`, `eslint`, `vitest`, Playwright smoke) jobs.

#### `E1-T2` — Database Models, Alembic Migrations & Auth/RBAC/PAT Backend
- **Scope:** `backend`
- **Dependencies:** `E1-T1`
- **Status:** `PR_OPEN`
- **Acceptance Criteria:**
  - Async SQLAlchemy 2 + Alembic migrations create `users`, `api_tokens`, `audit_logs`, `projects`, `credentials`, `playbook_runs`, `run_events`.
  - Argon2id password hashing (`argon2-cffi`), JWT access token + HttpOnly refresh cookie endpoints (`/api/v1/auth/login`, `/refresh`, `/logout`, `/me`).
  - Bootstrap Admin user creation via CLI/startup flag when DB has no users.
  - Role guards (`Admin`, `Operator`, `Viewer`) implemented as reusable FastAPI dependencies.
  - PAT CRUD endpoints (`/api/v1/tokens`) generating `ans_pat_...` tokens stored hashed, accepted via `Authorization: Bearer ans_pat_...`, and scoped to user role.
  - OpenAPI 3.1 schema served at `/api/v1/docs`; audit logs recorded for auth & token mutations.
  - Full `pytest` + `httpx` test coverage for auth, refresh rotation, PAT auth, and RBAC 401/403 enforcement.

#### `E1-T3` — i18n App Shell, Auth UI, User Management & PAT Settings
- **Scope:** `frontend`
- **Dependencies:** `E1-T2`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - React 19 + TypeScript strict + Tailwind + shadcn/ui application shell with sidebar navigation, top bar, project switcher placeholder, and user menu.
  - `react-i18next` configured with English (`en`) locale bundles; zero hardcoded UI strings.
  - Login page, session hydration/refresh handling, protected routes, and role-aware navigation.
  - Admin User Management page (create/edit/deactivate users, assign roles) and User PAT Settings page (create with one-time copy dialog, list, revoke).
  - Unit tests (`vitest`) + Playwright e2e covering login, role restriction, and PAT lifecycle with zero console/network errors.

---

### Epic 2: Projects, SSH Credentials & Inventory Visualizer

#### `E2-T1` — Multi-Project CRUD & Path-Traversal Guarded File Service
- **Scope:** `backend`
- **Dependencies:** `E1-T2`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - CRUD endpoints (`/api/v1/projects`) creating/registering standard Ansible directories (`inventory/`, `group_vars/`, `host_vars/`, `playbooks/`, `roles/`, `ansible.cfg`).
  - Strict canonical path guard rejecting `..`, absolute escapes, and symlink traversal outside `project_root`.
  - Fernet-encrypted SSH Credentials CRUD (`/api/v1/credentials`) supporting `ssh_key`, `ssh_password`, `become_password`; secrets never returned in plaintext or logged.
  - RBAC: `Admin` mutates projects/credentials; `Operator`/`Viewer` read non-secret metadata.
  - `pytest` security tests explicitly verifying traversal rejection and Fernet roundtrip/non-leakage.

#### `E2-T2` — Inventory Parser, Effective Variables Precedence Engine & Inventory YAML CRUD
- **Scope:** `backend`
- **Dependencies:** `E2-T1`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Safe `ansible-inventory --list` execution (no `shell=True`) returning structured groups, parent-child edges, hosts, and variables.
  - **Effective Variables Inspector API** (`/api/v1/projects/{id}/inventory/hosts/{host}/vars`) returning final merged variables AND exact source provenance chain (`all` → `group_vars/<group>` → inventory inline → `host_vars/<host>`).
  - Comment-preserving YAML CRUD (`ruamel.yaml`) for adding/updating/removing hosts, groups, `group_vars/`, and `host_vars/`.
  - RBAC: `Operator`+ can mutate inventory; `Viewer` read-only.

#### `E2-T3` — Projects, Credentials & Inventory Visualizer Frontend
- **Scope:** `frontend`
- **Dependencies:** `E1-T3`, `E2-T1`, `E2-T2`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Projects dashboard & creation modal; SSH Credentials manager (Admin-only mutations, masked secret inputs).
  - **Inventory Visualizer:** React Flow (`@xyflow/react` + `dagre`) Group↔Host interactive topology graph paired with a filterable Hosts/Groups table view.
  - **Effective Variables Drawer:** Clicking any host or group shows resolved variables with color-coded precedence badges (`all` → `group_vars` → `host_vars`) and overridden values.
  - Inline YAML / form editors for hosts, groups, `group_vars`, and `host_vars` (Operator+ only).
  - Zero hardcoded strings; Playwright e2e verified with screenshot artifacts.

---

### Epic 3: 3-Pane Bidirectional Playbook Constructor

#### `E3-T1` — Playbook File API & Dynamic Ansible Module Catalog
- **Scope:** `backend`
- **Dependencies:** `E2-T1`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Endpoints to list, read, create, update, and validate playbooks under `playbooks/` with path-traversal guards and YAML syntax validation.
  - Local project roles discovery (`roles/`).
  - Dynamic Ansible module catalog endpoint powered by safe `ansible-doc -t module -j` (cached per environment) exposing curated core modules + searchable full catalog with option schemas.

#### `E3-T2` — Lossless Bidirectional YAML AST Sync Engine (`eemeli/yaml`)
- **Scope:** `frontend`
- **Dependencies:** `E1-T3`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Pure TypeScript library in `frontend/src/lib/playbook-ast/` built on `yaml` (`eemeli/yaml`) converting Playbook YAML ↔ typed Graph Model (Plays, `pre_tasks`, `roles`, `tasks`, `post_tasks`, `handlers`, `block`/`rescue`/`always`, `notify` edges, `when`/`loop`/`tags`/`register` metadata, source line ranges).
  - Graph→Code edits mutate the existing AST document in place, preserving YAML comments, blank lines, and formatting.
  - Code→Graph parser handles partial/invalid syntax gracefully by returning structured error diagnostics with line/column without discarding the last valid graph state.
  - Comprehensive `vitest` round-trip and comment-preservation test suite.

#### `E3-T3` — 3-Pane Playbook Constructor UI (Palette, React Flow Canvas, CodeMirror 6)
- **Scope:** `frontend`
- **Dependencies:** `E3-T1`, `E3-T2`, `E2-T3`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - **Left Pane:** Categorized draggable block palette (`Play`, local `Roles`, curated core modules, `block`/`rescue`/`always`, `handler`, searchable dynamic `ansible-doc` catalog).
  - **Center Pane:** React Flow + `dagre` auto-layout Play containers (`hosts` picker wired to project inventory) → sequential `pre_tasks` → `roles` → `tasks` → `post_tasks`, dashed edges from `notify` → `handlers`, badges for `when`/`loop`/`tags`/`register`, and node parameter form inspector.
  - **Right Pane:** CodeMirror 6 YAML editor with 250 ms debounced Code→Graph sync, non-destructive syntax error badge, and bidirectional node↔line-range selection & scroll sync.
  - Save action persists changes to backend (Operator+ only; read-only mode for Viewer).
  - Playwright e2e verifying drag-and-drop, parameter edit→YAML update, YAML edit→graph update, and comment preservation.

---

### Epic 4: Playbook Runner & Live Graph Overlay

#### `E4-T1` — `ansible-runner` Execution Engine & WebSocket Event Stream
- **Scope:** `backend`
- **Dependencies:** `E2-T1`, `E3-T1`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - `POST /api/v1/projects/{id}/runs` launches `ansible-runner` asynchronously with validated flags (`--check`, `--diff`, `--limit`, `--tags`), ephemeral `0600` decrypted SSH credential handling (always cleaned up), and audit logging.
  - Structured runner callbacks persist `playbook_runs` status and per-event `run_events` (host, play, task, status, stdout, diff) in PostgreSQL.
  - Authenticated WebSocket endpoint (`/api/v1/ws/runs/{run_id}`) streams live structured events + replay of past events on reconnect.
  - Run cancellation endpoint (`POST /api/v1/runs/{run_id}/cancel`) and history/diff REST endpoints (`GET /api/v1/runs`, `GET /api/v1/runs/{run_id}/events`).
  - RBAC: `Operator`+ can start/cancel runs; `Viewer` can view history and subscribe to live streams.

#### `E4-T2` — Live Graph Execution Overlay, Run History & Diff Drawer
- **Scope:** `frontend`
- **Dependencies:** `E3-T3`, `E4-T1`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Run launcher modal in Constructor & Playbooks view supporting credential picker, `--check`, `--diff`, `--limit`, and `--tags`.
  - Live WebSocket status overlay rendered directly on the Playbook Constructor's React Flow nodes (`running` spinner, `ok` green, `changed` amber, `failed` red, `unreachable` purple) with per-task host counters.
  - Collapsible live console log panel, Run History page, and Per-Host Diff Drawer showing unified diffs for changed tasks.
  - Playwright e2e verifying run launch, live node state transitions (mocked/integration WS), and diff drawer rendering.

---

## Phase 2 — Post-MVP (Epics 5–7)

### Epic 5: Git Integration

#### `E5-T1` — Project Git Service (Status, Diff, Commit/Push, Pull-Before-Run)
- **Scope:** `both`
- **Dependencies:** `E4-T2`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Safe Git subprocess wrapper (no `shell=True`) supporting `status`, `diff`, `commit`, `push`, and optional `pull-before-run` toggle on playbook execution using encrypted Git/SSH credentials.
  - Frontend Git panel showing modified files, unified diff viewer, commit message form, and pull/push status indicators.

### Epic 6: Ansible Galaxy Integration

#### `E6-T1` — Galaxy `requirements.yml` Manager & Palette Auto-Refresh
- **Scope:** `both`
- **Dependencies:** `E3-T3`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Backend reads/writes project `requirements.yml`, searches Ansible Galaxy, and runs `ansible-galaxy install` scoped to project roles/collections.
  - Installing collections invalidates and refreshes the dynamic `ansible-doc` module catalog in the Playbook Constructor Left Pane.

### Epic 7: Host Facts Collector & Ansible Vault UI

#### `E7-T1` — Host Facts Collector (`setup` Module) & PostgreSQL Cache
- **Scope:** `both`
- **Dependencies:** `E4-T1`, `E2-T3`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - On-demand fact gathering via `ansible-runner` (`setup` module) cached in PostgreSQL (`host_facts` table) with timestamp.
  - Host detail view displays OS, hardware, network interfaces, and searchable JSON facts tree.

#### `E7-T2` — Ansible Vault UI (Encrypt/Decrypt Strings & Files)
- **Scope:** `both`
- **Dependencies:** `E2-T3`
- **Status:** `TODO`
- **Acceptance Criteria:**
  - Backend encrypts/decrypts inline `!vault` YAML strings and vault files using project vault credentials (Fernet-encrypted at rest); never persists decrypted vault plaintext to logs.
  - Frontend Vault modal in inventory/variable editors for encrypting values inline and viewing/editing vaulted files (Operator+ / Admin per policy).
