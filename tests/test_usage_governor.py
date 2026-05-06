"""Tests for usage pressure state and maintenance summaries."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import cli
from core import maintenance
from core import planner
from core import shell
from core import usage


class UsageStateTests(unittest.TestCase):
    def test_usage_state_loads_defaults_when_missing(self) -> None:
        with TemporaryDirectory() as tmp:
            loaded = usage.load_usage_state(Path(tmp) / "missing.json")

        self.assertEqual(loaded["qwen"], "healthy")
        self.assertEqual(loaded["gemini"], "abundant")
        self.assertEqual(loaded["codex"], "unknown")
        self.assertEqual(loaded["claude"], "unknown")
        self.assertEqual(loaded["gpt"], "unknown")
        self.assertEqual(loaded["mode"], "advisory")
        self.assertEqual(loaded["source"]["qwen"], "assumed")

    def test_usage_state_save_and_reload(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "USAGE_STATE.json"
            saved = usage.save_usage_state({"claude": "low", "codex": "medium"}, path=path)
            loaded = usage.load_usage_state(path)
            raw = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(saved["claude"], "low")
        self.assertEqual(loaded["codex"], "medium")
        self.assertEqual(loaded["mode"], "advisory")
        self.assertEqual(loaded["source"]["claude"], "manual")
        self.assertIn("updated_at", raw)

    def test_usage_mode_save_and_reload(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "USAGE_STATE.json"
            saved = usage.save_usage_mode("conservation", path=path)
            loaded = usage.load_usage_state(path)

        self.assertEqual(saved["mode"], "conservation")
        self.assertEqual(loaded["mode"], "conservation")
        self.assertTrue(usage.is_conservation_mode(loaded))

    def test_invalid_usage_status_is_rejected(self) -> None:
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                usage.save_usage_state(
                    {"claude": "expensive"},
                    path=Path(tmp) / "USAGE_STATE.json",
                )


class PlannerPacketUsageTests(unittest.TestCase):
    def test_planner_packet_includes_usage_and_conservation_summary(self) -> None:
        decision = planner.decide(
            "Add usage commands and update planner routing tests",
            usage_state={
                "mode": "conservation",
                "qwen": "healthy",
                "gemini": "abundant",
                "codex": "low",
                "claude": "unknown",
                "gpt": "unknown",
            },
        )
        packet = planner.build_packet(
            "Add usage commands and update planner routing tests",
            decision,
            project_name="jarvis",
        )

        self.assertIn("expected_usage", packet)
        self.assertIn("conservation_notes", packet)
        self.assertIn("Codex usage is low", packet)
        self.assertIn("staged", packet)


class MaintenanceSummaryTests(unittest.TestCase):
    def test_maintenance_summary_contains_required_fields(self) -> None:
        summary = maintenance.build_summary(
            what_changed=["Added usage governor."],
            decisions_made=["Keep Opus manual only."],
            files_touched=["core/planner.py"],
            tests_run=["python3 -m unittest tests.test_planner"],
            risks=["Heuristic classification may need tuning."],
            next_action="Use on the next HRM planning task.",
        )

        for heading in (
            "## What Changed",
            "## Decisions Made",
            "## Files Touched",
            "## Tests Run",
            "## Risks",
            "## Next Action",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, summary)
        self.assertIn("Use on the next HRM planning task.", summary)


class UsageCommandSurfaceTests(unittest.TestCase):
    def test_cli_usage_command_parses(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(["usage", "set", "claude", "low"])

        self.assertEqual(args.command, "usage")
        self.assertEqual(args.usage_args, ["set", "claude", "low"])

    def test_cli_usage_mode_command_shows_mode(self) -> None:
        stdout = StringIO()
        with mock.patch.object(cli.usage, "governor_mode", return_value="advisory"):
            with redirect_stdout(stdout):
                result = cli.main(["usage", "mode"])

        self.assertEqual(result, 0)
        self.assertIn("Usage governor mode: advisory", stdout.getvalue())

    def test_shell_usage_command_parses(self) -> None:
        command = shell.parse_command("usage set gemini abundant")

        assert command is not None
        self.assertEqual(command.name, "usage")
        self.assertEqual(command.argument, "set gemini abundant")

    def test_shell_usage_mode_command_parses(self) -> None:
        command = shell.parse_command("usage mode conservation")

        assert command is not None
        self.assertEqual(command.name, "usage")
        self.assertEqual(command.argument, "mode conservation")


if __name__ == "__main__":
    unittest.main()
