"""File-size ratchet: keep source files under a token budget for single-pass reading."""
from __future__ import annotations

import argparse
import codecs
import math
import posixpath
import stat
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import (
    find_repo_root,
    git_staged_files,
    git_tracked_files,
    load_config,
)

HEADER_BYTES = 4096
HEADER_MAX_BYTES = 65536
HEADER_LINES = 10

SOURCE_EXTENSIONS = frozenset({
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".kt", ".swift", ".c", ".cc", ".cpp", ".h", ".hpp",
    ".cs", ".rb", ".php", ".sh", ".bash", ".zsh", ".sql", ".css", ".scss", ".html",
    ".vue", ".svelte", ".astro", ".yaml", ".yml", ".toml", ".json", ".md",
})


@dataclass(frozen=True)
class FileSizeSettings:
    budget: int
    bytes_per_token: int
    ignore_comment: str
    exclude_paths: tuple[str, ...]
    attr_skips: tuple[str, ...]


@dataclass(frozen=True)
class FileCheckResult:
    path: str
    tokens: int
    budget: int
    status: str  # ok | opted_out | violation_new | violation_grew | grandfathered
    head_tokens: int | None = None


def estimate_tokens(byte_count: int, bytes_per_token: int) -> int:
    return math.ceil(byte_count / max(bytes_per_token, 1))


def load_gitattributes_skips(repo_root: Path) -> list[str]:
    attr_path = repo_root / ".gitattributes"
    if not attr_path.is_file():
        return []
    patterns: list[str] = []
    for raw in attr_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        attrs = set(parts[1:])
        if "linguist-generated" in attrs or "linguist-vendored" in attrs:
            patterns.append(parts[0])
    return patterns


def load_file_size_settings(
    repo_root: Path,
    max_tokens_override: int | None = None,
    *,
    file_size_cfg: dict[str, Any] | None = None,
    attr_skips: Sequence[str] | None = None,
) -> FileSizeSettings:
    cfg = file_size_cfg if file_size_cfg is not None else load_config(repo_root).get("fileSize", {})
    skips = tuple(attr_skips) if attr_skips is not None else tuple(load_gitattributes_skips(repo_root))
    return FileSizeSettings(
        budget=max_tokens_override or int(cfg.get("maxTokens", 8000)),
        bytes_per_token=int(cfg.get("bytesPerToken", 4)),
        ignore_comment=str(cfg.get("ignoreComment", "@ratchet-files-ignore")),
        exclude_paths=tuple(cfg.get("excludePaths", ())),
        attr_skips=skips,
    )


def is_excluded(
    rel_path: str,
    exclude_paths: Sequence[str],
    attr_patterns: Sequence[str],
) -> bool:
    norm = rel_path.replace("\\", "/")
    basename = posixpath.basename(norm)
    _, ext = posixpath.splitext(basename)
    if ext.lower() not in SOURCE_EXTENSIONS:
        return True
    for excluded in exclude_paths:
        if norm == excluded or norm.endswith("/" + excluded) or fnmatch(norm, excluded):
            return True
    for pattern in attr_patterns:
        if fnmatch(norm, pattern) or fnmatch(basename, pattern):
            return True
    return False


def has_ignore_pragma(text: str, pragma: str, rel_path: str = "") -> bool:
    if pragma not in text:
        return False
    if posixpath.basename(rel_path.replace("\\", "/")) == "checks.json":
        return False
    first_lines = text.splitlines()[:10]
    return any(pragma in line for line in first_lines)


def _read_text_header(full: Path) -> tuple[int, str] | None:
    """Stat file size and decode up to 10 lines (bounded 4KB-64KB); None for binary/missing."""
    try:
        st = full.stat()
        if not stat.S_ISREG(st.st_mode):
            return None
        with full.open("rb") as handle:
            head = handle.read(HEADER_BYTES)
            if head.count(b"\n") < HEADER_LINES and st.st_size > HEADER_BYTES:
                while len(head) < HEADER_MAX_BYTES and head.count(b"\n") < HEADER_LINES:
                    chunk = handle.read(min(HEADER_BYTES, HEADER_MAX_BYTES - len(head)))
                    if not chunk:
                        break
                    head += chunk
    except OSError:
        return None

    if b"\x00" in head:
        return None
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        head_text = decoder.decode(head, final=st.st_size <= len(head))
    except UnicodeDecodeError:
        return None
    return st.st_size, head_text


