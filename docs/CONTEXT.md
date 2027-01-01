# Ansiblete — Living System Architecture & Context

> **Status:** Phase 0 (Agent Factory + Conveyor Debug UI) initialized. Product implementation (`backend/`, `frontend/`) begins in Phase 1 via `/conveyor`.

---

## 1. Project Vision

**Ansiblete** is a self-hosted Ansible management web application focused on visualizing infrastructure configurations, host/group topologies, effective variable resolution, and playbooks with bidirectional visual/YAML editing and live execution overlays.

Key differentiators:
- **Visual-First Configuration Explorer:** Interactive Group↔Host topology graphs and an **Effective Variables Inspector** tracing exact precedence (`all` → `group_vars` → `host_vars`).
- **3-Pane Bidirectional Playbook Constructor:** Drag-and-drop block palette, auto-layouted React Flow play/task graph, and CodeMirror 6 YAML editor synchronized via lossless `eemeli/yaml` AST manipulation.
- **Live Execution Overlay:** Real-time `ansible-runner` WebSocket streaming rendered directly onto the Constructor's graph nodes (`running`, `ok`, `changed`, `failed`, `unreachable`).
- **Hybrid Storage & Standard Ansible Layout:** Works on real Ansible project directories on disk while storing multi-user state, encrypted credentials, and execution telemetry in PostgreSQL 16.
- **i18n-Ready from Day One:** English UI by default, strictly powered by `react-i18next` with zero hardcoded UI strings.

---

## 2. Agent Factory ("Conveyor") Architecture (Phase 0)

The repository includes an automated, deterministic multi-agent delivery pipeline built on Antigravity primitives.

```text
User / Orchestrator
  │
  ├── /conveyor <task> ──► .agents/workflows/conveyor.py (run_workflow)
  │                         ├── Phase 1: Plan & Contract (shared API/UI spec)
  │                         ├── Phase 2: Build (subagent-backend || subagent-frontend)
  │                         ├── Phase 3: Quality Gates (parallel)
  │                         │     ├── gate-code-review (diff, contract, tests)
  │                         │     ├── gate-security    (OWASP, injection, RBAC, secrets)
  │                         │     └── gate-ui-review   (Playwright, a11y, i18n audit)
  │                         └── Auto-Fix Loop (max 3 iterations)
  │                               ├── All PASS ──► PR_READY ──► Orchestrator updates docs & `gh pr create --base dev`
  │                               └── Retries hit ─► NEEDS_HUMAN ──► Escalation in Conveyor Debug UI
  │
  ├── Situational Subagents: /devops, /conveyor-ui, /review, /status
  ├── Lifecycle Hooks (.agents/hooks.json):
  │     ├── PreToolUse  ──► .agents/hooks/safety_guard.py (blocks push to main/dev & destructive cmds)
  │     └── PostToolUse & Stop ──► .agents/hooks/telemetry_logger.py (writes to .conveyor/state.db)
  └── Isolated Conveyor Debug UI (http://localhost:8765):
        ├── State DB: .conveyor/state.db (SQLite WAL: runs, stages, events, gate_verdicts, artifacts, approvals)
        ├── Backend:  tools/conveyor-ui/backend/ (FastAPI REST + SSE + static SPA)
        └── Frontend: tools/conveyor-ui/frontend/ (React + TS + Vite + Tailwind dark-mode SPA)
```

### Isolation Guarantee
`tools/conveyor-ui/` and `.conveyor/` are completely decoupled from Ansiblete's product stack (`backend/`, `frontend/`). Product dependencies never import Conveyor tooling, and `/conveyor-ui` is prohibited from touching product code.

---

## 3. Target Product Architecture (Phase 1 & Phase 2)

### 3.1 Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Backend API** | Python 3.12, FastAPI, Pydantic v2 | Async REST + WebSocket API, OpenAPI 3.1 at `/api/v1/docs` |
| **Database** | PostgreSQL 16, async SQLAlchemy 2, Alembic | Multi-user state, RBAC, encrypted credentials, run history & events |
| **Ansible Engine** | `ansible-core`, `ansible-runner`, `ruamel.yaml` | Inventory parsing, module catalog (`ansible-doc`), playbook runs, comment-preserving YAML |
| **Security & Auth** | `argon2-cffi`, `PyJWT`, `cryptography` (Fernet) | Argon2id passwords, JWT + HttpOnly refresh cookie, PATs, encrypted SSH secrets |
| **Frontend UI** | React 19, TypeScript (strict), Vite, Tailwind CSS, shadcn/ui | Modular SPA with accessible component primitives |
| **Visual Graphs** | `@xyflow/react` (React Flow) + `dagre` | Inventory topology graph & auto-layouted Playbook Constructor canvas |
| **Code & YAML AST** | CodeMirror 6 + `yaml` (`eemeli/yaml`) | Raw YAML editing & bidirectional lossless AST sync |
| **i18n** | `react-i18next` | Zero hardcoded UI strings, English (`en`) default |
| **Testing & QA** | `pytest`, `httpx`, `ruff`, `mypy`; `vitest`, `eslint`, `tsc`, Playwright | Automated unit, API, type, lint, and browser e2e gates |

