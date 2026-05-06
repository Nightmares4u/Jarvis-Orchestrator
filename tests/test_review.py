"""Tests for Gemini structured review parsing."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import review


def _decision(
    decision: str = "accept",
    risk_level: str = "low",
    required_changes: list[str] | None = None,
    reason: str = "The diff satisfies the objective.",
) -> dict:
    return {
        "decision": decision,
        "risk_level": risk_level,
        "reason": reason,
        "required_changes": required_changes or [],
        "recommended_next_action": "Proceed.",
    }


def _git_context(
    files: list[str],
    diff: str = "",
    stat: str | None = None,
) -> dict:
    status = "\n".join(f" M {path}" for path in files)
    diff_stat = stat
    if diff_stat is None:
        diff_stat = "\n".join(f" {path} | 1 +" for path in files)
    return {
        "git_status_short": status,
        "git_diff_stat": diff_stat,
        "git_diff": diff,
        "untracked_file_contents": "## Untracked/New File Contents\n\n(none)",
    }


class GeminiReviewDecisionParserTests(unittest.TestCase):
    def test_parses_and_normalizes_valid_decision(self) -> None:
        text = """
        Looks fine.

        ```json
        {
          "decision": " Revise ",
          "risk_level": " MEDIUM ",
          "reason": "Needs one scoped fix.",
          "required_changes": [" Fix parser ", "", "Add test"],
          "recommended_next_action": "Generate a Codex revision prompt."
        }
        ```
        """

        self.assertEqual(
            review.parse_gemini_review_decision(text),
            {
                "decision": "revise",
                "risk_level": "medium",
                "reason": "Needs one scoped fix.",
                "required_changes": ["Fix parser", "Add test"],
                "recommended_next_action": "Generate a Codex revision prompt.",
            },
        )

    def test_uses_last_valid_fenced_json_object(self) -> None:
        text = """
        Earlier scratch:

        ```json
        {"decision": "reject"}
        ```

        Final decision:

        ```json
        {
          "decision": "accept",
          "risk_level": "low",
          "reason": "The diff satisfies the objective.",
          "required_changes": [],
          "recommended_next_action": "Proceed to human visual check."
        }
        ```
        """

        decision = review.parse_gemini_review_decision(text)

        self.assertEqual(decision["decision"], "accept")
        self.assertEqual(decision["risk_level"], "low")

    def test_rejects_missing_fenced_json_object(self) -> None:
        with self.assertRaisesRegex(ValueError, "No fenced JSON object"):
            review.parse_gemini_review_decision("No structured decision here.")

    def test_rejects_missing_required_keys(self) -> None:
        text = """
        ```json
        {
          "decision": "accept",
          "risk_level": "low",
          "reason": "Fine.",
          "required_changes": []
        }
        ```
        """

        with self.assertRaisesRegex(ValueError, "recommended_next_action"):
            review.parse_gemini_review_decision(text)

    def test_rejects_non_list_required_changes(self) -> None:
        text = """
        ```json
        {
          "decision": "revise",
          "risk_level": "medium",
          "reason": "Needs changes.",
          "required_changes": "Fix the thing.",
          "recommended_next_action": "Generate a revision prompt."
        }
        ```
        """

        with self.assertRaisesRegex(ValueError, "required_changes must be a list"):
            review.parse_gemini_review_decision(text)


class CodexEscalationPolicyTests(unittest.TestCase):
    def test_low_risk_accept_with_small_non_core_diff_does_not_escalate(self) -> None:
        policy = review.evaluate_codex_escalation_policy(
            _decision(),
            _git_context(["projects/sandbox-web/index.html"]),
            codex_output="Tests passed.",
        )

        self.assertFalse(policy.required)
        self.assertEqual(policy.reasons, ())

    def test_medium_risk_review_escalates(self) -> None:
        policy = review.evaluate_codex_escalation_policy(
            _decision(risk_level="medium"),
            _git_context(["projects/sandbox-web/index.html"]),
        )

        self.assertTrue(policy.required)
        self.assertIn("Gemini risk level is medium.", policy.reasons)

    def test_gemini_escalate_decision_escalates(self) -> None:
        policy = review.evaluate_codex_escalation_policy(
            _decision(decision="escalate"),
            _git_context(["projects/sandbox-web/index.html"]),
        )

        self.assertTrue(policy.required)
        self.assertIn("Gemini decision is escalate.", policy.reasons)

    def test_high_risk_core_file_escalates_even_if_gemini_accepts(self) -> None:
        policy = review.evaluate_codex_escalation_policy(
            _decision(),
            _git_context(["core/review.py"]),
            codex_output="Tests passed.",
        )

        self.assertTrue(policy.required)
        self.assertTrue(
            any("core/review.py" in reason for reason in policy.reasons)
        )

    def test_large_file_count_escalates(self) -> None:
        files = [f"projects/sandbox-web/file_{index}.js" for index in range(6)]

        policy = review.evaluate_codex_escalation_policy(
            _decision(),
            _git_context(files),
            codex_output="Tests passed.",
        )

        self.assertTrue(policy.required)
        self.assertTrue(any("above the 5-file threshold" in reason for reason in policy.reasons))

    def test_required_changes_touching_core_architecture_escalate(self) -> None:
        policy = review.evaluate_codex_escalation_policy(
            _decision(required_changes=["Fix routing fallback behavior."]),
            _git_context(["projects/sandbox-web/index.html"]),
        )

        self.assertTrue(policy.required)
        self.assertIn(
            "Gemini required changes touch core architecture.",
            policy.reasons,
        )

    def test_policy_packet_notes_include_required_fields(self) -> None:
        decision = _decision(risk_level="medium")
        git_context = _git_context(["core/review.py"], diff="diff --git a/core/review.py")
        policy = review.evaluate_codex_escalation_policy(
            decision,
            git_context,
            codex_output="Tests passed.",
        )

        notes = review.build_policy_escalation_upstream_notes(
            objective="Implement automatic escalation policy.",
            decision=decision,
            policy=policy,
            git_context=git_context,
            gemini_output="Gemini review body.",
            codex_output="Codex final output.",
        )

        self.assertIn("## Objective", notes)
        self.assertIn("## Changed Files", notes)
        self.assertIn("## Git Diff Summary", notes)
        self.assertIn("## Gemini Review Decision", notes)
        self.assertIn("## Reason Escalation Was Triggered", notes)
        self.assertIn("## Exact Claude/Opus Audit Prompt", notes)
        self.assertIn("core/review.py", notes)

    def test_default_review_handler_does_not_auto_launch_claude(self) -> None:
        gemini_output = """
        Review needs senior audit.

        ```json
        {
          "decision": "accept",
          "risk_level": "medium",
          "reason": "Medium-risk core orchestration change.",
          "required_changes": [],
          "recommended_next_action": "Prepare audit packet."
        }
        ```
        """
        prepared = {
            "prompt_path": Path("/tmp/jarvis-test-claude-prompt.md"),
            "launch_command": "cd /tmp && claude",
        }

        with mock.patch.object(
            review,
            "prepare_policy_escalation",
            return_value=prepared,
        ) as prepare_mock, mock.patch.object(review.state, "append_agent_log"):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                review.handle_gemini_review_decision(
                    task_id="task-1",
                    project_name="jarvis",
                    project_path="/tmp",
                    objective="Implement automatic escalation policy.",
                    route={"agent": "codex", "model": "gpt-5.3-codex"},
                    output=gemini_output,
                    git_context=_git_context(["projects/sandbox-web/index.html"]),
                    codex_output="Tests passed.",
                )

        prepare_mock.assert_called_once()
        rendered = stdout.getvalue()
        self.assertIn("Run manually: cd /tmp && claude", rendered)
        self.assertNotIn("Auto-launch Claude flag was set", rendered)

    def test_codex_revision_auto_launch_disabled_by_default(self) -> None:
        gemini_output = """
        Needs a scoped revision.

        ```json
        {
          "decision": "revise",
          "risk_level": "low",
          "reason": "One issue remains.",
          "required_changes": ["Fix the edge case."],
          "recommended_next_action": "Generate a Codex revision prompt."
        }
        ```
        """

        with mock.patch.object(review.state, "append_agent_log"), mock.patch.object(
            review,
            "save_codex_revision_prompt",
            return_value=Path("/tmp/jarvis-test-revision.md"),
        ), mock.patch.object(review.codex, "launch") as launch_mock, mock.patch(
            "builtins.input",
            return_value="y",
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = review.handle_gemini_review_decision(
                    task_id="task-1",
                    project_name="jarvis",
                    project_path="/tmp",
                    objective="Fix bug.",
                    route={"agent": "codex", "model": "gpt-5.3-codex"},
                    output=gemini_output,
                    git_context=_git_context(["projects/sandbox-web/index.html"]),
                    codex_output="Tests passed.",
                )

        self.assertEqual(result, 0)
        launch_mock.assert_not_called()
        self.assertIn("Codex was not launched automatically.", stdout.getvalue())

    def test_codex_revision_auto_launch_uses_saved_prompt(self) -> None:
        gemini_output = """
        Needs a scoped revision.

        ```json
        {
          "decision": "revise",
          "risk_level": "low",
          "reason": "One issue remains.",
          "required_changes": ["Fix the edge case."],
          "recommended_next_action": "Generate a Codex revision prompt."
        }
        ```
        """

        with tempfile.TemporaryDirectory() as temp_dir:
            prompt_path = Path(temp_dir) / "revision.md"
            prompt_path.write_text("revision prompt body\n", encoding="utf-8")
            with mock.patch.object(review.state, "append_agent_log"), mock.patch.object(
                review,
                "save_codex_revision_prompt",
                return_value=prompt_path,
            ), mock.patch.object(
                review.codex,
                "launch",
                return_value=0,
            ) as launch_mock, mock.patch("builtins.input", return_value="y"):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    result = review.handle_gemini_review_decision(
                        task_id="task-1",
                        project_name="jarvis",
                        project_path=temp_dir,
                        objective="Fix bug.",
                        route={"agent": "codex", "model": "gpt-5.3-codex"},
                        output=gemini_output,
                        git_context=_git_context(["projects/sandbox-web/index.html"]),
                        codex_output="Tests passed.",
                        auto_launch_codex_revision=True,
                    )

        self.assertEqual(result, 0)
        launch_mock.assert_called_once_with("revision prompt body\n", cwd=temp_dir)
        rendered = stdout.getvalue()
        self.assertIn("Auto-launch Codex revision flag enabled.", rendered)
        self.assertIn("Codex revision command exited with code 0.", rendered)


if __name__ == "__main__":
    unittest.main()
