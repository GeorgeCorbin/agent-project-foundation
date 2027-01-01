---
name: refactor
description: >-
  Refactor code cleanly without layering sediment, compatibility shims, or scope creep.
  Use when renaming concepts, removing duplication, simplifying overengineered modules,
  splitting an accreted god module, or cleaning up before adding a feature.
---

# Clean Refactor

Improve structure while holding observable behavior strictly constant.

## Workflow

1. Confirm a green test baseline before touching code (`python3 tools/checks/runner.py --mode changed` for targeted checks, or `--mode full` for the baseline gate).
2. Identify the structural smell: duplicated ownership, parallel abstractions, speculative fallbacks, stale names, or an oversized module owning multiple concepts.
3. Move to one clear owner per concept:
   - Delete obsolete wrappers, dead flags, and unused compatibility shims instead of layering new adapters on top.
   - Rename stale identifiers everywhere in one pass rather than keeping aliases.
4. Keep the refactor separate from behavior changes: commit the refactor on its own before adding new features.
5. Use `python3 tools/checks/runner.py --mode changed` between edits, then run `--mode full` once at final integration to prove zero behavioral drift.

## Rules

- Never mix a structural refactor and a feature change in the same commit when either is non-trivial.
- Prefer deleting unnecessary defensive code over abstracting it.
- Keep every resulting file under the `checks.json` token budget.

## Done

Done when each concept has a single owner, dead layers are deleted, all existing tests pass unchanged, and the refactor is isolated cleanly.
