"""Load and validate repository check thresholds from checks.json."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

IGNORED_DIRS = frozenset(
    {
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        ".expo",
        ".turbo",
        "Pods",
        "DerivedData",
        "coverage",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)

DEFAULT_CONFIG: dict[str, Any] = {
    "fileSize": {
        "maxTokens": 8000,
        "bytesPerToken": 4,
        "ignoreComment": "@ratchet-files-ignore",
        "excludePaths": [
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "uv.lock",
            "poetry.lock",
            "Cargo.lock",
            "go.sum",
        ],
    },
    "coverage": {
        "minLinePercent": 80,
        "enforce": True,
        "pythonSourceDirs": "auto",
    },
    "secrets": {
        "enabled": True,
        "allowlistPaths": [
            "tests/",
            "tools/checks/secrets.py",
            "tools/hooks/safety_gate.py",
        ],
    },
    "commits": {
        "enforceConventional": True,
        "allowedTypes": [
            "feat",
            "fix",
            "docs",
            "style",
            "refactor",
            "perf",
            "test",
            "build",
            "ci",
            "chore",
            "revert",
        ],
    },
    "stacks": {
        "autoDetect": True,
        "override": None,
    },
    "hooks": {
        "blockNoVerify": True,
        "blockInteractiveCommands": True,
        "askOnChecksConfigEdit": True,
        "protectedBranches": ["main", "master"],
        "protectedFiles": [".env", ".env.local", ".env.production", ".env.staging"],
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def find_repo_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "checks.json").is_file() or (candidate / ".git").exists():
            return candidate
    return current


def load_config(repo_root: Path | None = None) -> dict[str, Any]:
    root = find_repo_root(repo_root)
    config_path = root / "checks.json"
    if not config_path.is_file():
        return deep_merge(DEFAULT_CONFIG, {})
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise TypeError("checks.json must contain a JSON object")
    return deep_merge(DEFAULT_CONFIG, raw)


def is_ignored_path(repo_root: Path, path: Path) -> bool:
    try:
        parts = path.relative_to(repo_root).parts
    except ValueError:
        parts = path.parts
    return not IGNORED_DIRS.isdisjoint(parts)


def iter_repo_files(
    repo_root: Path,
    base: Path | None = None,
    suffixes: tuple[str, ...] | None = None,
) -> list[Path]:
    """Walk repo files while pruning IGNORED_DIRS before descending into them."""
    start = base if base is not None else repo_root
    if not start.is_dir():
        return []
    if base is not None and is_ignored_path(repo_root.resolve(), start.resolve()):
        return []
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(start):
        dirnames[:] = [d for d in sorted(dirnames) if d not in IGNORED_DIRS]
        cur_dir = Path(dirpath)
        for name in sorted(filenames):
            if suffixes is not None and not name.endswith(suffixes):
                continue
            files.append(cur_dir / name)
    return sorted(files)


def git_changed_files(repo_root: Path) -> list[str]:
    """Return existing modified, added, renamed, copied, or untracked paths since HEAD."""
    repo_resolved = repo_root.resolve()
    git_root = next(
        (c for c in (repo_resolved, *repo_resolved.parents) if (c / ".git").exists()),
        repo_resolved,
    )
    result = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "-uall", "--", "."],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0 or not result.stdout:
        return []
    entries = result.stdout.split("\0")
    changed: set[str] = set()
    idx = 0
    while idx < len(entries):
        entry = entries[idx]
        idx += 1
        if len(entry) < 4:
            continue
        status = entry[:2]
        git_rel = entry[3:]
        if "R" in status or "C" in status:
            idx += 1
        if not git_rel:
            continue
        full = (git_root / git_rel).resolve()
        try:
            rel_to_repo = full.relative_to(repo_resolved).as_posix()
        except ValueError:
            continue
        if full.is_file():
            changed.add(rel_to_repo)
    return sorted(changed)


def git_staged_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "diff", "--cached", "-z", "--name-only", "--diff-filter=ACMR"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        return []
    return [entry for entry in result.stdout.split("\0") if entry]


def git_tracked_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode == 0 and result.stdout:
        return [entry for entry in result.stdout.split("\0") if entry]
    return [
        p.relative_to(repo_root).as_posix()
        for p in iter_repo_files(repo_root)
        if p.is_file()
    ]


def detect_node_pm(repo_root: Path) -> str | None:
    candidates = (
        ("pnpm-lock.yaml", "pnpm"),
        ("yarn.lock", "yarn"),
        ("bun.lockb", "bun"),
        ("bun.lock", "bun"),
    )
    for lockfile, binary in candidates:
        if (repo_root / lockfile).is_file() and shutil.which(binary):
            return binary
    return "npm" if shutil.which("npm") else None
