---
name: bootstrap-project
description: >-
  Set up the agent-project-foundation workflow, universal hooks, skills, optional
  domain packs, and quality checks for either a brand-new project or an existing
  repository. Use when starting from this template, creating a new repo from scratch
  with this foundation, or installing this foundation into an existing codebase.
---

# Bootstrap Project

Configure a new or existing repository with the multi-agent workflow, universal hooks, core skills, relevant optional domain packs, Git hooks, and quality gates in one clean pass.

## Workflow

1. **Select optional domain packs** (install ONLY packs that match the application):
   - **`mobile` pack** (`packs/mobile/` → `mobile-ui-ux` skill, 14-section field guide, `Screen-brief.md`, and `Layout-lab.html`): include `--pack mobile` **only** when the project targets iOS, iPadOS, or Android (Swift/SwiftUI/UIKit, Kotlin/Compose, React Native, Expo, Flutter, Capacitor/Ionic).
   - **Non-mobile projects** (web apps, APIs, CLIs, libraries, servers): do **not** pass `--pack mobile`, and pass `--prune-packs` on `init` so `mobile-ui-ux` is never installed and `packs/` is removed cleanly.
2. **Initialize or install**:
   - **Already created from this template**:
     - Mobile app: `python3 tools/workflow.py init --name "<Name>" --goal "<Goal>" --stack "<Stack>" --pack mobile --prune-packs`
     - Non-mobile app: `python3 tools/workflow.py init --name "<Name>" --goal "<Goal>" --stack "<Stack>" --prune-packs`
   - **Brand-new empty directory**: clone `https://github.com/GeorgeCorbin/agent-project-foundation`, remove its `.git` history, run `git init -b main`, then run the matching `init` command above.
   - **Existing repository**: inspect the repo's stack, scripts, CI, and existing agent/hook configs first. Clone `https://github.com/GeorgeCorbin/agent-project-foundation` to a temporary directory outside the repo and run `python3 <temp>/tools/workflow.py install "."` (adding `--pack mobile` or `--pack auto` **only** if it is a mobile app). Preserve existing `.claude/tasks.md` and `.claude/decisions.md`; merge any reported conflicts carefully without losing existing settings, then remove the temporary clone.
3. **Tailor project configuration**:
   - Update `Project notes` in `.claude/CLAUDE.md` with the repo's actual goal, key directories, and build/test commands.
   - Tune `checks.json` (`coverage.pythonSourceDirs`, thresholds, allowlists) for the repo's stack.
   - Enable the matching grouped monthly ecosystem(s) in `.github/dependabot.yml` (copying it from the foundation if adding to an existing repo without one).
   - For new projects, replace the template `README.md` intro with the new product's overview.
4. **Sync adapters & install Git hooks**:
   - Run `python3 tools/workflow.py sync`
   - Run `bash scripts/install-hooks.sh`
5. **Verify baseline**:
   - Run `python3 tools/checks/runner.py --mode full` and report what was set up (including which optional packs were enabled or omitted), any pre-existing oversized files or coverage gaps found, and what checks ran.

## Rules

- Never install `mobile` (or any domain pack) into a project that does not use that domain.
- Keep `.claude/CLAUDE.md`, `.claude/agents/*.md`, `.agents/skills/*/SKILL.md`, and `checks.json` as the single source of truth; regenerate derived adapters with `python3 tools/workflow.py sync`.
- Never overwrite unrelated files or weaken `checks.json` gates without explicit user approval.

## Done

Done when only matching domain packs are installed (and unused `packs/` pruned on new projects), `Project notes`/`checks.json`/`.github/dependabot.yml` match the project, Git hooks are installed, `workflow.py check` passes, and `runner.py --mode full` exits 0.
