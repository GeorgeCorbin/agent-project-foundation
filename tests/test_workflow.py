"""Behavioral tests for tools/workflow.py (fully isolated from live downstream project state)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_packs import build_synthetic_foundation
from tools import workflow

REPO_ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    _template_tmp: tempfile.TemporaryDirectory[str]
    _template_source: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._template_tmp = tempfile.TemporaryDirectory()
        cls._template_source = build_synthetic_foundation(
            Path(cls._template_tmp.name) / "foundation-src"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._template_tmp.cleanup()

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_root = Path(tmp.name)
        self.source = self._template_source

    def test_current_repository_passes_workflow_check(self) -> None:
        self.assertEqual(workflow.main(["check", str(REPO_ROOT)]), 0)

    def test_derive_scopes_researcher_readonly_for_antigravity(self) -> None:
        derived = workflow.derive(self.source)
        researcher_ag = derived[".agents/agents/researcher.md"]
        builder_ag = derived[".agents/agents/builder.md"]
        self.assertNotIn("run_command", researcher_ag)
        self.assertNotIn("write_file", researcher_ag)
        self.assertIn("grep_search", researcher_ag)
        self.assertIn("find_by_name", researcher_ag)
        self.assertIn("list_dir", researcher_ag)
        self.assertIn('model: "flash"', researcher_ag)
        self.assertIn("write_file", builder_ag)
        self.assertIn('model: "pro"', builder_ag)
        self.assertIn(".claude/skills/spec/SKILL.md", derived)
        self.assertIn(".codex/hooks.json", derived)
        self.assertIn(".gemini/settings.json", derived)
        self.assertIn(".cursor/hooks.json", derived)
        self.assertIn(".devin.md", derived)

    def test_derive_scopes_debugger_shell_without_edit_across_clients(self) -> None:
        derived = workflow.derive(self.source)
        debugger_ag = derived[".agents/agents/debugger.md"]
        self.assertIn('"run_command"', debugger_ag)
        self.assertIn('"grep_search"', debugger_ag)
        self.assertIn('model: "pro"', debugger_ag)
        self.assertNotIn('"write_file"', debugger_ag)
        self.assertNotIn('"edit_file"', debugger_ag)

        debugger_gem = derived[".gemini/agents/debugger.md"]
        self.assertIn('"run_shell_command"', debugger_gem)
        self.assertNotIn('"write_file"', debugger_gem)
        self.assertNotIn('"replace"', debugger_gem)

        debugger_gh = derived[".github/agents/debugger.agent.md"]
        self.assertIn('"execute"', debugger_gh)
        self.assertNotIn('"edit"', debugger_gh)

        debugger_cursor = derived[".cursor/agents/debugger.md"]
        self.assertIn("readonly: true", debugger_cursor)

        debugger_oc = derived[".opencode/agents/debugger.md"]
        self.assertIn('"action": "edit"', debugger_oc)
        self.assertIn('"effect": "deny"', debugger_oc)
        self.assertNotIn('"action": "shell"', debugger_oc)

        debugger_codex = derived[".codex/agents/debugger.toml"]
        self.assertIn("Do not modify project files.", debugger_codex)

    def test_derived_subagents_embed_guidance_without_manager_rules(self) -> None:
        derived = workflow.derive(self.source)
        templates = (
            ".agents/agents/{role}.md",
            ".codex/agents/{role}.toml",
            ".gemini/agents/{role}.md",
            ".github/agents/{role}.agent.md",
            ".cursor/agents/{role}.md",
            ".opencode/agents/{role}.md",
        )
        for role in workflow.ROLES:
            for pattern in templates:
                rel = pattern.format(role=role)
                content = derived[rel]
                self.assertIn("Product goal", content, rel)
                self.assertNotIn("# Orchestrator Manager Rules", content, rel)
                self.assertNotIn("Read the project rules in AGENTS.md", content, rel)
                self.assertNotIn("Manage work.", content, rel)

    def test_decisions_log_includes_autonomous_calls_section(self) -> None:
        for text in (
            workflow.DEFAULT_DECISIONS_MD,
            (REPO_ROOT / ".claude/decisions.md").read_text(encoding="utf-8"),
        ):
            self.assertIn("## Autonomous calls", text)
            self.assertIn("## Asks", text)
            self.assertIn("## Approved standing rules", text)

        agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("3-Tier Autonomy Ladder", agents_md)
        self.assertIn("--mode changed", agents_md)
        self.assertTrue((REPO_ROOT / ".claude/agents/debugger.md").is_file())

    def test_install_preserves_existing_state_and_blocks_conflicts(self) -> None:
        target = self.tmp_root / "target-repo"
        target.mkdir()
        (target / ".claude").mkdir()
        (target / ".claude/tasks.md").write_text("# My existing tasks\n", encoding="utf-8")
        (target / ".claude/decisions.md").write_text("# My decisions\n", encoding="utf-8")

        rc = workflow.main(["install", str(target), "--source", str(self.source)])
        self.assertEqual(rc, 0)
        self.assertEqual(
            (target / ".claude/tasks.md").read_text(encoding="utf-8"),
            "# My existing tasks\n",
        )
        self.assertEqual(workflow.main(["check", str(target)]), 0)

        (target / "AGENTS.md").write_text("custom edits\n", encoding="utf-8")
        self.assertEqual(workflow.main(["install", str(target), "--source", str(self.source)]), 1)
        self.assertEqual(workflow.main(["check", str(target)]), 1)

        self.assertEqual(
            workflow.main(["install", str(target), "--source", str(self.source), "--force"]), 0
        )
        self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_init_personalizes_project_notes_and_resets_logs(self) -> None:
        target = self.tmp_root / "new-project"
        target.mkdir()
        self.assertEqual(workflow.main(["install", str(target), "--source", str(self.source)]), 0)
        (target / ".claude/tasks.md").write_text("- [ ] old task\n", encoding="utf-8")

        rc = workflow.main(
            [
                "init",
                str(target),
                "--source",
                str(self.source),
                "--name",
                "Pulse API",
                "--goal",
                "Low-latency telemetry ingestion",
                "--stack",
                "Go + Postgres",
            ]
        )
        self.assertEqual(rc, 0)
        claude_md = (target / ".claude/CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Pulse API — Low-latency telemetry ingestion", claude_md)
        self.assertIn("- **Supported environments**: Go + Postgres", claude_md)
        self.assertNotIn("old task", (target / ".claude/tasks.md").read_text(encoding="utf-8"))
        decisions_md = (target / ".claude/decisions.md").read_text(encoding="utf-8")
        self.assertIn("## Autonomous calls", decisions_md)
        self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_preview_writes_without_touching_target(self) -> None:
        out_dir = self.tmp_root / "preview-out"
        rc = workflow.main(["preview", str(self.source), "--out", str(out_dir)])
        self.assertEqual(rc, 0)
        self.assertTrue((out_dir / "AGENTS.md").is_file())
        self.assertTrue((out_dir / ".agents/agents/reviewer.md").is_file())

    def test_validate_skills_rejects_mismatched_folder_name(self) -> None:
        root = self.tmp_root / "bad-skill-repo"
        bad_skill = root / ".agents/skills/wrong-name"
        bad_skill.mkdir(parents=True)
        (bad_skill / "SKILL.md").write_text(
            "---\nname: other-name\ndescription: Test skill.\n---\n\n# Body\n",
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            workflow.validate_skills(root)

    def test_validate_configs_flags_invalid_json_and_missing_keys(self) -> None:
        root = self.tmp_root / "bad-cfg-repo"
        root.mkdir()
        (root / "checks.json").write_text("{not valid json", encoding="utf-8")
        (root / ".claude").mkdir()
        (root / ".claude/settings.json").write_text(json.dumps({}), encoding="utf-8")
        errors = workflow.validate_configs(root)
        self.assertEqual(len(errors), 2)

    def test_safe_path_rejects_symlinks_and_parent_traversal(self) -> None:
        root = self.tmp_root / "symlink-repo"
        root.mkdir()
        real = root / "real.txt"
        real.write_text("ok", encoding="utf-8")
        link = root / "link.txt"
        link.symlink_to(real)
        with self.assertRaises(ValueError):
            workflow.safe_path(root, "link.txt")
        with self.assertRaises(ValueError):
            workflow.safe_path(root, "../escape.txt")

    def test_sync_updates_drifted_adapter_in_place(self) -> None:
        target = self.tmp_root / "sync-repo"
        target.mkdir()
        self.assertEqual(workflow.main(["install", str(target), "--source", str(self.source)]), 0)
        (target / "GEMINI.md").write_text("stale\n", encoding="utf-8")
        self.assertEqual(workflow.main(["check", str(target)]), 1)
        self.assertEqual(workflow.main(["sync", str(target)]), 0)
        self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_shared_settings_preserve_user_permissions_and_codex_options(self) -> None:
        target = self.tmp_root / "existing-configured-repo"
        target.mkdir()
        (target / ".claude").mkdir()
        (target / ".claude/settings.json").write_text(
            json.dumps(
                {
                    "permissions": {"allow": ["Bash(npm test)"]},
                    "hooks": {
                        "PostToolUse": [
                            {
                                "matcher": "Write",
                                "hooks": [{"type": "command", "command": "echo custom"}],
                            }
                        ]
                    },
                }
            ),
            encoding="utf-8",
        )
        (target / ".codex").mkdir()
        (target / ".codex/config.toml").write_text(
            'model = "o3"\n\n[mcp_servers.docs]\nurl = "https://example.com"\n',
            encoding="utf-8",
        )

        # Install merges hooks & max_threads without clobbering or conflicting
        self.assertEqual(workflow.main(["install", str(target), "--source", str(self.source)]), 0)
        self.assertEqual(workflow.main(["check", str(target)]), 0)

        # Adding more user settings later still passes check and survives sync
        gem_cfg = json.loads((target / ".gemini/settings.json").read_text(encoding="utf-8"))
        gem_cfg["mcpServers"] = {"local": {"command": "node"}}
        (target / ".gemini/settings.json").write_text(
            json.dumps(gem_cfg, indent=2) + "\n", encoding="utf-8"
        )
        self.assertEqual(workflow.main(["check", str(target)]), 0)
        self.assertEqual(workflow.main(["sync", str(target)]), 0)

        claude_after = json.loads((target / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_after["permissions"]["allow"], ["Bash(npm test)"])
        self.assertEqual(len(claude_after["hooks"]["PostToolUse"]), 2)
        codex_after = (target / ".codex/config.toml").read_text(encoding="utf-8")
        self.assertIn('model = "o3"', codex_after)
        self.assertIn("max_threads = 3", codex_after)
        self.assertIn("[mcp_servers.docs]", codex_after)
        gem_after = json.loads((target / ".gemini/settings.json").read_text(encoding="utf-8"))
        self.assertIn("local", gem_after["mcpServers"])

    def test_hooks_and_git_commit_work_in_paths_with_spaces_and_subdirectories(self) -> None:
        spaced_repo = self.tmp_root / "CSS LLC" / "My Project"
        spaced_repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=spaced_repo, check=True)

        self.assertEqual(
            workflow.main(["install", str(spaced_repo), "--source", str(REPO_ROOT)]), 0
        )
        subprocess.run(["bash", "scripts/install-hooks.sh"], cwd=spaced_repo, check=True)

        # Run Codex hook command from a nested subdirectory inside a spaced repo path
        nested = spaced_repo / "packages/app/src"
        nested.mkdir(parents=True)
        codex_hooks = json.loads((spaced_repo / ".codex/hooks.json").read_text(encoding="utf-8"))
        cmd_str = codex_hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        deny_proc = subprocess.run(
            cmd_str,
            cwd=nested,
            shell=True,
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "git reset --hard"}}),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(deny_proc.returncode, 2)

        # Real git commit inside spaced path runs pre-commit + commit-msg hooks cleanly
        subprocess.run(["git", "add", "-A"], cwd=spaced_repo, check=True)
        commit_proc = subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=t@example.com",
                "commit",
                "-m",
                "feat: initialize spaced path project",
            ],
            cwd=spaced_repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(commit_proc.returncode, 0, commit_proc.stderr)

    def test_initialized_downstream_project_with_pruned_packs_and_active_tasks_passes_all_tests(
        self,
    ) -> None:
        """Regression test: once a template clone runs init --pack mobile --prune-packs and has
        active tasks + custom checks.json, the entire test suite still passes with zero skips."""
        downstream = self.tmp_root / "downstream-app"
        downstream.mkdir()
        for item in ("tools", "tests", "scripts", ".githooks", ".claude", ".agents"):
            src = REPO_ROOT / item
            if src.is_dir():
                shutil.copytree(src, downstream / item, ignore=shutil.ignore_patterns("__pycache__"))
        if (REPO_ROOT / "packs").is_dir():
            shutil.copytree(REPO_ROOT / "packs", downstream / "packs")
            pack_args = ["--pack", "mobile", "--prune-packs"]
        else:
            pack_args = ["--prune-packs"]
        shutil.copy2(REPO_ROOT / "checks.json", downstream / "checks.json")

        self.assertEqual(
            workflow.main(
                [
                    "init",
                    str(downstream),
                    "--name",
                    "Downstream Mobile App",
                    "--goal",
                    "Verify tests survive post-init state",
                    *pack_args,
                ]
            ),
            0,
        )
        # Simulate mid-flight project state: unfinished tasks + customized checks.json
        (downstream / ".claude/tasks.md").write_text(
            "- [~] Build onboarding screen\n- [?] Review navigation flow\n",
            encoding="utf-8",
        )
        (downstream / "checks.json").write_text(
            json.dumps(
                {
                    "fileSize": {"maxTokens": 8000, "bytesPerToken": 4},
                    "coverage": {"minLinePercent": 80, "enforce": True, "pythonSourceDirs": ["tools"]},
                    "secrets": {"enabled": True, "allowlistPaths": ["tests/"]},
                    "commits": {"enforceConventional": False},
                    "hooks": {"blockNoVerify": False, "askOnChecksConfigEdit": False},
                }
            ),
            encoding="utf-8",
        )

        # Verify installing from the pruned-packs downstream repo still succeeds
        downstream_target = self.tmp_root / "downstream-install-target"
        downstream_target.mkdir()
        self.assertEqual(
            workflow.main(["install", str(downstream_target), "--source", str(downstream)]),
            0,
        )

        # Exclude this outer meta-test and redundant heavy subprocess-only tests already run above
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys, unittest\n"
                    "SKIP_IDS = (\n"
                    "    'downstream_project_with_pruned_packs',\n"
                    "    'test_hooks_and_git_commit_work_in_paths_with_spaces_and_subdirectories',\n"
                    "    'test_ratchet_blocks_new_oversized_and_growth_but_allows_shrink_and_optout',\n"
                    "    'test_python_coverage_gate_passes_and_fails_by_threshold',\n"
                    "    'test_git_z_scans_non_ascii_and_spaced_filenames',\n"
                    "    'test_coverage_perf',\n"
                    ")\n"
                    "suite = unittest.defaultTestLoader.discover('tests', top_level_dir='.')\n"
                    "def _filter(s):\n"
                    "    out = unittest.TestSuite()\n"
                    "    for t in s:\n"
                    "        if isinstance(t, unittest.TestSuite):\n"
                    "            out.addTest(_filter(t))\n"
                    "        elif not any(tok in t.id() for tok in SKIP_IDS):\n"
                    "            out.addTest(t)\n"
                    "    return out\n"
                    "res = unittest.TextTestRunner(verbosity=0).run(_filter(suite))\n"
                    "sys.exit(0 if (res.wasSuccessful() and len(res.skipped) == 0) else 1)\n"
                ),
            ],
            cwd=downstream,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"Downstream test suite failed or skipped tests:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
