---
name: conveyor
description: >-
  Run the deterministic Ansiblete Agent Factory conveyor pipeline for a backlog task ID or description.
  Creates a feature/fix branch, runs Plan -> Build -> Quality Gates (with up to 3 auto-fix iterations)
  via .agents/workflows/conveyor.py, updates docs, and opens a GitHub PR via gh pr create when all gates pass.
---

# `/conveyor` — Automated Delivery Pipeline

Executes an end-to-end feature or bugfix delivery through `.agents/workflows/conveyor.py`.

## Inputs

The user provides either:
- A Backlog Task ID from `docs/BACKLOG.md` (e.g., `/conveyor E1-T2`), **or**
- A free-form task description (e.g., `/conveyor fix host vars precedence bug`), optionally specifying scope (`backend` | `frontend` | `both`) and type (`feat` | `fix`).

## Procedure

1. **Resolve Task & Scope:**
   - If a task ID was given, read `docs/BACKLOG.md` and `docs/CONTEXT.md` to extract the full task description, acceptance criteria, and `scope` (`backend`, `frontend`, or `both`).
   - If the task has `scope: devops`, advise using `/devops` (or delegate to `/devops`).
   - Derive a clean slug and branch name: `feat/<task-id-lower>-<slug>` or `fix/<slug>`.
2. **Prepare Git Branch:**
   - Verify the working tree is clean (or stash/confirm with user if dirty).
   - Ensure you are branching from up-to-date `dev`:
     ```bash
     git checkout dev && git pull --ff-only origin dev
     git checkout -b <branch_name>
     ```
   - **NEVER** commit directly to `main` or `dev`, and **NEVER** push directly to `main` or `dev`.
3. **Execute Deterministic Conveyor Workflow:**
   - Invoke `run_workflow` with `ScriptPath: "/home/kby/ansiblete/.agents/workflows/conveyor.py"` and `Args`:
     ```json
     {
       "task_id": "<TASK_ID>",
       "task_description": "<full description + acceptance criteria>",
       "branch_name": "<branch_name>",
       "scope": "backend | frontend | both",
       "max_fix_iterations": 3
     }
     ```
4. **Handle Workflow Result:**
   - **Case A — `status == "PR_READY"`:**
     1. Update `docs/BACKLOG.md` (mark task `PR_OPEN`), `docs/CHANGELOG.md` (add entry under `[Unreleased]`), and `docs/CONTEXT.md` / `docs/adr/` if architecture changed.
     2. Stage and commit changes using Conventional Commits (`feat(<scope>): ...` or `fix(<scope>): ...`). Ensure `.conveyor/state.db` and `.conveyor/artifacts/` are NOT staged.
     3. Push the feature branch via Git (`git push -u origin <branch_name>`).
     4. Open or link the GitHub Pull Request targeting `dev`:
        - If `gh auth status` succeeds, run `gh pr create --base dev` populated with the structured PR title, summary, and Quality Gates verdict table.
        - Otherwise (pure `git` mode), output the direct GitHub PR compare URL (`https://github.com/Krybordevelop/ansible-bricks/compare/dev...<branch_name>?expand=1`) along with the ready-to-paste PR title and body matching `.github/pull_request_template.md`.
     5. Record the PR/compare URL in `.conveyor/state.db` (`runs.pr_url`) and report it to the user for human review & merge into `dev`.
   - **Case B — `status == "NEEDS_HUMAN"`:**
     1. Do **NOT** open a PR and do **NOT** push.
     2. Present the remaining blockers, failing gate summaries, iteration count (`3/3`), and direct the user to the **Conveyor Debug UI** (`http://localhost:8765`) Escalation Inbox to `Approve Override`, `Retry with Guidance`, or `Abort Run`.
   - **Case C — Workflow Error / Budget Exceeded:**
     1. Report the exact phase and error recorded in `.conveyor/state.db`, keeping the branch intact for inspection.
