"""Load and validate repository check thresholds from checks.json."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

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
        "pythonSourceDirs": ["tools"],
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
        raise ValueError("checks.json must contain a JSON object")
    return deep_merge(DEFAULT_CONFIG, raw)
