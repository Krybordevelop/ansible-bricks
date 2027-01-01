---
name: status
description: >-
  Report active and recent Conveyor runs, human escalations, gate verdicts, and open GitHub PRs
  by reading .conveyor/state.db and running gh pr list.
---

# `/status` — Conveyor & PR Status Dashboard (CLI)

Provides an immediate operational snapshot of the Agent Factory.

## Procedure

1. **Query `.conveyor/state.db`:**
   - Check if `/home/kby/ansiblete/.conveyor/state.db` exists. If not, report that no Conveyor runs have been recorded yet.
   - Run a read-only Python query against `.conveyor/state.db` to summarize:
     - **Active / Escalated Runs:** Any runs in `RUNNING`, `FIX_LOOP`, or `NEEDS_HUMAN` status (with `task_id`, `branch_name`, `iteration/max_iterations`, `total_tokens`, `updated_at`).
     - **Recent Completed Runs:** Last 10 runs (`PR_READY`, `MERGED`, `FAILED`, `ABORTED`) with latest gate verdicts (`code`, `security`, `ui`).
     - **Pending Human Escalations / Approvals:** Any unresolved `NEEDS_HUMAN` runs or recent rows in `approvals`.
2. **Check Git Branches & Remote Status:**
   - Run `git branch -vv`, `git status --short`, and `git log --oneline -n 10 --decorate` to show local/pushed branches and unmerged feature work relative to `dev`.
   - Optionally run `gh pr list --state open --limit 20` if `gh auth status` succeeds; otherwise rely on `git` branch tracking without failing.
3. **Check Conveyor Debug UI Availability:**
   - Optionally probe `http://localhost:8765/api/health` (fast 1s timeout) and report whether the Debug UI is currently running, plus the start command `./tools/conveyor-ui/start.sh` if stopped.
4. **Format Report:**
   - Present concise Markdown tables for **Escalations (Action Needed)**, **Recent Conveyor Runs**, and **Open Pull Requests**.
