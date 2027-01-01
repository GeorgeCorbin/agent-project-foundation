"""Generate native hook configuration files for all supported coding agents."""
from __future__ import annotations

import json


def _pretty(obj: object) -> str:
    return json.dumps(obj, indent=2) + "\n"


def derive_hook_configs() -> dict[str, str]:
    """Return all client hook config files pointing at the shared tools/hooks/ engine."""
    root_expr = '$(git rev-parse --show-toplevel 2>/dev/null || pwd)'
    antigravity = {
        "safety-gate": {
            "PreToolUse": [
                {
                    "matcher": "run_command|write_file|edit_file",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ../tools/hooks/safety_gate.py --client antigravity",
                            "timeout": 10,
                        }
                    ],
                }
            ]
        },
        "post-edit-check": {
            "PostToolUse": [
                {
                    "matcher": "write_file|edit_file",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ../tools/hooks/post_edit_check.py --client antigravity",
                            "timeout": 10,
                        }
                    ],
                }
            ]
        },
        "session-context": {
            "SessionStart": [
                {
                    "type": "command",
                    "command": "python3 ../tools/hooks/session_context.py --client antigravity",
                    "timeout": 10,
                }
            ]
        },
        "stop-gate": {
            "Stop": [
                {
                    "type": "command",
                    "command": "python3 ../tools/hooks/stop_gate.py --client antigravity",
                    "timeout": 10,
                }
            ]
        },
    }

    claude = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|Write|Edit|MultiEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "${CLAUDE_PROJECT_DIR:-.}/tools/hooks/safety_gate.py" --client claude',
                            "timeout": 10,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "Write|Edit|MultiEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "${CLAUDE_PROJECT_DIR:-.}/tools/hooks/post_edit_check.py" --client claude',
                            "timeout": 10,
                        }
                    ],
                }
            ],
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "${CLAUDE_PROJECT_DIR:-.}/tools/hooks/session_context.py" --client claude',
                            "timeout": 10,
                        }
                    ]
                }
            ],
            "Stop": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": 'python3 "${CLAUDE_PROJECT_DIR:-.}/tools/hooks/stop_gate.py" --client claude',
                            "timeout": 10,
                        }
                    ]
                }
            ],
        }
    }

    codex = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|Edit|Write|apply_patch",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python3 "{root_expr}/tools/hooks/safety_gate.py" --client codex',
                            "timeout": 10,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "Edit|Write|apply_patch",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f'python3 "{root_expr}/tools/hooks/post_edit_check.py" --client codex',
                            "timeout": 10,
                        }
                    ],
                }
            ],
        }
    }

    gemini = {
        "hooks": {
            "BeforeTool": [
                {
                    "matcher": "run_shell_command|write_file|replace",
                    "sequential": True,
                    "hooks": [
                        {
                            "name": "safety-gate",
                            "type": "command",
                            "command": f'python3 "{root_expr}/tools/hooks/safety_gate.py" --client gemini',
                            "timeout": 10000,
                        }
                    ],
                }
            ],
            "AfterTool": [
                {
                    "matcher": "write_file|replace",
                    "hooks": [
                        {
                            "name": "post-edit-check",
                            "type": "command",
                            "command": f'python3 "{root_expr}/tools/hooks/post_edit_check.py" --client gemini',
                            "timeout": 10000,
                        }
                    ],
                }
            ],
            "SessionStart": [
                {
                    "hooks": [
                        {
                            "name": "session-context",
                            "type": "command",
                            "command": f'python3 "{root_expr}/tools/hooks/session_context.py" --client gemini',
                            "timeout": 10000,
                        }
                    ]
                }
            ],
        }
    }

    cursor = {
        "version": 1,
        "hooks": {
            "beforeShellExecution": [
                {
                    "command": f'python3 "{root_expr}/tools/hooks/safety_gate.py" --client cursor',
                    "failClosed": True,
                }
            ],
            "afterFileEdit": [
                {
                    "command": f'python3 "{root_expr}/tools/hooks/post_edit_check.py" --client cursor',
                }
            ],
            "stop": [
                {
                    "command": f'python3 "{root_expr}/tools/hooks/stop_gate.py" --client cursor',
                }
            ],
        },
    }

    devin_playbook = """# Devin Repository Playbook

Read `AGENTS.md`, `checks.json`, `.claude/decisions.md`, and `.claude/tasks.md` first.
Follow the skills under `.agents/skills/*/SKILL.md` for specs, reviews, testing, refactoring, security, and shipping.

## Environment Setup

1. Install worktree-safe Git hooks (enforces workflow sync, secret scan, file-size ratchet, Conventional Commits, and coverage):
   ```sh
   bash scripts/install-hooks.sh
   ```
2. Copy `.env.example` to `.env` locally only if needed for local development; never commit `.env` or real secrets.
3. Verify the baseline passes:
   ```sh
   python3 tools/checks/runner.py --mode full
   ```

## Universal Hook Gates

Before risky shell commands, after editing files, and before finishing a task, use the universal hook wrapper:

```sh
scripts/agent-hook.sh session-start
scripts/agent-hook.sh pre-command "<command>"
scripts/agent-hook.sh post-edit <path/to/file>
scripts/agent-hook.sh stop
```

## Completion Gate

- Never bypass Git hooks (`--no-verify`).
- Run `python3 tools/checks/runner.py --mode full` before opening a PR.
- If an independent review did not run in a separate session, mark independent review as pending in the PR summary and `.claude/tasks.md`.
"""

    return {
        ".agents/hooks.json": _pretty(antigravity),
        ".claude/settings.json": _pretty(claude),
        ".codex/hooks.json": _pretty(codex),
        ".gemini/settings.json": _pretty(gemini),
        ".cursor/hooks.json": _pretty(cursor),
        ".devin.md": devin_playbook,
    }
