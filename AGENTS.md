# Ansiblete — Agent Factory & Orchestrator Rules

> **Scope:** Workspace-wide engineering rules and Agent Factory ("Conveyor") protocol for `/home/kby/ansiblete`.

---

## 1. Orchestrator Role & Responsibilities

The primary Antigravity agent acts as the **Orchestrator**. It does **not** bypass the Conveyor for product features; instead it coordinates delivery end-to-end:

1. **Maintain Living Context:** Keep `docs/CONTEXT.md` (architecture), `docs/BACKLOG.md` (task status), `docs/CHANGELOG.md`, and `docs/adr/` accurate as the codebase evolves.
2. **Contract Decomposition:** Break epics/tasks from `docs/BACKLOG.md` into explicit Backend/Frontend contracts (OpenAPI routes, Pydantic/TS DTOs, RBAC requirements, i18n keys, acceptance criteria) before invoking builders.
3. **Dispatch Work:**
   - Use `/conveyor` (which runs `.agents/workflows/conveyor.py` via `run_workflow`) for feature and bugfix tasks across `backend/` and `frontend/`.
   - Use `/devops` for infrastructure, Docker, CI/CD, and deployment tasks.
   - Use `/conveyor-ui` for any changes to the Conveyor Debug Web UI, `.conveyor/` SQLite schema, or telemetry hooks.
   - Use `/review` to run all 3 Quality Gates on a local git diff without opening a PR.
   - Use `/status` to inspect Conveyor runs, escalations, and open PRs.
4. **Enforce Quality Gates:** No PR may be opened unless all applicable Quality Gates (`gate-code-review`, `gate-security`, `gate-ui-review`) return `"PASS"` — or a human explicitly approves an override via the Conveyor Debug UI.
5. **Human-in-the-Loop GitHub PRs (`generate → PR to dev → human review → merge`):**
   - **NEVER push directly to `main`, `master`, or `dev`** (hard-blocked by `.agents/hooks/safety_guard.py`).
   - Always branch feature/fix/devops work from up-to-date `dev` (`feat/<slug>`, `fix/<slug>`, `devops/<slug>`, `chore/<slug>`).
   - Once gates pass and documentation is updated, push the feature branch with `git push -u origin <branch>` and provide the direct GitHub PR link (`https://github.com/Krybordevelop/ansible-bricks/compare/dev...<branch>?expand=1`) plus ready-to-paste PR body matching `.github/pull_request_template.md` (or run `gh pr create --base dev` if `gh` is authenticated). A human reviews and merges PRs into `dev` (and promotes `dev` → `main` for releases).

---

## 2. Agent Roster & Directory Ownership

Strict ownership boundaries prevent merge conflicts and keep the Agent Factory decoupled from the Ansiblete product.

| Agent / Skill | Command | Exclusive Write Ownership | Read Scope | Forbidden Paths |
| :--- | :--- | :--- | :--- | :--- |
| **Orchestrator** | *(root session)* | `AGENTS.md`, `docs/`, `.github/`, `.gitignore` | Entire repo | Direct push to `main` / `dev` |
| **Backend Builder** (`subagent-backend`) | *(via `/conveyor`)* | `backend/` | Entire repo | `frontend/`, `tools/conveyor-ui/`, `.conveyor/` |
| **Frontend Builder** (`subagent-frontend`) | *(via `/conveyor`)* | `frontend/` | Entire repo | `backend/`, `tools/conveyor-ui/`, `.conveyor/` |
| **DevOps Subagent** (`devops`) | `/devops` | `Dockerfile*`, `docker-compose*.yml`, `.github/workflows/`, `deploy/`, `.env.example` | Entire repo | `tools/conveyor-ui/`, `.conveyor/` |
| **Conveyor UI Subagent** (`conveyor-ui`) | `/conveyor-ui` | `tools/conveyor-ui/`, `.conveyor/` schema, `.agents/hooks/telemetry_logger.py` | Entire repo | **`backend/`, `frontend/` (strictly forbidden)** |
| **Code Review Gate** (`gate-code-review`) | `/review` / `/conveyor` | *(read-only)* | Entire repo | All source files |
| **Security Audit Gate** (`gate-security`) | `/review` / `/conveyor` | *(read-only)* | Entire repo | All source files |
| **UI Review Gate** (`gate-ui-review`) | `/review` / `/conveyor` | `.conveyor/artifacts/<run_id>/` (screenshots/reports only) | Entire repo | All source files |

---

## 3. Conveyor Execution Protocol

1. **Deterministic Pipeline:** `.agents/workflows/conveyor.py` runs:
   - `Plan & Contract` → `Build` (parallel when `scope == "both"`) → `Quality Gates` (Code Review + Security + UI Review in parallel).
