---
name: review
description: >-
  Run an independent code review after builder implementation, before marking a task
  done or merging a PR. Use when reviewing diffs, checking requirement fidelity,
  hunting bugs/edge cases/security flaws/overengineering, or issuing a PASS or
  SEND BACK verdict.
---

# Independent Review

Verify finished work from a fresh perspective. You never edit code during a review; you inspect, execute checks, and issue a binary verdict.

## Workflow

1. Read the original task brief (or `specs/<feature>/spec.md`) and the full git diff (`git diff` / `git diff --cached`).
2. Check requirement fidelity: every acceptance criterion met, no silent scope creep, no unrelated refactors.
3. Audit the diff in priority order:
   - **Correctness**: logic bugs, off-by-one errors, nil/empty inputs, race conditions, error handling.
   - **Security**: injection, auth/authz gaps, secret leaks, unsafe defaults, path traversal.
   - **Tests**: verify tests pin real behavior and failure paths rather than mocking away the logic or gaming coverage.
   - **Simplicity**: flag speculative abstractions, dead fallbacks, and overengineering.
4. Execute checks independently (`python3 tools/checks/runner.py --mode changed` or targeted edge-case tests; the manager runs `--mode full` once at final integration). Never rely on the builder's claim alone.
5. Return a structured verdict (`<= 150 words`):
   - **Verdict**: `PASS`, `SEND BACK`, or `BLOCKED`
   - **Checks run**: exact commands and results
   - **Findings** (if `SEND BACK`, sorted `[blocker]` → `[important]` → `[nit]`): file, area, concrete defect, and why it matters.

## Rules

- Do not nitpick formatting already enforced by linters.
- Do not fabricate issues to look thorough.
- A self-check by the builder never substitutes for an independent review.

## Done

Done when checks have been executed independently and a clear `PASS` or `SEND BACK` verdict with concrete evidence is delivered.
