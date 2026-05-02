"""Tests for Gemini structured review parsing."""

from __future__ import annotations

import unittest

from core import review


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


if __name__ == "__main__":
    unittest.main()
