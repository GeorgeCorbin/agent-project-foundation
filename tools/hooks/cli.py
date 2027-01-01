#!/usr/bin/env python3
"""Universal CLI entry point for any agent (Devin, OpenCode, Cline, future tools) to run hook gates."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config  # noqa: E402
from tools.hooks.post_edit_check import inspect_edited_file  # noqa: E402
from tools.hooks.safety_gate import evaluate_command, evaluate_file_write  # noqa: E402
from tools.hooks.session_context import build_summary  # noqa: E402
from tools.hooks.stop_gate import evaluate_stop  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    sub = parser.add_subparsers(dest="event", required=True)

    p_cmd = sub.add_parser("pre-command", help="Evaluate a shell command against safety rules")
    p_cmd.add_argument("command", help="Command string to validate")

    p_write = sub.add_parser("pre-write", help="Evaluate a file path + optional content before writing")
    p_write.add_argument("path", help="Target file path")
    p_write.add_argument("--content-file", type=Path, default=None, help="Optional file containing new content")

    p_post = sub.add_parser("post-edit", help="Run fast syntax and file-size checks on an edited file")
    p_post.add_argument("path", help="Edited file path")

    sub.add_parser("session-start", help="Print compact task and hook status for session startup")
    sub.add_parser("stop", help="Check whether in-progress or unreviewed tasks remain open")

    args = parser.parse_args(argv)
    repo_root = find_repo_root(args.repo)
    cfg = load_config(repo_root)

    if args.event == "pre-command":
        decision, reason = evaluate_command(args.command, cfg)
        print(json.dumps({"decision": decision, "reason": reason}))
        return 0 if decision == "allow" else (2 if decision == "deny" else 3)

    if args.event == "pre-write":
        content = args.content_file.read_text(encoding="utf-8") if args.content_file else ""
        decision, reason = evaluate_file_write(args.path, content, cfg)
        print(json.dumps({"decision": decision, "reason": reason}))
        return 0 if decision == "allow" else (2 if decision == "deny" else 3)

    if args.event == "post-edit":
        warnings = inspect_edited_file(repo_root, args.path)
        print(json.dumps({"ok": not warnings, "warnings": warnings}))
        return 1 if warnings else 0

    if args.event == "session-start":
        print(build_summary(repo_root))
        return 0

    if args.event == "stop":
        should_continue, reason, _ = evaluate_stop({}, "generic", repo_root)
        print(json.dumps({"openTasks": should_continue, "reason": reason}))
        return 1 if should_continue else 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
