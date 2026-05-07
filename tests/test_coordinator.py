"""Tests for the Jarvis self-build coordinator helpers."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core import coordinator


class CoordinatorClassificationTests(unittest.TestCase):
    def test_simple_docs_objective_skips_investigation(self) -> None:
        decision = coordinator.classify_objective(
            "Add a README note about running local verification."
        )

        self.assertIn(coordinator.DOCS_ONLY, decision.categories)
        self.assertIn(coordinator.NEEDS_REVIEW, decision.categories)
        self.assertIn(coordinator.NEEDS_MEMORY_FLUSH, decision.categories)
        self.assertNotIn(coordinator.NEEDS_INVESTIGATION, decision.categories)

    def test_vague_core_objective_needs_investigation(self) -> None:
        decision = coordinator.classify_objective("Make Jarvis self-build smarter.")

        self.assertIn(coordinator.IMPLEMENTATION, decision.categories)
        self.assertIn(coordinator.HIGH_RISK_CORE, decision.categories)
        self.assertIn(coordinator.NEEDS_INVESTIGATION, decision.categories)
        self.assertIn(coordinator.NEEDS_REVIEW, decision.categories)

    def test_ambiguous_high_risk_self_build_objective_needs_investigation(self) -> None:
        decision = coordinator.classify_objective(
            "Improve how Jarvis self-build handles vague high-risk tasks."
        )

        self.assertIn(coordinator.IMPLEMENTATION, decision.categories)
        self.assertIn(coordinator.HIGH_RISK_CORE, decision.categories)
        self.assertIn(coordinator.NEEDS_INVESTIGATION, decision.categories)

    def test_bugfix_objective_is_classified(self) -> None:
        decision = coordinator.classify_objective(
            "Fix tests/test_self_build.py failing assertion."
        )

        self.assertIn(coordinator.BUGFIX, decision.categories)
        self.assertIn(coordinator.IMPLEMENTATION, decision.categories)


class CoordinatorArtifactTests(unittest.TestCase):
    def test_board_is_created_with_required_columns(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = Path(temp_dir)

            board_md, board_json = coordinator.create_board(
                session,
                "Add coordinator board.",
            )

            self.assertTrue(board_md.is_file())
            self.assertTrue(board_json.is_file())
            text = board_md.read_text(encoding="utf-8")
            data = json.loads(board_json.read_text(encoding="utf-8"))
            for column in coordinator.BOARD_COLUMNS:
                self.assertIn(f"## {column}", text)
                self.assertIn(column, data["columns"])

    def test_delegate_packet_is_created_without_auto_launch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            session = Path(temp_dir)

            packet = coordinator.create_delegate_task(
                session_dir=session,
                delegate_type="investigator",
                objective="Investigate risky self-build change.",
                reason="High-risk core orchestration change.",
                context="Look for affected files and tests.",
            )

            self.assertTrue(packet.packet_path.is_file())
            self.assertTrue(packet.json_path.is_file())
            data = json.loads(packet.json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["delegate_type"], "investigator")
            self.assertFalse(data["auto_launch"])
            self.assertIn("Manual Gemini packet", data["command_hint"])


class CommandSafetyTests(unittest.TestCase):
    def test_auto_allows_read_status_diff_and_tests(self) -> None:
        allowed = [
            "rg self-build core",
            "git status --short",
            "git diff",
            "python3 -m unittest discover",
        ]

        for command in allowed:
            with self.subTest(command=command):
                decision = coordinator.classify_command_safety(command)
                self.assertTrue(decision.allowed)
                self.assertFalse(decision.requires_approval)
                self.assertEqual(decision.tier, "auto_allowed")

    def test_requires_approval_for_installs_commit_push_destructive_and_external(self) -> None:
        blocked = [
            "pip install requests",
            "npm install",
            "git commit -m update",
            "git push",
            "rm -rf _ai_state/self_build/test",
            "curl https://example.com",
        ]

        for command in blocked:
            with self.subTest(command=command):
                decision = coordinator.classify_command_safety(command)
                self.assertFalse(decision.allowed)
                self.assertTrue(decision.requires_approval)
                self.assertEqual(decision.tier, "approval_required")


if __name__ == "__main__":
    unittest.main()
