"""Universal PostToolUse fast syntax and file-size budget check across all clients."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import stat
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config
from tools.checks.file_size import check_file
from tools.hooks.adapter import (
    SUPPORTED_CLIENTS,
    format_post_edit_response,
    normalize_payload,
    read_stdin_payload,
    resolve_repo_hint,
)

DEFAULT_FILE_SIZE_BUDGET_BYTES = 8000 * 4
DEFAULT_STALL_THRESHOLD = 3


def _streak_file_path(repo_root: Path) -> Path:
    repo_hash = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"agf-edit-streaks-{repo_hash}.json"


def _file_size_budget_bytes(repo_root: Path) -> int:
    try:
        cfg = load_config(repo_root).get("fileSize", {})
        max_tokens = int(cfg.get("maxTokens", 8000))
        bytes_per_token = int(cfg.get("bytesPerToken", 4))
        return max_tokens * max(bytes_per_token, 1)
    except (OSError, ValueError, TypeError):
        return DEFAULT_FILE_SIZE_BUDGET_BYTES


def record_edit_streak(
    repo_root: Path,
    rel_or_abs: str,
    had_warnings: bool,
    threshold: int = DEFAULT_STALL_THRESHOLD,
) -> int:
    """Track consecutive post-edit check failures per file without breaking hooks."""
    del threshold
    streak_path = _streak_file_path(repo_root)
    if not had_warnings and not streak_path.is_file():
        return 0
    try:
        raw = json.loads(streak_path.read_text(encoding="utf-8"))
        data: dict[str, int] = raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        data = {}

    if not had_warnings:
        if rel_or_abs in data:
            del data[rel_or_abs]
            try:
                streak_path.write_text(json.dumps(data), encoding="utf-8")
            except OSError:
                pass
        return 0

    prev = data.get(rel_or_abs, 0)
    streak = (prev if isinstance(prev, int) and not isinstance(prev, bool) else 0) + 1
    data[rel_or_abs] = streak
    try:
        streak_path.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return streak


def inspect_edited_file(repo_root: Path, raw_path: str) -> list[str]:
    if not raw_path:
        return []
    path = Path(raw_path)
    if not path.is_absolute():
        path = (repo_root / path).resolve()
    try:
        st = path.stat()
    except OSError:
        return []
    if not stat.S_ISREG(st.st_mode):
        return []

    resolved_path = path.resolve()
    try:
        rel = resolved_path.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        rel = ""
    streak_key = rel or str(resolved_path)

    suffix = path.suffix.lower()
    if suffix not in (".py", ".json") and st.st_size <= _file_size_budget_bytes(repo_root):
        record_edit_streak(repo_root, streak_key, False)
        return []

    warnings: list[str] = []
    if suffix in (".py", ".json"):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            return []

        if suffix == ".py":
            try:
                ast.parse(text, filename=str(path))
            except SyntaxError as exc:
                warnings.append(f"Python syntax error in {path.name}:{exc.lineno}: {exc.msg}")
        else:
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                warnings.append(f"JSON syntax error in {path.name}:{exc.lineno}: {exc.msg}")

    if rel:
        size_res = check_file(repo_root, rel, ratchet_against_head=True)
        if size_res and size_res.status in ("violation_new", "violation_grew"):
            warnings.append(
                f"File-size budget exceeded: {rel} is {size_res.tokens} tokens "
                f"(budget {size_res.budget}). Split by concept before committing."
            )

    if warnings:
        streak = record_edit_streak(repo_root, streak_key, True)
        if streak >= DEFAULT_STALL_THRESHOLD:
            warnings.append(
                f"Anti-stall circuit breaker: {path.name} failed post-edit checks "
                f"{streak} times in a row. Stop blind retries and report BLOCKED "
                "(or route to debugger)."
            )
    else:
        record_edit_streak(repo_root, streak_key, False)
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
