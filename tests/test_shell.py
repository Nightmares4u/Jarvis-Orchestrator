"""Tests for the interactive Jarvis shell parser and dispatcher."""

from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import cli
from core import shell


class ShellCommandParserTests(unittest.TestCase):
    def test_blank_line_returns_none(self) -> None:
        self.assertIsNone(shell.parse_command(""))
        self.assertIsNone(shell.parse_command("   \n"))

    def test_recognizes_keyword_commands(self) -> None:
        for keyword in ("help", "status", "exit", "quit", "project", "start"):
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

    def test_multiline_plan_marker_is_preserved_as_argument(self) -> None:
        command = shell.parse_command("plan <<")

        assert command is not None
        self.assertEqual(command.name, "plan")
        self.assertEqual(command.argument, "<<")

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

    def test_plan_accepts_pasted_multiline_objective(self) -> None:
        output = self._run(
            "plan <<\n"
            "Fix typo in CTA copy\n"
            "Keep the existing layout unchanged.\n"
            ".\n"
            "exit\n"
        )

        self.assertEqual(output.count("Planner decision:"), 1)
        self.assertIn("planner_needed: False", output)
        self.assertIn("Keep the existing layout unchanged.", output)

    def test_route_accepts_pasted_multiline_objective(self) -> None:
        output = self._run(
            "use jarvis\n"
            "route <<\n"
            "Fix typo in CTA copy\n"
            "Keep the existing layout unchanged.\n"
            ".\n"
            "exit\n"
        )

        self.assertIn("Active project: jarvis", output)
        self.assertIn("python3 cli.py route jarvis", output)
        self.assertIn("Keep the existing layout unchanged.", output)

    def test_empty_plan_enters_typed_multiline_mode(self) -> None:
        output = self._run(
            "plan\n"
            "Fix typo in CTA copy\n"
            "Keep the existing layout unchanged.\n"
            ".\n"
            "exit\n"
        )

        self.assertEqual(output.count("Planner decision:"), 1)
        self.assertIn("planner_needed: False", output)
        self.assertIn("Keep the existing layout unchanged.", output)

    def test_eof_terminates_shell(self) -> None:
        output = self._run("")

        self.assertIsInstance(output, str)


class CLIBackwardCompatibilityTests(unittest.TestCase):
    def test_natural_objective_normalizes_to_jarvis_route(self) -> None:
        args = cli._normalize_argv(["fix", "the", "router"])

        self.assertEqual(args, ["route", "jarvis", "fix the router"])

    def test_empty_cli_args_normalize_to_shell(self) -> None:
        self.assertEqual(cli._normalize_argv([]), ["shell"])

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

    def test_review_commit_and_range_options_parse(self) -> None:
        parser = cli._create_parser()
        commit_args = parser.parse_args(
            ["review", "jarvis", "Review this bugfix", "--commit", "HEAD"]
        )
        range_args = parser.parse_args(
            ["review", "jarvis", "Review this bugfix", "--range", "HEAD~1..HEAD"]
        )

        self.assertEqual(commit_args.commit, "HEAD")
        self.assertEqual(range_args.revision_range, "HEAD~1..HEAD")

    def test_review_commit_shortcut_parses(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(["review-commit", "HEAD"])

        self.assertEqual(args.command, "review-commit")
        self.assertEqual(args.project, "jarvis")
        self.assertEqual(args.commit, "HEAD")

    def test_auto_launch_codex_revision_flag_parses(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(
            [
                "review",
                "jarvis",
                "Review this bugfix",
                "--auto-launch-codex-revision",
            ]
        )

        self.assertTrue(args.auto_launch_codex_revision)

    def test_lanes_plan_subcommand_is_registered(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(["lanes", "plan", "jarvis", "split the work"])

        self.assertEqual(args.command, "lanes")
        self.assertEqual(args.lanes_command, "plan")
        self.assertEqual(args.project_name, "jarvis")
        self.assertEqual(args.objective, "split the work")


class JarvisWrapperTests(unittest.TestCase):
    def _run_wrapper_with_fake_python(self, *args: str) -> list[str]:
        root = Path(cli.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            log_path = temp_path / "python-argv.log"
            fake_python = temp_path / "python3"
            fake_python.write_text(
                "#!/usr/bin/env bash\n"
                'printf "%s\\n" "$@" > "$JARVIS_FAKE_PYTHON_LOG"\n',
                encoding="utf-8",
            )
            os.chmod(fake_python, 0o755)
            env = os.environ.copy()
            env["PATH"] = f"{temp_path}{os.pathsep}{env.get('PATH', '')}"
            env["JARVIS_FAKE_PYTHON_LOG"] = str(log_path)

            completed = subprocess.run(
                [str(root / "jarvis"), *args],
                cwd=str(root),
                text=True,
                check=False,
                capture_output=True,
                env=env,
                timeout=10,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            return log_path.read_text(encoding="utf-8").splitlines()

    def test_no_args_opens_shell(self) -> None:
        argv = self._run_wrapper_with_fake_python()

        self.assertEqual(argv[-1], "shell")

    def test_quoted_objective_delegates_to_cli_normalization(self) -> None:
        argv = self._run_wrapper_with_fake_python("Fix CTA copy")

        self.assertEqual(argv[-1], "Fix CTA copy")

    def test_natural_local_prompt_delegates_to_cli_normalization(self) -> None:
        argv = self._run_wrapper_with_fake_python("start planning project HRM")

        self.assertEqual(argv[-1], "start planning project HRM")

    def test_charter_command_is_forwarded(self) -> None:
        argv = self._run_wrapper_with_fake_python("charter", "status", "HRM")

        self.assertEqual(argv[-3:], ["charter", "status", "HRM"])

    def test_lanes_command_is_forwarded(self) -> None:
        argv = self._run_wrapper_with_fake_python(
            "lanes",
            "plan",
            "jarvis",
            "split the work",
        )

        self.assertEqual(argv[-4:], ["lanes", "plan", "jarvis", "split the work"])

    def test_self_build_command_is_forwarded(self) -> None:
        argv = self._run_wrapper_with_fake_python(
            "self-build",
            "Improve Jarvis safely.",
        )

        self.assertEqual(argv[-2:], ["self-build", "Improve Jarvis safely."])


if __name__ == "__main__":
    unittest.main()
