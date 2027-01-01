"""Stack-aware test and line-coverage threshold gate (zero external dependencies)."""
from __future__ import annotations

import argparse
import ast
import importlib.util
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import FrameType
from typing import Any, TypeVar

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.checks.config import (
    IGNORED_DIRS,
    detect_node_pm,
    find_repo_root,
    iter_repo_files,
    load_config,
)

_MISSING = object()
_T = TypeVar("_T")
_WORKER_CODE_CACHE: str | None = None


@dataclass(frozen=True)
class CoverageResult:
    stack: str
    passed: bool
    line_percent: float | None
    threshold: float
    details: str


def is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If):
        return False
    test = node.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1 or len(test.comparators) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq):
        return False
    left, right = test.left, test.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(right, ast.Constant)
        and right.value == "__main__"
    )


def collect_executable_lines(py_file: Path) -> set[int]:
    """Return executable statement line numbers, excluding docstrings and __main__ guards."""
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))
    lines: set[int] = set()

    def walk_block(stmts: list[ast.stmt], is_container: bool) -> None:
        for idx, stmt in enumerate(stmts):
            if (
                idx == 0
                and is_container
                and isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            if is_main_guard(stmt):
                continue
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
                continue
            if hasattr(stmt, "lineno"):
                lines.add(stmt.lineno)
            for child_attr in ("body", "orelse", "finalbody"):
                child = getattr(stmt, child_attr, None)
                if isinstance(child, list):
                    walk_block(
                        child,
                        isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)),
                    )
            if isinstance(stmt, ast.Try):
                for handler in stmt.handlers:
                    if hasattr(handler, "lineno"):
                        lines.add(handler.lineno)
                    walk_block(handler.body, False)

    walk_block(tree.body, True)
    return lines


def resolve_python_source_dirs(repo_root: Path, configured: list[str] | str) -> list[str]:
    if isinstance(configured, list):
        return [str(d) for d in configured]
    dirs: list[str] = []
    for candidate in ("src", "app"):
        base = repo_root / candidate
        if base.is_dir() and iter_repo_files(repo_root, base, (".py",)):
            dirs.append(candidate)
    if (repo_root / "tests/test_workflow.py").is_file() and (repo_root / "tools").is_dir():
        dirs.append("tools")
    return dirs


def discover_python_sources(repo_root: Path, source_dirs: list[str]) -> list[Path]:
    files: list[Path] = []
    for rel in source_dirs:
        base = repo_root / rel
        if not base.is_dir():
            continue
        for py in iter_repo_files(repo_root, base, (".py",)):
            if py.name.startswith("test_") or py.name.endswith("_test.py"):
                continue
            files.append(py.resolve())
    return files


def has_python_tests(tests_dir: Path) -> bool:
    if not tests_dir.is_dir():
        return False
    return any(
        p.name.startswith("test") or p.name.endswith("_test.py")
        for p in iter_repo_files(tests_dir, suffixes=(".py",))
    )


def _resolve_repo_source(
    filename: str, repo_prefix: str, ignored_dirs: frozenset[str]
) -> str | None:
    if not filename or filename.startswith("<"):
        return None
    resolved = os.path.realpath(filename)
    if not resolved.startswith(repo_prefix):
        return None
    rel_parts = resolved[len(repo_prefix) :].split(os.sep)
    if not rel_parts or rel_parts[0] == "tests" or any(part in ignored_dirs for part in rel_parts):
        return None
    return resolved


def _make_line_tracer(target: set[int]) -> Callable[[FrameType, str, Any], Any]:
    def _line_trace(frame: FrameType, event: str, _arg: Any) -> Any:
        if event == "line":
            target.add(frame.f_lineno)
        return _line_trace

    return _line_trace