### 3.2 Authentication, RBAC & API Access
- **Local Accounts:** Username/email + Argon2id password hash. Initial admin bootstrap via environment/CLI.
- **Sessions:** Short-lived JWT access token (`Authorization: Bearer <jwt>`) + rotating `HttpOnly` refresh cookie.
- **Personal Access Tokens (PAT):** Generated per user with `ans_pat_` prefix; stored hashed in `api_tokens`; accepted on `Authorization: Bearer ans_pat_...`; inherits user's role; supports expiration & revocation.
- **RBAC Matrix:**
  - `Admin`: Full system access (users, roles, projects, SSH credentials, global settings, audit logs).
  - `Operator`: Read/write project inventory & playbooks; execute playbooks (`--check`, `--diff`, `--limit`, `--tags`).
  - `Viewer`: Read-only access to projects, topology, effective variables, playbooks, and run logs/diffs.

### 3.3 Hybrid Multi-Project Storage

Each project maps to a dedicated root directory under the configured `ANSIBLETE_PROJECTS_DIR`:
```text
<projects_dir>/<project_slug>/
├── ansible.cfg
├── inventory/          # INI or YAML inventory sources
├── group_vars/         # Group variable YAML files (including all.yml)
├── host_vars/          # Host-specific variable YAML files
├── playbooks/          # Playbook YAML files
└── roles/              # Local Ansible roles
```

All filesystem operations enforce strict path canonicalization (`Path.resolve()` + `is_relative_to(project_root)`) to eliminate directory traversal and symlink escapes.

**PostgreSQL 16 Core Tables:**
- `users`: id, username, email, password_hash (Argon2id), role (`admin` | `operator` | `viewer`), is_active, created_at, updated_at.
- `api_tokens`: id, user_id, name, token_prefix, token_hash, expires_at, last_used_at, revoked_at, created_at.
- `audit_logs`: id, actor_user_id, actor_token_id, action, resource_type, resource_id, metadata_json, ip_address, created_at.
- `projects`: id, slug, name, description, root_path, default_inventory, git_remote_url, created_by, created_at, updated_at.
- `credentials`: id, project_id (nullable for global), name, kind (`ssh_key` | `ssh_password` | `become_password` | `vault_password`), username, encrypted_secret (Fernet), created_by, created_at, updated_at.
- `playbook_runs`: id, project_id, playbook_path, inventory_path, credential_id, triggered_by, status, flags_json (`check`, `diff`, `limit`, `tags`), exit_code, started_at, finished_at.
- `run_events`: id, run_id, counter, event_type, host, play, task, status (`running` | `ok` | `changed` | `failed` | `unreachable` | `skipped`), stdout, diff_json, payload_json, created_at.

### 3.4 Core MVP Modules (Phase 1 — Epics 1–4)
1. **Epic 1 — Foundation & Auth:** Docker Compose (PostgreSQL 16 + FastAPI + Vite/Nginx), GitHub Actions CI, Auth (Argon2id + JWT + Refresh Cookie + PAT + RBAC), i18n React app shell.
2. **Epic 2 — Projects, SSH Credentials & Inventory Visualizer:** Multi-project CRUD, Fernet-encrypted credentials CRUD, `ansible-inventory --list` parser, React Flow Group↔Host topology graph & searchable table, **Effective Variables Inspector** (`all` → `group_vars` → `host_vars` precedence tracing), and inventory YAML CRUD via `ruamel.yaml`.
3. **Epic 3 — 3-Pane Bidirectional Playbook Constructor:**
   - **Left Pane:** Categorized draggable block palette (`Play`, local `Roles`, curated core modules, `block`/`rescue`/`always`, `handler`, dynamic module catalog from `ansible-doc -t module -j`).
   - **Center Pane:** React Flow auto-layouted Play container (with inventory-linked `hosts` picker) → sequential `pre_tasks` → `roles` → `tasks` → `post_tasks`, dashed edges from `notify` → `handlers`, badges for `when`/`loop`/`tags`/`register`, and node parameter form inspector.
   - **Right Pane:** CodeMirror 6 raw YAML editor.
   - **Bidirectional AST Sync (`eemeli/yaml`):** Code→Graph debounced (~250 ms) with non-destructive syntax error badge; Graph→Code mutates AST in place preserving comments/formatting; bidirectional node↔line-range selection & scroll sync.
4. **Epic 4 — Playbook Runner & Live Graph Overlay:** `ansible-runner` execution (`--check`, `--diff`, `--limit`, `--tags`), WebSocket real-time event streaming, live node status overlay directly on the Constructor canvas (`running`/`ok`/`changed`/`failed`/`unreachable`), run history table, and per-host diff drawer.

### 3.5 Post-MVP Roadmap (Phase 2 — Epics 5–7)
5. **Epic 5 — Git Integration:** Project repo status, unified diffs, commit/push, and optional pull-before-run.
6. **Epic 6 — Ansible Galaxy:** `requirements.yml` viewer/editor, Galaxy search/install for roles & collections, automatic palette refresh.
7. **Epic 7 — Host Facts & Ansible Vault UI:** On-demand `setup` module facts collector cached in PostgreSQL, plus encrypted string/file management via Ansible Vault UI.
