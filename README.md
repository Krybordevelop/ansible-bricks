# Ansiblete

**Ansiblete** is a self-hosted Ansible management web application focused on visualizing infrastructure configurations, hosts, effective variables, and playbooks with bidirectional visual/YAML editing and live execution overlays.

---

## Core Capabilities

- **Multi-Project Hybrid Storage:** Works directly on standard Ansible project directories on disk (`inventory/`, `group_vars/`, `host_vars/`, `playbooks/`, `roles/`, `ansible.cfg`) with canonical `O_NOFOLLOW` path-traversal guards, while storing users, RBAC, Personal Access Tokens, audit logs, Fernet-encrypted SSH credentials, and run history in **PostgreSQL 16**.
- **Auth, RBAC & Personal Access Tokens (PAT):**
  - Local accounts hashed with **Argon2id**, short-lived JWT access tokens + rotating `HttpOnly` refresh cookies.
  - 3 server-side roles: **`Admin`** (users, projects, credentials, settings), **`Operator`** (edit inventory/playbooks, execute playbooks), and **`Viewer`** (read-only topology, variables, playbooks, runs/logs).
  - Revocable Personal Access Tokens (`Authorization: Bearer ans_pat_...`, stored hashed, scoped to user role) + OpenAPI 3.1 docs at `/api/v1/docs`.
- **Inventory Visualizer & Effective Variables Inspector:** Safe `ansible-inventory --list` parsing, interactive Group↔Host topology graph, 6-layer effective variable provenance (`group_vars/all` → `group_vars/<group>` → inline → `host_vars/<host>`), and comment-preserving `ruamel.yaml` CRUD.
- **3-Pane Bidirectional Playbook Constructor *(Epic 3)*:** Draggable block palette (`ansible-doc` dynamic catalog + local roles), React Flow + `dagre` play/task graph, and CodeMirror 6 raw YAML editor with lossless `eemeli/yaml` AST synchronization.
- **Live Playbook Runner *(Epic 4)*:** `ansible-runner` execution (`--check`, `--diff`, `--limit`, `--tags`) with WebSocket streaming and live status overlays on graph nodes.
- **i18n-Ready from Day One:** English (`en`) default UI strictly powered by `react-i18next` with zero hardcoded UI strings.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.12+, FastAPI, Pydantic v2, async SQLAlchemy 2, Alembic, PostgreSQL 16, `ansible-core`, `ruamel.yaml`, `argon2-cffi`, `PyJWT`, `cryptography` (Fernet) |
| **Frontend** | React 19, TypeScript (strict), Vite, Tailwind CSS, `react-router-dom`, `react-i18next`, `lucide-react` *(+ `@xyflow/react`, `dagre`, CodeMirror 6, `yaml` in Epics 2–3)* |
| **Testing & Lint** | `pytest`, `httpx`, `ruff`, `mypy` (backend); `vitest`, `eslint`, `tsc`, Playwright (frontend) |
| **Agent Factory** | Antigravity deterministic workflow (`.agents/workflows/conveyor.py`), lifecycle hooks (`.agents/hooks.json`), isolated **Conveyor Debug Web UI** (`tools/conveyor-ui/`, port `8765`) |

---

## Run Guide

### Option 1 — Docker / Podman Compose (Full Stack with PostgreSQL 16)

1. **Create your `.env` file from the template:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` and replace all `CHANGE_ME_*` placeholders:
   ```bash
   # Generate JWT_SECRET_KEY
   openssl rand -hex 32

   # Generate FERNET_KEY
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

2. **Start production-like stack (Nginx on `:8080`, Backend on `:8000`, PostgreSQL 16):**
   ```bash
   docker compose up --build -d
   # (or `podman compose up --build -d`)
   ```
   Run Alembic migrations on first start:
   ```bash
   docker compose exec backend alembic upgrade head
   ```
   - Web UI: `http://127.0.0.1:8080`
   - OpenAPI 3.1 Docs: `http://127.0.0.1:8000/api/v1/docs`

3. **Or start hot-reload development mode (Vite HMR on `:5173`, Uvicorn `--reload` on `:8000`):**
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
   ```

---

### Option 2 — Local Dev Without Containers (SQLite + Uvicorn + Vite)

Great for fast local UI/API exploration without starting PostgreSQL:

1. **Backend setup & migrations (Terminal 1):**
   ```bash
   cd backend
   python3 -m venv --system-site-packages .venv
   ./.venv/bin/pip install -e ".[dev]"

   export DATABASE_URL="sqlite+aiosqlite:////tmp/ansiblete-dev.db"
   export JWT_SECRET_KEY="$(openssl rand -hex 32)"
   export FERNET_KEY="$(./.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
   export ANSIBLETE_PROJECTS_DIR="/tmp/ansiblete-projects"
   export BOOTSTRAP_ADMIN_USERNAME="admin"
   export BOOTSTRAP_ADMIN_EMAIL="admin@ansiblete.local"
   export BOOTSTRAP_ADMIN_PASSWORD="AdminPass123!"

   ./.venv/bin/python -m alembic upgrade head
   ./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```

2. **Frontend dev server (Terminal 2):**
   ```bash
   cd frontend
   npm install
   npm run dev -- --host 127.0.0.1 --port 5173
   ```

3. **Open in browser:**
   - **Web App:** `http://127.0.0.1:5173` (sign in with `admin` / `AdminPass123!`)
   - **Swagger API Docs:** `http://127.0.0.1:8000/api/v1/docs`

---

### Option 3 — Conveyor Debug Web UI (Isolated Agent Factory Monitor, Port `8765`)

Completely decoupled from Ansiblete product code, backed by local `.conveyor/state.db` (SQLite WAL):

```bash
./tools/conveyor-ui/start.sh
```
Open **`http://127.0.0.1:8765`** to view Conveyor runs, pipeline stage graphs, Quality Gate verdicts, Playwright screenshots, live SSE logs, Real-Time Process Watch, and the Human Escalation Inbox.

---

## Running Tests & Quality Checks

### Backend (`backend/`)
```bash
cd backend
ruff check .
ruff format --check .
./.venv/bin/python -m mypy app
./.venv/bin/python -m pytest -v
```

### Frontend (`frontend/`)
```bash
cd frontend
npx tsc --noEmit
npm run lint
npm run test
npm run build
npx playwright test
```

### Conveyor Factory & Debug UI (`tools/conveyor-ui/`)
```bash
pytest tools/conveyor-ui/tests/test_phase0.py -v
```

---

## Development Workflow & Documentation

This repository follows a human-in-the-loop branching flow:

```text
generate (on feature branch off dev) ──► PR to dev ──► human review ──► merge ──► release PR (dev → main)
```

Direct pushes to `main`, `master`, and `dev` are blocked by `.agents/hooks/safety_guard.py`.

- **Architecture & Target Spec:** [docs/CONTEXT.md](docs/CONTEXT.md)
- **Conveyor Backlog (Epics 1–7):** [docs/BACKLOG.md](docs/BACKLOG.md)
- **Changelog:** [docs/CHANGELOG.md](docs/CHANGELOG.md)
- **ADR 0001 (Factory & Stack):** [docs/adr/0001-agent-factory-and-stack.md](docs/adr/0001-agent-factory-and-stack.md)
- **Orchestrator & Engineering Rules:** [AGENTS.md](AGENTS.md)
