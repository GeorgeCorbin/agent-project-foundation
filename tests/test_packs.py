"""Isolated tests for optional domain packs (holds even after packs/ is pruned at init)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tools import packs, workflow


def build_synthetic_foundation(root: Path) -> Path:
    """Create a self-contained foundation source fixture with a mobile pack."""
    root.mkdir(parents=True, exist_ok=True)
    (root / ".claude/agents").mkdir(parents=True)
    (root / ".claude/CLAUDE.md").write_text(
        "# Project guidance\n\n## Project notes\n\n- **Product goal**: Template\n\n"
        "Describe what actually ran.\n\n# Orchestrator Manager Rules\n\nManage work.\n",
        encoding="utf-8",
    )
    for role in ("builder", "reviewer", "researcher", "debugger"):
        (root / f".claude/agents/{role}.md").write_text(
            f"---\nname: {role}\ndescription: {role} role.\n---\n\nWork as {role}.\n",
            encoding="utf-8",
        )
    (root / ".claude/tasks.md").write_text(workflow.DEFAULT_TASKS_MD, encoding="utf-8")
    (root / ".claude/decisions.md").write_text(workflow.DEFAULT_DECISIONS_MD, encoding="utf-8")
    (root / "checks.json").write_text(
        '{"fileSize": {}, "coverage": {}, "secrets": {}, "hooks": {}}\n', encoding="utf-8"
    )

    core_skill = root / ".agents/skills/spec"
    core_skill.mkdir(parents=True)
    (core_skill / "SKILL.md").write_text(
        "---\nname: spec\ndescription: Write specs.\n---\n\n# Spec\n", encoding="utf-8"
    )

    mobile_skill = root / "packs/mobile/skills/mobile-ui-ux"
    (mobile_skill / "references").mkdir(parents=True)
    (mobile_skill / "assets").mkdir(parents=True)
    (mobile_skill / "SKILL.md").write_text(
        "---\nname: mobile-ui-ux\ndescription: Mobile UI/UX skill.\n---\n\n# Mobile UI/UX\n",
        encoding="utf-8",
    )
    (mobile_skill / "references/Mobile-UI-UX.md").write_text("# Field guide\n", encoding="utf-8")
    (mobile_skill / "assets/Screen-brief.md").write_text("# Screen brief\n", encoding="utf-8")
    (mobile_skill / "assets/Layout-lab.html").write_text("<!doctype html>\n", encoding="utf-8")

    workflow.cmd_sync(root)
    return root


class PackUnitTests(unittest.TestCase):
    _template_tmp: tempfile.TemporaryDirectory[str]
    _template_source: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._template_tmp = tempfile.TemporaryDirectory()
        cls._template_source = build_synthetic_foundation(Path(cls._template_tmp.name) / "source")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._template_tmp.cleanup()

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_root = Path(tmp.name)
        self.source = self._template_source
        self.target = self.tmp_root / "target"
        self.target.mkdir()

    def test_enable_then_disable_leaves_no_skill_behind(self) -> None:
        self.assertEqual(packs.enable_pack(self.source, self.target, "mobile"), ["mobile-ui-ux"])
        self.assertTrue((self.target / ".agents/skills/mobile-ui-ux/SKILL.md").is_file())
        self.assertEqual(packs.disable_pack(self.source, self.target, "mobile"), ["mobile-ui-ux"])
        self.assertFalse((self.target / ".agents/skills/mobile-ui-ux").exists())

    def test_unknown_pack_is_rejected(self) -> None:
        for action in (packs.enable_pack, packs.disable_pack):
            with self.assertRaises(ValueError):
                action(self.source, self.target, "missing")
        with self.assertRaises(ValueError):
            packs.resolve_requested_packs(["missing"], self.source, self.target)

    def test_auto_selects_mobile_only_for_mobile_projects(self) -> None:
        self.assertEqual(packs.resolve_requested_packs(["auto"], self.source, self.target), [])
        (self.target / "package.json").write_text(
            '{"dependencies": {"express": "5.0.0"}}', encoding="utf-8"
        )
        self.assertEqual(packs.resolve_requested_packs(["auto"], self.source, self.target), [])
        (self.target / "package.json").write_text(
            '{"dependencies": {"expo": "52.0.0"}}', encoding="utf-8"
        )
        self.assertEqual(
            packs.resolve_requested_packs(["auto"], self.source, self.target), ["mobile"]
        )

    def test_collected_files_cover_both_skill_locations_and_assets(self) -> None:
        collected = packs.collect_pack_files(self.source, ["mobile"])
        self.assertIn(".agents/skills/mobile-ui-ux/SKILL.md", collected)
        self.assertIn(".agents/skills/mobile-ui-ux/assets/Layout-lab.html", collected)
        self.assertIn(".claude/skills/mobile-ui-ux/references/Mobile-UI-UX.md", collected)

    def test_validation_rejects_mismatched_name_and_empty_body(self) -> None:
        mutable_source = self.tmp_root / "source-mut"
        shutil.copytree(self.source, mutable_source)
        packs.validate_pack_skills(
            mutable_source, workflow.parse_frontmatter, workflow.extract_yaml_scalar
        )
        skill_md = mutable_source / "packs/mobile/skills/mobile-ui-ux/SKILL.md"
        for bad in (
            "---\nname: other\ndescription: Demo\n---\nBody\n",
            "---\nname: mobile-ui-ux\ndescription: Demo\n---\n",
        ):
            skill_md.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                packs.validate_pack_skills(
                    mutable_source, workflow.parse_frontmatter, workflow.extract_yaml_scalar
                )

    def test_non_mobile_install_and_init_exclude_mobile_pack_completely(self) -> None:
        web_repo = self.tmp_root / "web-api"
        web_repo.mkdir()
        (web_repo / "package.json").write_text(
            '{"dependencies": {"express": "5.0.0"}}', encoding="utf-8"
        )

        self.assertEqual(
            workflow.main(
                ["install", str(web_repo), "--source", str(self.source), "--pack", "auto"]
            ),
            0,
        )
        self.assertFalse((web_repo / ".agents/skills/mobile-ui-ux").exists())
        self.assertFalse((web_repo / ".claude/skills/mobile-ui-ux").exists())

        shutil.copytree(self.source / "packs", web_repo / "packs")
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

    def test_mobile_pack_cli_lifecycle_and_post_prune_commands(self) -> None:
        mobile_repo = self.tmp_root / "yardage-app"
        mobile_repo.mkdir()
        (mobile_repo / "app.json").write_text('{"expo": {"name": "Yardage"}}', encoding="utf-8")

        self.assertEqual(
            workflow.main(
                ["install", str(mobile_repo), "--source", str(self.source), "--pack", "auto"]
            ),
            0,
        )
        self.assertTrue((mobile_repo / ".agents/skills/mobile-ui-ux/SKILL.md").is_file())
        self.assertTrue(
            (mobile_repo / ".claude/skills/mobile-ui-ux/assets/Layout-lab.html").is_file()
        )
        self.assertEqual(workflow.main(["check", str(mobile_repo)]), 0)

        # Disable removes from both locations cleanly
        self.assertEqual(
            workflow.main(
                [
                    "pack",
                    "disable",
                    "mobile",
                    "--repo",
                    str(mobile_repo),
                    "--source",
                    str(self.source),
                ]
            ),
            0,
        )
        self.assertFalse((mobile_repo / ".agents/skills/mobile-ui-ux").exists())
        self.assertFalse((mobile_repo / ".claude/skills/mobile-ui-ux").exists())

        # Init with --pack mobile --prune-packs activates mobile and removes packs/
        shutil.copytree(self.source / "packs", mobile_repo / "packs")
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

        # Even when both target and source have pruned packs/, pack list and disable still work
        self.assertEqual(
            workflow.main(
                ["pack", "list", "--repo", str(mobile_repo), "--source", str(mobile_repo)]
            ),
            0,
        )
        self.assertEqual(
            workflow.main(
                [
                    "pack",
                    "disable",
                    "mobile",
                    "--repo",
                    str(mobile_repo),
                    "--source",
                    str(mobile_repo),
                ]
            ),
            0,
        )
        self.assertFalse((mobile_repo / ".agents/skills/mobile-ui-ux").exists())
        self.assertEqual(workflow.main(["check", str(mobile_repo)]), 0)


if __name__ == "__main__":
    unittest.main()
