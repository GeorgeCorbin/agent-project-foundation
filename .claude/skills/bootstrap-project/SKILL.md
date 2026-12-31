---
name: bootstrap-project
description: >-
  Initialize a brand-new repository created from the agent-project-foundation template.
  Use on the first session of a new project to personalize project notes, configure
  checks.json thresholds, install Git hooks, sync multi-client adapters, and verify
  a green baseline.
---

# Bootstrap New Project

Configure a freshly created repository from this template in one clean pass.

## Workflow

1. Confirm with the user (or read from the prompt):
   - Project name and one-line product goal
   - Primary tech stack (Node/TS, Python, Go, Rust, or multi-stack)
   - Any non-default thresholds for `checks.json` (e.g., coverage %, file-size budget)
2. Run the project initializer:
   `python3 tools/workflow.py init --name "<Project Name>" --goal "<Goal>" --stack "<Stack>"`
3. Update `checks.json` (`coverage.pythonSourceDirs` if adding a Python package like `src/`, or `stacks.override` if needed), uncomment the matching grouped ecosystem in `.github/dependabot.yml`, and update `README.md` for the new product.
4. Install Git hooks across checkouts/worktrees:
   `bash scripts/install-hooks.sh`
5. Verify everything is green:
   `python3 tools/checks/runner.py --mode full`

## Rules

- Keep `.claude/CLAUDE.md` and `.claude/agents/*.md` as the single source of truth; always regenerate derived adapters with `python3 tools/workflow.py sync`.
- Never delete `.githooks/` or weaken `checks.json` gates during bootstrap unless explicitly approved.

## Done

Done when `Project notes` reflect the new project, Git hooks are installed, `workflow.py check` passes, and `runner.py --mode full` exits 0.
