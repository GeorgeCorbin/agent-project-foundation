# Agent Project Foundation

A reusable, language-agnostic project template and multi-client agent workflow with universal lifecycle hooks, curated engineering skills, Git hooks, test coverage gates, and CI.

## Principles

- **Single source of truth**: Edit `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, and `checks.json`. Run `python3 tools/workflow.py sync` to regenerate every client adapter, hook config, and mirrored skill with zero drift.
- **Universal enforcement over prompt hopes**: One shared Python hook engine (`tools/hooks/`) powers native lifecycle hooks for Antigravity, Claude Code, Codex, Gemini CLI, and Cursor, plus a universal CLI wrapper (`scripts/agent-hook.sh`) and `.devin.md` playbook for Devin, OpenCode, Cline, Kiro, and future agents — backed universally by Git hooks (`.githooks/`) and GitHub Actions CI.
- **4 core subagents & independent review**: The main session plans, coordinates, and handles tiny direct edits (`<= 30 lines`, `1–2 files`). **researcher** investigates read-only (no shell), **debugger** reproduces bugs and isolates root causes (shell, no file-edit tools), **builder** implements bounded `Owned files`, and a separate **reviewer** independently verifies (max 2 Builder↔Reviewer rounds).
- **Zero-dependency core**: Workflow sync, hooks, secret scanning, file-size ratchet, and Python coverage run on Python 3.9+ stdlib alone, while auto-detecting Node/TS, Python, Go, and Rust toolchains when present.

## Quick Start

### 1. Start a new project

Write your normal prompt describing what you want to build, then **tack this onto the end** (works whether you clicked **Use this template** first or are starting in an empty folder):

```text
Set up this project using the foundation at https://github.com/GeorgeCorbin/agent-project-foundation (or initialize it in place if already created from that template). Read its AGENTS.md and follow .agents/skills/bootstrap-project/SKILL.md to configure the workflow, hooks, skills, checks, and Dependabot for the project above before building.
```

Or run it manually from a template clone:

```sh
# Non-mobile app (omits mobile skills and prunes packs/):
python3 tools/workflow.py init --name "My App" --goal "One-line product goal" --prune-packs
# Mobile app (iOS / iPadOS / Android — enables mobile-ui-ux skill + toolkit, then prunes packs/):
python3 tools/workflow.py init --name "My Mobile App" --goal "One-line product goal" --pack mobile --prune-packs
make setup
```

`make setup` installs worktree-safe Git hooks (`core.hooksPath = .githooks`), syncs all client adapters and skills, and runs the full check and coverage suite.

### 2. Add to an existing repository

Open your existing repo and **tack this onto the end of your prompt**:

```text
Add the agent workflow, universal hooks, skills, and code checks from https://github.com/GeorgeCorbin/agent-project-foundation to this repository. Follow the existing-repository steps in its .agents/skills/bootstrap-project/SKILL.md and AGENTS.md without overwriting existing configs or logs, then verify the checks pass.
```

Or run it manually from a clone of this repo:

```sh
# Non-mobile repo (default — does NOT install mobile skills):
python3 tools/workflow.py install "/path/to/your-repo"
# Mobile repo (or pass --pack auto to auto-detect iOS/Android/Expo/RN/Flutter):
python3 tools/workflow.py install "/path/to/your-mobile-repo" --pack mobile
cd "/path/to/your-repo" && bash scripts/install-hooks.sh
```

Existing `.claude/tasks.md` and `.claude/decisions.md` logs are preserved; differing files fail safely unless `--force` is passed.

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

## Core Subagents & Autonomy Ladder

Canonical briefs live in `.claude/agents/*.md` and sync to every client with the shared `# Project guidance` block embedded (omitting `# Orchestrator Manager Rules` to keep subagent context lean):

| Role | Access | Responsibility |
| --- | --- | --- |
| **`researcher`** | Read-only, no shell (fast/light model) | Broad lookups, log/config tracing, convention checks (`<= 150 words`). |
| **`debugger`** | Read + shell, no file-edit tools | Reproduce failing tests/bugs, test up to 3 hypotheses, return root cause + fix seam (`<= 150 words`). |
| **`builder`** | Read + write + shell | Bounded implementation within `Owned files`; run `--mode changed` inner loop (`<= 150 words`). |
| **`reviewer`** | Read + shell, no file-edit tools | Independent diff review + targeted checks; `PASS`, `SEND BACK`, or `BLOCKED` (`<= 150 words`, max 2 rounds). |

The manager follows a **3-tier Autonomy Ladder** tracked in `.claude/decisions.md`:

- **Tier 1 — Resolve autonomously (two-way doors, default)**: Resolve reversible engineering choices (layout, internal APIs, error format, test strategy, task splitting) after checking `decisions.md`, `specs/`, and repo conventions; log 1 line under `## Autonomous calls`.
- **Tier 2 — Defer & batch product ambiguities**: Keep unrelated work moving; batch product/UX questions into one concise ask with a recommended default under `## Asks`.
- **Tier 3 — Always ask (one-way doors only)**: Deleting files/data/branches, new external dependencies, live DB schema/migrations, prod deploys, paid APIs, lowering `checks.json` thresholds, or unclear goals. Standing rules may be proposed after 2 consistent approvals (never for Tier 3).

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
- `bootstrap-project` — First-session onboarding for new or existing repos (automatically selects or skips optional domain packs).

## Optional Domain Packs (`packs/`)

Domain-specific skills and specs live in [`packs/`](packs/README.md) so **non-matching projects never load or install them** (zero wasted context tokens):

- **`mobile`** (`packs/mobile/skills/mobile-ui-ux/`) — Complete iOS, iPadOS, and Android UI/UX skill + toolkit:
  - `SKILL.md` — Progressive-disclosure design, implementation, and review workflow.
  - `references/Mobile-UI-UX.md` — 14-section mobile design specification & acceptance checklist.
  - `assets/Screen-brief.md` — Reusable screen planning template (copy into `specs/<feature>/`).
  - `assets/Layout-lab.html` — Offline interactive browser layout & reflow lab.
  - `agents/openai.yaml` — OpenAI/Codex Agent Skills metadata.

Manage packs anytime with `python3 tools/workflow.py pack list`, `pack enable mobile`, or `pack disable mobile`.

## Common Commands

```sh
make setup      # Install git hooks, sync adapters/skills, and run full checks
make sync       # Regenerate all client adapters, hook configs, and mirrored skills
make check-changed  # Fast inner-loop checks for changed files (`runner.py --mode changed`)
make check          # Final gate: workflow check, secrets, file-size ratchet, linters, tests, coverage (`--mode full`)
make test       # Run unit tests directly
make coverage   # Run test coverage gate only
make detect     # Show auto-detected stacks
```

All thresholds, protected branches/files, and allowlists are controlled in `checks.json`. See [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md) for contribution and security policies.
