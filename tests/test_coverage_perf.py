"""Unit tests for repo-scoped coverage tracers (sys.settrace and sys.monitoring)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import types
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tools.checks import coverage_gate


def _load_module_from_path(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeMonitoringEvents:
    PY_START = 1
    LINE = 2


class _FakeMonitoring:
    """Minimal PEP 669 stub so the monitoring code path is exercised on Python 3.9-3.11."""

    COVERAGE_ID = 1
    DISABLE = object()
    events = _FakeMonitoringEvents()

    def __init__(self, busy_ids: set[int] | None = None) -> None:
        self.busy_ids = set(busy_ids or ())
        self.active_ids: set[int] = set()
        self.global_events: dict[int, int] = {}
        self.local_events: dict[tuple[int, Any], int] = {}
        self.callbacks: dict[tuple[int, int], Callable[..., Any] | None] = {}
        self.freed_ids: list[int] = []

    def use_tool_id(self, tool_id: int, _name: str) -> None:
        if tool_id in self.busy_ids or tool_id in self.active_ids:
            raise ValueError(f"tool id {tool_id} already in use")
        self.active_ids.add(tool_id)

    def free_tool_id(self, tool_id: int) -> None:
        self.active_ids.discard(tool_id)
        self.freed_ids.append(tool_id)

    def register_callback(
        self, tool_id: int, event: int, callback: Callable[..., Any] | None
    ) -> None:
        self.callbacks[(tool_id, event)] = callback

    def set_events(self, tool_id: int, events: int) -> None:
        self.global_events[tool_id] = events

    def set_local_events(self, tool_id: int, code: Any, events: int) -> None:
        self.local_events[(tool_id, code)] = events


class _FakeCode:
    def __init__(self, co_filename: str) -> None:
        self.co_filename = co_filename


class RepoTracerTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "tests").mkdir(parents=True)
        (self.repo / "build").mkdir(parents=True)
        self.outside = self.root / "outside.py"

        self.src_file = self.repo / "src/calc.py"
        self.src_file.write_text(
            "def add(a: int, b: int) -> int:\n"
            "    total = a + b\n"
            "    return total\n",
            encoding="utf-8",
        )
        self.test_file = self.repo / "tests/helper_t.py"
        self.test_file.write_text(
            "def run_helper(fn):\n"
            "    return fn(2, 3)\n",
            encoding="utf-8",
        )
        self.ignored_file = self.repo / "build/gen.py"
        self.ignored_file.write_text(
            "def ignored_fn(x: int) -> int:\n"
            "    return x * 2\n",
            encoding="utf-8",
        )
        self.outside.write_text(
            "def spin(n: int) -> int:\n"
            "    acc = 0\n"
            "    for i in range(n):\n"
            "        acc += i\n"
            "    return acc\n",
            encoding="utf-8",
        )

    def _run_workload(self) -> tuple[int, int, int]:
        src_mod = _load_module_from_path("_cov_src", self.src_file)
        test_mod = _load_module_from_path("_cov_test", self.test_file)
        ignored_mod = _load_module_from_path("_cov_ignored", self.ignored_file)
        outside_mod = _load_module_from_path("_cov_outside", self.outside)
        return (
            test_mod.run_helper(src_mod.add),
            ignored_mod.ignored_fn(4),
            outside_mod.spin(200),
        )

    def test_settrace_scopes_hits_and_restores_previous_tracer(self) -> None:
        sentinel_calls: list[str] = []

        def _sentinel(_frame: Any, event: str, _arg: Any) -> Any:
            sentinel_calls.append(event)
            return None

        prev = sys.gettrace()
        sys.settrace(_sentinel)
        try:
            result, hits = coverage_gate.run_with_settrace(self.repo, self._run_workload)
            self.assertIs(sys.gettrace(), _sentinel)
            with self.assertRaises(RuntimeError):
                coverage_gate.run_with_settrace(
                    self.repo, lambda: (_ for _ in ()).throw(RuntimeError("boom"))
                )
            self.assertIs(sys.gettrace(), _sentinel)
        finally:
            sys.settrace(prev)

        self.assertEqual(result[0], 5)
        self.assertEqual(result[1], 8)
        self.assertIn(self.src_file.resolve(), hits)
        self.assertTrue({1, 2, 3}.issubset(hits[self.src_file.resolve()]))
        self.assertNotIn(self.test_file.resolve(), hits)
        self.assertNotIn(self.ignored_file.resolve(), hits)
        self.assertNotIn(self.outside.resolve(), hits)
        self.assertTrue(sentinel_calls)

    def test_resolve_repo_source_filters_external_tests_and_ignored_dirs(self) -> None:
        nested_root = self.root / "build" / "my-repo"
        nested_src = nested_root / "src/mod.py"
        nested_ignored = nested_root / "build/out.py"
        nested_tests = nested_root / "tests/test_x.py"
        for p in (nested_src, nested_ignored, nested_tests):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("X = 1\n", encoding="utf-8")
        prefix = str(nested_root.resolve()) + os.sep
        ignored = frozenset({"build", "__pycache__"})
        self.assertIsNone(coverage_gate._resolve_repo_source("", prefix, ignored))
        self.assertIsNone(coverage_gate._resolve_repo_source("<string>", prefix, ignored))
        self.assertIsNone(coverage_gate._resolve_repo_source(str(self.outside), prefix, ignored))
        self.assertIsNone(coverage_gate._resolve_repo_source(str(nested_tests), prefix, ignored))
        self.assertIsNone(coverage_gate._resolve_repo_source(str(nested_ignored), prefix, ignored))
        self.assertEqual(
            coverage_gate._resolve_repo_source(str(nested_src), prefix, ignored),
            str(nested_src.resolve()),
        )

    def test_monitoring_callback_contract_with_fake(self) -> None:
        fake = _FakeMonitoring()
        src_code = _FakeCode(str(self.src_file))
        test_code = _FakeCode(str(self.test_file))
        ignored_code = _FakeCode(str(self.ignored_file))
        outside_code = _FakeCode(str(self.outside))
        synthetic_code = _FakeCode("<string>")

        def _drive() -> str:
            on_start = fake.callbacks[(fake.COVERAGE_ID, fake.events.PY_START)]
            on_line = fake.callbacks[(fake.COVERAGE_ID, fake.events.LINE)]
            if on_start is None or on_line is None:
                self.fail("Expected monitoring callbacks to be registered")
            self.assertIsNone(on_start(src_code, 0))
            self.assertIs(on_start(test_code, 0), fake.DISABLE)
            self.assertIs(on_start(ignored_code, 0), fake.DISABLE)
            self.assertIs(on_start(outside_code, 0), fake.DISABLE)
            self.assertIs(on_start(synthetic_code, 0), fake.DISABLE)
            on_line(src_code, 2)
            on_line(src_code, 3)
            self.assertIs(on_line(outside_code, 1), fake.DISABLE)
            return "ok"

        with patch.object(sys, "monitoring", fake, create=True):
            result, hits = coverage_gate.run_with_monitoring(self.repo, _drive)

        self.assertEqual(result, "ok")
        self.assertEqual(hits, {self.src_file.resolve(): {2, 3}})
        self.assertEqual(fake.active_ids, set())
        self.assertEqual(fake.freed_ids, [fake.COVERAGE_ID])
        self.assertEqual(fake.global_events[fake.COVERAGE_ID], 0)
        self.assertEqual(fake.local_events[(fake.COVERAGE_ID, src_code)], 0)

    def test_monitoring_tracer_scopes_hits_and_cleans_up(self) -> None:
        if not hasattr(sys, "monitoring"):
            return
        tool_ids = (sys.monitoring.COVERAGE_ID, 2, 3, 4)
        tools_before = {tid: sys.monitoring.get_tool(tid) for tid in tool_ids}
        for _ in range(2):
            result, hits = coverage_gate.run_with_monitoring(self.repo, self._run_workload)
            self.assertEqual(result[0], 5)
            self.assertIn(self.src_file.resolve(), hits)
            self.assertTrue({1, 2, 3}.issubset(hits[self.src_file.resolve()]))
            self.assertNotIn(self.test_file.resolve(), hits)
            self.assertNotIn(self.ignored_file.resolve(), hits)
            self.assertNotIn(self.outside.resolve(), hits)
            tools_after = {tid: sys.monitoring.get_tool(tid) for tid in tool_ids}
            self.assertEqual(tools_after, tools_before)

        with self.assertRaises(RuntimeError):
            coverage_gate.run_with_monitoring(
                self.repo, lambda: (_ for _ in ()).throw(RuntimeError("boom"))
            )
        tools_after_err = {tid: sys.monitoring.get_tool(tid) for tid in tool_ids}
        self.assertEqual(tools_after_err, tools_before)

    def test_monitoring_falls_back_to_settrace_when_tool_ids_exhausted(self) -> None:
        fake = _FakeMonitoring(busy_ids={1, 2, 3, 4})
        with patch.object(sys, "monitoring", fake, create=True):
            result, hits = coverage_gate.run_with_monitoring(self.repo, self._run_workload)
        self.assertEqual(result[0], 5)
        self.assertIn(self.src_file.resolve(), hits)
        self.assertNotIn(self.outside.resolve(), hits)

    def test_worker_reports_failures_and_crashes_cleanly(self) -> None:
        tests_dir = self.repo / "tests"
        (tests_dir / "test_sample.py").write_text(
            "import unittest\n"
            "from src.calc import add\n"
            "class CalcTest(unittest.TestCase):\n"
            "    def test_fail(self):\n"
            "        self.assertEqual(add(1, 2), 99)\n",
            encoding="utf-8",
        )
        ok, err, hits = coverage_gate.run_traced_unittest_worker(self.repo, tests_dir)
        self.assertFalse(ok)
        self.assertIn("Unit tests failed (1 failures, 0 errors).", err)
        self.assertIn(self.src_file.resolve(), hits)
        self.assertNotIn((tests_dir / "test_sample.py").resolve(), hits)

        (tests_dir / "test_sample.py").write_text(
            "import unittest\n"
            "from src.calc import add\n"
            "class CalcTest(unittest.TestCase):\n"
            "    def test_pass(self):\n"
            "        self.assertEqual(add(1, 2), 3)\n",
            encoding="utf-8",
        )
        ok_pass, err_pass, pass_hits = coverage_gate.run_traced_unittest_worker(
            self.repo, tests_dir
        )
        self.assertTrue(ok_pass)
        self.assertEqual(err_pass, "")
        self.assertIn(self.src_file.resolve(), pass_hits)
        self.assertNotIn((tests_dir / "test_sample.py").resolve(), pass_hits)

        crash = subprocess.CompletedProcess(args=[], returncode=2, stdout="", stderr="")
        with patch("subprocess.run", return_value=crash):
            ok_crash, err_crash, crash_hits = coverage_gate.run_traced_unittest_worker(
                self.repo, tests_dir
            )
        self.assertFalse(ok_crash)
        self.assertEqual(err_crash, "Test worker process crashed.")
        self.assertEqual(crash_hits, {})

    def test_repo_tracer_skips_heavy_external_loop_quickly(self) -> None:
        outside_mod = _load_module_from_path("_cov_heavy", self.outside)
        src_mod = _load_module_from_path("_cov_fast_src", self.src_file)

        def _heavy() -> tuple[int, int]:
            return src_mod.add(10, 20), outside_mod.spin(20_000)

        start = time.perf_counter()
        (added, spun), hits = coverage_gate.run_with_repo_tracer(self.repo, _heavy)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        self.assertEqual(added, 30)
        self.assertEqual(spun, 199_990_000)
        self.assertIn(self.src_file.resolve(), hits)
        self.assertNotIn(self.outside.resolve(), hits)
        self.assertLess(elapsed_ms, 500.0, f"Repo tracer took {elapsed_ms:.1f} ms")

    def test_coverage_gate_skip_and_auto_branches(self) -> None:
        self.assertTrue(coverage_gate.run_node_coverage(self.repo, 80.0, True).passed)
        self.assertTrue(coverage_gate.run_go_coverage(self.repo, 80.0, True).passed)
        self.assertTrue(coverage_gate.run_rust_coverage(self.repo, 80.0, True).passed)

        (self.repo / "package.json").write_text("{}", encoding="utf-8")
        no_nm = coverage_gate.run_node_coverage(self.repo, 80.0, True)
        self.assertIsNone(no_nm.line_percent)
        (self.repo / "node_modules").mkdir()
        with patch("tools.checks.coverage_gate.detect_node_pm", return_value="npm"):
            no_script = coverage_gate.run_node_coverage(self.repo, 80.0, True)
        self.assertTrue(no_script.passed)

        (self.repo / "go.mod").write_text("module demo\n", encoding="utf-8")
        (self.repo / "Cargo.toml").write_text("[package]\nname='demo'\n", encoding="utf-8")
        with patch("shutil.which", return_value=None):
            self.assertIsNone(coverage_gate.run_go_coverage(self.repo, 80.0, True).line_percent)
            self.assertIsNone(coverage_gate.run_rust_coverage(self.repo, 80.0, True).line_percent)

        self.assertEqual(coverage_gate.resolve_python_source_dirs(self.repo, "auto"), ["src"])
        empty_repo = self.root / "empty-repo"
        empty_repo.mkdir()
        self.assertEqual(coverage_gate.run_coverage_gate(empty_repo), [])
        with patch("shutil.which", return_value=None):
            auto_results = coverage_gate.run_coverage_gate(self.repo)
        self.assertEqual([r.stack for r in auto_results], ["python", "node", "go", "rust"])
        self.assertTrue(all(r.passed for r in auto_results))

        (self.repo / "tests/test_placeholder.py").write_text(
            "import unittest\n", encoding="utf-8"
        )
        with patch(
            "tools.checks.coverage_gate.run_traced_unittest_worker",
            return_value=(True, "", {}),
        ):
            empty = coverage_gate.run_python_stdlib_coverage(self.repo, 80.0, True, ["missing"])
            self.assertEqual(empty.line_percent, 100.0)
        with patch(
            "tools.checks.coverage_gate.run_traced_unittest_worker",
            return_value=(False, "boom", {}),
        ):
            failed = coverage_gate.run_python_stdlib_coverage(self.repo, 80.0, True, ["src"])
            self.assertFalse(failed.passed)

    def test_coverage_py_ctracer_path_and_fallbacks(self) -> None:
        # Missing coverage.py returns None cleanly
        with patch("importlib.util.find_spec", return_value=None):
            self.assertIsNone(coverage_gate.run_with_coverage_py(self.repo, lambda: 7))

        # Happy path with fake coverage.py module under a repo whose parent contains "build"
        nested_repo = self.root / "build" / "nested-repo"
        nested_src = nested_repo / "src/mod.py"
        nested_empty = nested_repo / "src/empty.py"
        nested_test = nested_repo / "tests/test_mod.py"
        nested_ignored = nested_repo / "build/gen.py"
        for p in (nested_src, nested_empty, nested_test, nested_ignored):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("X = 1\n", encoding="utf-8")

        events: list[str] = []
        captured_kwargs: dict[str, Any] = {}

        class _FakeCovData:
            def measured_files(self) -> list[str]:
                return [
                    str(nested_src),
                    str(nested_empty),
                    str(nested_test),
                    str(nested_ignored),
                    str(self.outside_path),
                ]

            def __init__(self, outside_path: Path) -> None:
                self.outside_path = outside_path

            def lines(self, fname: str) -> list[int] | None:
                if fname == str(nested_empty):
                    return []
                return [1, 3]

        outside_path = self.outside

        class _FakeCoverage:
            def __init__(self, **kwargs: Any) -> None:
                captured_kwargs.update(kwargs)

            def start(self) -> None:
                events.append("start")

            def stop(self) -> None:
                events.append("stop")

            def get_data(self) -> _FakeCovData:
                return _FakeCovData(outside_path)

        fake_mod = types.SimpleNamespace(Coverage=_FakeCoverage)
        with patch("importlib.util.find_spec", return_value=object()), patch.dict(
            sys.modules, {"coverage": fake_mod}
        ):
            res = coverage_gate.run_with_coverage_py(nested_repo, lambda: "done")
            self.assertEqual(res, ("done", {nested_src.resolve(): {1, 3}}))
            self.assertEqual(events, ["start", "stop"])
            self.assertIsNone(captured_kwargs["data_file"])
            self.assertFalse(captured_kwargs["branch"])
            self.assertNotIn("*/build/*", captured_kwargs["omit"])

            # fn() exception propagates and still calls stop()
            events.clear()
            with self.assertRaises(RuntimeError):
                coverage_gate.run_with_coverage_py(
                    nested_repo, lambda: (_ for _ in ()).throw(RuntimeError("boom"))
                )
            self.assertEqual(events, ["start", "stop"])

        # Init failure falls back cleanly (returns None)
        class _BrokenCoverage:
            def __init__(self, **_kwargs: Any) -> None:
                raise RuntimeError("no ctr")

        broken_mod = types.SimpleNamespace(Coverage=_BrokenCoverage)
        with patch("importlib.util.find_spec", return_value=object()), patch.dict(
            sys.modules, {"coverage": broken_mod}
        ):
            self.assertIsNone(coverage_gate.run_with_coverage_py(nested_repo, lambda: 1))

        # run_with_repo_tracer dispatches to coverage.py on Python < 3.12
        with patch.object(sys, "version_info", (3, 11, 0)), patch.object(
            sys, "monitoring", None, create=True
        ), patch(
            "tools.checks.coverage_gate.run_with_coverage_py",
            return_value=("cov", {self.src_file.resolve(): {1}}),
        ) as mock_cov, patch("tools.checks.coverage_gate.run_with_settrace") as mock_st:
            out = coverage_gate.run_with_repo_tracer(self.repo, lambda: "x")
        self.assertEqual(out, ("cov", {self.src_file.resolve(): {1}}))
        mock_cov.assert_called_once()
        mock_st.assert_not_called()

        # Falls back to settrace when run_with_coverage_py returns None
        with patch.object(sys, "version_info", (3, 11, 0)), patch.object(
            sys, "monitoring", None, create=True
        ), patch(
            "tools.checks.coverage_gate.run_with_coverage_py",
            return_value=None,
        ), patch(
            "tools.checks.coverage_gate.run_with_settrace",
            return_value=("st", {}),
        ) as mock_st2:
            out2 = coverage_gate.run_with_repo_tracer(self.repo, lambda: "x")
        self.assertEqual(out2, ("st", {}))
        mock_st2.assert_called_once()


if __name__ == "__main__":
    unittest.main()