def run_with_settrace(
    repo_root: Path,
    fn: Callable[[], _T],
    ignored_dirs: frozenset[str] = IGNORED_DIRS,
) -> tuple[_T, dict[Path, set[int]]]:
    """Run fn under a filename-cached sys.settrace scoped to repo source files."""
    repo_real = os.path.realpath(str(repo_root))
    repo_prefix = repo_real if repo_real.endswith(os.sep) else repo_real + os.sep
    hits: dict[Path, set[int]] = {}
    tracer_cache: dict[str, Callable[[FrameType, str, Any], Any] | None] = {}

    def _trace_call(frame: FrameType, event: str, _arg: Any) -> Any:
        if event != "call":
            return None
        fname = frame.f_code.co_filename
        line_tracer = tracer_cache.get(fname, _MISSING)
        if line_tracer is _MISSING:
            resolved = _resolve_repo_source(fname, repo_prefix, ignored_dirs)
            if resolved is None:
                line_tracer = None
            else:
                target = hits.setdefault(Path(resolved), set())
                line_tracer = _make_line_tracer(target)
            tracer_cache[fname] = line_tracer
        return line_tracer

    prev_trace = sys.gettrace()
    sys.settrace(_trace_call)
    try:
        result = fn()
    finally:
        sys.settrace(prev_trace)
    return result, hits


def run_with_monitoring(
    repo_root: Path,
    fn: Callable[[], _T],
    ignored_dirs: frozenset[str] = IGNORED_DIRS,
) -> tuple[_T, dict[Path, set[int]]]:
    """Run fn under PEP 669 sys.monitoring scoped to repo source files."""
    mon = sys.monitoring
    tool_id: int | None = None
    for candidate in (mon.COVERAGE_ID, 2, 3, 4):
        try:
            mon.use_tool_id(candidate, "coverage_gate")
        except ValueError:
            continue
        tool_id = candidate
        break
    if tool_id is None:
        return run_with_settrace(repo_root, fn, ignored_dirs)

    repo_real = os.path.realpath(str(repo_root))
    repo_prefix = repo_real if repo_real.endswith(os.sep) else repo_real + os.sep
    hits: dict[Path, set[int]] = {}
    file_cache: dict[str, set[int] | None] = {}
    instrumented_codes: set[Any] = set()

    def _on_py_start(code: Any, _offset: int) -> Any:
        fname = code.co_filename
        target = file_cache.get(fname, _MISSING)
        if target is _MISSING:
            resolved = _resolve_repo_source(fname, repo_prefix, ignored_dirs)
            target = None if resolved is None else hits.setdefault(Path(resolved), set())
            file_cache[fname] = target
        if target is None:
            return mon.DISABLE
        if code not in instrumented_codes:
            instrumented_codes.add(code)
            mon.set_local_events(tool_id, code, mon.events.LINE)
        return None

    def _on_line(code: Any, line_number: int) -> Any:
        target = file_cache.get(code.co_filename)
        if target is None:
            return mon.DISABLE
        target.add(line_number)
        return None

    try:
        mon.register_callback(tool_id, mon.events.PY_START, _on_py_start)
        mon.register_callback(tool_id, mon.events.LINE, _on_line)
        mon.set_events(tool_id, mon.events.PY_START)
        result = fn()
    finally:
        mon.set_events(tool_id, 0)
        for code in instrumented_codes:
            mon.set_local_events(tool_id, code, 0)
        mon.register_callback(tool_id, mon.events.PY_START, None)
        mon.register_callback(tool_id, mon.events.LINE, None)
        mon.free_tool_id(tool_id)
    return result, hits


