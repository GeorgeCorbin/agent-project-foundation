"""Unit tests for pruned directory traversal, git_changed_files, and --mode changed."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import workflow
from tools.checks import config, file_size, runner, secrets

REPO_ROOT = Path(__file__).resolve().parents[1]


def _init_git_repo(path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)


class PrunedWalkTests(unittest.TestCase):
    def test_iter_repo_files_prunes_ignored_dirs_and_respects_suffixes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "build" / "project"
            (root / "src").mkdir(parents=True)
            (root / "src/app.py").write_text("X = 1\n", encoding="utf-8")
            (root / "src/readme.md").write_text("# hi\n", encoding="utf-8")
            for ignored in ("node_modules/pkg", ".venv/lib", "target/debug"):
                d = root / ignored
                d.mkdir(parents=True)
                (d / "skip.py").write_text("def broken(:\n", encoding="utf-8")

            visited_dirs: list[Path] = []
            real_walk = config.os.walk

            def _spy_walk(top: Path, *args: object, **kwargs: object):
                for dirpath, dirnames, filenames in real_walk(top, *args, **kwargs):
                    visited_dirs.append(Path(dirpath))
                    yield dirpath, dirnames, filenames

            with patch.object(config.os, "walk", side_effect=_spy_walk):
                py_files = config.iter_repo_files(root, suffixes=(".py",))
                all_files = config.iter_repo_files(root)

            self.assertEqual(py_files, [root / "src/app.py"])
            self.assertEqual(all_files, [root / "src/app.py", root / "src/readme.md"])
            for visited in visited_dirs:
                rel_parts = visited.relative_to(root).parts
                self.assertTrue(config.IGNORED_DIRS.isdisjoint(rel_parts))

            # Explicit base inside ignored dir or missing returns []
            self.assertEqual(config.iter_repo_files(root, root / "node_modules"), [])
            self.assertEqual(config.iter_repo_files(root, root / "missing"), [])

            # Non-git fallback in git_tracked_files uses pruned traversal
            self.assertEqual(
                config.git_tracked_files(root),
                ["src/app.py", "src/readme.md"],
            )

    def test_check_python_syntax_is_in_memory_and_catches_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "good.py"
            good.write_text("VALUE = 42\n", encoding="utf-8")
            res_ok = runner.check_python_syntax(root)
            self.assertEqual(res_ok.status, "PASS")
            self.assertFalse((root / "__pycache__").exists())

            bad_syntax = root / "bad_syntax.py"
            bad_syntax.write_text("def broken(:\n", encoding="utf-8")
            self.assertEqual(runner.check_python_syntax(root, ["bad_syntax.py"]).status, "FAIL")

            bad_null = root / "bad_null.py"
            bad_null.write_bytes(b"X = 1\x00\n")
            self.assertEqual(runner.check_python_syntax(root, ["bad_null.py"]).status, "FAIL")

            bad_enc = root / "bad_enc.py"
            bad_enc.write_bytes(b"\xff\xfe\xfd\n")
            self.assertEqual(runner.check_python_syntax(root, ["bad_enc.py"]).status, "FAIL")


class GitChangedFilesTests(unittest.TestCase):
    def test_handles_modified_renamed_copied_deleted_untracked_and_spaced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / "keep.py").write_text("A = 1\n", encoding="utf-8")
            (root / "old name.py").write_text("B = 2\n", encoding="utf-8")
            (root / "gone.py").write_text("C = 3\n", encoding="utf-8")
            (root / "orig.py").write_text("D = 4\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "chore: seed"], cwd=root, check=True)

            self.assertEqual(config.git_changed_files(root), [])

            # Modify, rename with spaces, delete, add untracked with unicode/spaces
            (root / "keep.py").write_text("A = 2\n", encoding="utf-8")
            subprocess.run(["git", "mv", "old name.py", "new name.py"], cwd=root, check=True)
            (root / "gone.py").unlink()
            (root / "café notes.md").write_text("# notes\n", encoding="utf-8")
            (root / "a").write_text("short\n", encoding="utf-8")

            changed = config.git_changed_files(root)
            self.assertEqual(
                changed,
                ["a", "café notes.md", "keep.py", "new name.py"],
            )

        with tempfile.TemporaryDirectory() as non_git:
            self.assertEqual(config.git_changed_files(Path(non_git)), [])

    def test_parses_copy_and_rename_modified_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("copied file.py", "renamed mod.py"):
                (root / name).write_text("X = 1\n", encoding="utf-8")
            porcelain = (
                "C  copied file.py\0orig.py\0"
                "RM renamed mod.py\0old.py\0"
                "RD vanished.py\0prior.py\0"
                "D  deleted.py\0"
                "x\0"
            )
            fake = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=porcelain, stderr=""
            )
            with patch("subprocess.run", return_value=fake):
                changed = config.git_changed_files(root)
            self.assertEqual(changed, ["copied file.py", "renamed mod.py"])


class ChangedModeRoutingTests(unittest.TestCase):
    def test_workflow_trigger_and_affected_stacks(self) -> None:
        for rel in (
            ".claude/agents/a.md",
            ".github/workflows/ci.yml",
            "packs/security/pack.json",
            "tools/workflow.py",
            "tools/hook_configs.py",
            "tools/packs.py",
            "AGENTS.md",
            "GEMINI.md",
            ".devin.md",
            "checks.json",
        ):
            self.assertTrue(runner._needs_workflow_check([rel]), rel)
        self.assertFalse(runner._needs_workflow_check(["src/app.py", "docs/guide.md"]))

        stacks = ["python", "node", "go", "rust"]
        self.assertEqual(runner._affected_stacks(stacks, ["README.md"]), [])
        self.assertEqual(runner._affected_stacks(stacks, ["src/app.py"]), ["python"])
        self.assertEqual(runner._affected_stacks(stacks, ["web/index.ts"]), ["node"])
        self.assertEqual(runner._affected_stacks(stacks, ["go.mod"]), ["go"])
        self.assertEqual(runner._affected_stacks(stacks, ["src/lib.rs"]), ["rust"])

    def test_discover_changed_tests_maps_all_repo_areas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests_dir = root / "tests"
            tests_dir.mkdir()
            for name in (
                "test_hooks.py",
                "test_packs.py",
                "test_workflow.py",
                "test_coverage_perf.py",
                "test_checks.py",
                "test_changed_mode.py",
                "test_widget.py",
                "test_extra.py",
            ):
                (tests_dir / name).write_text("", encoding="utf-8")

            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/hooks/safety_gate.py"]),
                ["tests/test_hooks.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/packs.py"]),
                ["tests/test_packs.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/workflow.py", "tools/hook_configs.py"]),
                ["tests/test_workflow.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/checks/coverage_gate.py"]),
                ["tests/test_checks.py", "tests/test_coverage_perf.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/checks/config.py"]),
                ["tests/test_changed_mode.py", "tests/test_checks.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tools/checks/secrets.py"]),
                ["tests/test_checks.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["src/pkg/widget.py", "tests/test_extra.py"]),
                ["tests/test_extra.py", "tests/test_widget.py"],
            )
            self.assertEqual(
                runner.discover_changed_tests(root, ["tests/__init__.py", "README.md", "src/none.py"]),
                [],
            )

    def test_changed_suite_clean_docs_workflow_python_and_node_routing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            workflow.main(["install", str(root), "--source", str(REPO_ROOT)])
            (root / "package.json").write_text(
                json.dumps({"name": "demo", "scripts": {"lint": "eslint ."}}),
                encoding="utf-8",
            )
            (root / "src").mkdir()
            (root / "src/widget.py").write_text("def val():\n    return 1\n", encoding="utf-8")
            (root / "tests").mkdir(exist_ok=True)
            (root / "tests/test_widget.py").write_text(
                "import unittest\nfrom src.widget import val\n"
                "class T(unittest.TestCase):\n    def test_v(self):\n        self.assertEqual(val(), 1)\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "commit", "--no-verify", "-q", "-m", "chore: seed"], cwd=root, check=True)

            # 1. Clean repo fast exit
            clean = runner.run_suite(root, "changed")
            self.assertEqual(
                [(o.name, o.status) for o in clean],
                [("changed:clean", "PASS")],
            )

            # 2. Docs-only edit skips workflow, linters, and tests
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            docs = runner.run_suite(root, "changed")
            self.assertEqual(
                [o.name for o in docs],
                ["security:secrets", "hygiene:file-size"],
            )
            (root / "README.md").unlink()
            subprocess.run(["git", "checkout", "-q", "--", "."], cwd=root, check=True)

            # 3. Workflow file edit triggers workflow:check and catches drift
            (root / "GEMINI.md").write_text("drift\n", encoding="utf-8")
            wf = runner.run_suite(root, "changed")
            self.assertEqual(
                next(o.status for o in wf if o.name == "workflow:check"),
                "FAIL",
            )
            subprocess.run(["git", "checkout", "-q", "--", "GEMINI.md"], cwd=root, check=True)

            # 4. Python edit runs syntax + targeted ruff + targeted unittest (no workflow:check, no node)
            (root / "src/widget.py").write_text("def val():\n    return 2\n", encoding="utf-8")
            recorded_cmds: list[list[str]] = []

            def _fake_cmd(cmd: list[str], cwd: Path, *, print_on_fail: bool = True) -> tuple[bool, str]:
                recorded_cmds.append(cmd)
                return True, ""

            with patch("shutil.which", return_value="/usr/bin/ruff"), patch(
                "tools.checks.runner.run_cmd", side_effect=_fake_cmd
            ):
                py_outcomes = runner.run_suite(root, "changed")
            names = [o.name for o in py_outcomes]
            self.assertNotIn("workflow:check", names)
            self.assertNotIn("node:checks", names)
            self.assertIn("python:syntax", names)
            self.assertIn("python:ruff", names)
            self.assertIn("tests:changed", names)
            self.assertIn(["ruff", "check", "--", "src/widget.py"], recorded_cmds)

            # Real unittest failure on changed module fails tests:changed
            real_fail = runner.run_suite(root, "changed")
            self.assertEqual(
                next(o.status for o in real_fail if o.name == "tests:changed"),
                "FAIL",
            )

            # Restore widget and verify real unittest pass + CLI exit 0
            (root / "src/widget.py").write_text("def val():\n    return 1\n", encoding="utf-8")
            (root / "src/untested.py").write_text("X = 1\n", encoding="utf-8")
            skip_res = runner._run_changed_tests(root, [])
            self.assertEqual(skip_res.status, "SKIP")
            (root / "src/untested.py").unlink()
            (root / "src/widget.py").write_text("def val():\n    return 1  # touched\n", encoding="utf-8")
            self.assertEqual(runner.main(["--mode", "changed", "--repo", str(root)]), 0)

            # 5. pytest branch uses sys.executable -m pytest -q
            pytest_cmds: list[list[str]] = []

            def _fake_pytest(cmd: list[str], cwd: Path, *, print_on_fail: bool = True) -> tuple[bool, str]:
                pytest_cmds.append(cmd)
                return True, ""

            with patch("importlib.util.find_spec", return_value=object()), patch(
                "tools.checks.runner.run_cmd", side_effect=_fake_pytest
            ):
                pt_out = runner._run_changed_tests(root, ["tests/test_widget.py"])
            self.assertEqual(pt_out.status, "PASS")
            self.assertEqual(
                pytest_cmds,
                [[sys.executable, "-m", "pytest", "-q", "tests/test_widget.py"]],
            )

            # 6. Node-only edit skips python and workflow
            subprocess.run(["git", "checkout", "-q", "--", "src/widget.py"], cwd=root, check=True)
            (root / "app.ts").write_text("export const x = 1;\n", encoding="utf-8")
            node_out = runner.run_suite(root, "changed")
            node_names = [o.name for o in node_out]
            self.assertIn("node:checks", node_names)
            self.assertNotIn("python:syntax", node_names)
            self.assertNotIn("workflow:check", node_names)
            self.assertNotIn("tests:changed", node_names)


class ReviewerRegressionTests(unittest.TestCase):
    def test_file_size_batch_excludes_cr_and_splits_strictly_on_lf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_batch = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout="blob 10\nHEAD:line\u2028sep.py missing\nblob 25\n",
                stderr="",
            )
            with patch("tools.checks.file_size.git_head_bytes", return_value=7) as mock_single, patch(
                "subprocess.run", return_value=fake_batch
            ) as mock_run:
                sizes = file_size.git_head_bytes_batch(
                    root, ["ok1.py", "has\rcr.py", "line\u2028sep.py", "ok2.py"]
                )
            mock_single.assert_called_once_with(root, "has\rcr.py")
            sent_input = mock_run.call_args.kwargs["input"]
            self.assertNotIn("has\rcr.py", sent_input)
            self.assertEqual(
                sizes,
                {"ok1.py": 10, "has\rcr.py": 7, "line\u2028sep.py": None, "ok2.py": 25},
            )

    def test_file_size_header_reads_past_4kb_up_to_line_10(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text(
                json.dumps({"fileSize": {"maxTokens": 10, "bytesPerToken": 4}}),
                encoding="utf-8",
            )
            long_line = "# " + ("a" * 600) + "\n"
            content = (long_line * 9) + "# @ratchet-files-ignore: table\nX = 1\n"
            (root / "late_pragma.py").write_text(content, encoding="utf-8")
            res = file_size.check_file(root, "late_pragma.py", ratchet_against_head=False)
            assert res is not None
            self.assertEqual(res.status, "opted_out")

    def test_runner_list_python_files_uses_utf8_encoding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "café.py").write_text("X = 1\n", encoding="utf-8")
            fake_ls = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="café.py\0", stderr=""
            )
            with patch("subprocess.run", return_value=fake_ls) as mock_run:
                found = runner._list_python_files(root)
            self.assertEqual(mock_run.call_args.kwargs.get("encoding"), "utf-8")
            self.assertEqual(found, [root / "café.py"])

    def test_secrets_trigger_uses_casefold_for_unicode(self) -> None:
        sample = "\u017fecret_key = '" + ("AbCdEfGhIjKlMnOpQrSt" * 2) + "'"
        self.assertTrue(secrets._has_trigger_token(sample))
        findings = secrets.scan_text(sample, "cfg.py")
        self.assertEqual([f.kind for f in findings], ["Hardcoded Secret Assignment"])


if __name__ == "__main__":
    unittest.main()
