#!/usr/bin/env python3
"""PreToolUse safety gate for Antigravity and Claude Code."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config
from tools.checks.secrets import scan_text

DENY_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Destructive recursive deletion of root, home, or workspace root",
        re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(?:/\s*$|/\*|~|\.\s*$)"),
    ),
    (
        "Hard reset discards uncommitted work",
        re.compile(r"\bgit\s+reset\s+--hard\b"),
    ),
    (
        "git clean -fdx permanently deletes untracked and ignored files",
        re.compile(r"\bgit\s+clean\s+-[a-zA-Z]*f[a-zA-Z]*[dx]"),
    ),
    (
        "Piping remote script directly into a shell",
        re.compile(r"\b(?:curl|wget)\b[^|]*\|\s*(?:ba|z|da)?sh\b"),
    ),
    (
        "Destructive SQL DROP statement",
        re.compile(r"(?i)\bDROP\s+(?:DATABASE|SCHEMA|TABLE)\b"),
    ),
)

NO_VERIFY_PATTERN = re.compile(
    r"\bgit\s+(?:commit|push)\b[^\n]*(?:--no-verify|\s-n(?:\s|$))"
)

FORCE_PUSH_PATTERN = re.compile(r"\bgit\s+push\b[^\n]*(?:--force(?:-with-lease)?|\s-f(?:\s|$))")

ASK_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Production deployment or package publish requires explicit approval",
        re.compile(
            r"\b(?:wrangler\s+deploy|vercel\s+--prod|fly\s+deploy|terraform\s+apply|"
            r"kubectl\s+apply|npm\s+publish|twine\s+upload|cargo\s+publish|gh\s+release\s+create)\b"
        ),
    ),
    (
        "Database migration requires explicit approval",
        re.compile(
            r"\b(?:prisma\s+migrate|alembic\s+upgrade|drizzle-kit\s+push|"
            r"rails\s+db:migrate|django-admin\s+migrate|manage\.py\s+migrate)\b"
        ),
    ),
    (
        "Adding a new dependency requires explicit approval",
        re.compile(
            r"\b(?:npm\s+(?:install|i|add)\s+[^-\s]|pnpm\s+add\s+[^-\s]|yarn\s+add\s+[^-\s]|"
            r"pip3?\s+install\s+[^-\s]|uv\s+add\s+[^-\s]|cargo\s+add\s+[^-\s]|go\s+get\s+[^-\s])"
        ),
    ),
)


def extract_tool_info(payload: dict[str, Any], client: str) -> tuple[str, dict[str, Any]]:
    if client == "antigravity":
        tc = payload.get("toolCall") or {}
        return str(tc.get("name", "")), dict(tc.get("args") or {})
    return str(payload.get("tool_name", "")), dict(payload.get("tool_input") or {})


def evaluate_command(command: str, config: dict[str, Any]) -> tuple[str, str]:
    hooks_cfg = config.get("hooks", {})
    if hooks_cfg.get("blockNoVerify", True) and NO_VERIFY_PATTERN.search(command):
        return (
            "deny",
            "Blocked: bypassing Git hooks with --no-verify/-n is forbidden by repository policy.",
        )

    protected_branches = hooks_cfg.get("protectedBranches", ["main", "master"])
    if FORCE_PUSH_PATTERN.search(command):
        for branch in protected_branches:
            if re.search(rf"\b{re.escape(branch)}\b", command):
                return (
                    "deny",
                    f"Blocked: force-pushing to protected branch '{branch}' is forbidden.",
                )
        return ("ask", "Force-push rewrites remote history. Confirm before proceeding.")

    for reason, pattern in DENY_COMMAND_PATTERNS:
        if pattern.search(command):
            return ("deny", f"Blocked by safety gate: {reason}.")

    for reason, pattern in ASK_COMMAND_PATTERNS:
        if pattern.search(command):
            return ("ask", f"Approval required: {reason}.")

    return ("allow", "")


def evaluate_file_write(
    file_path: str, content: str, config: dict[str, Any]
) -> tuple[str, str]:
    norm = file_path.replace("\\", "/")
    base = Path(norm).name
    hooks_cfg = config.get("hooks", {})
    protected = set(hooks_cfg.get("protectedFiles", []))
    if base in protected or norm.endswith("/.git/config") or "/.git/hooks/" in norm:
        return (
            "deny",
            f"Blocked: writing to protected file '{base}' is not allowed without manual edit.",
        )

    allowlist = list(config.get("secrets", {}).get("allowlistPaths", []))
    is_allowlisted = any(
        norm.endswith(entry.rstrip("/")) or f"/{entry}" in f"/{norm}" for entry in allowlist
    )
    if content and not is_allowlisted:
        findings = scan_text(content, norm)
        if findings:
            kinds = ", ".join(sorted({f.kind for f in findings}))
            return (
                "deny",
                f"Blocked: possible secret detected ({kinds}) in write to '{base}'. "
                "Use environment variables instead of hardcoded credentials.",
            )
    return ("allow", "")


def evaluate_payload(payload: dict[str, Any], client: str, repo_root: Path) -> tuple[str, str]:
    config = load_config(repo_root)
    tool_name, args = extract_tool_info(payload, client)
    lowered = tool_name.lower()

    if lowered in ("run_command", "bash"):
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        return evaluate_command(cmd, config)

    if lowered in ("write_file", "edit_file", "write", "edit", "multiedit"):
        path = str(args.get("Path") or args.get("file_path") or args.get("path") or "")
        content_parts = [
            str(args.get("Content") or ""),
            str(args.get("Replacement") or ""),
            str(args.get("content") or ""),
            str(args.get("new_string") or ""),
        ]
        for edit in args.get("Edits") or args.get("edits") or []:
            if isinstance(edit, dict):
                content_parts.append(str(edit.get("Replacement") or edit.get("new_string") or ""))
        return evaluate_file_write(path, "\n".join(content_parts), config)

    return ("allow", "")


def format_output(decision: str, reason: str, client: str) -> dict[str, Any]:
    if client == "antigravity":
        if decision == "allow":
            return {"decision": "allow"}
        return {"decision": decision, "reason": reason}
    if decision == "allow":
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=("antigravity", "claude"), required=True)
    args = parser.parse_args(argv)

    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    cwd_hint = payload.get("cwd") or (payload.get("workspacePaths") or [None])[0]
    repo_root = find_repo_root(Path(cwd_hint) if cwd_hint else None)
    decision, reason = evaluate_payload(payload, args.client, repo_root)
    print(json.dumps(format_output(decision, reason, args.client)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
