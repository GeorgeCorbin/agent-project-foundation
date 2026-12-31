#!/usr/bin/env python3
"""SessionStart hook: inject concise project workflow status."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root


def summarize_tasks(repo_root: Path) -> dict[str, int]:
    counts = {"todo": 0, "in_progress": 0, "in_review": 0, "blocked": 0, "done": 0}
    tasks_path = repo_root / ".claude/tasks.md"
    if not tasks_path.is_file():
        return counts
    text = tasks_path.read_text(encoding="utf-8", errors="ignore")
    counts["todo"] = len(re.findall(r"^\s*[-*]\s+\[ \]", text, re.M))
    counts["in_progress"] = len(re.findall(r"^\s*[-*]\s+\[~\]", text, re.M))
    counts["in_review"] = len(re.findall(r"^\s*[-*]\s+\[\?\]", text, re.M))
    counts["blocked"] = len(re.findall(r"^\s*[-*]\s+\[!\]", text, re.M))
    counts["done"] = len(re.findall(r"^\s*[-*]\s+\[x\]", text, re.M | re.I))
    return counts


def hooks_installed(repo_root: Path) -> bool:
    result = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and ".githooks" in result.stdout.strip()


def build_summary(repo_root: Path) -> str:
    counts = summarize_tasks(repo_root)
    active = counts["todo"] + counts["in_progress"] + counts["in_review"] + counts["blocked"]
    parts = [
        f"Workflow active ({repo_root.name}):",
        f"tasks open={active} (in_progress={counts['in_progress']}, "
        f"in_review={counts['in_review']}, blocked={counts['blocked']}).",
        "Read .claude/decisions.md and .claude/tasks.md before starting.",
    ]
    if (repo_root / ".git").exists() and not hooks_installed(repo_root):
        parts.append("Git hooks not installed yet: run `bash scripts/install-hooks.sh`.")
    return " ".join(parts)


def format_output(summary: str, client: str) -> dict[str, Any]:
    if client == "antigravity":
        return {"injectSteps": [{"systemMessage": {"systemMessage": summary}}]}
    return {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": summary,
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
    print(json.dumps(format_output(build_summary(repo_root), args.client)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
