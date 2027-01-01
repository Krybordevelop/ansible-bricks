---
name: review
description: >-
  Run all 3 Quality Gate subagents (Code Review, Security Audit, and UI Review) in parallel
  against the current git diff without opening a Pull Request.
---

# `/review` — Parallel Quality Gate Audit (No PR)

Runs the Agent Factory's Quality Gates on local working tree or branch changes without pushing or opening a PR.

## Procedure

1. **Inspect Diff Scope:**
   - Run `git status --short` and `git diff --name-only main...HEAD` (plus unstaged/staged changes via `git diff --name-only`).
   - Determine whether `frontend/` files were touched.
2. **Dispatch Quality Gates in Parallel:**
   Invoke subagents (via `invoke_subagent` with `research` or `self` as needed; `gate-ui-review` needs `self` to run Playwright/lint commands):
   - **Code Review Gate:** Follow `.agents/skills/gate-code-review/SKILL.md`.
   - **Security Audit Gate:** Follow `.agents/skills/gate-security/SKILL.md`.
   - **UI Review Gate:** Follow `.agents/skills/gate-ui-review/SKILL.md` (run whenever `frontend/` files are modified, or when the user explicitly requests a full UI check; otherwise mark `N/A`).
3. **Aggregate Verdicts:**
   - Collect the strict JSON verdict object (`{status, summary, blockers, warnings, artifacts}`) from each gate.
   - Present a consolidated Markdown table to the user:
     - Overall Verdict (`PASS` only if every executed gate returned `PASS`)
     - Blockers grouped by gate with file paths, line numbers, and concrete remediation steps
     - Warnings and saved artifact paths (`.conveyor/artifacts/<run_id>/`)
4. **Do NOT Push or Open PR:** Leave changes local so the user or Orchestrator can address findings first.
