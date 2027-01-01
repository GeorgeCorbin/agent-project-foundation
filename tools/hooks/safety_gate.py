"""Universal PreToolUse safety gate across Antigravity, Claude, Codex, Gemini CLI, Cursor, and generic clients."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config
from tools.hooks.adapter import (
    SHELL_TOOLS,
    SUPPORTED_CLIENTS,
    WRITE_TOOLS,
    NormalizedEvent,
    format_pre_tool_response,
    normalize_payload,
    read_stdin_payload,
    resolve_repo_hint,
)

DENY_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Destructive recursive deletion of root, home, or workspace root",
        re.compile(
            r"\brm\b(?=[^\n;|&]*(?:\s-(?:[a-zA-Z]*r[a-zA-Z]*f|[a-zA-Z]*f[a-zA-Z]*r)[a-zA-Z]*"
            r"|\s(?:-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b[^\n;|&]*\s(?:-[a-zA-Z]*f[a-zA-Z]*|--force)\b"
            r"|\s(?:-[a-zA-Z]*f[a-zA-Z]*|--force)\b[^\n;|&]*\s(?:-[a-zA-Z]*r[a-zA-Z]*|--recursive)\b))"
            r"[^\n;|&]*\s(?:/|/\*|~|~/|\$HOME|\.)(?=\s|$|[;|&])"
        ),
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
    r"\bgit\b(?:[^\n]*(?:commit|push)\b[^\n]*(?:--no-verify|\s-n(?:\s|$))|[^\n]*\bcore\.hooksPath\s*=)"
)

FORCE_PUSH_PATTERN = re.compile(r"\bgit\s+push\b[^\n]*(?:--force(?:-with-lease)?|\s-f(?:\s|$))")

INTERACTIVE_HANG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Jest watch mode hangs headless agents; re-run with `CI=1 npx jest --watchAll=false`",
        re.compile(r"\bjest\b[^\n;|&]*\s(?:--watch\b|--watchAll(?!=false)\b)"),
    ),
    (
        "Vitest watch mode hangs headless agents; re-run with `vitest run` (or `CI=1 vitest run`)",
        re.compile(
            r"\bvitest\b[^\n;|&]*\s(?:watch\b|--watch\b)"
            r"|(?:^|[;&|]\s*)(?![^\n;|&]*\bCI=(?:1|true)\b)"
            r"(?:(?:npx|bunx)\s+|pnpm\s+(?:exec\s+)?|yarn\s+)?vitest(?:\s|$)"
            r"(?![^\n;|&]*(?:\brun\b|--run\b|--version\b|-v\b|--help\b|-h\b|\blist\b))"
        ),
    ),
    (
        "File-watcher mode hangs headless agents; run a single pass (e.g. `tsc --noEmit` or `cargo test`)",
        re.compile(r"\b(?:tsc\b[^\n;|&]*\s(?:-w|--watch)\b|cargo\s+watch\b|pytest-watch\b|ptw\b)"),
    ),
    (
        "Interactive Python debugger (`--pdb`/`pdb`) waits on stdin; re-run without `--pdb` and inspect tracebacks",
        re.compile(r"\b(?:pytest\b[^\n;|&]*\s(?:--pdb|--trace)\b|python3?\s+-m\s+pdb\b)"),
    ),
    (
        "Interactive `npm init`/`yarn init` blocks on stdin prompts; re-run with `-y` (e.g. `npm init -y`)",
        re.compile(r"(?:^|[;&|]\s*)(?:npm|yarn)\s+init(?:\s*$|(?=\s*[;&|]))"),
    ),
    (
        "Interactive git mode (`-i`/`-p`) opens an editor or prompt and hangs agents; pass explicit non-interactive flags",
        re.compile(
            r"\bgit\b[^\n;|&]*(?:\brebase\b[^\n;|&]*\s(?:-i|--interactive)\b"
            r"|\b(?:add|checkout|reset|stash)\b[^\n;|&]*\s(?:-p|--patch|-i|--interactive)\b)"
        ),
    ),
    (
        "Bare `git commit` opens `$EDITOR` and hangs agents; pass `-m \"<type>: <summary>\"` (or `--no-edit`)",
        re.compile(
            r"\bgit(?:\s+(?:-[cC]\s+\S+|--[a-z-]+(?:=\S+)?|-[a-zA-Z]+))*\s+commit\b"
            r"(?![^\n;|&]*\s(?:-[a-zA-Z]*m\b|--message(?:=|\b)|-[a-zA-Z]*F\b|--file(?:=|\b)"
            r"|--no-edit\b|-[a-zA-Z]*C\b|--reuse-message(?:=|\b)|--help\b|-h\b|--dry-run\b))"
        ),
    ),
    (
        "Bare REPL invocation waits on stdin forever; pass `-c \"<code>\"` or a script path instead",
        re.compile(r"^\s*(?:python3?|node|irb|ghci)\s*$"),
    ),
)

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
    (
        "Deleting a git branch requires explicit approval",
        re.compile(r"\bgit\s+(?:branch\s+-D\s+|push\b[^\n]*--delete\b)"),
    ),
)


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

    if hooks_cfg.get("blockInteractiveCommands", True):
        for hint, pattern in INTERACTIVE_HANG_PATTERNS:
            if pattern.search(command):
                return ("deny", f"Blocked interactive/watch command: {hint}.")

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

    if (
        base == "checks.json" or "/.githooks/" in f"/{norm}"
    ) and hooks_cfg.get("askOnChecksConfigEdit", True):
        return (
            "ask",
            f"Approval required: editing '{base}' can alter repository quality or hook enforcement.",
        )

    allowlist = list(config.get("secrets", {}).get("allowlistPaths", []))
    is_allowlisted = any(
        norm.endswith(entry.rstrip("/")) or f"/{entry}" in f"/{norm}" for entry in allowlist
    )
    if content and not is_allowlisted:
        from tools.checks.secrets import scan_text

        findings = scan_text(content, norm)
        if findings:
            kinds = ", ".join(sorted({f.kind for f in findings}))
            msg = (
                f"Blocked: possible secret detected ({kinds}) in write to '{base}'. "
                "Use environment variables instead of hardcoded credentials."
            )
            return ("deny", msg)
    return ("allow", "")


def evaluate_payload(
    payload: dict[str, Any],
    requested_client: str,
    repo_root: Path,
    event: NormalizedEvent | None = None,
) -> tuple[str, str, str]:
    config = load_config(repo_root)
    resolved_event = event if event is not None else normalize_payload(payload, requested_client)
    lowered = resolved_event.tool_name.lower()

    if lowered in SHELL_TOOLS or (not lowered and resolved_event.command):
        decision, reason = evaluate_command(resolved_event.command, config)
        return decision, reason, resolved_event.client

    if lowered in WRITE_TOOLS or (not lowered and resolved_event.file_path):
        decision, reason = evaluate_file_write(
            resolved_event.file_path, resolved_event.content, config
        )
        return decision, reason, resolved_event.client

    return "allow", "", resolved_event.client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=SUPPORTED_CLIENTS, default="auto")
    args = parser.parse_args(argv)

    payload = read_stdin_payload()
    event = normalize_payload(payload, args.client)
    repo_root = find_repo_root(resolve_repo_hint(event.cwd))
    decision, reason, resolved_client = evaluate_payload(
        payload, args.client, repo_root, event=event
    )
    output, code, err_msg = format_pre_tool_response(decision, reason, resolved_client)
    print(json.dumps(output))
    if err_msg:
        print(err_msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
