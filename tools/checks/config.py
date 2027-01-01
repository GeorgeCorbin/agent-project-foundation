"""Load and validate repository check thresholds from checks.json."""
from __future__ import annotations

import json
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
        for p in sorted(repo_root.rglob("*"))
        if p.is_file() and not is_ignored_path(repo_root, p)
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
