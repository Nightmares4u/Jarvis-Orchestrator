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


if __name__ == "__main__":
    unittest.main()
