#!/usr/bin/env python3
"""File-size ratchet: keep source files under a token budget for single-pass reading."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from fnmatch import fnmatch
import math
from pathlib import Path
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config

SOURCE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".go", ".rs", ".java", ".kt", ".swift", ".c", ".cc", ".cpp", ".h", ".hpp",
    ".cs", ".rb", ".php", ".sh", ".bash", ".zsh", ".sql", ".css", ".scss", ".html",
    ".vue", ".svelte", ".astro", ".yaml", ".yml", ".toml", ".json", ".md",
}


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


def is_excluded(rel_path: str, exclude_paths: list[str], attr_patterns: list[str]) -> bool:
    norm = rel_path.replace("\\", "/")
    path_obj = Path(norm)
    if path_obj.suffix.lower() not in SOURCE_EXTENSIONS:
        return True
    for excluded in exclude_paths:
        if norm == excluded or norm.endswith("/" + excluded) or fnmatch(norm, excluded):
            return True
    for pattern in attr_patterns:
        if fnmatch(norm, pattern) or fnmatch(path_obj.name, pattern):
            return True
    return False


def has_ignore_pragma(text: str, pragma: str, rel_path: str = "") -> bool:
    if Path(rel_path).name == "checks.json":
        return False
    first_lines = text.splitlines()[:10]
    return any(pragma in line for line in first_lines)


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


def check_file(
    repo_root: Path,
    rel_path: str,
    ratchet_against_head: bool,
    max_tokens_override: int | None = None,
) -> FileCheckResult | None:
    cfg = load_config(repo_root).get("fileSize", {})
    budget = max_tokens_override or int(cfg.get("maxTokens", 8000))
    bpt = int(cfg.get("bytesPerToken", 4))
    pragma = str(cfg.get("ignoreComment", "@ratchet-files-ignore"))
    excludes = list(cfg.get("excludePaths", []))
    attr_skips = load_gitattributes_skips(repo_root)

    if is_excluded(rel_path, excludes, attr_skips):
        return None
    full = repo_root / rel_path
    if not full.is_file():
        return None
    raw_bytes = full.read_bytes()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None

    tokens = estimate_tokens(len(raw_bytes), bpt)
    if has_ignore_pragma(text, pragma, rel_path):
        return FileCheckResult(path=rel_path, tokens=tokens, budget=budget, status="opted_out")
    if tokens <= budget:
        return FileCheckResult(path=rel_path, tokens=tokens, budget=budget, status="ok")

    if ratchet_against_head:
        head_size = git_head_bytes(repo_root, rel_path)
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
    return FileCheckResult(path=rel_path, tokens=tokens, budget=budget, status="violation_new")


def git_staged_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def list_repo_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and result.stdout.strip():
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return [
        p.relative_to(repo_root).as_posix()
        for p in sorted(repo_root.rglob("*"))
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="Ratchet staged files against HEAD")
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

    violations: list[FileCheckResult] = []
    opted_out: list[FileCheckResult] = []
    checked = 0
    for rel in targets:
        res = check_file(repo_root, rel, ratchet_against_head=ratchet, max_tokens_override=args.max_tokens)
        if res is None:
            continue
        checked += 1
        if res.status == "opted_out":
            opted_out.append(res)
        elif res.status in ("violation_new", "violation_grew"):
            violations.append(res)

    if violations:
        print("File-size ratchet FAILED:")
        for v in violations:
            if v.status == "violation_grew":
                print(
                    f"  - {v.path}: {v.tokens} tokens (grew from {v.head_tokens}, budget {v.budget})"
                )
            else:
                print(f"  - {v.path}: {v.tokens} tokens (exceeds budget {v.budget})")
        print(
            "Split oversized files by concept (see .agents/skills/ratchet-files/SKILL.md) "
            "or document an opt-out with '@ratchet-files-ignore: <reason>' in the first 10 lines."
        )
        return 1

    extra = f", {len(opted_out)} opted-out" if opted_out else ""
    print(f"File-size check passed ({checked} source files checked{extra}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
