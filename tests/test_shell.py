"""Tests for the interactive Jarvis shell parser and dispatcher."""

from __future__ import annotations

import io
import unittest

import cli
from core import shell


class ShellCommandParserTests(unittest.TestCase):
    def test_blank_line_returns_none(self) -> None:
        self.assertIsNone(shell.parse_command(""))
        self.assertIsNone(shell.parse_command("   \n"))

    def test_recognizes_keyword_commands(self) -> None:
        for keyword in ("help", "status", "exit", "quit", "project"):
            with self.subTest(keyword=keyword):
                command = shell.parse_command(keyword)

                self.assertIsNotNone(command)
                assert command is not None
                self.assertEqual(command.name, keyword)
                self.assertEqual(command.argument, "")

    def test_use_command_carries_argument(self) -> None:
        command = shell.parse_command("use jarvis")

        assert command is not None
        self.assertEqual(command.name, "use")
        self.assertEqual(command.argument, "jarvis")

    def test_plan_command_carries_objective(self) -> None:
        command = shell.parse_command("plan refactor the routing layer")

        assert command is not None
        self.assertEqual(command.name, "plan")
        self.assertEqual(command.argument, "refactor the routing layer")

    def test_bare_text_becomes_objective(self) -> None:
        command = shell.parse_command("redesign the homepage")

        assert command is not None
        self.assertEqual(command.name, "objective")
        self.assertEqual(command.argument, "redesign the homepage")


class ShellRunTests(unittest.TestCase):
    def _run(self, script: str) -> str:
        stdin = io.StringIO(script)
        stdout = io.StringIO()
        return_code = shell.run_shell(stdin=stdin, stdout=stdout)
        self.assertEqual(return_code, 0)
        return stdout.getvalue()

    def test_exit_command_terminates_shell(self) -> None:
        output = self._run("exit\n")

        self.assertIn("Goodbye", output)

    def test_help_lists_commands(self) -> None:
        output = self._run("help\nexit\n")

        self.assertIn("help", output)
        self.assertIn("plan", output)
        self.assertIn("exit", output)

    def test_bare_objective_runs_planner_and_suggests_route(self) -> None:
        output = self._run("Fix typo in CTA copy\nexit\n")

        self.assertIn("planner_needed: False", output)
        self.assertIn("python3 cli.py route", output)

    def test_eof_terminates_shell(self) -> None:
        output = self._run("")

        self.assertIsInstance(output, str)


class CLIBackwardCompatibilityTests(unittest.TestCase):
    def test_route_command_still_parses(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(
            ["route", "jarvis", "do something", "--review-after-codex"]
        )

        self.assertEqual(args.command, "route")
        self.assertEqual(args.project_name, "jarvis")
        self.assertEqual(args.objective, "do something")
        self.assertTrue(args.review_after_codex)

    def test_shell_subcommand_is_registered(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(["shell"])

        self.assertEqual(args.command, "shell")


if __name__ == "__main__":
    unittest.main()
