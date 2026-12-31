# Contributing

## First-Time Setup

```sh
make setup
```

This installs worktree-safe Git hooks (`core.hooksPath = .githooks`), syncs multi-client adapters and skills, and runs the full quality and coverage suite.

## Workflow Rules

1. **Single source of truth**: Edit `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, or `checks.json`, then run `python3 tools/workflow.py sync`. Never hand-edit derived client adapters.
2. **Specs for non-trivial work**: Write a concise slice plan in `specs/<feature>/spec.md` before large or risky changes.
3. **Tests & coverage**: Add behavioral tests for new features and bug regressions. Keep coverage at or above `checks.json` (`80%` default).
4. **File size**: Keep every source file under the `checks.json` token budget (`8,000` tokens).
5. **Conventional Commits**: Format commit subjects as `<type>[optional (scope)]: <description>` (e.g., `feat(hooks): add codex adapter`). Never bypass hooks with `--no-verify`.
6. **Independent review**: Have changes reviewed independently before merging.

## Verification Before PR

```sh
python3 tools/checks/runner.py --mode full
```
