# Feature Specs

Store vertical-slice implementation specs for non-trivial features under `specs/<feature>/spec.md` (follow `.agents/skills/spec/SKILL.md`).

Each spec should stay concise and include:
- Goal & non-goals
- Single-owner module seams and interfaces
- Ordered vertical slices (each sized for one builder pass + one independent review)
- Risks, edge cases, and checkable acceptance criteria

Move finished specs to `specs/done/` once shipped if you want to preserve durable architectural rationale.
