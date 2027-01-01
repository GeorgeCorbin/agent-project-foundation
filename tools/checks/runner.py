"""Unified, stack-aware quality, security, file-size, and coverage runner."""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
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
    git_changed_files,
    git_staged_files,
    git_tracked_files,
    is_ignored_path,
    iter_repo_files,
    load_config,
)
from tools.checks.coverage_gate import run_coverage_gate
from tools.checks.file_size import run_file_size_check
from tools.checks.secrets import run_secret_scan

_WORKFLOW_PREFIXES = (
    ".claude/",
    ".agents/",
    ".codex/",
    ".gemini/",
    ".cursor/",
    ".github/",
    ".opencode/",
    "packs/",
)

_WORKFLOW_FILES = frozenset(
    {
        "tools/workflow.py",
        "tools/hook_configs.py",
        "tools/packs.py",
        "AGENTS.md",
        "GEMINI.md",
        ".devin.md",
        "checks.json",
    }
)

_STACK_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "python": (".py",),
    "node": (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"),
    "go": (".go",),
    "rust": (".rs",),
}

_STACK_FILENAMES: dict[str, frozenset[str]] = {
    "python": frozenset({"pyproject.toml", "requirements.txt"}),
    "node": frozenset({"package.json", "tsconfig.json"}),
    "go": frozenset({"go.mod", "go.sum"}),
    "rust": frozenset({"Cargo.toml", "Cargo.lock"}),
}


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
        encoding="utf-8",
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
        for p in iter_repo_files(repo_root, suffixes=(".py",))
        if p.is_file()
    ]


def check_python_syntax(
    repo_root: Path, rel_paths: Sequence[str] | None = None
) -> StepOutcome:
    py_files = _list_python_files(repo_root, rel_paths)
    errors: list[str] = []
    for py in py_files:
        try:
            source_bytes = py.read_bytes()
            compile(source_bytes, str(py), "exec", dont_inherit=True)
        except (SyntaxError, ValueError, OSError) as exc:
            errors.append(f"{py}: {exc}")
    if errors:
        return StepOutcome("python:syntax", "FAIL", "; ".join(errors[:3]))
    return StepOutcome(
        "python:syntax", "PASS", f"{len(py_files)} Python files compiled cleanly"
    )


def _needs_workflow_check(rel_paths: Sequence[str]) -> bool:
    for raw in rel_paths:
        norm = raw.replace("\\", "/")
        if norm in _WORKFLOW_FILES or norm.startswith(_WORKFLOW_PREFIXES):
            return True
    return False


def _affected_stacks(stacks: list[str], rel_paths: Sequence[str]) -> list[str]:
    affected: list[str] = []
    norm_paths = [raw.replace("\\", "/") for raw in rel_paths]
    for stack in stacks:
        exts = _STACK_EXTENSIONS.get(stack, ())
        names = _STACK_FILENAMES.get(stack, frozenset())
        if any(p.endswith(exts) or Path(p).name in names for p in norm_paths):
            affected.append(stack)
    return affected


def discover_changed_tests(
    repo_root: Path, changed_paths: Sequence[str]
) -> list[str]:
    """Map changed Python files to matching existing tests/test_*.py modules."""
    matched: set[str] = set()

    def _add_if_exists(rel_test: str) -> None:
        if (repo_root / rel_test).is_file():
            matched.add(rel_test)

    for raw in changed_paths:
        norm = raw.replace("\\", "/")
        if not norm.endswith(".py"):
            continue
        if norm.startswith("tests/"):
            if Path(norm).name.startswith("test_"):
                _add_if_exists(norm)
            continue
        if norm.startswith("tools/hooks/"):
            _add_if_exists("tests/test_hooks.py")
        elif norm == "tools/packs.py":
            _add_if_exists("tests/test_packs.py")
        elif norm in ("tools/workflow.py", "tools/hook_configs.py"):
            _add_if_exists("tests/test_workflow.py")
        elif norm == "tools/checks/coverage_gate.py":
            _add_if_exists("tests/test_coverage_perf.py")
            _add_if_exists("tests/test_checks.py")
        elif norm.startswith("tools/checks/"):
            _add_if_exists("tests/test_checks.py")
            if norm in ("tools/checks/config.py", "tools/checks/runner.py"):
                _add_if_exists("tests/test_changed_mode.py")
        stem = Path(norm).stem
        if stem and stem != "__init__":
            _add_if_exists(f"tests/test_{stem}.py")
    return sorted(matched)


