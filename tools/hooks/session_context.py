"""Universal SessionStart hook: inject concise project workflow status."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root
from tools.hooks.adapter import (
    SUPPORTED_CLIENTS,
    format_session_start_response,
    normalize_payload,
    read_stdin_payload,
    resolve_repo_hint,
)


def summarize_tasks(repo_root: Path) -> dict[str, int]:
    counts = {"todo": 0, "in_progress": 0, "in_review": 0, "blocked": 0, "done": 0}
    tasks_path = repo_root / ".claude/tasks.md"
    if not tasks_path.is_file():
        return counts
    text = tasks_path.read_text(encoding="utf-8", errors="ignore")
    counts["todo"] = len(re.findall(r"^\s*[-*]\s+\[ \]", text, re.MULTILINE))
    counts["in_progress"] = len(re.findall(r"^\s*[-*]\s+\[~\]", text, re.MULTILINE))
    counts["in_review"] = len(re.findall(r"^\s*[-*]\s+\[\?\]", text, re.MULTILINE))
    counts["blocked"] = len(re.findall(r"^\s*[-*]\s+\[!\]", text, re.MULTILINE))
    counts["done"] = len(re.findall(r"^\s*[-*]\s+\[x\]", text, re.MULTILINE | re.IGNORECASE))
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
    status_line = (
        f"tasks open={active} (in_progress={counts['in_progress']}, "
        f"in_review={counts['in_review']}, blocked={counts['blocked']})."
    )
    parts = [
        f"Workflow active ({repo_root.name}):",
        status_line,
        "Read .claude/decisions.md and .claude/tasks.md before starting.",
    ]
    if (repo_root / ".git").exists() and not hooks_installed(repo_root):
        parts.append("Git hooks not installed yet: run `bash scripts/install-hooks.sh`.")
    return " ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=SUPPORTED_CLIENTS, default="auto")
    args = parser.parse_args(argv)

    payload = read_stdin_payload()
    event = normalize_payload(payload, args.client)
    repo_root = find_repo_root(resolve_repo_hint(event.cwd))
    print(json.dumps(format_session_start_response(build_summary(repo_root), event.client)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
