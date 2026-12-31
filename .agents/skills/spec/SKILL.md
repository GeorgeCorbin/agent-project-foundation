---
name: spec
description: >-
  Write a concise, sliceable implementation spec before coding non-trivial features,
  architecture changes, or ambiguous work. Use when a task touches multiple modules,
  introduces new interfaces, carries migration/security risk, or needs explicit
  acceptance criteria before delegating to the builder.
---

# Spec Before Build

Turn ambiguous or multi-file work into small, independently verifiable vertical slices under `specs/<feature>/spec.md`.

## Workflow

1. Inspect the codebase first to identify existing owners, interfaces, and constraints. Never invent requirements that contradict current code.
2. Surface open questions or ambiguous trade-offs to the user before freezing the design.
3. Write `specs/<feature>/spec.md` with:
   - **Goal & Non-goals**: one paragraph on what changes and what stays untouched.
   - **Interfaces & Ownership**: exact module boundaries and single owners per concept.
   - **Slices**: ordered, shippable vertical slices (each small enough for one builder task + one reviewer pass).
   - **Risks & Edge Cases**: failure modes, security boundaries, and rollback path.
   - **Acceptance Criteria**: checkable commands, tests, and observable behavior for each slice.
4. Copy the slice checklist into `.claude/tasks.md` once approved.

## Rules

- Keep specs short enough to read in one pass; delete prose that does not constrain implementation.
- Order slices so the riskiest unknown is validated first (*tracer bullet*).
- Never start coding a slice whose acceptance criteria are still fuzzy.

## Done

Done when `specs/<feature>/spec.md` has explicit non-goals, single-owner seams, and checkable acceptance criteria for every slice, and `.claude/tasks.md` mirrors the slices.
