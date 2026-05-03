"""Tests for explicit agent override handling."""

from __future__ import annotations

import unittest

import cli
from core import model_registry


def _route(agent: str = "codex", model: str = "gpt-5.3-codex") -> dict:
    fallback_agent, fallback_model = model_registry.default_fallback_for_agent(agent)
    return {
        "agent": agent,
        "model": model,
        "fallback_agent": fallback_agent,
        "fallback_model": fallback_model,
        "reason": "Qwen selected the route.",
        "risk_level": "low",
        "task_packet": "Do the work.",
    }


class ExplicitAgentOverrideTests(unittest.TestCase):
    def test_unquoted_use_agent_overrides_route(self) -> None:
        route = cli._apply_explicit_agent_override(
            "Please use gemini to audit this project.",
            _route(agent="codex"),
        )

        self.assertEqual(route["agent"], "gemini")
        self.assertEqual(
            route["model"],
            model_registry.default_model_for_agent("gemini"),
        )
        self.assertEqual(route["fallback_agent"], "codex")

    def test_same_agent_override_preserves_existing_model(self) -> None:
        original = _route(agent="gemini", model="gemini-3.1-pro-preview")

        route = cli._apply_explicit_agent_override(
            "Use gemini for this high-context review.",
            original,
        )

        self.assertIs(route, original)
        self.assertEqual(route["model"], "gemini-3.1-pro-preview")

    def test_quoted_use_agent_does_not_override_route(self) -> None:
        original = _route(agent="codex")

        route = cli._apply_explicit_agent_override(
            "Improve the docs and mention the phrase 'use gemini' as an example.",
            original,
        )

        self.assertIs(route, original)
        self.assertEqual(route["agent"], "codex")

    def test_backticked_use_agent_does_not_override_route(self) -> None:
        original = _route(agent="codex")

        route = cli._apply_explicit_agent_override(
            "Add a test case for `use claude` routing text.",
            original,
        )

        self.assertIs(route, original)
        self.assertEqual(route["agent"], "codex")


if __name__ == "__main__":
    unittest.main()
