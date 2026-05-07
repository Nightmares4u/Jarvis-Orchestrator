"""Tests for the Jarvis self-build loop MVP."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import cli
from core import self_build


def _review_text(
    decision: str = "accept",
    risk_level: str = "low",
    required_changes: list[str] | None = None,
) -> str:
    required = required_changes or []
    changes_json = "[" + ", ".join(f'"{change}"' for change in required) + "]"
    return (
        "Review body.\n\n"
        "```json\n"
        "{\n"
        f'  "decision": "{decision}",\n'
        f'  "risk_level": "{risk_level}",\n'
        f'  "reason": "{decision} reason",\n'
        f'  "required_changes": {changes_json},\n'
        '  "recommended_next_action": "Proceed with the next safe step."\n'
        "}\n"
        "```\n"
    )


def _git_context(files: list[str] | None = None) -> dict:
    files = files or ["core/self_build.py"]
    return {
        "is_git_project": True,
        "project_path": "/tmp/jarvis",
        "review_diff_source": "working tree",
        "changed_files": files,
        "git_status_short": "\n".join(f" M {path}" for path in files),
        "git_diff_stat": "\n".join(f" {path} | 1 +" for path in files),
        "git_diff": "## Unstaged Git Diff\n\n```diff\n+change\n```",
        "untracked_file_contents": "## Untracked/New File Contents\n\n(none)",
    }


class FakeRunner:
    def __init__(
        self,
        *,
        branch: str = "dev",
        dirty: bool = False,
        test_codes: list[int] | None = None,
    ) -> None:
        self.branch = branch
        self.dirty = dirty
        self.test_codes = list(test_codes or [0])
        self.calls: list[list[str]] = []
        self.codex_calls = 0
        self.test_calls = 0

    def __call__(
        self,
        command: list[str],
        cwd: Path,
        input_text: str | None,
        timeout: int | None,
    ) -> self_build.CommandResult:
        self.calls.append(command)
        if command[:3] == ["git", "branch", "--show-current"]:
            return self_build.CommandResult(0, f"{self.branch}\n", "")
        if command[:3] == ["git", "status", "--short"]:
            status = f"## {self.branch}\n"
            if self.dirty:
                status += " M cli.py\n"
            return self_build.CommandResult(0, status, "")
        if command[:3] == ["git", "status", "--porcelain"]:
            return self_build.CommandResult(0, " M cli.py\n" if self.dirty else "", "")
        if command and command[0] == "codex":
            self.codex_calls += 1
            return self_build.CommandResult(0, f"codex loop {self.codex_calls}\n", "")
        if command == ["python3", "-m", "unittest", "discover"]:
            self.test_calls += 1
            code = self.test_codes.pop(0) if self.test_codes else 0
            output = "OK\n" if code == 0 else "FAILED (failures=1)\n"
            return self_build.CommandResult(code, output, "")
        return self_build.CommandResult(0, "", "")


class SequenceReviewer:
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = list(outputs)
        self.calls: list[tuple[str, str, int]] = []

    def __call__(self, prompt: str, model: str, timeout: int) -> str:
        self.calls.append((prompt, model, timeout))
        if self.outputs:
            return self.outputs.pop(0)
        return _review_text("accept")


class SelfBuildLoopTests(unittest.TestCase):
    def _run(
        self,
        *,
        runner: FakeRunner | None = None,
        reviewer: SequenceReviewer | None = None,
        objective: str = "Add a small self-build improvement.",
        git_context: dict | None = None,
    ) -> tuple[self_build.SelfBuildResult, Path, FakeRunner, SequenceReviewer]:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "_ai_state").mkdir()
        runner = runner or FakeRunner()
        reviewer = reviewer or SequenceReviewer([_review_text("accept")])

        result = self_build.run_self_build(
            objective,
            root_dir=root,
            runner=runner,
            reviewer=reviewer,
            git_context_collector=lambda root_dir, session_dir: git_context
            or _git_context(),
            session_id="test-session",
        )
        return result, root, runner, reviewer

    def test_session_folder_and_required_files_are_created(self) -> None:
        result, root, _runner, _reviewer = self._run()

        self.assertEqual(result.session_dir, root / "_ai_state/self_build/test-session")
        for name in (
            "objective.md",
            "codex_prompt_1.md",
            "codex_output_1.txt",
            "tests_1.txt",
            "review_prompt_1.md",
            "review_result_1.md",
            "board.md",
            "board.json",
            "coordinator_classification.json",
            "final_report.md",
        ):
            self.assertTrue((result.session_dir / name).is_file(), name)

    def test_simple_objective_skips_investigator_delegate(self) -> None:
        result, _root, runner, _reviewer = self._run(
            objective="Add a README note about running local verification."
        )

        self.assertEqual(runner.codex_calls, 1)
        self.assertFalse((result.session_dir / "delegates").exists())
        self.assertNotIn("needs_investigation", result.coordinator_categories)

    def test_vague_high_risk_objective_creates_investigator_delegate(self) -> None:
        result, _root, runner, _reviewer = self._run(
            objective="Make Jarvis self-build smarter."
        )

        self.assertEqual(runner.codex_calls, 1)
        delegate = result.session_dir / "delegates/001-investigator.md"
        self.assertTrue(delegate.is_file())
        self.assertIn("needs_investigation", result.coordinator_categories)
        self.assertIn("Auto-launch: False", delegate.read_text(encoding="utf-8"))
        prompt = (result.session_dir / "codex_prompt_1.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("## Coordinator Preflight", prompt)
        self.assertIn("Narrow the objective to one auditable behavior", prompt)
        self.assertIn(
            "Avoid broad routing, agent, safety, or architecture rewrites",
            prompt,
        )

    def test_simple_objective_omits_coordinator_preflight_from_codex_prompt(self) -> None:
        result, _root, _runner, _reviewer = self._run(
            objective="Add a README note about running local verification."
        )

        prompt = (result.session_dir / "codex_prompt_1.md").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("## Coordinator Preflight", prompt)

    def test_step_report_and_memory_flush_are_produced(self) -> None:
        result, _root, _runner, _reviewer = self._run()

        self.assertTrue((result.session_dir / "step_report.md").is_file())
        self.assertTrue((result.session_dir / "step_report.json").is_file())
        self.assertTrue((result.session_dir / "memory_flush.md").is_file())
        self.assertTrue((result.session_dir / "memory_flush.json").is_file())

    def test_objective_and_prompt_files_include_constraints(self) -> None:
        result, _root, _runner, _reviewer = self._run(
            objective="Implement a CLI self-build command."
        )

        self.assertIn(
            "Implement a CLI self-build command.",
            (result.session_dir / "objective.md").read_text(encoding="utf-8"),
        )
        prompt = (result.session_dir / "codex_prompt_1.md").read_text(encoding="utf-8")
        self.assertIn("Do not commit or push.", prompt)
        self.assertIn("python3 -m unittest discover", prompt)

    def test_refuses_to_run_on_main(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            runner = FakeRunner(branch="main")

            with self.assertRaises(self_build.SelfBuildSafetyError):
                self_build.run_self_build(
                    "Change Jarvis.",
                    root_dir=root,
                    runner=runner,
                    reviewer=SequenceReviewer([_review_text("accept")]),
                    git_context_collector=lambda root_dir, session_dir: _git_context(),
                    session_id="blocked",
                )

            self.assertFalse((root / "_ai_state/self_build/blocked").exists())

    def test_dirty_tree_requires_explicit_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            runner = FakeRunner(dirty=True)
            with self.assertRaises(self_build.SelfBuildSafetyError):
                self_build.run_self_build(
                    "Change Jarvis.",
                    root_dir=Path(temp_dir),
                    runner=runner,
                    reviewer=SequenceReviewer([_review_text("accept")]),
                    git_context_collector=lambda root_dir, session_dir: _git_context(),
                    session_id="dirty",
                )

    def test_subprocess_calls_are_mockable(self) -> None:
        result, _root, runner, reviewer = self._run()

        self.assertEqual(result.final_decision, "accept")
        self.assertEqual(runner.codex_calls, 1)
        self.assertEqual(runner.test_calls, 1)
        self.assertTrue(any(call and call[0] == "codex" for call in runner.calls))
        self.assertEqual(len(reviewer.calls), 1)
        self.assertEqual(reviewer.calls[0][1], "gemini-3.1-pro-preview")

    def test_codex_accept_flow_writes_final_report(self) -> None:
        result, _root, _runner, _reviewer = self._run()

        report = (result.session_dir / "final_report.md").read_text(encoding="utf-8")
        self.assertEqual(result.final_decision, "accept")
        self.assertIn("Final decision: accept", report)
        self.assertIn("Commit only after human review", report)

    def test_commit_suggestion_excludes_self_build_runtime_artifacts(self) -> None:
        result, _root, _runner, _reviewer = self._run(
            git_context=_git_context(
                [
                    "core/self_build.py",
                    "tests/test_self_build.py",
                    "docs/self-build.md",
                    "_ai_state/self_build/",
                    "_ai_state/self_build/test-session/objective.md",
                ]
            )
        )

        report = (result.session_dir / "final_report.md").read_text(encoding="utf-8")
        summary = self_build.format_cli_summary(result)
        commit_line = next(
            line for line in summary.splitlines() if line.startswith("Commit command")
        )

        for real_path in (
            "core/self_build.py",
            "tests/test_self_build.py",
            "docs/self-build.md",
        ):
            self.assertIn(real_path, report)
            self.assertIn(real_path, summary)
            self.assertIn(real_path, commit_line)

        self.assertNotIn("_ai_state/self_build/", report)
        self.assertNotIn("_ai_state/self_build/", commit_line)
        self.assertIn("git add core/self_build.py", summary)

    def test_revise_flow_runs_at_most_one_extra_codex_loop(self) -> None:
        runner = FakeRunner()
        reviewer = SequenceReviewer(
            [
                _review_text("revise", "low", ["Tighten the CLI output."]),
                _review_text("revise", "low", ["Still needs work."]),
                _review_text("accept"),
            ]
        )

        result, _root, runner, reviewer = self._run(runner=runner, reviewer=reviewer)

        self.assertEqual(runner.codex_calls, 2)
        self.assertEqual(len(reviewer.calls), 2)
        self.assertEqual(result.final_decision, "revise")
        self.assertTrue((result.session_dir / "codex_prompt_2.md").is_file())

    def test_escalate_flow_writes_claude_audit_packet(self) -> None:
        reviewer = SequenceReviewer([_review_text("escalate", "medium")])

        result, _root, _runner, _reviewer = self._run(reviewer=reviewer)

        self.assertEqual(result.final_decision, "escalate")
        self.assertIsNotNone(result.audit_packet_path)
        assert result.audit_packet_path is not None
        self.assertTrue(result.audit_packet_path.is_file())
        self.assertIn(
            "Claude",
            result.audit_packet_path.read_text(encoding="utf-8"),
        )

    def test_high_risk_flow_writes_claude_audit_packet(self) -> None:
        reviewer = SequenceReviewer([_review_text("accept", "high")])

        result, _root, _runner, _reviewer = self._run(reviewer=reviewer)

        self.assertEqual(result.final_decision, "escalate")
        self.assertTrue((result.session_dir / "claude_audit_packet.md").is_file())

    def test_tests_failure_path_creates_fix_prompt(self) -> None:
        runner = FakeRunner(test_codes=[1, 0])
        reviewer = SequenceReviewer([_review_text("accept"), _review_text("accept")])

        result, _root, runner, _reviewer = self._run(runner=runner, reviewer=reviewer)

        self.assertEqual(runner.codex_calls, 2)
        prompt = (result.session_dir / "codex_prompt_2.md").read_text(encoding="utf-8")
        self.assertIn("unittest discover` failed", prompt)
        self.assertEqual(result.final_decision, "accept")

    def test_cli_self_build_command_parses(self) -> None:
        parser = cli._create_parser()
        args = parser.parse_args(["self-build", "Improve Jarvis.", "--allow-dirty"])

        self.assertEqual(args.command, "self-build")
        self.assertEqual(args.objective, "Improve Jarvis.")
        self.assertTrue(args.allow_dirty)


if __name__ == "__main__":
    unittest.main()
