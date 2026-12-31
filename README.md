# Agent Project Foundation

A reusable, language-agnostic project template and multi-client agent workflow with universal lifecycle hooks, curated engineering skills, Git hooks, test coverage gates, and CI.

## Principles

- **Single source of truth**: Edit `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, and `checks.json`. Run `python3 tools/workflow.py sync` to regenerate every client adapter, hook config, and mirrored skill with zero drift.
- **Universal enforcement over prompt hopes**: One shared Python hook engine (`tools/hooks/`) powers native lifecycle hooks for Antigravity, Claude Code, Codex, Gemini CLI, and Cursor, plus a universal CLI wrapper (`scripts/agent-hook.sh`) and `.devin.md` playbook for Devin, OpenCode, Cline, Kiro, and future agents — backed universally by Git hooks (`.githooks/`) and GitHub Actions CI.
- **Independent review**: The main session plans and coordinates; **builder** implements and tests; a separate **reviewer** independently verifies and runs checks; **researcher** investigates strictly read-only.
- **Zero-dependency core**: Workflow sync, hooks, secret scanning, file-size ratchet, and Python coverage run on Python 3.9+ stdlib alone, while auto-detecting Node/TS, Python, Go, and Rust toolchains when present.

## Quick Start

### 1. Start a new project from this template

Click **Use this template** on GitHub (or clone this repo), then either run the setup commands yourself or paste the AI starter prompt below into Antigravity, Claude Code, Codex, Devin, Cursor, or any other agent:

```sh
python3 tools/workflow.py init --name "My App" --goal "One-line product goal"
make setup
```

`make setup` installs worktree-safe Git hooks (`core.hooksPath = .githooks`), syncs all client adapters and skills, and runs the full check and coverage suite.

**AI starter prompt — New project:**

```text
Read AGENTS.md and follow the `bootstrap-project` skill in .agents/skills/bootstrap-project/SKILL.md.
Set up this new project for me:
- Project name: <YOUR_PROJECT_NAME>
- Goal: <ONE_LINE_GOAL>
- Stack: <e.g. TypeScript + Next.js / Python + FastAPI / Go / Rust>

Please:
1. Run `python3 tools/workflow.py init` with my project details and update Project notes in `.claude/CLAUDE.md`.
2. Configure `checks.json` (source directories, coverage floor, file-size budget) and uncomment the matching grouped ecosystem in `.github/dependabot.yml`.
3. Install Git hooks (`bash scripts/install-hooks.sh`) and run `python3 tools/workflow.py sync`.
4. Run `python3 tools/checks/runner.py --mode full` and confirm every check and test passes before reporting back.
```

### 2. Add this foundation to an existing repository

Run the installer from a clone of this repo, or paste the AI starter prompt below inside your existing repository:

```sh
python3 tools/workflow.py install "/path/to/your-repo"
cd "/path/to/your-repo" && bash scripts/install-hooks.sh
```

Existing `.claude/tasks.md` and `.claude/decisions.md` logs are preserved; differing files fail safely unless `--force` is passed.

**AI starter prompt — Existing repository:**

```text
Set up the multi-agent workflow, universal hooks, skills, and code quality checks from https://github.com/GeorgeCorbin/agent-project-foundation in this repository:
1. Inspect this repository's current tech stack, scripts, CI, and any existing agent/hook configs before modifying files.
2. Clone `https://github.com/GeorgeCorbin/agent-project-foundation` to a temporary directory outside this repo and run `python3 <temp>/tools/workflow.py install "."` (preserving any existing `.claude/tasks.md` and `.claude/decisions.md`; merge any reported conflicts carefully without losing existing settings).
3. Update `Project notes` in `.claude/CLAUDE.md` to match this repo's real goal, directories, and build/test commands, then run `python3 tools/workflow.py sync`.
4. Tune `checks.json` and `.github/dependabot.yml` for this repo's stack (keep grouped monthly updates), install worktree-safe Git hooks with `bash scripts/install-hooks.sh`, and run `python3 tools/checks/runner.py --mode full`.
5. Report what was installed, any existing oversized files or coverage gaps found, and what checks ran.
```

## Supported Agents & Universal Hooks

All native hook files are generated from `tools/hook_configs.py` and invoke the shared `tools/hooks/` engine (which also supports `--client auto` for future JSON-hook clients):

| Client | Instructions & Roles | Lifecycle Hooks / Enforcement |
| --- | --- | --- |
| **Google Antigravity** | `AGENTS.md`, `.agents/agents/*.md`, `.agents/skills/` | `.agents/hooks.json` (`PreToolUse`, `PostToolUse`, `SessionStart`, `Stop`) |
| **Claude Code** | `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.claude/skills/` | `.claude/settings.json` (`PreToolUse`, `PostToolUse`, `SessionStart`, `Stop`) |
| **OpenAI Codex CLI** | `AGENTS.md`, `.codex/config.toml`, `.codex/agents/*.toml` | `.codex/hooks.json` (`PreToolUse`, `PostToolUse`; review/trust via `/hooks`) |
| **Devin AI** | `AGENTS.md`, `.devin.md`, `.agents/skills/`, `.env.example` | `scripts/agent-hook.sh` + `.githooks/` (auto-enforced on commit/push) |
| **Gemini CLI** | `GEMINI.md`, `.gemini/agents/*.md` | `.gemini/settings.json` (`BeforeTool`, `AfterTool`, `SessionStart`) |
| **Cursor** | `AGENTS.md`, `.cursor/agents/*.md` | `.cursor/hooks.json` (`beforeShellExecution`, `afterFileEdit`, `stop`) |
| **GitHub Copilot** | `.github/copilot-instructions.md`, `.github/agents/*.agent.md` | `scripts/agent-hook.sh` + `.githooks/` + GitHub Actions CI |
| **OpenCode / Cline / Kiro / Future** | `AGENTS.md`, `.opencode/agents/*.md`, `.agents/skills/` | `scripts/agent-hook.sh` + `--client auto` + `.githooks/` |

## Enforcement Layers

| Layer | Config | What it enforces |
| --- | --- | --- |
| **Universal agent hooks** | `tools/hooks/`, `scripts/agent-hook.sh`, client hook configs | Blocks destructive commands, `--no-verify`, force-push to protected branches, `.env`/`.git/` edits, and hardcoded secrets; prompts on deploys, migrations, branch deletion, new deps, and `checks.json` edits; runs post-edit syntax + file-size checks; injects startup context; guards stopping with `[~]`/`[?]` tasks. |
| **Git hooks** | `.githooks/` (`scripts/install-hooks.sh`) | `pre-commit` (workflow drift, secrets, file-size ratchet, fast linters), `commit-msg` (Conventional Commits), `pre-push` (full suite + coverage gate). |
| **Quality & coverage gates** | `checks.json`, `tools/checks/` | Configurable line-coverage floor (`80%` default), 8,000-token file-size ratchet, secret & DB-credential scanner, and auto-detected stack linters/tests (Python, Node/TS, Go, Rust). |
| **CI & repo hygiene** | `.github/workflows/ci.yml` | Runs workflow check, hook wrapper check, secret scan, file-size audit, stack linters, tests, and coverage gate on every push and PR. |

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
make sync       # Regenerate all client adapters, hook configs, and mirrored skills
make check      # Run workflow check, secret scan, file-size ratchet, linters, tests, and coverage
make test       # Run unit tests directly
make coverage   # Run test coverage gate only
make detect     # Show auto-detected stacks
```

All thresholds, protected branches/files, and allowlists are controlled in `checks.json`. See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md) for contribution and security policies.
