#!/usr/bin/env python3
"""Unified, stack-aware quality, security, file-size, and coverage runner."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools import workflow  # noqa: E402
from tools.checks.config import detect_node_pm, find_repo_root, is_ignored_path, load_config  # noqa: E402
from tools.checks.coverage_gate import run_coverage_gate  # noqa: E402
from tools.checks.file_size import main as file_size_main  # noqa: E402
from tools.checks.secrets import main as secrets_main  # noqa: E402


@dataclass(frozen=True)
class StepOutcome:
    name: str
    status: str  # PASS | FAIL | SKIP
    detail: str = ""


def detect_stacks(repo_root: Path) -> list[str]:
    cfg = load_config(repo_root).get("stacks", {})
    override = cfg.get("override")
    if isinstance(override, list) and override:
        return [str(s) for s in override]

    detected: list[str] = []
    if (
        (repo_root / "pyproject.toml").is_file()
        or (repo_root / "requirements.txt").is_file()
        or (repo_root / "tools").is_dir()
    ):
        detected.append("python")
    if (repo_root / "package.json").is_file():
        detected.append("node")
    if (repo_root / "go.mod").is_file():
        detected.append("go")
    if (repo_root / "Cargo.toml").is_file():
        detected.append("rust")
    return detected


def run_cmd(cmd: list[str], cwd: Path) -> tuple[bool, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    output = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, output


def check_python_syntax(repo_root: Path) -> StepOutcome:
    py_files = [
        p
        for p in sorted(repo_root.rglob("*.py"))
        if not is_ignored_path(repo_root, p)
    ]
    errors: list[str] = []
    for py in py_files:
        try:
            py_compile.compile(str(py), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(str(exc))
    if errors:
        return StepOutcome("python:syntax", "FAIL", "; ".join(errors[:3]))
    return StepOutcome("python:syntax", "PASS", f"{len(py_files)} Python files compiled cleanly")


def run_stack_linters(repo_root: Path, stacks: list[str]) -> list[StepOutcome]:
    outcomes: list[StepOutcome] = []

    if "python" in stacks:
        outcomes.append(check_python_syntax(repo_root))
        if shutil.which("ruff"):
            ok, out = run_cmd(["ruff", "check", "."], repo_root)
            outcomes.append(StepOutcome("python:ruff", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("python:ruff", "SKIP", "ruff not installed"))
        if shutil.which("mypy") and (repo_root / "pyproject.toml").is_file():
            ok, out = run_cmd(["mypy", "."], repo_root)
            outcomes.append(StepOutcome("python:mypy", "PASS" if ok else "FAIL", out[:240]))

    if "node" in stacks:
        pkg = json.loads((repo_root / "package.json").read_text(encoding="utf-8"))
        scripts = pkg.get("scripts") or {}
        if not (repo_root / "node_modules").is_dir():
            outcomes.append(StepOutcome("node:checks", "SKIP", "node_modules not installed"))
        else:
            pm = detect_node_pm(repo_root)
            for script in ("lint", "typecheck", "format:check"):
                if script in scripts and pm:
                    ok, out = run_cmd([pm, "run", script], repo_root)
                    outcomes.append(StepOutcome(f"node:{script}", "PASS" if ok else "FAIL", out[:240]))

    if "go" in stacks:
        if shutil.which("go"):
            ok, out = run_cmd(["go", "vet", "./..."], repo_root)
            outcomes.append(StepOutcome("go:vet", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("go:vet", "SKIP", "go not installed"))

    if "rust" in stacks:
        if shutil.which("cargo"):
            ok, out = run_cmd(["cargo", "fmt", "--check"], repo_root)
            outcomes.append(StepOutcome("rust:fmt", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("rust:fmt", "SKIP", "cargo not installed"))

    return outcomes


def run_suite(repo_root: Path, mode: str) -> list[StepOutcome]:
    stacks = detect_stacks(repo_root)
    outcomes: list[StepOutcome] = []

    if mode == "detect":
        outcomes.append(StepOutcome("stacks", "PASS", ", ".join(stacks) or "none"))
        return outcomes

    if mode == "pre-commit":
        outcomes.extend(run_stack_linters(repo_root, stacks))
        return outcomes

    # Full / CI mode
    wf_ok = workflow.cmd_check(repo_root) == 0
    outcomes.append(StepOutcome("workflow:check", "PASS" if wf_ok else "FAIL"))

    sec_ok = secrets_main(["--all", "--repo", str(repo_root)]) == 0
    outcomes.append(StepOutcome("security:secrets", "PASS" if sec_ok else "FAIL"))

    size_ok = file_size_main(["--all", "--repo", str(repo_root)]) == 0
    outcomes.append(StepOutcome("hygiene:file-size", "PASS" if size_ok else "FAIL"))

    outcomes.extend(run_stack_linters(repo_root, stacks))

    for cov in run_coverage_gate(repo_root, stacks):
        outcomes.append(
            StepOutcome(
                f"coverage:{cov.stack}",
                "PASS" if cov.passed else "FAIL",
                cov.details,
            )
        )
    return outcomes


def print_summary(outcomes: list[StepOutcome]) -> int:
    print("\n=== Check Summary ===")
    failed = 0
    for item in outcomes:
        suffix = f" — {item.detail}" if item.detail else ""
        print(f"  [{item.status:4s}] {item.name}{suffix}")
        if item.status == "FAIL":
            failed += 1
    print(f"Total: {len(outcomes)} steps, {failed} failed.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("detect", "pre-commit", "ci", "full"),
        default="full",
        help="Check mode to execute",
    )
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    args = parser.parse_args(argv)

    repo_root = find_repo_root(args.repo)
    outcomes = run_suite(repo_root, args.mode)
    return print_summary(outcomes)


if __name__ == "__main__":
    sys.exit(main())