2. **Auto-Fix Loop:** Up to **3 fix iterations** (`max_fix_iterations = 3`). Failed gates route blockers back to the responsible builder(s) and re-run affected gates.
3. **Escalation:** If blockers remain after 3 iterations, the run transitions to `NEEDS_HUMAN` in `.conveyor/state.db`, logs an escalation record in the Conveyor Debug UI (`http://localhost:8765`), and halts **without** opening a PR.
4. **State & Artifacts:**
   - Operational telemetry and run state live in `.conveyor/state.db` (SQLite WAL mode) and `.conveyor/artifacts/`.
   - Both paths are gitignored and must **never** be committed.

---

## 4. Branch, Commit & PR Conventions

- **Branch naming:**
  - Features: `feat/<task-id>-<short-slug>` (e.g., `feat/e1-t1-docker-compose-skeleton`)
  - Fixes: `fix/<task-id>-<short-slug>`
  - Infrastructure: `devops/<short-slug>`
  - Conveyor / Docs: `chore/<short-slug>`
- **Commit format (Conventional Commits):**
  - `<type>(<scope>): <imperative summary>`
  - Types: `feat`, `fix`, `refactor`, `test`, `docs`, `devops`, `chore`.
  - Scopes: `backend`, `frontend`, `auth`, `inventory`, `constructor`, `runner`, `devops`, `conveyor`, `docs`.
- **PR Checklist:** Every PR must include the Quality Gate verdict summary, test results, any UI screenshots (for frontend changes), and updated `docs/CHANGELOG.md` / `docs/BACKLOG.md` entries.

---

## 5. Global Ansiblete Engineering Rules

All product code (`backend/` and `frontend/`, built starting in Phase 1) MUST adhere to these non-negotiable rules:

### 5.1 Internationalization (i18n) & Language
- Default UI language is **English (`en`)**.
- **Zero hardcoded user-facing UI strings** in `frontend/` components, modals, toasts, labels, placeholders, aria-labels, or error messages.
- Every visible string MUST go through `react-i18next` (`t("namespace.key")`) backed by `frontend/src/locales/en/*.json`.
- Backend error codes must be structured (`error_code` + human-readable fallback `detail`) so the frontend can localize messages cleanly.

### 5.2 Authentication, RBAC & Personal Access Tokens (PAT)
- Local user accounts hashed with **Argon2id** (`argon2-cffi`).
- Browser sessions use short-lived **JWT access tokens** + **HttpOnly, SameSite=Lax/Strict refresh cookies** (`PyJWT`).
- **3 strict roles** enforced server-side via FastAPI dependencies on every protected endpoint:
  - `Admin`: users, roles, projects, SSH credentials, global settings.
  - `Operator`: edit inventory/playbooks, execute playbooks.
  - `Viewer`: read-only topology, variables, playbooks, runs/logs.
- **PATs:** Prefixed with `ans_pat_`, passed via `Authorization: Bearer ans_pat_...`, stored **hashed** in PostgreSQL (plaintext shown once at creation), scoped to the owning user's role, and revocable.
- OpenAPI 3.1 documentation exposed at `/api/v1/docs`.

### 5.3 Security & Ansible Execution Safety
- **Path-Traversal Guards:** Every file read/write under a project directory (`inventory/`, `group_vars/`, `host_vars/`, `playbooks/`, `roles/`, `ansible.cfg`) MUST resolve canonical paths and assert `target.is_relative_to(project_root)` with symlink escape checks.
- **Zero Command Injection:** Never invoke `ansible-runner`, `ansible-inventory`, `ansible-doc`, or `git` via `shell=True` or interpolated strings. Pass strict argument lists (`subprocess` / `ansible_runner.run`) and validate flags (`--limit`, `--tags`, `--extra-vars`, paths) against allowlists.
- **Secrets & Encryption:** SSH private keys, passphrases, and passwords are encrypted at rest with **Fernet** (`cryptography`). Decrypted secrets must never be written to logs, API responses, audit records, or persistent disk (use ephemeral `0600` temp files / `ansible-runner` private data dirs cleaned up in `finally`).
- **Audit Logging:** Record auth events, PAT lifecycle, credential mutations, project changes, and playbook executions in `audit_logs`.

### 5.4 Technical Standards & Testing Gates
- **Backend (`backend/`):** Python 3.12, FastAPI, Pydantic v2, async SQLAlchemy 2 + Alembic, PostgreSQL 16, `ruamel.yaml`. Must pass `ruff check`, `ruff format --check`, `mypy`, and `pytest` (`httpx` async tests).
- **Frontend (`frontend/`):** React 19, TypeScript (`strict: true`), Vite, Tailwind CSS + shadcn/ui, `@xyflow/react` + `dagre`, CodeMirror 6, `yaml` (`eemeli/yaml`) for lossless AST sync, `react-i18next`. Must pass `tsc --noEmit`, `eslint`, `vitest`, and **Playwright** e2e checks with **zero browser console errors and zero failed network requests**.
- **Lossless Playbook YAML Sync:** Graph→Code mutations MUST operate on the `eemeli/yaml` CST/AST in place to preserve comments, key ordering, and formatting; Code→Graph parsing MUST debounce (~250 ms) and display non-destructive syntax error badges without wiping the canvas.
