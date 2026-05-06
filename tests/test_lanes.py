"""Tests for Jarvis multi-lane packet planning."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core import lanes


class LaneObjectTests(unittest.TestCase):
    def test_lane_object_creation_defaults_model_effort_and_hint(self) -> None:
        lane = lanes.Lane(
            lane_id="codex_implementation",
            agent="codex",
            objective="Implement a focused change.",
            allowed_files=("core/lanes.py",),
            expected_output="Files changed and tests run.",
            can_edit_files=True,
        )

        self.assertEqual(lane.agent, "codex")
        self.assertEqual(lane.model, "gpt-5.3-codex")
        self.assertEqual(lane.effort, "medium")
        self.assertIn("codex", lane.run_command_hint)
        self.assertTrue(lane.parallel_safe)
        self.assertTrue(lane.to_dict()["can_edit_files"])


class LanePlannerTests(unittest.TestCase):
    def test_hrm_attendance_objective_creates_codex_and_gemini_lanes(self) -> None:
        plan = lanes.plan_lanes(
            "Implement HRM attendance approval workflow with tests",
            project_name="jarvis",
        )
        lane_ids = {lane.lane_id for lane in plan.lanes}
        agents = {lane.agent for lane in plan.lanes}

        self.assertIn("codex_implementation", lane_ids)
        self.assertIn("gemini_docs_memory", lane_ids)
        self.assertIn("gemini_review", lane_ids)
        self.assertIn("codex", agents)
        self.assertIn("gemini", agents)

    def test_high_risk_jarvis_routing_objective_creates_claude_audit_lane(self) -> None:
        plan = lanes.plan_lanes(
            "High-risk Jarvis routing architecture refactor across core planner safety",
            project_name="jarvis",
        )
        lane_ids = {lane.lane_id for lane in plan.lanes}
        claude_lane = next(
            lane for lane in plan.lanes if lane.lane_id == "claude_architecture_audit"
        )

        self.assertIn("claude_architecture_audit", lane_ids)
        self.assertEqual(claude_lane.agent, "claude")
        self.assertFalse(claude_lane.can_edit_files)

    def test_docs_only_task_creates_gemini_docs_lane(self) -> None:
        plan = lanes.plan_lanes(
            "Update documentation and memory checklist for the release notes",
            project_name="jarvis",
        )

        self.assertEqual(len(plan.lanes), 1)
        self.assertEqual(plan.lanes[0].lane_id, "gemini_docs_memory")
        self.assertEqual(plan.lanes[0].agent, "gemini")
        self.assertTrue(plan.lanes[0].can_edit_files)


class LaneConflictTests(unittest.TestCase):
    def test_same_file_editable_conflict_blocks_parallel_safe(self) -> None:
        first = lanes.Lane(
            lane_id="codex_a",
            agent="codex",
            objective="Edit lane planner.",
            allowed_files=("core/lanes.py",),
            can_edit_files=True,
        )
        second = lanes.Lane(
            lane_id="codex_b",
            agent="codex",
            objective="Also edit lane planner.",
            allowed_files=("core/lanes.py",),
            can_edit_files=True,
        )

        checked, conflicts = lanes.apply_parallel_safety((first, second))

        self.assertEqual(
            conflicts,
            ("codex_a and codex_b both edit core/lanes.py.",),
        )
        self.assertFalse(checked[0].parallel_safe)
        self.assertFalse(checked[1].parallel_safe)

    def test_safe_docs_code_split_is_parallel_safe(self) -> None:
        code_lane = lanes.Lane(
            lane_id="codex_implementation",
            agent="codex",
            objective="Edit code.",
            allowed_files=("core/lanes.py", "tests/test_lanes.py"),
            can_edit_files=True,
        )
        docs_lane = lanes.Lane(
            lane_id="gemini_docs_memory",
            agent="gemini",
            objective="Edit memory docs.",
            allowed_files=("memory/MULTI_AGENT_ORCHESTRATION.md",),
            can_edit_files=True,
        )

        checked, conflicts = lanes.apply_parallel_safety((code_lane, docs_lane))

        self.assertEqual(conflicts, ())
        self.assertTrue(all(lane.parallel_safe for lane in checked))


class LanePacketTests(unittest.TestCase):
    def test_packet_generation_includes_required_fields(self) -> None:
        plan = lanes.plan_lanes(
            "Implement lane packet generation and tests",
            project_name="jarvis",
        )

        with TemporaryDirectory() as tmp:
            packet_paths = lanes.write_lane_packets(plan, runs_dir=Path(tmp))

            self.assertTrue(packet_paths)
            packet = packet_paths[0].read_text(encoding="utf-8")

        for expected in (
            "## Original User Objective",
            "## Lane Objective",
            "## Agent / Model / Effort",
            "## Allowed Files",
            "## Forbidden Files",
            "## Constraints",
            "## Expected Output",
            "## Run Command Hint",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, packet)

        self.assertIn("Implement lane packet generation and tests", packet)


if __name__ == "__main__":
    unittest.main()
