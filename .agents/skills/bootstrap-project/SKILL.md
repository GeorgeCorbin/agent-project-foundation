---
name: bootstrap-project
description: >-
  Set up the agent-project-foundation workflow, universal hooks, skills, and quality
  checks for either a brand-new project or an existing repository. Use when starting
  from this template, creating a new repo from scratch with this foundation, or
  installing this foundation into an existing codebase.
---

# Bootstrap Project

Configure a new or existing repository with the multi-agent workflow, universal hooks, skills, Git hooks, and quality gates in one clean pass.

## Workflow

1. **Determine the mode** (new project vs. existing repository):
   - **Already created from this template**: run `python3 tools/workflow.py init --name "<Name>" --goal "<Goal>" --stack "<Stack>"` using the user's description (ask only if critical details are missing).
   - **Brand-new empty directory**: clone `https://github.com/GeorgeCorbin/agent-project-foundation` (removing its `.git` history and running `git init -b main`), then run `python3 tools/workflow.py init --name "<Name>" --goal "<Goal>" --stack "<Stack>"`.
   - **Existing repository**: inspect the repo's stack, scripts, CI, and existing agent/hook configs first. Clone `https://github.com/GeorgeCorbin/agent-project-foundation` to a temporary directory outside the repo and run `python3 <temp>/tools/workflow.py install "."`. Preserve existing `.claude/tasks.md` and `.claude/decisions.md`; merge any reported conflicts by hand without losing existing settings, then delete the temporary clone.
2. **Tailor project configuration**:
   - Update `Project notes` in `.claude/CLAUDE.md` with the repo's actual goal, key directories, and build/test commands.
   - Tune `checks.json` (`coverage.pythonSourceDirs`, thresholds, allowlists) for the repo's stack.
   - Enable the matching grouped monthly ecosystem(s) in `.github/dependabot.yml` (copying it from the foundation if adding to an existing repo without one).
   - For new projects, replace the template `README.md` intro with the new product's overview.
3. **Sync adapters & install Git hooks**:
   - Run `python3 tools/workflow.py sync`
   - Run `bash scripts/install-hooks.sh`
4. **Verify baseline**:
   - Run `python3 tools/checks/runner.py --mode full` and report what was set up, any pre-existing oversized files or coverage gaps found, and what checks ran.

## Rules

- Keep `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, and `checks.json` as the single source of truth; regenerate derived adapters with `python3 tools/workflow.py sync`.
- Never overwrite unrelated files or weaken `checks.json` gates without explicit user approval.

## Done

Done when `Project notes`, `checks.json`, and `.github/dependabot.yml` match the project, Git hooks are installed, `workflow.py check` passes, and `runner.py --mode full` exits 0 (or any pre-existing gaps in an existing repo are explicitly reported).
