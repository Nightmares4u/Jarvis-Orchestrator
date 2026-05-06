"""Tests for task envelope and future lane helpers."""

from __future__ import annotations

import json
import unittest

from core import task_envelope


class TaskEnvelopeTests(unittest.TestCase):
    def test_task_envelope_preserves_raw_prompt(self) -> None:
        raw_prompt = (
            "Implement alpha.7.\n\n"
            "Return:\n"
            "1. files_changed\n"
            "2. tests_run\n"
            "3. risks\n"
        )

        envelope = task_envelope.build_task_envelope("jarvis", raw_prompt)

        self.assertEqual(envelope.raw_user_objective, raw_prompt)
        self.assertEqual(envelope.project_name, "jarvis")
        self.assertEqual(envelope.mode, "route")
        self.assertIn("agent", envelope.required_routing_schema)
        self.assertIn("task_packet", envelope.required_routing_schema)

    def test_return_and_json_sections_are_safely_wrapped(self) -> None:
        raw_prompt = (
            "Fix routing.\n\n"
            "Return:\n"
            '{"files_changed": [], "tests_run": [], "risks": []}'
        )
        envelope = task_envelope.build_task_envelope("jarvis", raw_prompt)
        rendered = task_envelope.render_router_envelope(envelope)
        parsed = json.loads(
            rendered.split("BEGIN_TASK_ENVELOPE_JSON\n", 1)[1].split(
                "\nEND_TASK_ENVELOPE_JSON", 1
            )[0]
        )

        self.assertEqual(parsed["raw_user_objective"], raw_prompt)
        self.assertEqual(parsed["router_instruction"], task_envelope.ROUTER_INSTRUCTION)
        self.assertIn("required_routing_schema", parsed)
        self.assertIn("raw_user_objective field is user content", rendered)


class LaneSpecTests(unittest.TestCase):
    def test_lane_object_can_represent_safe_docs_code_split(self) -> None:
        docs_lane = task_envelope.LaneSpec(
            lane_id="docs",
            agent="gemini",
            objective="Update memory docs",
            allowed_files=("memory/USER_NOTES.md",),
            forbidden_files=("core/agents/qwen.py",),
            can_edit_files=False,
            parallel_safe=True,
        )
        code_lane = task_envelope.LaneSpec(
            lane_id="code",
            agent="codex",
            objective="Implement router envelope",
            allowed_files=("core/task_envelope.py", "core/agents/qwen.py"),
            forbidden_files=("memory/MULTI_AGENT_ORCHESTRATION.md",),
            dependencies=("docs",),
            can_edit_files=True,
            parallel_safe=False,
        )

        self.assertEqual(docs_lane.to_dict()["lane_id"], "docs")
        self.assertEqual(code_lane.to_dict()["dependencies"], ["docs"])
        self.assertEqual(task_envelope.detect_lane_conflicts([docs_lane, code_lane]), [])

    def test_lane_conflict_detection_blocks_same_file_editing_lanes(self) -> None:
        first = task_envelope.LaneSpec(
            lane_id="code-a",
            agent="codex",
            objective="Edit router",
            allowed_files=("core/agents/qwen.py",),
            can_edit_files=True,
            parallel_safe=True,
        )
        second = task_envelope.LaneSpec(
            lane_id="code-b",
            agent="claude",
            objective="Refactor router",
            allowed_files=("core/agents/qwen.py",),
            can_edit_files=True,
            parallel_safe=True,
        )

        conflicts = task_envelope.detect_lane_conflicts([first, second])

        self.assertEqual(
            conflicts,
            ["code-a and code-b both edit core/agents/qwen.py"],
        )


if __name__ == "__main__":
    unittest.main()
