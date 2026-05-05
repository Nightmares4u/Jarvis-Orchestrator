"""Tests for project-specific memory loading and packet inclusion."""

from __future__ import annotations

import io
import unittest

from core import planner
from core import shell
from core import state
from core.agents import qwen


class ProjectMemoryTests(unittest.TestCase):
    def test_hrm_project_memory_loads_required_files(self) -> None:
        context = state.load_project_memory_context("hrm")

        self.assertIn("## Project Memory: hrm", context)
        self.assertIn("memory/projects/hrm/HRM_CONTEXT.md", context)
        self.assertIn("memory/projects/hrm/ARCHITECTURE.md", context)
        self.assertIn("memory/projects/hrm/DECISIONS.md", context)
        self.assertIn("memory/projects/hrm/TASKS.md", context)
        self.assertIn("memory/projects/hrm/CURRENT_STATE.md", context)
        self.assertIn("internal human resources system for EN Consultants", context)

    def test_context_packet_includes_project_memory_before_objective(self) -> None:
        packet = state.build_context_packet("hrm", "Define first HRM slice")

        self.assertIn("## Project Memory: hrm", packet)
        self.assertLess(
            packet.index("## Project Memory: hrm"),
            packet.index("## Objective"),
        )

    def test_execution_context_includes_project_memory_before_objective(self) -> None:
        packet = state.build_agent_execution_context(
            "hrm",
            "Define first HRM slice",
            "codex",
        )

        self.assertIn("## Project Memory: hrm", packet)
        self.assertLess(
            packet.index("## Project Memory: hrm"),
            packet.index("## Original User Objective"),
        )

    def test_planner_packet_includes_project_memory(self) -> None:
        decision = planner.decide("Plan the HRM bootstrap architecture")
        packet = planner.build_packet(
            "Plan the HRM bootstrap architecture",
            decision,
            project_name="hrm",
        )

        self.assertIn("## Project Memory: hrm", packet)
        self.assertIn("memory/projects/hrm/HRM_CONTEXT.md", packet)

    def test_qwen_routing_prompt_includes_project_memory(self) -> None:
        prompt = qwen.build_routing_prompt("hrm", "start HRM project")

        self.assertIn("## Project Memory: hrm", prompt)
        self.assertIn("memory/projects/hrm/HRM_CONTEXT.md", prompt)


class ProjectBootstrapShellTests(unittest.TestCase):
    def test_start_hrm_project_sets_active_project_and_prints_memory(self) -> None:
        stdin = io.StringIO("start HRM project\nproject\nexit\n")
        stdout = io.StringIO()

        return_code = shell.run_shell(stdin=stdin, stdout=stdout)

        self.assertEqual(return_code, 0)
        output = stdout.getvalue()
        self.assertIn("Active project: hrm", output)
        self.assertIn("## Project Memory: hrm", output)
        self.assertIn("memory/projects/hrm/HRM_CONTEXT.md", output)


if __name__ == "__main__":
    unittest.main()
