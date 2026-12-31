---
name: ship
description: >-
  Run the final pre-merge and release verification gate before pushing a branch,
  opening a pull request, or declaring a milestone complete. Use when all tasks are
  ready to commit, push, or hand off for merge.
---

# Ship Checklist

Verify the repository is clean, reviewed, tested, and ready to push.

## Workflow

1. Inspect `.claude/tasks.md`: confirm every in-scope task is `[x]` (independent reviewer passed). If any independent review is pending, record it explicitly and do not claim it passed.
2. Inspect `git status` and `git diff`: ensure no stray files, temporary artifacts, debug prints, or secrets are present.
3. Run the complete quality and coverage gate:
   `python3 tools/checks/runner.py --mode full`
4. Verify Conventional Commit messages on the branch (`feat:`, `fix:`, `chore:`, etc.) and ensure Git hooks are installed (`bash scripts/install-hooks.sh`) without ever passing `--no-verify`.
5. Summarize the change concisely for the PR or handoff: what changed, exact verification commands run with coverage results, and any follow-ups or open risks.

## Rules

- Never push directly to `main`/`master` unless the user explicitly asked.
- Never claim a check passed if it was skipped or unavailable; report unavailable tools explicitly.

## Done

Done when all tasks are closed (or explicitly handed off), `runner.py --mode full` exits 0, the working tree is clean, and the PR/handoff summary is ready.
