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

_OPEN_TASK_RE = re.compile(r"^\s*[-*]\s+(\[[ ~?!]\])\s*(.*)$")
_BULLET_PREFIX_RE = re.compile(r"^(?:[-*]|\d+[.)])\s+")
_MAX_INLINED_ITEM_CHARS = 100


def _clip(text: str, max_len: int = _MAX_INLINED_ITEM_CHARS) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_len:
        return collapsed
    return collapsed[: max_len - 3].rstrip() + "..."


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


def extract_open_tasks(repo_root: Path, limit: int = 10) -> tuple[list[str], int]:
    """Return up to `limit` trimmed open task lines and the total open count."""
    tasks_path = repo_root / ".claude/tasks.md"
    if not tasks_path.is_file():
        return [], 0
    text = tasks_path.read_text(encoding="utf-8", errors="ignore")
    items: list[str] = []
    total = 0
    cap = max(limit, 0)
    for line in text.splitlines():
        match = _OPEN_TASK_RE.match(line)
        if not match:
            continue
        total += 1
        if len(items) < cap:
            marker = match.group(1)
            desc = " ".join(match.group(2).split())
            raw = f"{marker} {desc}" if desc else marker
            items.append(_clip(raw))
    return items, total


def extract_standing_rules(repo_root: Path, limit: int = 8) -> tuple[list[str], int]:
    """Return up to `limit` standing rules from .claude/decisions.md and total count."""
    decisions_path = repo_root / ".claude/decisions.md"
    if not decisions_path.is_file():
        return [], 0
    text = decisions_path.read_text(encoding="utf-8", errors="ignore")
    items: list[str] = []
    total = 0
    cap = max(limit, 0)
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if not in_section:
            if stripped.lower() == "## approved standing rules":
                in_section = True
            continue
        if stripped.startswith("## "):
            break
        if not stripped or stripped.startswith("#"):
            continue
        cleaned = _BULLET_PREFIX_RE.sub("", stripped).strip()
        if not cleaned or cleaned.lower() == "(none yet)":
            continue
        total += 1
        if len(items) < cap:
            items.append(_clip(cleaned))
    return items, total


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
    rules, total_rules = extract_standing_rules(repo_root)

    if active == 0 and total_rules == 0:
        empty_msg = (
            f"Workflow active ({repo_root.name}): tasks open=0, standing_rules=0 "
            "(logs empty — skip reading .claude/tasks.md and .claude/decisions.md)."
        )
        parts = [empty_msg]
    else:
        status_line = (
            f"tasks open={active} (in_progress={counts['in_progress']}, "
            f"in_review={counts['in_review']}, blocked={counts['blocked']})."
        )
        parts = [f"Workflow active ({repo_root.name}):", status_line]
        if active > 0:
            open_tasks, total_open = extract_open_tasks(repo_root)
            if open_tasks:
                extra = total_open - len(open_tasks)
                suffix = f" (+{extra} more in .claude/tasks.md)" if extra > 0 else ""
                parts.append(f"Open tasks: {'; '.join(open_tasks)}{suffix}.")
        if rules:
            extra_rules = total_rules - len(rules)
            suffix = f" (+{extra_rules} more in .claude/decisions.md)" if extra_rules > 0 else ""
            parts.append(f"Standing rules: {'; '.join(rules)}{suffix}.")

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
