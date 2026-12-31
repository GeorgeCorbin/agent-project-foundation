#!/usr/bin/env python3
"""High-signal secret scanner for staged diffs, files, or raw text."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import find_repo_root, load_config

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Private Key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("AWS Access Key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b")),
    ("GitHub Fine-Grained PAT", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("OpenAI / Anthropic Key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{24,}\b")),
    ("Stripe Live Key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{24,}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9]{10,}-[A-Za-z0-9-]{10,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "Database URL With Credentials",
        re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s/]+:[^@\s]{8,}@(?!localhost\b|127\.0\.0\.1\b)"),
    ),
    (
        "Hardcoded Secret Assignment",
        re.compile(
            r"""(?i)\b(?:api_key|apikey|secret_key|client_secret|access_token|auth_token|private_key|db_password)\b"""
            r"""\s*[:=]\s*['"]([A-Za-z0-9+/=_-]{20,})['"]"""
        ),
    ),
)

PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "changeme",
    "replace_me",
    "your_",
    "your-",
    "dummy",
    "fake",
    "sample",
    "xxxx",
    "00000000",
    "12345678",
)


@dataclass(frozen=True)
class SecretFinding:
    path: str
    line: int
    kind: str


def is_placeholder(text: str) -> bool:
    lowered = text.lower()
    if any(marker in lowered for marker in PLACEHOLDER_MARKERS):
        return True
    if "${" in text or "process.env" in text or "os.environ" in text:
        return True
    return False


def is_allowlisted(rel_path: str, allowlist: list[str]) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
    for entry in allowlist:
        clean = entry.replace("\\", "/").lstrip("./")
        if clean.endswith("/") and norm.startswith(clean):
            return True
        if norm == clean:
            return True
    return False


def scan_text(text: str, path_label: str = "<input>") -> list[SecretFinding]:
    findings: list[SecretFinding] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if "secret-scan-ignore" in line:
            continue
        for kind, pattern in SECRET_PATTERNS:
            match = pattern.search(line)
            if match and not is_placeholder(match.group(0)):
                findings.append(SecretFinding(path=path_label, line=line_no, kind=kind))
    return findings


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


def git_tracked_files(repo_root: Path) -> list[str]:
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


def scan_paths(repo_root: Path, rel_paths: list[str]) -> list[SecretFinding]:
    cfg = load_config(repo_root).get("secrets", {})
    if not cfg.get("enabled", True):
        return []
    allowlist = list(cfg.get("allowlistPaths", []))
    findings: list[SecretFinding] = []
    for rel in rel_paths:
        if is_allowlisted(rel, allowlist):
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            content = full.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        findings.extend(scan_text(content, rel))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true", help="Scan staged files")
    group.add_argument("--all", action="store_true", help="Scan all repository files")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("files", nargs="*", help="Specific relative files to scan")
    args = parser.parse_args(argv)

    repo_root = find_repo_root(args.repo)
    if args.files:
        targets = args.files
    elif args.staged:
        targets = git_staged_files(repo_root)
    else:
        targets = git_tracked_files(repo_root)

    findings = scan_paths(repo_root, targets)
    if findings:
        print("Secret scan FAILED:")
        for item in findings:
            print(f"  - {item.path}:{item.line}: possible {item.kind}")
        print("Remove secrets or mark intentional test fixtures with 'secret-scan-ignore'.")
        return 1
    print(f"Secret scan passed ({len(targets)} files checked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