def git_head_bytes(repo_root: Path, rel_path: str) -> int | None:
    result = subprocess.run(
        ["git", "cat-file", "-s", f"HEAD:{rel_path}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        return None


def git_head_bytes_batch(
    repo_root: Path, rel_paths: Sequence[str]
) -> dict[str, int | None]:
    """Fetch HEAD blob byte sizes for multiple paths in a single git cat-file call."""
    if not rel_paths:
        return {}
    sizes: dict[str, int | None] = {}
    batch_paths: list[str] = []
    for rel in rel_paths:
        if "\n" in rel or "\r" in rel:
            sizes[rel] = git_head_bytes(repo_root, rel)
        else:
            batch_paths.append(rel)
    if not batch_paths:
        return sizes

    payload = "".join(f"HEAD:{rel}\n" for rel in batch_paths)
    result = subprocess.run(
        ["git", "cat-file", "--batch-check=%(objecttype) %(objectsize)"],
        cwd=repo_root,
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        for rel in batch_paths:
            sizes[rel] = None
        return sizes

    lines = [line for line in result.stdout.split("\n") if line]
    for idx, rel in enumerate(batch_paths):
        if idx >= len(lines):
            sizes[rel] = None
            continue
        line = lines[idx]
        if line.startswith("blob "):
            try:
                sizes[rel] = int(line.split(" ", 1)[1])
            except ValueError:
                sizes[rel] = None
        else:
            sizes[rel] = None
    return sizes


def _classify_oversized(
    rel_path: str,
    tokens: int,
    budget: int,
    bpt: int,
    head_size: int | None,
) -> FileCheckResult:
    if head_size is None:
        return FileCheckResult(
            path=rel_path, tokens=tokens, budget=budget, status="violation_new"
        )
    head_tokens = estimate_tokens(head_size, bpt)
    if tokens > head_tokens:
        return FileCheckResult(
            path=rel_path,
            tokens=tokens,
            budget=budget,
            status="violation_grew",
            head_tokens=head_tokens,
        )
    return FileCheckResult(
        path=rel_path,
        tokens=tokens,
        budget=budget,
        status="grandfathered",
        head_tokens=head_tokens,
    )


def check_file(
    repo_root: Path,
    rel_path: str,
    ratchet_against_head: bool,
    max_tokens_override: int | None = None,
    *,
    settings: FileSizeSettings | None = None,
    head_bytes: int | None = None,
    head_bytes_loaded: bool = False,
) -> FileCheckResult | None:
    cfg = settings or load_file_size_settings(repo_root, max_tokens_override)
    budget = max_tokens_override or cfg.budget

    if is_excluded(rel_path, cfg.exclude_paths, cfg.attr_skips):
        return None
    header = _read_text_header(repo_root / rel_path)
    if header is None:
        return None
    byte_count, head_text = header

    tokens = estimate_tokens(byte_count, cfg.bytes_per_token)
    if has_ignore_pragma(head_text, cfg.ignore_comment, rel_path):
        return FileCheckResult(
            path=rel_path, tokens=tokens, budget=budget, status="opted_out"
        )
    if tokens <= budget:
        return FileCheckResult(path=rel_path, tokens=tokens, budget=budget, status="ok")

    if ratchet_against_head:
        resolved_head = (
            head_bytes if head_bytes_loaded else git_head_bytes(repo_root, rel_path)
        )
        return _classify_oversized(
            rel_path, tokens, budget, cfg.bytes_per_token, resolved_head
        )
    return FileCheckResult(
        path=rel_path, tokens=tokens, budget=budget, status="violation_new"
    )


def list_repo_files(repo_root: Path) -> list[str]:
    return git_tracked_files(repo_root)


def run_file_size_check(
    repo_root: Path,
    targets: Sequence[str],
    *,
    ratchet_against_head: bool,
    max_tokens_override: int | None = None,
) -> tuple[int, str]:
    """Evaluate target files with batched settings and HEAD lookups without printing."""
    settings = load_file_size_settings(repo_root, max_tokens_override)
    violations: list[FileCheckResult] = []
    opted_out: list[FileCheckResult] = []
    oversized: list[tuple[str, int]] = []
    checked = 0

    for rel in targets:
        if is_excluded(rel, settings.exclude_paths, settings.attr_skips):
            continue
        header = _read_text_header(repo_root / rel)
        if header is None:
            continue
        byte_count, head_text = header
        checked += 1
        tokens = estimate_tokens(byte_count, settings.bytes_per_token)
        if has_ignore_pragma(head_text, settings.ignore_comment, rel):
            opted_out.append(
                FileCheckResult(
                    path=rel, tokens=tokens, budget=settings.budget, status="opted_out"
                )
            )
            continue
        if tokens <= settings.budget:
            continue
        if ratchet_against_head:
            oversized.append((rel, tokens))
        else:
            violations.append(
                FileCheckResult(
                    path=rel,
                    tokens=tokens,
                    budget=settings.budget,
                    status="violation_new",
                )
            )

    if oversized:
        head_sizes = git_head_bytes_batch(repo_root, [rel for rel, _ in oversized])
        for rel, tokens in oversized:
            res = _classify_oversized(
                rel, tokens, settings.budget, settings.bytes_per_token, head_sizes.get(rel)
            )
            if res.status in ("violation_new", "violation_grew"):
                violations.append(res)

    if violations:
        lines = ["File-size ratchet FAILED:"]
        for v in violations:
            if v.status == "violation_grew":
                lines.append(
                    f"  - {v.path}: {v.tokens} tokens "
                    f"(grew from {v.head_tokens}, budget {v.budget})"
                )
            else:
                lines.append(f"  - {v.path}: {v.tokens} tokens (exceeds budget {v.budget})")
        lines.append(
            "Split oversized files by concept (see .agents/skills/ratchet-files/SKILL.md) "
            "or document an opt-out with '@ratchet-files-ignore: <reason>' in the first 10 lines."
        )
        return 1, "\n".join(lines)

    extra = f", {len(opted_out)} opted-out" if opted_out else ""
    return 0, f"File-size check passed ({checked} source files checked{extra})."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--staged", action="store_true", help="Ratchet staged files against HEAD"
    )
    parser.add_argument("--all", action="store_true", help="Audit all source files in repo")
    parser.add_argument("--max-tokens", type=int, default=None, help="Override token budget")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("files", nargs="*", help="Specific relative file paths to check")
    args = parser.parse_args(argv)

    repo_root = find_repo_root(args.repo)
    ratchet = bool(args.staged)
    if args.files:
        targets = args.files
    elif args.staged:
        targets = git_staged_files(repo_root)
    else:
        targets = list_repo_files(repo_root)

    rc, output = run_file_size_check(
        repo_root,
        targets,
        ratchet_against_head=ratchet,
        max_tokens_override=args.max_tokens,
    )
    print(output)
    return rc


if __name__ == "__main__":
    sys.exit(main())