def run_with_coverage_py(
    repo_root: Path,
    fn: Callable[[], _T],
    ignored_dirs: frozenset[str] = IGNORED_DIRS,
) -> tuple[_T, dict[Path, set[int]]] | None:
    """Run fn under coverage.py CTracer if available; return None to fall back."""
    if importlib.util.find_spec("coverage") is None:
        return None
    repo_real = os.path.realpath(str(repo_root))
    repo_prefix = repo_real if repo_real.endswith(os.sep) else repo_real + os.sep
    omit = [os.path.join(repo_real, "tests", "*")]
    for d in sorted(ignored_dirs):
        omit.append(os.path.join(repo_real, d, "*"))
    cov: Any = None
    started = False
    try:
        import coverage

        cov = coverage.Coverage(
            data_file=None,
            branch=False,
            source=[repo_real],
            omit=omit,
        )
        cov.start()
        started = True
    except Exception:
        if started and cov is not None:
            cov.stop()
        return None
    try:
        result = fn()
    finally:
        cov.stop()
    hits: dict[Path, set[int]] = {}
    cov_data = cov.get_data()
    for fname in cov_data.measured_files():
        resolved = _resolve_repo_source(fname, repo_prefix, ignored_dirs)
        if resolved is None:
            continue
        lines = cov_data.lines(fname)
        if lines:
            hits[Path(resolved)] = set(lines)
    return result, hits


def run_with_repo_tracer(
    repo_root: Path,
    fn: Callable[[], _T],
    ignored_dirs: frozenset[str] = IGNORED_DIRS,
) -> tuple[_T, dict[Path, set[int]]]:
    """Run fn with sys.monitoring (3.12+), coverage.py CTracer (<3.12), or settrace."""
    if hasattr(sys, "monitoring"):
        return run_with_monitoring(repo_root, fn, ignored_dirs)
    if sys.version_info < (3, 12):
        cov_result = run_with_coverage_py(repo_root, fn, ignored_dirs)
        if cov_result is not None:
            return cov_result
    return run_with_settrace(repo_root, fn, ignored_dirs)


def _build_worker_code() -> str:
    global _WORKER_CODE_CACHE
    if _WORKER_CODE_CACHE is not None:
        return _WORKER_CODE_CACHE
    # Inline tracer source so the worker does not pre-import coverage_gate before tracing starts.
    tracer_src = "\n\n".join(
        inspect.getsource(fn)
        for fn in (
            _resolve_repo_source,
            _make_line_tracer,
            run_with_settrace,
            run_with_monitoring,
            run_with_coverage_py,
            run_with_repo_tracer,
        )
    )
    _WORKER_CODE_CACHE = (
        "from __future__ import annotations\n"
        "import importlib.util\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "import unittest\n"
        "from collections.abc import Callable\n"
        "from pathlib import Path\n"
        "from types import FrameType\n"
        "from typing import Any, TypeVar\n"
        f"IGNORED_DIRS = frozenset({sorted(IGNORED_DIRS)!r})\n"
        "_MISSING = object()\n"
        "_T = TypeVar('_T')\n"
        f"{tracer_src}\n"
        "repo, tests_dir, out_file = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "sys.path.insert(0, repo)\n"
        "has_pytest = importlib.util.find_spec('pytest') is not None\n"
        "def _run():\n"
        "    if has_pytest:\n"
        "        import pytest\n"
        "        rc = int(pytest.main(['-q', tests_dir]))\n"
        "        return {'ok': rc == 0, 'failures': 0 if rc == 0 else 1, 'errors': 0}\n"
        "    top = repo if (Path(tests_dir) / '__init__.py').is_file() else tests_dir\n"
        "    suite = unittest.TestLoader().discover(tests_dir, top_level_dir=top)\n"
        "    res = unittest.TextTestRunner(verbosity=1).run(suite)\n"
        "    return {'ok': res.wasSuccessful(), 'failures': len(res.failures), 'errors': len(res.errors)}\n"
        "outcome, raw_hits = run_with_repo_tracer(Path(repo), _run, IGNORED_DIRS)\n"
        "outcome['hits'] = {str(k): sorted(v) for k, v in raw_hits.items() if v}\n"
        "Path(out_file).write_text(json.dumps(outcome), encoding='utf-8')\n"
    )
    return _WORKER_CODE_CACHE


