"""Tests for the Jarvis self-build operating layer scaffolds."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from core import memory_flush
from core import step_report


ROOT_DIR = Path(__file__).resolve().parents[1]


class StepReportTests(unittest.TestCase):
    def test_step_report_creation_and_rendering(self) -> None:
        report = step_report.create_step_report(
            objective="Implement self-build layer",
            agent="codex",
            action="Added helpers and tests",
            files_touched=["core/step_report.py"],
            tests_run=["python3 -m unittest discover"],
            result="passed",
            blockers=[],
            risks=["None known"],
            next_action="Release alpha.8",
            created_at="2026-05-07T00:00:00+00:00",
        )

        data = report.to_dict()
        rendered_json = json.loads(report.to_json())
        rendered_markdown = report.to_markdown()

        self.assertEqual(data["objective"], "Implement self-build layer")
        self.assertEqual(rendered_json["agent"], "codex")
        self.assertEqual(rendered_json["files_touched"], ["core/step_report.py"])
        self.assertIn("# Step Report", rendered_markdown)
        self.assertIn("## Files Touched", rendered_markdown)
        self.assertIn("- core/step_report.py", rendered_markdown)
        self.assertIn("## Tests Run", rendered_markdown)


class MemoryFlushTests(unittest.TestCase):
    def test_memory_flush_creation_and_rendering(self) -> None:
        flush = memory_flush.create_memory_flush(
            durable_decisions=["Keep alpha.8 dependency-free"],
            bugs_discovered=["No bug discovered"],
            files_changed=["core/memory_flush.py"],
            lessons_learned=["Flush packets preserve facts before compaction"],
            project_memory_updates=["Added safety policy"],
            next_recommended_action="Use this before session closure",
            created_at="2026-05-07T00:00:00+00:00",
        )

        data = flush.to_dict()
        rendered_json = json.loads(flush.to_json())
        rendered_markdown = flush.to_markdown()

        self.assertEqual(data["durable_decisions"], ["Keep alpha.8 dependency-free"])
        self.assertEqual(
            rendered_json["next_recommended_action"],
            "Use this before session closure",
        )
        self.assertIn("# Memory Flush", rendered_markdown)
        self.assertIn("## Durable Decisions", rendered_markdown)
        self.assertIn("## Project Memory Updates", rendered_markdown)


class MemoryScaffoldTests(unittest.TestCase):
    def test_hrm_board_exists_and_contains_required_sections(self) -> None:
        board = ROOT_DIR / "memory/projects/hrm/HRM_BOARD.md"

        self.assertTrue(board.exists())
        text = board.read_text(encoding="utf-8")

        for section in ("Todo", "Doing", "Blocked", "Review", "Done"):
            with self.subTest(section=section):
                self.assertIn(f"## {section}", text)

        for task in (
            "Complete HRM master context",
            "Define company structure",
            "Define employee/branch/department model",
            "Define attendance rules",
            "Define leave rules",
            "Define payroll-ready summary requirements",
            "Define roles and permissions",
            "Approve MVP scope",
            "Approve implementation plan",
        ):
            with self.subTest(task=task):
                self.assertIn(task, text)

    def test_safety_policy_contains_tiers(self) -> None:
        policy = ROOT_DIR / "memory/SAFETY_POLICY.md"

        self.assertTrue(policy.exists())
        text = policy.read_text(encoding="utf-8")

        self.assertIn("Tier 0: Auto-Allowed", text)
        self.assertIn("Tier 1: Approval Required", text)
        self.assertIn("read files", text)
        self.assertIn("run safe tests", text)
        self.assertIn("file edits", text)
        self.assertIn("external API calls", text)
        self.assertIn("modifying secrets/env files", text)

    def test_research_audit_file_exists(self) -> None:
        audit = ROOT_DIR / "memory/research/AGENT_FRAMEWORK_AUDIT.md"

        self.assertTrue(audit.exists())
        text = audit.read_text(encoding="utf-8")

        self.assertIn("JCode", text)
        self.assertIn("Hermes", text)
        self.assertIn("OpenClaw", text)
        self.assertIn("What To Copy Now", text)
        self.assertIn("What To Defer", text)
        self.assertIn("What To Avoid", text)

    def test_skill_template_exists_and_has_required_sections(self) -> None:
        readme = ROOT_DIR / "memory/skills/README.md"
        skill = ROOT_DIR / "memory/skills/jarvis-review-workflow/SKILL.md"

        self.assertTrue(readme.exists())
        self.assertTrue(skill.exists())
        text = skill.read_text(encoding="utf-8")

        for section in (
            "Name",
            "Purpose",
            "When To Use",
            "Inputs",
            "Procedure",
            "Outputs",
            "Safety Notes",
        ):
            with self.subTest(section=section):
                self.assertIn(f"## {section}", text)


if __name__ == "__main__":
    unittest.main()
