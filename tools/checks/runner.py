"""Unified, stack-aware quality, security, file-size, and coverage runner."""
from __future__ import annotations

import argparse
import io
import json
import py_compile
import shutil
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools import workflow
from tools.checks.config import (
    detect_node_pm,
    find_repo_root,
    git_staged_files,
    git_tracked_files,
    is_ignored_path,
    load_config,
)
from tools.checks.coverage_gate import run_coverage_gate
from tools.checks.file_size import run_file_size_check
from tools.checks.secrets import run_secret_scan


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


def run_cmd(
    cmd: list[str], cwd: Path, *, print_on_fail: bool = True
) -> tuple[bool, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    output = (proc.stdout + "\n" + proc.stderr).strip()
    if print_on_fail and proc.returncode != 0 and output:
        print(output)
    return proc.returncode == 0, output


def _list_python_files(repo_root: Path, rel_paths: Sequence[str] | None = None) -> list[Path]:
    if rel_paths is not None:
        files: list[Path] = []
        for entry in rel_paths:
            if not entry.endswith(".py"):
                continue
            full = repo_root / entry
            if full.is_file() and not is_ignored_path(repo_root, full):
                files.append(full)
        return sorted(files)

    result = subprocess.run(
        ["git", "ls-files", "-z", "*.py"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and result.stdout:
        candidates = (
            repo_root / entry for entry in result.stdout.split("\0") if entry
        )
        return sorted(
            p for p in candidates if p.is_file() and not is_ignored_path(repo_root, p)
        )
    return [
        p
        for p in sorted(repo_root.rglob("*.py"))
        if not is_ignored_path(repo_root, p)
    ]


def check_python_syntax(
    repo_root: Path, rel_paths: Sequence[str] | None = None
) -> StepOutcome:
    py_files = _list_python_files(repo_root, rel_paths)
    errors: list[str] = []
    for py in py_files:
        try:
            py_compile.compile(str(py), doraise=True)
        except py_compile.PyCompileError as exc:
            errors.append(str(exc))
    if errors:
        return StepOutcome("python:syntax", "FAIL", "; ".join(errors[:3]))
    return StepOutcome(
        "python:syntax", "PASS", f"{len(py_files)} Python files compiled cleanly"
    )


def _run_stack_linters_captured(
    repo_root: Path,
    stacks: list[str],
    *,
    rel_paths: Sequence[str] | None = None,
) -> tuple[list[StepOutcome], list[str]]:
    outcomes: list[StepOutcome] = []
    logs: list[str] = []

    if "python" in stacks:
        outcomes.append(check_python_syntax(repo_root, rel_paths))
        if shutil.which("ruff"):
            ok, out = run_cmd(["ruff", "check", "."], repo_root, print_on_fail=False)
            if not ok and out:
                logs.append(out)
            outcomes.append(StepOutcome("python:ruff", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("python:ruff", "SKIP", "ruff not installed"))
        if shutil.which("mypy") and (repo_root / "pyproject.toml").is_file():
            ok, out = run_cmd(["mypy", "."], repo_root, print_on_fail=False)
            if not ok and out:
                logs.append(out)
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
                    ok, out = run_cmd([pm, "run", script], repo_root, print_on_fail=False)
                    if not ok and out:
                        logs.append(out)
                    outcomes.append(
                        StepOutcome(f"node:{script}", "PASS" if ok else "FAIL", out[:240])
                    )

    if "go" in stacks:
        if shutil.which("go"):
            ok, out = run_cmd(["go", "vet", "./..."], repo_root, print_on_fail=False)
            if not ok and out:
                logs.append(out)
            outcomes.append(StepOutcome("go:vet", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("go:vet", "SKIP", "go not installed"))

    if "rust" in stacks:
        if shutil.which("cargo"):
            ok, out = run_cmd(["cargo", "fmt", "--check"], repo_root, print_on_fail=False)
            if not ok and out:
                logs.append(out)
            outcomes.append(StepOutcome("rust:fmt", "PASS" if ok else "FAIL", out[:240]))
        else:
            outcomes.append(StepOutcome("rust:fmt", "SKIP", "cargo not installed"))

    return outcomes, logs


def run_stack_linters(
    repo_root: Path,
    stacks: list[str],
    *,
    rel_paths: Sequence[str] | None = None,
) -> list[StepOutcome]:
    outcomes, logs = _run_stack_linters_captured(repo_root, stacks, rel_paths=rel_paths)
    for msg in logs:
        print(msg)
    return outcomes


def _run_workflow_captured(repo_root: Path) -> tuple[StepOutcome, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        wf_ok = workflow.cmd_check(repo_root) == 0
    return StepOutcome("workflow:check", "PASS" if wf_ok else "FAIL"), buf.getvalue().rstrip()


def _run_pre_commit_suite(repo_root: Path, stacks: list[str]) -> list[StepOutcome]:
    staged = git_staged_files(repo_root)
    outcomes: list[StepOutcome] = []

    wf_outcome, wf_out = _run_workflow_captured(repo_root)
    if wf_out:
        print(wf_out)
    outcomes.append(wf_outcome)

    sec_rc, sec_out = run_secret_scan(repo_root, staged)
    print(sec_out)
    outcomes.append(StepOutcome("security:secrets", "PASS" if sec_rc == 0 else "FAIL"))

    size_rc, size_out = run_file_size_check(
        repo_root, staged, ratchet_against_head=True
    )
    print(size_out)
    outcomes.append(StepOutcome("hygiene:file-size", "PASS" if size_rc == 0 else "FAIL"))

    outcomes.extend(run_stack_linters(repo_root, stacks, rel_paths=staged))
    return outcomes


def _run_full_suite(repo_root: Path, stacks: list[str]) -> list[StepOutcome]:
    tracked = git_tracked_files(repo_root)
    # Run workflow.cmd_check on the main thread because it writes directly to sys.stdout;
    # the background workers capture all output into return values without printing.
    with ThreadPoolExecutor(max_workers=3) as executor:
        sec_future = executor.submit(run_secret_scan, repo_root, tracked)
        size_future = executor.submit(
            run_file_size_check, repo_root, tracked, ratchet_against_head=False
        )
        lint_future = executor.submit(_run_stack_linters_captured, repo_root, stacks)
        wf_outcome, wf_out = _run_workflow_captured(repo_root)
        sec_rc, sec_out = sec_future.result()
        size_rc, size_out = size_future.result()
        lint_outcomes, lint_logs = lint_future.result()

    if wf_out:
        print(wf_out)
    print(sec_out)
    print(size_out)
    for msg in lint_logs:
        print(msg)

    outcomes: list[StepOutcome] = [
        wf_outcome,
        StepOutcome("security:secrets", "PASS" if sec_rc == 0 else "FAIL"),
        StepOutcome("hygiene:file-size", "PASS" if size_rc == 0 else "FAIL"),
        *lint_outcomes,
    ]
    for cov in run_coverage_gate(repo_root, stacks):
        outcomes.append(
            StepOutcome(
                f"coverage:{cov.stack}",
                "PASS" if cov.passed else "FAIL",
                cov.details,
            )
        )
    return outcomes


def run_suite(repo_root: Path, mode: str) -> list[StepOutcome]:
    stacks = detect_stacks(repo_root)
    if mode == "detect":
        return [StepOutcome("stacks", "PASS", ", ".join(stacks) or "none")]
    if mode == "pre-commit":
        return _run_pre_commit_suite(repo_root, stacks)
    return _run_full_suite(repo_root, stacks)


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
