"""High-signal secret scanner for staged diffs, files, or raw text."""
from __future__ import annotations

import argparse
import re
import stat
import sys
from collections.abc import Sequence
from dataclasses import dataclass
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

BINARY_SNIFF_BYTES = 8192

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
        re.compile(
            r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://"
            r"[^:\s/]+:[^@\s]{8,}@(?!localhost\b|127\.0\.0\.1\b)"
        ),
    ),
    (
        "Hardcoded Secret Assignment",
        re.compile(
            r"""(?i)\b(?:api_key|apikey|secret_key|client_secret|access_token|auth_token|private_key|db_password)\b"""
            r"""\s*[:=]\s*['"]([A-Za-z0-9+/=_-]{20,})['"]"""
        ),
    ),
)

MASTER_SECRET_RE = re.compile(
    r"PRIVATE KEY"
    r"|AKIA|ASIA"
    r"|gh[pousr]_"
    r"|github_pat_"
    r"|sk-"
    r"|[sr]k_live_"
    r"|xox[baprs]-"
    r"|AIza"
    r"|(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://"
    r"|(?i:api_key|apikey|secret_key|client_secret|access_token|auth_token|private_key|db_password)"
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


def _has_trigger_token(text: str) -> bool:
    """Fast C-level substring gate (sound superset of MASTER_SECRET_RE)."""
    # Python 3.9's SRE engine backtracks across alternations with (?i:...), so
    # pre-screening casefolded substrings avoids ~6x slower full-file regex scans.
    low = text.casefold()
    return (
        "private key" in low
        or "akia" in low
        or "asia" in low
        or "ghp_" in low
        or "gho_" in low
        or "ghu_" in low
        or "ghs_" in low
        or "ghr_" in low
        or "github_pat_" in low
        or "sk-" in low
        or "_live_" in low
        or "xox" in low
        or "aiza" in low
        or "postgres://" in low
        or "postgresql://" in low
        or "mysql://" in low
        or "mongodb://" in low
        or "mongodb+srv://" in low
        or "redis://" in low
        or "api_key" in low
        or "apikey" in low
        or "secret_key" in low
        or "client_secret" in low
        or "access_token" in low
        or "auth_token" in low
        or "private_key" in low
        or "db_password" in low
    )


def is_placeholder(text: str) -> bool:
    lowered = text.lower()
    if any(marker in lowered for marker in PLACEHOLDER_MARKERS):
        return True
    return "${" in text or "process.env" in text or "os.environ" in text


def is_allowlisted(rel_path: str, allowlist: Sequence[str]) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
    for entry in allowlist:
        clean = entry.replace("\\", "/").lstrip("./")
        if clean.endswith("/") and norm.startswith(clean):
            return True
        if norm == clean:
            return True
    return False


def scan_text(text: str, path_label: str = "<input>") -> list[SecretFinding]:
    if not _has_trigger_token(text) or not MASTER_SECRET_RE.search(text):
        return []
    findings: list[SecretFinding] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if (
            "secret-scan-ignore" in line
            or not _has_trigger_token(line)
            or not MASTER_SECRET_RE.search(line)
        ):
            continue
        for kind, pattern in SECRET_PATTERNS:
            match = pattern.search(line)
            if match and not is_placeholder(match.group(0)):
                findings.append(SecretFinding(path=path_label, line=line_no, kind=kind))
    return findings


def _read_text_if_not_binary(full: Path) -> str | None:
    try:
        st = full.stat()
        if not stat.S_ISREG(st.st_mode):
            return None
        with full.open("rb") as handle:
            head = handle.read(BINARY_SNIFF_BYTES)
            if b"\x00" in head:
                return None
            raw = head if st.st_size <= BINARY_SNIFF_BYTES else head + handle.read()
    except OSError:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def scan_paths(
    repo_root: Path,
    rel_paths: Sequence[str],
    *,
    secrets_cfg: dict[str, Any] | None = None,
) -> list[SecretFinding]:
    cfg = secrets_cfg if secrets_cfg is not None else load_config(repo_root).get("secrets", {})
    if not cfg.get("enabled", True):
        return []
    allowlist = tuple(cfg.get("allowlistPaths", ()))
    findings: list[SecretFinding] = []
    for rel in rel_paths:
        if is_allowlisted(rel, allowlist):
            continue
        content = _read_text_if_not_binary(repo_root / rel)
        if content is None:
            continue
        findings.extend(scan_text(content, rel))
    return findings


def run_secret_scan(
    repo_root: Path,
    targets: Sequence[str],
    *,
    secrets_cfg: dict[str, Any] | None = None,
) -> tuple[int, str]:
    """Scan target files and return (exit_code, formatted_report) without printing."""
    findings = scan_paths(repo_root, targets, secrets_cfg=secrets_cfg)
    if findings:
        lines = ["Secret scan FAILED:"]
        for item in findings:
            lines.append(f"  - {item.path}:{item.line}: possible {item.kind}")
        lines.append(
            "Remove secrets or mark intentional test fixtures with 'secret-scan-ignore'."
        )
        return 1, "\n".join(lines)
    return 0, f"Secret scan passed ({len(targets)} files checked)."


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

    rc, output = run_secret_scan(repo_root, targets)
    print(output)
    return rc


if __name__ == "__main__":
    sys.exit(main())
