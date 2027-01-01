#!/usr/bin/env python3
"""Universal Stop hook: guard against stopping with unreviewed or in-progress tasks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root  # noqa: E402
from tools.hooks.adapter import (  # noqa: E402
    SUPPORTED_CLIENTS,
    format_stop_response,
    normalize_payload,
    read_stdin_payload,
    resolve_repo_hint,
)
from tools.hooks.session_context import summarize_tasks  # noqa: E402


def evaluate_stop(payload: dict[str, Any], requested_client: str, repo_root: Path) -> tuple[bool, str, str]:
    event = normalize_payload(payload, requested_client)
    if event.continuation_active or event.is_subagent or not event.fully_idle:
        return False, "", event.client
    if event.stop_status not in ("", "completed"):
        return False, "", event.client
    if event.client == "antigravity" and event.termination_reason != "NO_TOOL_CALL":
        return False, "", event.client
    if event.last_message.rstrip().endswith("?"):
        return False, "", event.client

    counts = summarize_tasks(repo_root)
    if counts["in_progress"] > 0 or counts["in_review"] > 0:
        return (
            True,
            f".claude/tasks.md still has {counts['in_progress']} in-progress ([~]) and "
            f"{counts['in_review']} in-review ([?]) task(s). Finish or hand them off "
            "explicitly and update .claude/tasks.md before finishing.",
            event.client,
        )
    return False, "", event.client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=SUPPORTED_CLIENTS, default="auto")
    args = parser.parse_args(argv)

    payload = read_stdin_payload()
    event = normalize_payload(payload, args.client)
    repo_root = find_repo_root(resolve_repo_hint(event.cwd))
    should_continue, reason, resolved_client = evaluate_stop(payload, args.client, repo_root)
    output, code, err_msg = format_stop_response(should_continue, reason, resolved_client)
    print(json.dumps(output))
    if err_msg:
        print(err_msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
