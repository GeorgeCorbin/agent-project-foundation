"""Generate native hook configuration files for all supported coding agents."""
from __future__ import annotations

import json
import re
from typing import Any

SHARED_SETTINGS_FILES = frozenset(
    {
        ".claude/settings.json",
        ".gemini/settings.json",
        ".codex/config.toml",
    }
)


def _pretty(obj: object) -> str:
    return json.dumps(obj, indent=2) + "\n"


def _is_foundation_hook_group(group: Any) -> bool:
    if not isinstance(group, dict):
        return False
    for handler in group.get("hooks") or []:
        if isinstance(handler, dict) and "tools/hooks/" in str(handler.get("command", "")):
            return True
    return False


def merge_json_hooks_setting(existing_text: str | None, derived_text: str) -> str:
    derived = json.loads(derived_text)
    if not existing_text or not existing_text.strip():
        return _pretty(derived)
    try:
        existing = json.loads(existing_text)
    except json.JSONDecodeError:
        return _pretty(derived)
    if not isinstance(existing, dict):
        return _pretty(derived)

    merged = dict(existing)
    existing_hooks = merged.get("hooks")
    hooks_map: dict[str, Any] = dict(existing_hooks) if isinstance(existing_hooks, dict) else {}
    for event_name, derived_groups in (derived.get("hooks") or {}).items():
        prior_groups = hooks_map.get(event_name)
        preserved = (
            [g for g in prior_groups if not _is_foundation_hook_group(g)]
            if isinstance(prior_groups, list)
            else []
        )
        hooks_map[event_name] = list(derived_groups) + preserved
    merged["hooks"] = hooks_map
    return _pretty(merged)


def merge_codex_config_toml(existing_text: str | None, derived_text: str) -> str:
    if not existing_text or not existing_text.strip():
        return derived_text
    lines = existing_text.splitlines()
    agents_header_idx: int | None = None
    next_section_idx = len(lines)
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped == "[agents]":
            agents_header_idx = idx
        elif agents_header_idx is not None and stripped.startswith("[") and stripped.endswith("]"):
            next_section_idx = idx
            break

    if agents_header_idx is None:
        sep = "" if existing_text.endswith("\n\n") else ("\n" if existing_text.endswith("\n") else "\n\n")
        return existing_text + sep + "[agents]\nmax_threads = 3\n"

    replaced = False
    new_section: list[str] = []
    for line in lines[agents_header_idx + 1 : next_section_idx]:
        if re.match(r"^\s*max_threads\s*=", line):
            if not replaced:
                new_section.append("max_threads = 3")
                replaced = True
        else:
            new_section.append(line)
    if not replaced:
        new_section.insert(0, "max_threads = 3")

    rebuilt = lines[: agents_header_idx + 1] + new_section + lines[next_section_idx:]
    return "\n".join(rebuilt) + "\n"


def merge_shared_setting(rel_path: str, existing_text: str | None, derived_text: str) -> str:
    if rel_path in (".claude/settings.json", ".gemini/settings.json"):
        return merge_json_hooks_setting(existing_text, derived_text)
    if rel_path == ".codex/config.toml":
        return merge_codex_config_toml(existing_text, derived_text)
    return derived_text


def shared_setting_satisfied(rel_path: str, actual_text: str, derived_text: str) -> bool:
    if rel_path in (".claude/settings.json", ".gemini/settings.json"):
        try:
            actual_obj = json.loads(actual_text)
            merged_obj = json.loads(merge_json_hooks_setting(actual_text, derived_text))
        except json.JSONDecodeError:
            return False
        return actual_obj == merged_obj
    if rel_path == ".codex/config.toml":
        return merge_codex_config_toml(actual_text, derived_text) == (
            actual_text if actual_text.endswith("\n") else actual_text + "\n"
        )
    return actual_text == derived_text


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
