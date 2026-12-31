#!/usr/bin/env python3
"""Stop hook: gently guard against stopping with unreviewed or in-progress tasks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root
from tools.hooks.session_context import summarize_tasks


def evaluate_stop(payload: dict[str, Any], client: str, repo_root: Path) -> tuple[bool, str]:
    if client == "antigravity":
        if payload.get("continuationActive"):
            return False, ""
        reason = str(payload.get("terminationReason", "NO_TOOL_CALL"))
        if reason != "NO_TOOL_CALL":
            return False, ""
    else:
        if payload.get("stop_hook_active"):
            return False, ""

    counts = summarize_tasks(repo_root)
    if counts["in_progress"] > 0 or counts["in_review"] > 0:
        return (
            True,
            f".claude/tasks.md still has {counts['in_progress']} in-progress ([~]) and "
            f"{counts['in_review']} in-review ([?]) task(s). Finish or hand them off "
            "explicitly and update .claude/tasks.md before finishing.",
        )
    return False, ""


def format_output(should_continue: bool, reason: str, client: str) -> dict[str, Any]:
    if not should_continue:
        return {}
    if client == "antigravity":
        return {"decision": "continue", "reason": reason}
    return {"decision": "block", "reason": reason}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=("antigravity", "claude"), required=True)
    args = parser.parse_args(argv)

    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    cwd_hint = payload.get("cwd") or (payload.get("workspacePaths") or [None])[0]
    repo_root = find_repo_root(Path(cwd_hint) if cwd_hint else None)
    should_continue, reason = evaluate_stop(payload, args.client, repo_root)
    print(json.dumps(format_output(should_continue, reason, args.client)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
