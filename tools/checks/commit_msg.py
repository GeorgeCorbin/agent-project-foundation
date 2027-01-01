#!/usr/bin/env python3
"""Validate commit messages against Conventional Commits rules in checks.json."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config  # noqa: E402

MERGE_PREFIXES = ("Merge ", "Revert ", "fixup! ", "squash! ")


def validate_commit_message(message: str, repo_root: Path | None = None) -> tuple[bool, str]:
    cfg = load_config(repo_root).get("commits", {})
    if not cfg.get("enforceConventional", True):
        return True, "Commit message check disabled in checks.json."

    lines = [line for line in message.splitlines() if not line.startswith("#")]
    if not lines or not lines[0].strip():
        return False, "Commit message cannot be empty."

    subject = lines[0].strip()
    if subject.startswith(MERGE_PREFIXES):
        return True, "Merge/revert commit allowed."

    allowed = cfg.get(
        "allowedTypes",
        ["feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert"],
    )
    types_regex = "|".join(re.escape(t) for t in allowed)
    pattern = re.compile(rf"^({types_regex})(\([a-zA-Z0-9_./-]+\))?(!)?:\s+\S.+$")
    if not pattern.match(subject):
        return (
            False,
            f"Invalid commit subject: '{subject}'.\n"
            f"Expected Conventional Commit format: <type>[optional (scope)]: <description>\n"
            f"Allowed types: {', '.join(allowed)}\n"
            f"Example: feat(auth): add token refresh retry",
        )
    if len(subject) > 100:
        return False, f"Commit subject too long ({len(subject)} > 100 chars)."
    return True, "Valid Conventional Commit."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message_file", type=Path, help="Path to git commit message file")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    args = parser.parse_args(argv)

    repo_root = find_repo_root(args.repo)
    text = args.message_file.read_text(encoding="utf-8")
    ok, reason = validate_commit_message(text, repo_root)
    if not ok:
        print(reason, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