def run_traced_unittest_worker(repo_root: Path, tests_dir: Path) -> tuple[bool, str, dict[Path, set[int]]]:
    """Run pytest (if installed) or unittest in a fresh process with repo-scoped tracing."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        report_path = Path(tmp.name)
    worker_code = _build_worker_code()
    try:
        proc = subprocess.run(
            [sys.executable, "-c", worker_code, str(repo_root), str(tests_dir), str(report_path)],
            cwd=repo_root,
            check=False,
        )
        if proc.returncode != 0 or not report_path.is_file():
            return False, "Test worker process crashed.", {}
        data = json.loads(report_path.read_text(encoding="utf-8"))
        hits = {Path(k): set(v) for k, v in data.get("hits", {}).items()}
        if not data.get("ok"):
            return (
                False,
                f"Unit tests failed ({data.get('failures', 0)} failures, {data.get('errors', 0)} errors).",
                hits,
            )
        return True, "", hits
    finally:
        report_path.unlink(missing_ok=True)


def run_python_stdlib_coverage(
    repo_root: Path, threshold: float, enforce: bool, source_dirs: list[str]
) -> CoverageResult:
    tests_dir = repo_root / "tests"
    if not has_python_tests(tests_dir):
        return CoverageResult("python", True, None, threshold, "No Python tests in tests/.")

    ok_tests, err_msg, executed_by_file = run_traced_unittest_worker(repo_root, tests_dir)
    if not ok_tests:
        return CoverageResult("python", False, 0.0, threshold, err_msg)

    source_files = discover_python_sources(repo_root, source_dirs)
    total_exec = 0
    total_hit = 0
    per_file_low: list[str] = []
    for src in source_files:
        exec_lines = collect_executable_lines(src)
        if not exec_lines:
            continue
        hit_lines = exec_lines & executed_by_file.get(src, set())
        total_exec += len(exec_lines)
        total_hit += len(hit_lines)
        file_pct = (len(hit_lines) / len(exec_lines)) * 100.0
        if file_pct < threshold:
            rel = src.relative_to(repo_root.resolve()).as_posix()
            per_file_low.append(f"{rel}: {file_pct:.1f}%")

    if total_exec == 0:
        return CoverageResult("python", True, 100.0, threshold, "No executable Python lines found.")

    pct = (total_hit / total_exec) * 100.0
    ok = (not enforce) or (pct >= threshold)
    summary = f"Line coverage: {pct:.1f}% ({total_hit}/{total_exec} lines, min {threshold:.0f}%)"
    if per_file_low and not ok:
        summary += " | Below threshold: " + ", ".join(per_file_low[:5])
    return CoverageResult("python", ok, pct, threshold, summary)


def run_node_coverage(repo_root: Path, threshold: float, enforce: bool) -> CoverageResult:
    pkg_json = repo_root / "package.json"
    if not pkg_json.is_file():
        return CoverageResult("node", True, None, threshold, "No package.json.")
    data = json.loads(pkg_json.read_text(encoding="utf-8"))
    scripts = data.get("scripts") or {}
    if not (repo_root / "node_modules").is_dir():
        return CoverageResult(
            "node", True, None, threshold, "Skipped Node tests (node_modules not installed)."
        )
    pm = detect_node_pm(repo_root)
    if not pm:
        return CoverageResult("node", True, None, threshold, "Skipped Node tests (package manager not found).")
    script_name = "test:coverage" if "test:coverage" in scripts else ("test" if "test" in scripts else None)
    if not script_name:
        return CoverageResult("node", True, None, threshold, "No test script defined in package.json.")

    proc = subprocess.run([pm, "run", script_name], cwd=repo_root, check=False)
    if proc.returncode != 0:
        return CoverageResult("node", False, 0.0, threshold, f"`{pm} run {script_name}` failed.")

    summary_file = repo_root / "coverage/coverage-summary.json"
    if summary_file.is_file():
        cov = json.loads(summary_file.read_text(encoding="utf-8"))
        pct = float(cov.get("total", {}).get("lines", {}).get("pct", 0.0))
        ok = (not enforce) or (pct >= threshold)
        return CoverageResult(
            "node", ok, pct, threshold, f"Node line coverage: {pct:.1f}% (min {threshold:.0f}%)"
        )
    return CoverageResult(
        "node",
        True,
        None,
        threshold,
        f"`{pm} run {script_name}` passed (no coverage/coverage-summary.json emitted).",
    )


def run_go_coverage(repo_root: Path, threshold: float, enforce: bool) -> CoverageResult:
    if not (repo_root / "go.mod").is_file():
        return CoverageResult("go", True, None, threshold, "No go.mod.")
    if not shutil.which("go"):
        return CoverageResult("go", True, None, threshold, "Skipped Go tests (`go` not installed).")
    with tempfile.NamedTemporaryFile(suffix=".out", delete=False) as tmp:
        profile = Path(tmp.name)
    try:
        proc = subprocess.run(
            ["go", "test", f"-coverprofile={profile}", "./..."], cwd=repo_root, check=False
        )
        if proc.returncode != 0:
            return CoverageResult("go", False, 0.0, threshold, "`go test` failed.")
        func_out = subprocess.run(
            ["go", "tool", "cover", f"-func={profile}"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        match = re.search(r"total:\s+\(statements\)\s+([0-9.]+)%", func_out.stdout)
        if match:
            pct = float(match.group(1))
            ok = (not enforce) or (pct >= threshold)
            return CoverageResult(
                "go", ok, pct, threshold, f"Go coverage: {pct:.1f}% (min {threshold:.0f}%)"
            )
        return CoverageResult("go", True, None, threshold, "`go test` passed.")
    finally:
        profile.unlink(missing_ok=True)


def run_rust_coverage(repo_root: Path, threshold: float, enforce: bool) -> CoverageResult:
    if not (repo_root / "Cargo.toml").is_file():
        return CoverageResult("rust", True, None, threshold, "No Cargo.toml.")
    if not shutil.which("cargo"):
        return CoverageResult("rust", True, None, threshold, "Skipped Rust tests (`cargo` not installed).")
    proc = subprocess.run(["cargo", "test"], cwd=repo_root, check=False)
    if proc.returncode != 0:
        return CoverageResult("rust", False, 0.0, threshold, "`cargo test` failed.")
    return CoverageResult(
        "rust", True, None, threshold, "`cargo test` passed (install cargo-llvm-cov for line %)."
    )


def run_coverage_gate(repo_root: Path, stacks: list[str] | None = None) -> list[CoverageResult]:
    cfg = load_config(repo_root).get("coverage", {})
    threshold = float(cfg.get("minLinePercent", 80))
    enforce = bool(cfg.get("enforce", True))
    py_dirs = resolve_python_source_dirs(repo_root, cfg.get("pythonSourceDirs", "auto"))

    selected = stacks or []
    if not selected:
        if (repo_root / "tests").is_dir() or (repo_root / "pyproject.toml").is_file():
            selected.append("python")
        if (repo_root / "package.json").is_file():
            selected.append("node")
        if (repo_root / "go.mod").is_file():
            selected.append("go")
        if (repo_root / "Cargo.toml").is_file():
            selected.append("rust")

    results: list[CoverageResult] = []
    for stack in selected:
        if stack == "python":
            results.append(run_python_stdlib_coverage(repo_root, threshold, enforce, py_dirs))
        elif stack == "node":
            results.append(run_node_coverage(repo_root, threshold, enforce))
        elif stack == "go":
            results.append(run_go_coverage(repo_root, threshold, enforce))
        elif stack == "rust":
            results.append(run_rust_coverage(repo_root, threshold, enforce))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("--stack", action="append", choices=("python", "node", "go", "rust"))
    args = parser.parse_args(argv)

    repo_root = find_repo_root(args.repo)
    results = run_coverage_gate(repo_root, args.stack)
    failed = False
    for res in results:
        status = "PASS" if res.passed else "FAIL"
        print(f"[coverage:{res.stack}] {status} - {res.details}")
        if not res.passed:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
