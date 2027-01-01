#!/usr/bin/env python3
"""Universal PostToolUse fast syntax and file-size budget check across all clients."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root  # noqa: E402
from tools.checks.file_size import check_file  # noqa: E402
from tools.hooks.adapter import (  # noqa: E402
    SUPPORTED_CLIENTS,
    format_post_edit_response,
    normalize_payload,
    read_stdin_payload,
    resolve_repo_hint,
)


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", choices=SUPPORTED_CLIENTS, default="auto")
    args = parser.parse_args(argv)

    payload = read_stdin_payload()
    event = normalize_payload(payload, args.client)
    if event.tool_error:
        print(json.dumps({}))
        return 0
    repo_root = find_repo_root(resolve_repo_hint(event.cwd))
    warnings = inspect_edited_file(repo_root, event.file_path)
    output, code, err_msg = format_post_edit_response(warnings, event.client)
    print(json.dumps(output))
    if err_msg:
        print(err_msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
