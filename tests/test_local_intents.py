"""Tests for local natural intent mapping before model routing."""

from __future__ import annotations

import io
import unittest
from unittest import mock

import cli
from core import local_intents
from core import shell


class LocalIntentParserTests(unittest.TestCase):
    def test_planning_phrases_map_to_charter_init(self) -> None:
        prompts = (
            "start planning project HRM",
            "start project planning HRM",
            "plan project HRM",
            "create project charter HRM",
        )

        for prompt in prompts:
            with self.subTest(prompt=prompt):
                intent = local_intents.parse_local_intent(prompt)

                self.assertIsNotNone(intent)
                assert intent is not None
                self.assertEqual(intent.to_argv(), ["charter", "init", "HRM"])

    def test_project_charter_maps_to_status(self) -> None:
        intent = local_intents.parse_local_intent("project charter HRM")

        self.assertIsNotNone(intent)
        assert intent is not None
        self.assertEqual(intent.to_argv(), ["charter", "status", "HRM"])

    def test_approve_charter_maps_to_approve(self) -> None:
        intent = local_intents.parse_local_intent("approve charter HRM")

        self.assertIsNotNone(intent)
        assert intent is not None
        self.assertEqual(intent.to_argv(), ["charter", "approve", "HRM"])

    def test_implementation_phrases_map_to_start(self) -> None:
        prompts = ("start implementation HRM", "begin implementation HRM")

        for prompt in prompts:
            with self.subTest(prompt=prompt):
                intent = local_intents.parse_local_intent(prompt)

                self.assertIsNotNone(intent)
                assert intent is not None
                self.assertEqual(intent.to_argv(), ["charter", "start", "HRM"])

    def test_unrelated_prompt_is_not_local(self) -> None:
        self.assertIsNone(local_intents.parse_local_intent("fix the router"))


class LocalIntentCLITests(unittest.TestCase):
    def test_one_shot_planning_prompt_normalizes_to_charter_init(self) -> None:
        self.assertEqual(
            cli._normalize_argv(["start planning project HRM"]),
            ["charter", "init", "HRM"],
        )

    def test_unquoted_one_shot_planning_prompt_normalizes_to_charter_init(self) -> None:
        self.assertEqual(
            cli._normalize_argv(["start", "planning", "project", "HRM"]),
            ["charter", "init", "HRM"],
        )

    def test_mapped_prompt_does_not_call_route_pipeline(self) -> None:
        with (
            mock.patch("cli._handle_charter_command", return_value=0) as charter_command,
            mock.patch("cli._route_task", side_effect=AssertionError("route called")),
        ):
            return_code = cli.main(["start planning project HRM"])

        self.assertEqual(return_code, 0)
        charter_args = charter_command.call_args.args[0]
        self.assertEqual(charter_args.command, "charter")
        self.assertEqual(charter_args.charter_command, "init")
        self.assertEqual(charter_args.project_name, "HRM")

    def test_unrelated_prompt_still_routes_normally(self) -> None:
        with (
            mock.patch("cli._handle_charter_command", return_value=0) as charter_command,
            mock.patch("cli._route_task", return_value=0) as route_task,
        ):
            return_code = cli.main(["fix the router"])

        self.assertEqual(return_code, 0)
        charter_command.assert_not_called()
        route_task.assert_called_once()
        self.assertEqual(route_task.call_args.args[0], "jarvis")
        self.assertEqual(route_task.call_args.args[1], "fix the router")


class LocalIntentShellTests(unittest.TestCase):
    def _run_shell(self, script: str) -> str:
        stdin = io.StringIO(script)
        stdout = io.StringIO()
        return_code = shell.run_shell(stdin=stdin, stdout=stdout)
        self.assertEqual(return_code, 0)
        return stdout.getvalue()

    def test_shell_planning_prompt_maps_to_charter_init(self) -> None:
        with mock.patch(
            "core.shell.planner.decide",
            side_effect=AssertionError("planner called"),
        ):
            output = self._run_shell("start planning project HRM\nexit\n")

        self.assertIn("python3 cli.py charter init HRM", output)
        self.assertNotIn("Planner decision:", output)

    def test_shell_project_charter_maps_to_status(self) -> None:
        output = self._run_shell("project charter HRM\nexit\n")

        self.assertIn("python3 cli.py charter status HRM", output)

    def test_shell_approve_charter_maps_to_approve(self) -> None:
        output = self._run_shell("approve charter HRM\nexit\n")

        self.assertIn("python3 cli.py charter approve HRM", output)

    def test_shell_start_implementation_maps_to_start(self) -> None:
        output = self._run_shell("start implementation HRM\nexit\n")

        self.assertIn("python3 cli.py charter start HRM", output)


if __name__ == "__main__":
    unittest.main()
