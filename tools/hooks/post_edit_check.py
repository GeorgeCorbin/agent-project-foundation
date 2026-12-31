#!/usr/bin/env python3
"""PostToolUse fast syntax and file-size budget check after file edits."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root
from tools.checks.file_size import check_file


def extract_edited_path(payload: dict[str, Any], client: str) -> str:
    if client == "antigravity":
        args = (payload.get("toolCall") or {}).get("args") or {}
        return str(args.get("Path") or "")
    tool_input = payload.get("tool_input") or {}
    return str(tool_input.get("file_path") or tool_input.get("path") or "")


def inspect_edited_file(repo_root: Path, raw_path: str) -> list[str]:
    if not raw_path:
        return []
    path = Path(raw_path)
    if not path.is_absolute():
        path = (repo_root / path).resolve()
    if not path.is_file():
        return []

    warnings: list[str] = []
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []

    if suffix == ".py":
        try:
            ast.parse(text, filename=str(path))
        except SyntaxError as exc:
            warnings.append(f"Python syntax error in {path.name}:{exc.lineno}: {exc.msg}")
    elif suffix == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            warnings.append(f"JSON syntax error in {path.name}:{exc.lineno}: {exc.msg}")

    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = ""
    if rel:
        size_res = check_file(repo_root, rel, ratchet_against_head=True)
        if size_res and size_res.status in ("violation_new", "violation_grew"):
            warnings.append(
                f"File-size budget exceeded: {rel} is {size_res.tokens} tokens "
                f"(budget {size_res.budget}). Split by concept before committing."
            )
    return warnings


def format_output(warnings: list[str], client: str) -> dict[str, Any]:
    if not warnings:
        return {}
    note = "Post-edit check warnings:\n" + "\n".join(f"- {w}" for w in warnings)
    if client == "antigravity":
        return {"overwriteResult": f"Edit applied with warnings:\n{note}"}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": note,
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
    edited_path = extract_edited_path(payload, args.client)
    warnings = inspect_edited_file(repo_root, edited_path)
    print(json.dumps(format_output(warnings, args.client)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
