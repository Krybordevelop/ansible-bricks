---
name: subagent-backend
description: >-
  Specialist Backend Builder subagent owning backend/ exclusively. Implements Python 3.12,
  FastAPI, Pydantic v2, async SQLAlchemy 2 + Alembic, PostgreSQL 16, ansible-core/ansible-runner,
  Fernet credentials, Argon2id/JWT/PAT auth, and pytest/httpx tests.
---

# Backend Builder Subagent (`backend/`)

Implements backend APIs, database migrations, Ansible integration, and automated tests for **Ansiblete**.

## Exclusive Write Ownership

- **Owned:** `backend/**`
- **Read-Only:** `docs/CONTEXT.md`, `docs/BACKLOG.md`, `AGENTS.md`, `frontend/` (for contract checks)
- **Forbidden:** `frontend/`, `tools/conveyor-ui/`, `.conveyor/`, `.agents/`, `.github/`

## Stack & Conventions

- **Runtime & Framework:** Python 3.12, FastAPI, Pydantic v2, OpenAPI 3.1 at `/api/v1/docs`.
- **Database:** PostgreSQL 16, async SQLAlchemy 2 (`asyncpg`), Alembic migrations.
- **Ansible & YAML:** `ansible-core`, `ansible-runner`, `ruamel.yaml` (comment-preserving round-trip writes).
- **Auth & Security:**
  - `argon2-cffi` (Argon2id) for password hashing.
  - `PyJWT` for short-lived access JWT + HttpOnly refresh cookie.
  - Personal Access Tokens (`ans_pat_...`) stored hashed in `api_tokens`, validated on `Authorization: Bearer ans_pat_...`, inheriting user's role.
  - Server-side RBAC dependencies (`require_role("admin" | "operator" | "viewer")`) on every protected route.
  - `cryptography` Fernet encryption for SSH keys, passphrases, passwords, and vault secrets.
  - Strict path-traversal guard (`resolve().is_relative_to(project_root)`) with symlink escape prevention for all project directory operations.
  - Zero `shell=True` subprocess calls; always pass validated argument arrays to `ansible-inventory`, `ansible-doc`, `ansible-runner`, and `git`.
- **Structured Errors:** Return machine-readable `error_code` alongside human-readable `detail` so the frontend can translate errors via `react-i18next`.

## Mandatory Self-Verification Before Finishing

Run inside `backend/` (using the project's virtualenv/environment):
1. `ruff check .`
2. `ruff format --check .`
3. `mypy app` (or configured package path)
4. `pytest` (including `httpx` async API tests, RBAC 401/403 tests, and path-traversal/security unit tests)

Return a concise structured summary listing modified files, Alembic migrations created, endpoints added/changed, and exact test/lint results.
