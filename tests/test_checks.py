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

from tools import workflow
from tools.checks import commit_msg, config, coverage_gate, file_size, runner, secrets

REPO_ROOT = Path(__file__).resolve().parents[1]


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

    def test_master_secret_regex_and_trigger_cover_all_pattern_families(self) -> None:
        samples = [
            ("Private Key", "-----BEGIN RSA PRIVATE KEY-----"),
            ("AWS Access Key", "AKIA" + "Z7Q9M2L4X8R5K3N2"),
            ("GitHub Token", "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ9847261950"),
            ("GitHub Fine-Grained PAT", "github_pat_" + ("A1b2_" * 10)),
            ("OpenAI / Anthropic Key", "sk-proj-" + ("Ab12Cd34" * 4)),
            ("Stripe Live Key", "rk_live_" + ("9z8Y7x6W" * 4)),
            ("Slack Token", "xoxb-" + "948271635490" + "-" + "AbCdEfGhIjKl"),
            ("Google API Key", "AIza" + "9a8b7c6d5e4f3g2h1i0jK9L8M7N6P5Q4R2S"),
            (
                "Database URL With Credentials",
                "postgresql://svc:S3cr3tPass!@db.internal:5432/prod",
            ),
            (
                "Hardcoded Secret Assignment",
                "API_KEY = '" + ("XyZ9876543210abcdefG" * 2) + "'",
            ),
        ]
        self.assertEqual(len(samples), len(secrets.SECRET_PATTERNS))
        self.assertEqual([kind for kind, _ in samples], [k for k, _ in secrets.SECRET_PATTERNS])
        for kind, sample in samples:
            self.assertTrue(
                secrets._has_trigger_token(sample),
                f"_has_trigger_token missed {kind}",
            )
            self.assertIsNotNone(
                secrets.MASTER_SECRET_RE.search(sample),
                f"MASTER_SECRET_RE missed {kind}",
            )
            found = secrets.scan_text(sample, "sample.py")
            self.assertEqual([f.kind for f in found], [kind], f"scan_text failed for {kind}")

    def test_scan_text_skips_splitlines_on_clean_input_and_scan_paths_skips_binary(self) -> None:
        class SpyStr(str):
            def splitlines(self, keepends: bool = False) -> list[str]:  # type: ignore[override]
                raise AssertionError("splitlines should not run when pre-filter misses")

        self.assertEqual(secrets.scan_text(SpyStr("def clean(x): return x + 1\n"), "ok.py"), [])
        token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ9847261950"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text("{}", encoding="utf-8")
            (root / "blob.dat").write_bytes(b"\x00" * 16 + b"a" * 9000 + token.encode("utf-8"))
            (root / "bad_utf8.txt").write_bytes(b"\xff\xfe\xfd")
            (root / "subdir").mkdir()
            (root / "late_tok.txt").write_text(("a" * 100) + f"\nT = '{token}'\n", encoding="utf-8")
            self.assertEqual(
                secrets.scan_paths(root, ["blob.dat", "bad_utf8.txt", "missing.txt", "subdir"]), []
            )
            found = secrets.scan_paths(root, ["late_tok.txt"])
            self.assertEqual([(f.line, f.kind) for f in found], [(2, "GitHub Token")])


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

    def test_header_only_read_handles_multibyte_utf8_binary_and_preloaded_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text(
                json.dumps({"comment": "@ratchet-files-ignore", "fileSize": {"maxTokens": 2000, "bytesPerToken": 4}}),
                encoding="utf-8",
            )
            straddle = ("a" * 4095) + "é" + ("b" * 1000)
            (root / "utf8_boundary.py").write_text(straddle, encoding="utf-8")
            (root / "nul_bin.py").write_bytes(b"# ok\n\x00binary")
            (root / "trunc_utf8.py").write_bytes(b"abc\xc3")
            (root / "opted.py").write_text("# @ratchet-files-ignore: table\nx = 1\n", encoding="utf-8")
            cfg = file_size.load_file_size_settings(root)
            res = file_size.check_file(root, "utf8_boundary.py", False, settings=cfg)
            assert res is not None
            self.assertEqual(res.status, "ok")
            self.assertEqual(res.tokens, file_size.estimate_tokens(len(straddle.encode("utf-8")), 4))
            self.assertIsNone(file_size.check_file(root, "nul_bin.py", False, settings=cfg))
            self.assertIsNone(file_size.check_file(root, "trunc_utf8.py", False, settings=cfg))
            opted = file_size.check_file(root, "opted.py", False, settings=cfg)
            assert opted is not None
            self.assertEqual(opted.status, "opted_out")
            self.assertFalse(file_size.has_ignore_pragma("# @ratchet-files-ignore", "@ratchet-files-ignore", "checks.json"))
            with patch.object(file_size, "git_head_bytes") as mock_head:
                over = file_size.check_file(
                    root, "utf8_boundary.py", True, 100,
                    settings=cfg, head_bytes=len(straddle.encode("utf-8")), head_bytes_loaded=True,
                )
            mock_head.assert_not_called()
            assert over is not None
            self.assertEqual(over.status, "grandfathered")

    def test_git_head_bytes_batch_handles_spaces_unicode_missing_and_unborn_head(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root)
            (root / "checks.json").write_text(
                json.dumps({"fileSize": {"maxTokens": 10, "bytesPerToken": 4}}),
                encoding="utf-8",
            )
            self.assertEqual(file_size.git_head_bytes_batch(root, []), {})
            # Unborn HEAD returns None for every entry without raising
            (root / "a.py").write_text("x = '" + ("a" * 80) + "'\n", encoding="utf-8")
            self.assertEqual(file_size.git_head_bytes_batch(root, ["a.py"]), {"a.py": None})

            spaced = root / "café file.py"
            spaced.write_text("y = '" + ("b" * 100) + "'\n", encoding="utf-8")
            subprocess.run(["git", "add", "checks.json", "a.py", "café file.py"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "chore: seed"], cwd=root, check=True)

            sizes = file_size.git_head_bytes_batch(
                root, ["a.py", "café file.py", "missing.py"]
            )
            self.assertEqual(sizes["a.py"], (root / "a.py").stat().st_size)
            self.assertEqual(sizes["café file.py"], spaced.stat().st_size)
            self.assertIsNone(sizes["missing.py"])

            # Single batched call checks all oversized staged files; zero calls when under budget
            with patch.object(
                file_size, "git_head_bytes_batch", wraps=file_size.git_head_bytes_batch
            ) as mock_batch:
                rc_ok, _ = file_size.run_file_size_check(
                    root, ["a.py", "café file.py"], ratchet_against_head=True
                )
            self.assertEqual(rc_ok, 0)
            self.assertEqual(mock_batch.call_count, 1)

            (root / "small.py").write_text("X = 1\n", encoding="utf-8")
            with patch.object(file_size, "git_head_bytes_batch") as mock_skip:
                rc_under, _ = file_size.run_file_size_check(
                    root, ["small.py"], ratchet_against_head=True
                )
            self.assertEqual(rc_under, 0)
            mock_skip.assert_not_called()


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
            init_git_repo(root)
            workflow.main(["install", str(root), "--source", str(REPO_ROOT)])
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-q", "-m", "chore: seed"], cwd=root, check=True)
            (root / "tools/ok.py").write_text("X = 1\n", encoding="utf-8")
            subprocess.run(["git", "add", "tools/ok.py"], cwd=root, check=True)
            self.assertEqual(runner.main(["--mode", "detect", "--repo", str(root)]), 0)
            self.assertEqual(runner.main(["--mode", "pre-commit", "--repo", str(root)]), 0)

            # Unstaged broken .py must NOT fail pre-commit (only staged .py compiled)
            (root / "tools/unstaged_bad.py").write_text("def broken(:\n", encoding="utf-8")
            outcomes_ok = runner.run_suite(root, "pre-commit")
            self.assertEqual(
                [o.name for o in outcomes_ok[:4]],
                ["workflow:check", "security:secrets", "hygiene:file-size", "python:syntax"],
            )
            self.assertTrue(all(o.status != "FAIL" for o in outcomes_ok))

            # Staged broken .py DOES fail pre-commit
            subprocess.run(["git", "add", "tools/unstaged_bad.py"], cwd=root, check=True)
            self.assertEqual(runner.main(["--mode", "pre-commit", "--repo", str(root)]), 1)
            subprocess.run(["git", "reset", "-q", "HEAD", "tools/unstaged_bad.py"], cwd=root, check=True)
            (root / "tools/unstaged_bad.py").unlink()

            # Staged secret fails unified pre-commit
            token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ9847261950"
            (root / "leak.py").write_text(f"T = '{token}'\n", encoding="utf-8")
            subprocess.run(["git", "add", "leak.py"], cwd=root, check=True)
            outcomes_sec = runner.run_suite(root, "pre-commit")
            self.assertEqual(
                next(o.status for o in outcomes_sec if o.name == "security:secrets"), "FAIL"
            )
            subprocess.run(["git", "reset", "-q", "HEAD", "leak.py"], cwd=root, check=True)
            (root / "leak.py").unlink()

            # Workflow drift fails unified pre-commit
            (root / "GEMINI.md").write_text("drifted\n", encoding="utf-8")
            outcomes_wf = runner.run_suite(root, "pre-commit")
            self.assertEqual(
                next(o.status for o in outcomes_wf if o.name == "workflow:check"), "FAIL"
            )

    def test_runner_full_mode_uses_git_ls_files_and_deterministic_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_git_repo(root)
            workflow.main(["install", str(root), "--source", str(REPO_ROOT)])
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-q", "-m", "chore: seed"], cwd=root, check=True)
            # Untracked broken .py is skipped when git ls-files returns tracked .py files
            (root / "scratch_bad.py").write_text("def broken(:\n", encoding="utf-8")
            py_files = runner._list_python_files(root)
            self.assertNotIn(root / "scratch_bad.py", py_files)
            self.assertIn(root / "tools/workflow.py", py_files)

            outcomes = runner.run_suite(root, "full")
            self.assertEqual(
                [o.name for o in outcomes[:4]],
                ["workflow:check", "security:secrets", "hygiene:file-size", "python:syntax"],
            )
            self.assertTrue(all(o.status != "FAIL" for o in outcomes))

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
                    elif not (isinstance(stmt, ast.If) and "sys.path" in ast.dump(stmt)):
                        seen_non_import = True
                self.assertEqual(stdlib_imports, sorted(stdlib_imports), f"I001 unsorted imports in {py}")
                self.assertEqual(stdlib_froms, sorted(stdlib_froms), f"I001 unsorted from-imports in {py}")
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module == "typing":
                        bad_up = {a.name for a in node.names} & {
                            "Callable", "Iterable", "Iterator", "Mapping",
                            "MutableMapping", "MutableSequence", "Sequence", "Set",
                        }
                        if bad_up:
                            self.fail(f"UP035 import {sorted(bad_up)} from collections.abc in {py}")
                    if (
                        isinstance(node, ast.If)
                        and len(node.body) == 1
                        and isinstance(node.body[0], ast.Raise)
                        and isinstance(node.body[0].exc, ast.Call)
                        and isinstance(node.body[0].exc.func, ast.Name)
                        and node.body[0].exc.func.id == "ValueError"
                        and any(
                            isinstance(s, ast.Call) and isinstance(s.func, ast.Name) and s.func.id == "isinstance"
                            for s in ast.walk(node.test)
                        )
                    ):
                        self.fail(f"TRY004 raise TypeError for isinstance check in {py}:{node.lineno}")
                    if isinstance(node, (ast.List, ast.Tuple)):
                        for elt in node.elts:
                            if (
                                isinstance(elt, ast.Constant)
                                and isinstance(elt.value, str)
                                and elt.end_lineno is not None
                                and elt.end_lineno > elt.lineno
                            ):
                                first = lines[elt.lineno - 1]
                                prev = lines[elt.lineno - 2].rstrip() if elt.lineno >= 2 else ""
                                wrapped = first[: elt.col_offset].rstrip().endswith("(") or prev.endswith("(")
                                if not wrapped and '"""' not in first and "'''" not in first:
                                    self.fail(f"ISC004 implicit string concat in {py}:{elt.lineno}")
                for line_no, line in enumerate(lines, start=1):
                    if line.startswith(("import ", "from ")) and len(line) > 88:
                        self.fail(f"I001 import line > 88 chars in {py}:{line_no}")


if __name__ == "__main__":
    unittest.main()
