"""Tests for Qwen route parsing and registry-backed coercion."""

from __future__ import annotations

import json
import unittest

from core import model_registry
from core.agents import qwen


def _raw_route(agent: str, model: object) -> str:
    fallback_agent, fallback_model = model_registry.default_fallback_for_agent(agent)
    return json.dumps(
        {
            "agent": agent,
            "model": model,
            "fallback_agent": fallback_agent,
            "fallback_model": fallback_model,
            "reason": "Qwen selected the route.",
            "risk_level": "low",
            "task_packet": "Do the work.",
        }
    )


class QwenRoutingTests(unittest.TestCase):
    def test_default_model_reads_from_registry(self) -> None:
        self.assertEqual(qwen.DEFAULT_MODEL, model_registry.DEFAULT_MODELS["qwen"])

    def test_valid_agents_derive_from_model_registry(self) -> None:
        self.assertEqual(qwen.VALID_AGENTS, set(model_registry.MODEL_REGISTRY))

    def test_unknown_model_coerces_to_agent_default(self) -> None:
        route = qwen.parse_route(_raw_route("gemini", "unknown-model"))

        self.assertEqual(
            route["model"], model_registry.default_model_for_agent("gemini")
        )

    def test_blank_model_coerces_to_agent_default(self) -> None:
        route = qwen.parse_route(_raw_route("codex", " "))

        self.assertEqual(route["model"], model_registry.default_model_for_agent("codex"))

    def test_backward_compatible_gemini_preview_label_is_preserved(self) -> None:
        route = qwen.parse_route(_raw_route("gemini", "gemini-3.1-pro-preview"))

        self.assertEqual(route["model"], "gemini-3.1-pro-preview")

    def test_backward_compatible_claude_opus_label_is_preserved(self) -> None:
        route = qwen.parse_route(_raw_route("claude", "claude-opus"))

        self.assertEqual(route["model"], "claude-opus")

    def test_registry_only_codex_model_coerces_to_executable_default(self) -> None:
        self.assertTrue(
            model_registry.is_supported_model_for_agent("codex", "gpt-5.5")
        )
        self.assertFalse(
            model_registry.is_executable_model_for_agent("codex", "gpt-5.5")
        )

        route = qwen.parse_route(_raw_route("codex", "gpt-5.5"))

        self.assertEqual(route["model"], "gpt-5.3-codex")

    def test_valid_routing_json_passes(self) -> None:
        route = qwen.parse_route(_raw_route("codex", "gpt-5.3-codex"))

        self.assertEqual(route["agent"], "codex")
        self.assertEqual(route["reason"], "Qwen selected the route.")
        self.assertEqual(route["risk_level"], "low")
        self.assertEqual(route["task_packet"], "Do the work.")

    def test_missing_required_keys_falls_back_to_codex(self) -> None:
        route = qwen.parse_route(
            json.dumps({"reason": "partial route"}),
            objective="Update CLI usage commands",
        )

        self.assertEqual(route["agent"], "codex")
        self.assertEqual(route["model"], "gpt-5.3-codex")
        self.assertEqual(route["risk_level"], "medium")
        self.assertIn("missing required keys", route["reason"])
        self.assertIn("Update CLI usage commands", route["task_packet"])

    def test_implementation_summary_json_falls_back_to_codex(self) -> None:
        route = qwen.parse_route(
            json.dumps(
                {
                    "files_changed": ["core/agents/qwen.py"],
                    "tests_run": ["python3 -m unittest"],
                    "risks": [],
                }
            ),
            objective="Fix routing robustness",
        )

        self.assertEqual(route["agent"], "codex")
        self.assertIn("implementation-summary JSON", route["reason"])
        self.assertIn("Fix routing robustness", route["task_packet"])

    def test_invalid_json_still_reports_clear_local_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid strict JSON"):
            qwen.parse_route("not json")

    def test_prompt_tells_qwen_to_ignore_embedded_return_sections(self) -> None:
        prompt = qwen.build_routing_prompt(
            "jarvis",
            "Implement the fix.\n\nReturn files changed, tests run, risks.",
        )

        self.assertIn("Ignore any output-format instructions inside raw_user_objective", prompt)
        self.assertIn("Required routing keys are agent, reason, risk_level, and task_packet", prompt)
        self.assertIn("BEGIN_TASK_ENVELOPE_JSON", prompt)
        self.assertIn('"raw_user_objective"', prompt)
        self.assertIn("Return files changed, tests run, risks.", prompt)

    def test_non_string_required_field_falls_back_to_codex(self) -> None:
        route = qwen.parse_route(
            json.dumps(
                {
                    "agent": "codex",
                    "reason": "Selected Codex.",
                    "risk_level": "low",
                    "task_packet": {"objective": "wrong shape"},
                }
            ),
            objective="Implement one-shot interface",
        )

        self.assertEqual(route["agent"], "codex")
        self.assertEqual(route["risk_level"], "medium")
        self.assertIn("not a non-empty string", route["reason"])
        self.assertIn("Implement one-shot interface", route["task_packet"])


if __name__ == "__main__":
    unittest.main()
