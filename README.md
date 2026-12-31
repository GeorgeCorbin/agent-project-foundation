# Agent Project Foundation

A reusable, language-agnostic project template and multi-client agent workflow with real lifecycle hooks, curated engineering skills, Git hooks, test coverage gates, and CI.

## Principles

- **Single source of truth**: Edit `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, and `checks.json`. Run `python3 tools/workflow.py sync` to regenerate every client adapter (`AGENTS.md`, `GEMINI.md`, Antigravity, Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode) with zero drift.
- **Enforcement over prompt hopes**: Prompt instructions are backed by runtime agent lifecycle hooks (`.agents/hooks.json`, `.claude/settings.json`), Git hooks (`.githooks/`), and GitHub Actions CI.
- **Independent review**: The main session plans and coordinates; **builder** implements and tests; a separate **reviewer** independently verifies and runs checks; **researcher** investigates strictly read-only.
- **Zero-dependency core**: All workflow, hook, secret-scan, file-size ratchet, and Python coverage checks run on Python 3.9+ stdlib alone, while automatically engaging Node/TS, Python, Go, and Rust toolchains when present.

## Quick Start

### 1. Start a new project from this template

Click **Use this template** on GitHub (or clone this repo), then initialize:

```sh
python3 tools/workflow.py init --name "My App" --goal "One-line product goal"
make setup
```

`make setup` installs worktree-safe Git hooks (`core.hooksPath = .githooks`), syncs all client adapters and skills, and runs the full check and coverage suite.

### 2. Install into an existing repository

```sh
python3 tools/workflow.py install "/path/to/your-repo"
cd "/path/to/your-repo" && bash scripts/install-hooks.sh
```

Existing `.claude/tasks.md` and `.claude/decisions.md` logs are preserved; differing files fail safely unless `--force` is passed.

## Enforcement Layers

| Layer | Config | What it enforces |
| --- | --- | --- |
| **Agent lifecycle hooks** | `.agents/hooks.json`, `.claude/settings.json` | Blocks destructive commands, `--no-verify`, force-push to protected branches, and secret writes; prompts on deploys/migrations/deps; runs post-edit syntax + file-size checks; injects task status on session start; guards stopping with open `[~]`/`[?]` tasks. |
| **Git hooks** | `.githooks/` (`scripts/install-hooks.sh`) | `pre-commit` (workflow drift, secrets, file-size ratchet, fast linters), `commit-msg` (Conventional Commits), `pre-push` (full suite + coverage gate). |
| **Quality & coverage gates** | `checks.json`, `tools/checks/` | Configurable line-coverage floor (`80%` default), 8,000-token file-size ratchet, secret scanner, and auto-detected stack linters/tests (Python, Node/TS, Go, Rust). |
| **CI & repo hygiene** | `.github/workflows/ci.yml` | Runs workflow check, secret scan, file-size audit, stack linters, tests, and coverage gate on every push and PR. |

## Bundled Core Skills

Canonical skills live under `.agents/skills/` and sync to `.claude/skills/`:

- `spec` — Write vertical-slice specs under `specs/` before complex builds.
- `review` — Independent `PASS` / `SEND BACK` code review protocol.
- `test-coverage` — Behavioral testing and coverage-gate discipline.
- `refactor` — Clean single-owner refactors without layering sediment.
- `security` — Trust-boundary, injection, path-safety, and secret audits.
- `ratchet-files` — Split oversized files by concept to stay under the token budget.
- `ship` — Pre-merge and release verification checklist.
- `bootstrap-project` — First-session onboarding for repos created from this template.

## Common Commands

```sh
make setup      # Install git hooks, sync adapters/skills, and run full checks
make sync       # Regenerate all client adapters and mirrored skills
make check      # Run workflow check, secret scan, file-size ratchet, linters, tests, and coverage
make test       # Run unit tests directly
make coverage   # Run test coverage gate only
make detect     # Show auto-detected stacks
```

All thresholds, protected branches/files, and allowlists are controlled in `checks.json`.