def _run_changed_tests(repo_root: Path, test_files: Sequence[str]) -> StepOutcome:
    if not test_files:
        return StepOutcome(
            "tests:changed", "SKIP", "No matching test modules for changed files"
        )
    if importlib.util.find_spec("pytest") is not None:
        cmd = [sys.executable, "-m", "pytest", "-q", *test_files]
    else:
        cmd = [sys.executable, "-m", "unittest", *test_files]
    ok, out = run_cmd(cmd, repo_root, print_on_fail=False)
    if not ok and out:
        print(out)
    detail = (
        f"{len(test_files)} test module(s) passed"
        if ok
        else (out.splitlines()[-1][:240] if out else "Targeted tests failed")
    )
    return StepOutcome("tests:changed", "PASS" if ok else "FAIL", detail)


def _run_stack_linters_captured(
    repo_root: Path,
    stacks: list[str],
    *,
    rel_paths: Sequence[str] | None = None,
    changed_only: bool = False,
) -> tuple[list[StepOutcome], list[str]]:
    outcomes: list[StepOutcome] = []
    logs: list[str] = []

    if "python" in stacks:
        py_files = _list_python_files(repo_root, rel_paths)
        py_rel = [p.relative_to(repo_root).as_posix() for p in py_files]
        if not changed_only or py_rel:
            outcomes.append(check_python_syntax(repo_root, rel_paths))
            if not py_rel:
                outcomes.append(
                    StepOutcome("python:ruff", "SKIP", "no target Python files")
                )
            elif shutil.which("ruff"):
                ok, out = run_cmd(
                    ["ruff", "check", "--", *py_rel], repo_root, print_on_fail=False
                )
                if not ok and out:
                    logs.append(out)
                outcomes.append(
                    StepOutcome("python:ruff", "PASS" if ok else "FAIL", out[:240])
                )
            else:
                outcomes.append(StepOutcome("python:ruff", "SKIP", "ruff not installed"))
        if not changed_only and shutil.which("mypy") and (repo_root / "pyproject.toml").is_file():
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
    changed_only: bool = False,
) -> list[StepOutcome]:
    outcomes, logs = _run_stack_linters_captured(
        repo_root, stacks, rel_paths=rel_paths, changed_only=changed_only
    )
    for msg in logs:
        print(msg)
    return outcomes


def _run_workflow_captured(repo_root: Path) -> tuple[StepOutcome, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        wf_ok = workflow.cmd_check(repo_root) == 0
    return StepOutcome("workflow:check", "PASS" if wf_ok else "FAIL"), buf.getvalue().rstrip()


def _run_changed_suite(repo_root: Path, stacks: list[str]) -> list[StepOutcome]:
    changed = git_changed_files(repo_root)
    if not changed:
        return [StepOutcome("changed:clean", "PASS", "No modified or untracked files")]

    outcomes: list[StepOutcome] = []
    if _needs_workflow_check(changed):
        wf_outcome, wf_out = _run_workflow_captured(repo_root)
        if wf_out:
            print(wf_out)
        outcomes.append(wf_outcome)

    sec_rc, sec_out = run_secret_scan(repo_root, changed)
    print(sec_out)
    outcomes.append(StepOutcome("security:secrets", "PASS" if sec_rc == 0 else "FAIL"))

    size_rc, size_out = run_file_size_check(
        repo_root, changed, ratchet_against_head=True
    )
    print(size_out)
    outcomes.append(StepOutcome("hygiene:file-size", "PASS" if size_rc == 0 else "FAIL"))

    affected = _affected_stacks(stacks, changed)
    if affected:
        outcomes.extend(
            run_stack_linters(
                repo_root, affected, rel_paths=changed, changed_only=True
            )
        )

    if any(p.endswith(".py") for p in changed):
        matched_tests = discover_changed_tests(repo_root, changed)
        outcomes.append(_run_changed_tests(repo_root, matched_tests))
    return outcomes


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
    if mode == "changed":
        return _run_changed_suite(repo_root, stacks)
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
        choices=("detect", "changed", "pre-commit", "ci", "full"),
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
