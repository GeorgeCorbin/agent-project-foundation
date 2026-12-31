"""Behavioral tests for tools/workflow.py."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools import packs, workflow

REPO_ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_check_passes_on_foundation_repo(self) -> None:
        self.assertEqual(workflow.main(["check", str(REPO_ROOT)]), 0)

    def test_derive_scopes_researcher_readonly_for_antigravity(self) -> None:
        derived = workflow.derive(REPO_ROOT)
        researcher_ag = derived[".agents/agents/researcher.md"]
        builder_ag = derived[".agents/agents/builder.md"]
        self.assertNotIn("run_command", researcher_ag)
        self.assertNotIn("write_file", researcher_ag)
        self.assertIn('model: "flash"', researcher_ag)
        self.assertIn("write_file", builder_ag)
        self.assertIn('model: "pro"', builder_ag)
        self.assertIn(".claude/skills/spec/SKILL.md", derived)
        self.assertIn(".codex/hooks.json", derived)
        self.assertIn(".gemini/settings.json", derived)
        self.assertIn(".cursor/hooks.json", derived)
        self.assertIn(".devin.md", derived)

    def test_install_preserves_existing_state_and_blocks_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target-repo"
            target.mkdir()
            (target / ".claude").mkdir()
            (target / ".claude/tasks.md").write_text("# My existing tasks\n", encoding="utf-8")
            (target / ".claude/decisions.md").write_text("# My decisions\n", encoding="utf-8")

            rc = workflow.main(["install", str(target)])
            self.assertEqual(rc, 0)
            self.assertEqual(
                (target / ".claude/tasks.md").read_text(encoding="utf-8"),
                "# My existing tasks\n",
            )
            self.assertEqual(workflow.main(["check", str(target)]), 0)

            # Mutating a managed file triggers conflict without --force
            (target / "AGENTS.md").write_text("custom edits\n", encoding="utf-8")
            self.assertEqual(workflow.main(["install", str(target)]), 1)
            self.assertEqual(workflow.main(["check", str(target)]), 1)

            # --force restores alignment cleanly
            self.assertEqual(workflow.main(["install", str(target), "--force"]), 0)
            self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_init_personalizes_project_notes_and_resets_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "new-project"
            target.mkdir()
            self.assertEqual(workflow.main(["install", str(target)]), 0)
            (target / ".claude/tasks.md").write_text("- [ ] old task\n", encoding="utf-8")

            rc = workflow.main(
                [
                    "init",
                    str(target),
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
            self.assertIn("Go + Postgres", claude_md)
            self.assertNotIn("old task", (target / ".claude/tasks.md").read_text(encoding="utf-8"))
            self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_preview_writes_without_touching_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "preview-out"
            rc = workflow.main(["preview", str(REPO_ROOT), "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "AGENTS.md").is_file())
            self.assertTrue((out_dir / ".agents/agents/reviewer.md").is_file())

    def test_validate_skills_rejects_mismatched_folder_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_skill = root / ".agents/skills/wrong-name"
            bad_skill.mkdir(parents=True)
            (bad_skill / "SKILL.md").write_text(
                "---\nname: other-name\ndescription: Test skill.\n---\n\n# Body\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                workflow.validate_skills(root)

    def test_validate_configs_flags_invalid_json_and_missing_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checks.json").write_text("{not valid json", encoding="utf-8")
            (root / ".claude").mkdir()
            (root / ".claude/settings.json").write_text(json.dumps({}), encoding="utf-8")
            errors = workflow.validate_configs(root)
            self.assertEqual(len(errors), 2)

    def test_safe_path_rejects_symlinks_and_parent_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real.txt"
            real.write_text("ok", encoding="utf-8")
            link = root / "link.txt"
            link.symlink_to(real)
            with self.assertRaises(ValueError):
                workflow.safe_path(root, "link.txt")
            with self.assertRaises(ValueError):
                workflow.safe_path(root, "../escape.txt")

    def test_sync_updates_drifted_adapter_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sync-repo"
            target.mkdir()
            self.assertEqual(workflow.main(["install", str(target)]), 0)
            (target / "GEMINI.md").write_text("stale\n", encoding="utf-8")
            self.assertEqual(workflow.main(["check", str(target)]), 1)
            self.assertEqual(workflow.main(["sync", str(target)]), 0)
            self.assertEqual(workflow.main(["check", str(target)]), 0)

    def test_non_mobile_install_and_init_exclude_mobile_pack_completely(self) -> None:
        # Foundation default has mobile pack stored in packs/mobile, NOT active in .agents/skills
        self.assertFalse((REPO_ROOT / ".agents/skills/mobile-ui-ux").exists())
        self.assertIn("mobile", packs.list_available_packs(REPO_ROOT))

        with tempfile.TemporaryDirectory() as tmp:
            web_repo = Path(tmp) / "web-api"
            web_repo.mkdir()
            (web_repo / "package.json").write_text('{"dependencies": {"express": "5.0.0"}}', encoding="utf-8")

            # Default install and --pack auto both skip mobile on a non-mobile repo
            self.assertEqual(workflow.main(["install", str(web_repo), "--pack", "auto"]), 0)
            self.assertFalse((web_repo / ".agents/skills/mobile-ui-ux").exists())
            self.assertFalse((web_repo / ".claude/skills/mobile-ui-ux").exists())

            # Template init for non-mobile with --prune-packs removes packs/ and leaves zero mobile files
            shutil.copytree(REPO_ROOT / "packs", web_repo / "packs")
            self.assertEqual(
                workflow.main(
                    [
                        "init",
                        str(web_repo),
                        "--name",
                        "Web API",
                        "--goal",
                        "REST backend",
                        "--prune-packs",
                    ]
                ),
                0,
            )
            self.assertFalse((web_repo / "packs").exists())
            self.assertFalse((web_repo / ".agents/skills/mobile-ui-ux").exists())
            self.assertEqual(workflow.main(["check", str(web_repo)]), 0)

    def test_mobile_pack_auto_detect_init_and_enable_disable_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mobile_repo = Path(tmp) / "yardage-app"
            mobile_repo.mkdir()
            (mobile_repo / "app.json").write_text('{"expo": {"name": "Yardage"}}', encoding="utf-8")

            # --pack auto detects Expo mobile app and installs mobile-ui-ux + toolkit assets
            self.assertTrue(packs.detect_mobile_signals(mobile_repo))
            self.assertEqual(workflow.main(["install", str(mobile_repo), "--pack", "auto"]), 0)
            self.assertTrue((mobile_repo / ".agents/skills/mobile-ui-ux/SKILL.md").is_file())
            self.assertTrue(
                (mobile_repo / ".agents/skills/mobile-ui-ux/references/Mobile-UI-UX.md").is_file()
            )
            self.assertTrue(
                (mobile_repo / ".agents/skills/mobile-ui-ux/assets/Screen-brief.md").is_file()
            )
            self.assertTrue(
                (mobile_repo / ".agents/skills/mobile-ui-ux/assets/Layout-lab.html").is_file()
            )
            self.assertTrue(
                (mobile_repo / ".claude/skills/mobile-ui-ux/assets/Layout-lab.html").is_file()
            )
            self.assertEqual(workflow.main(["check", str(mobile_repo)]), 0)

            # Disable removes from both .agents/skills and .claude/skills cleanly
            self.assertEqual(
                workflow.main(["pack", "disable", "mobile", "--repo", str(mobile_repo)]), 0
            )
            self.assertFalse((mobile_repo / ".agents/skills/mobile-ui-ux").exists())
            self.assertFalse((mobile_repo / ".claude/skills/mobile-ui-ux").exists())
            self.assertEqual(workflow.main(["check", str(mobile_repo)]), 0)

            # Template init with --pack mobile --prune-packs activates mobile and removes packs/
            shutil.copytree(REPO_ROOT / "packs", mobile_repo / "packs")
            self.assertEqual(workflow.main(["pack", "list", "--repo", str(mobile_repo)]), 0)
            self.assertEqual(
                workflow.main(
                    [
                        "init",
                        str(mobile_repo),
                        "--name",
                        "Yardage",
                        "--goal",
                        "iPhone GPS golf app",
                        "--stack",
                        "SwiftUI",
                        "--pack",
                        "mobile",
                        "--prune-packs",
                    ]
                ),
                0,
            )
            self.assertFalse((mobile_repo / "packs").exists())
            self.assertTrue((mobile_repo / ".agents/skills/mobile-ui-ux/SKILL.md").is_file())
            self.assertTrue((mobile_repo / ".claude/skills/mobile-ui-ux/SKILL.md").is_file())
            claude_notes = (mobile_repo / ".claude/CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("Enabled domain packs**: mobile", claude_notes)
            self.assertEqual(workflow.main(["check", str(mobile_repo)]), 0)


if __name__ == "__main__":
    unittest.main()
