"""Behavioral tests for checks: config, secrets, file-size ratchet, commit-msg, runner, coverage."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.checks import commit_msg, config, coverage_gate, file_size, runner, secrets


def init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)


class ConfigTests(unittest.TestCase):
    def test_load_config_merges_overrides_with_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text(
                json.dumps({"coverage": {"minLinePercent": 90}}), encoding="utf-8"
            )
            loaded = config.load_config(root)
            self.assertEqual(loaded["coverage"]["minLinePercent"], 90)
            self.assertTrue(loaded["coverage"]["enforce"])
            self.assertEqual(loaded["fileSize"]["maxTokens"], 8000)


class SecretScanTests(unittest.TestCase):
    def test_detects_real_tokens_and_ignores_placeholders(self) -> None:
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        real_aws = "AKIA" + "Z7Q9M2L4X8R5K3N2"
        self.assertEqual(secrets.scan_text(f"KEY = '{fake_aws}'", "a.py"), [])
        found = secrets.scan_text(f"KEY = '{real_aws}'", "a.py")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].kind, "AWS Access Key")

        db_leak = "postgres://admin:S3cur3Pr0dPass!@db.prod.internal:5432/app"
        db_local = "postgres://admin:S3cur3Pr0dPass!@localhost:5432/app"
        self.assertEqual(len(secrets.scan_text(db_leak, "cfg.py")), 1)
        self.assertEqual(secrets.scan_text(db_local, "cfg.py"), [])

    def test_respects_inline_ignore_and_allowlist(self) -> None:
        token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ9847261950"
        self.assertEqual(
            secrets.scan_text(f"TOKEN = '{token}'  # secret-scan-ignore", "app.py"), []
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text(
                json.dumps({"secrets": {"enabled": True, "allowlistPaths": ["fixtures/"]}}),
                encoding="utf-8",
            )
            (root / "fixtures").mkdir()
            (root / "fixtures/sample.py").write_text(f"T = '{token}'\n", encoding="utf-8")
            (root / "src.py").write_text(f"T = '{token}'\n", encoding="utf-8")
            self.assertEqual(secrets.scan_paths(root, ["fixtures/sample.py"]), [])
            self.assertEqual(len(secrets.scan_paths(root, ["src.py"])), 1)
            self.assertEqual(secrets.main(["--repo", str(root), "src.py"]), 1)
            self.assertEqual(secrets.main(["--repo", str(root), "fixtures/sample.py"]), 0)


class FileSizeRatchetTests(unittest.TestCase):
    def test_ratchet_blocks_new_oversized_and_growth_but_allows_shrink_and_optout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root)
            (root / "checks.json").write_text(
                json.dumps({"fileSize": {"maxTokens": 20, "bytesPerToken": 4}}),
                encoding="utf-8",
            )
            # Commit a pre-existing oversized file (120 bytes = 30 tokens > 20)
            legacy = root / "legacy.py"
            legacy.write_text("x = '" + ("a" * 110) + "'\n", encoding="utf-8")
            subprocess.run(["git", "add", "checks.json", "legacy.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "chore: seed"], cwd=root, check=True)

            # Growing legacy.py fails staged ratchet
            legacy.write_text("x = '" + ("a" * 150) + "'\n", encoding="utf-8")
            subprocess.run(["git", "add", "legacy.py"], cwd=root, check=True)
            self.assertEqual(file_size.main(["--staged", "--repo", str(root)]), 1)

            # Shrinking legacy.py passes staged ratchet even if still > 20 tokens
            legacy.write_text("x = '" + ("a" * 95) + "'\n", encoding="utf-8")
            subprocess.run(["git", "add", "legacy.py"], cwd=root, check=True)
            self.assertEqual(file_size.main(["--staged", "--repo", str(root)]), 0)

            # New oversized file fails unless opted out with pragma
            new_big = root / "new_big.py"
            new_big.write_text("y = '" + ("b" * 120) + "'\n", encoding="utf-8")
            subprocess.run(["git", "add", "new_big.py"], cwd=root, check=True)
            self.assertEqual(file_size.main(["--staged", "--repo", str(root)]), 1)

            new_big.write_text(
                "# @ratchet-files-ignore: single lookup table\ny = '" + ("b" * 120) + "'\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "new_big.py"], cwd=root, check=True)
            self.assertEqual(file_size.main(["--staged", "--repo", str(root)]), 0)

    def test_gitattributes_linguist_generated_is_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text(
                json.dumps({"fileSize": {"maxTokens": 10, "bytesPerToken": 4}}),
                encoding="utf-8",
            )
            (root / ".gitattributes").write_text("generated.py linguist-generated\n", encoding="utf-8")
            (root / "generated.py").write_text("z = '" + ("c" * 200) + "'\n", encoding="utf-8")
            self.assertIsNone(file_size.check_file(root, "generated.py", ratchet_against_head=False))


class CommitMessageTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        (self.repo / "checks.json").write_text("{}", encoding="utf-8")

    def test_accepts_valid_conventional_and_merge_commits(self) -> None:
        ok, _ = commit_msg.validate_commit_message("feat(hooks): add pre-commit secret scan", self.repo)
        self.assertTrue(ok)
        ok_break, _ = commit_msg.validate_commit_message("refactor!: drop legacy format", self.repo)
        self.assertTrue(ok_break)
        ok_merge, _ = commit_msg.validate_commit_message("Merge branch 'main' into feat", self.repo)
        self.assertTrue(ok_merge)

    def test_rejects_invalid_and_empty_messages(self) -> None:
        for bad in ("", "wip", "Fixed stuff", "unknown(core): nope", "feat: " + ("a" * 110)):
            ok, _ = commit_msg.validate_commit_message(bad, self.repo)
            self.assertFalse(ok, f"Expected rejection for: {bad!r}")

    def test_cli_reads_message_file(self) -> None:
        msg = self.repo / "COMMIT_EDITMSG"
        msg.write_text("fix(ci): pin python version\n# comment\n", encoding="utf-8")
        self.assertEqual(commit_msg.main(["--repo", str(self.repo), str(msg)]), 0)
        msg.write_text("bad commit message\n", encoding="utf-8")
        self.assertEqual(commit_msg.main(["--repo", str(self.repo), str(msg)]), 1)


class RunnerAndCoverageTests(unittest.TestCase):
    def test_detect_stacks_recognizes_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
            (root / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")
            (root / "Cargo.toml").write_text("[package]\nname='demo'\n", encoding="utf-8")
            stacks = runner.detect_stacks(root)
            self.assertEqual(stacks, ["node", "go", "rust"])

    def test_collect_executable_lines_skips_docstrings_and_main_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "sample.py"
            sample.write_text(
                '"""Module doc."""\n'
                "from __future__ import annotations\n\n"
                "def add(a: int, b: int) -> int:\n"
                '    """Add two numbers."""\n'
                "    return a + b\n\n"
                'if __name__ == "__main__":\n'
                "    print(add(1, 2))\n",
                encoding="utf-8",
            )
            lines = coverage_gate.collect_executable_lines(sample)
            self.assertIn(4, lines)
            self.assertIn(6, lines)
            self.assertNotIn(1, lines)
            self.assertNotIn(5, lines)
            self.assertNotIn(8, lines)
            self.assertNotIn(9, lines)

    def test_runner_detect_and_precommit_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tools/ok.py").write_text("X = 1\n", encoding="utf-8")
            (root / "checks.json").write_text("{}", encoding="utf-8")
            self.assertEqual(runner.main(["--mode", "detect", "--repo", str(root)]), 0)
            self.assertEqual(runner.main(["--mode", "pre-commit", "--repo", str(root)]), 0)

    def test_python_coverage_gate_passes_and_fails_by_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src/__init__.py").write_text("", encoding="utf-8")
            (root / "src/math_ops.py").write_text(
                "def double(x: int) -> int:\n    return x * 2\n\n"
                "def unused(x: int) -> int:\n    y = x + 1\n    z = y + 2\n    return z\n",
                encoding="utf-8",
            )
            (root / "tests/test_math_ops.py").write_text(
                "import unittest\nfrom src.math_ops import double\n"
                "class T(unittest.TestCase):\n    def test_double(self):\n        self.assertEqual(double(3), 6)\n",
                encoding="utf-8",
            )
            (root / "checks.json").write_text(
                json.dumps({"coverage": {"minLinePercent": 90, "enforce": True, "pythonSourceDirs": ["src"]}}),
                encoding="utf-8",
            )
            self.assertEqual(coverage_gate.main(["--repo", str(root), "--stack", "python"]), 1)

            (root / "checks.json").write_text(
                json.dumps({"coverage": {"minLinePercent": 30, "enforce": True, "pythonSourceDirs": ["src"]}}),
                encoding="utf-8",
            )
            self.assertEqual(coverage_gate.main(["--repo", str(root), "--stack", "python"]), 0)

    def test_node_go_rust_coverage_gates_enforce_threshold(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"name": "demo", "scripts": {"test:coverage": "vitest --coverage"}}),
                encoding="utf-8",
            )
            (root / "node_modules").mkdir()
            (root / "coverage").mkdir()
            (root / "coverage/coverage-summary.json").write_text(
                json.dumps({"total": {"lines": {"pct": 85.0}}}), encoding="utf-8"
            )
            ok_proc = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
            with patch("shutil.which", return_value="/usr/bin/npm"), patch(
                "subprocess.run", return_value=ok_proc
            ):
                res = coverage_gate.run_node_coverage(root, 80.0, True)
                self.assertTrue(res.passed)
                res_low = coverage_gate.run_node_coverage(root, 90.0, True)
                self.assertFalse(res_low.passed)

            (root / "go.mod").write_text("module demo\n", encoding="utf-8")
            go_out = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="total:\t(statements)\t88.5%\n", stderr=""
            )
            with patch("shutil.which", return_value="/usr/bin/go"), patch(
                "subprocess.run", side_effect=[ok_proc, go_out]
            ):
                res_go = coverage_gate.run_go_coverage(root, 80.0, True)
                self.assertTrue(res_go.passed)

            (root / "Cargo.toml").write_text("[package]\nname='demo'\n", encoding="utf-8")
            with patch("shutil.which", return_value="/usr/bin/cargo"), patch(
                "subprocess.run", return_value=ok_proc
            ):
                res_rs = coverage_gate.run_rust_coverage(root, 80.0, True)
                self.assertTrue(res_rs.passed)

    def test_check_python_syntax_catches_syntax_error_and_skips_node_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Legacy Python 2 syntax inside node_modules/ must be ignored
            nm_py = root / "node_modules/node-gyp/legacy_py2.py"
            nm_py.parent.mkdir(parents=True)
            nm_py.write_text("print 'python 2 syntax'\n", encoding="utf-8")
            (root / "good.py").write_text("X = 1\n", encoding="utf-8")
            self.assertEqual(runner.check_python_syntax(root).status, "PASS")

            (root / "bad.py").write_text("def broken(:\n  pass\n", encoding="utf-8")
            outcome = runner.check_python_syntax(root)
            self.assertEqual(outcome.status, "FAIL")

    def test_typescript_tests_dir_without_python_tests_does_not_fail_python_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools").mkdir()
            (root / "tools/helper.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests/home.test.ts").write_text("test('ok', () => {});\n", encoding="utf-8")
            (root / "checks.json").write_text("{}", encoding="utf-8")
            self.assertEqual(coverage_gate.main(["--repo", str(root), "--stack", "python"]), 0)

    def test_git_z_scans_non_ascii_and_spaced_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root)
            (root / "checks.json").write_text("{}", encoding="utf-8")
            tricky = root / "café notes.py"
            token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ9847261950"
            tricky.write_text(f"TOKEN = '{token}'\n", encoding="utf-8")
            subprocess.run(["git", "add", "café notes.py"], cwd=root, check=True)
            self.assertEqual(secrets.main(["--staged", "--repo", str(root)]), 1)

    def test_foundation_python_files_comply_with_ruff_import_and_shebang_rules(self) -> None:
        repo = Path(__file__).resolve().parents[1]
        for folder in ("tools", "tests"):
            base = repo / folder
            if not base.is_dir():
                continue
            for py in sorted(base.rglob("*.py")):
                if "__pycache__" in py.parts:
                    continue
                src = py.read_text(encoding="utf-8")
                lines = src.splitlines()
                if lines and lines[0].startswith("#!") and not os.access(py, os.X_OK):
                    self.fail(f"EXE001 shebang in non-executable file: {py}")
                tree = ast.parse(src, filename=str(py))
                seen_non_import = False
                stdlib_imports: list[str] = []
                stdlib_froms: list[str] = []
                seen_stdlib_from = False
                for stmt in tree.body:
                    if (
                        isinstance(stmt, ast.Expr)
                        and isinstance(stmt.value, ast.Constant)
                        and isinstance(stmt.value.value, str)
                    ):
                        continue
                    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                        if isinstance(stmt, ast.Import) and len(stmt.names) > 1:
                            self.fail(f"E401 multiple imports on one line: {py}:{stmt.lineno}")
                        if seen_non_import and "noqa: E402" not in lines[stmt.lineno - 1]:
                            self.fail(f"E402 unannotated late import: {py}:{stmt.lineno}")
                        if not seen_non_import:
                            if isinstance(stmt, ast.Import):
                                mod = stmt.names[0].name
                                if seen_stdlib_from and not mod.startswith(("tools", "tests")):
                                    self.fail(f"I001 'import {mod}' after 'from ... import': {py}:{stmt.lineno}")
                                stdlib_imports.append(mod)
                            elif stmt.module != "__future__" and not (stmt.module or "").startswith(
                                ("tools", "tests")
                            ):
                                seen_stdlib_from = True
                                stdlib_froms.append(stmt.module or "")
                    else:
                        seen_non_import = True
                self.assertEqual(stdlib_imports, sorted(stdlib_imports), f"I001 unsorted imports in {py}")
                self.assertEqual(stdlib_froms, sorted(stdlib_froms), f"I001 unsorted from-imports in {py}")


if __name__ == "__main__":
    unittest.main()
