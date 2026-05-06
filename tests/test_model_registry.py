"""Tests for Jarvis model registry families, variants, and effort tiers."""

from __future__ import annotations

import unittest

from core import model_registry


class ModelRegistryTests(unittest.TestCase):
    def test_expected_agent_families_are_registered(self) -> None:
        self.assertTrue(
            {"qwen", "codex", "gemini", "claude"}.issubset(
                model_registry.MODEL_REGISTRY
            )
        )

    def test_each_required_family_has_model_variants(self) -> None:
        for family_name in ("qwen", "codex", "gemini", "claude"):
            with self.subTest(family=family_name):
                family = model_registry.MODEL_REGISTRY[family_name]

                self.assertTrue(family.variants)
                self.assertIn(family.default_model, family.variants)

    def test_required_variants_support_expected_effort_tiers(self) -> None:
        expected = {
            ("codex", "gpt-5.5"): ("medium", "high", "xhigh"),
            ("codex", "gpt-5.4"): ("medium", "high"),
            ("codex", "gpt-5.3"): ("medium", "high"),
            ("claude", "claude-opus-4.7"): ("medium", "high", "xhigh", "max"),
            ("claude", "claude-sonnet"): ("medium", "high", "xhigh"),
            ("gemini", "gemini-3-flash"): ("low", "medium"),
            ("gemini", "gemini-3"): ("medium", "high"),
            ("gemini", "gemini-3.1-pro"): ("medium", "high", "xhigh"),
            ("gemini", "gemini-2.5-pro"): ("medium", "high"),
            ("gemini", "gemini-2.5-flash"): ("low", "medium"),
        }

        for (agent, model), efforts in expected.items():
            with self.subTest(agent=agent, model=model):
                self.assertEqual(
                    model_registry.supported_efforts_for_model(agent, model),
                    efforts,
                )

    def test_codex_lower_tier_placeholders_are_registered(self) -> None:
        self.assertEqual(len(model_registry.CODEX_LOWER_TIER_PLACEHOLDERS), 2)
        for model in model_registry.CODEX_LOWER_TIER_PLACEHOLDERS:
            with self.subTest(model=model):
                self.assertTrue(
                    model_registry.is_supported_model_for_agent("codex", model)
                )
                self.assertEqual(
                    model_registry.supported_efforts_for_model("codex", model),
                    ("low", "medium"),
                )

    def test_existing_default_routing_labels_remain_unchanged(self) -> None:
        self.assertEqual(
            model_registry.default_model_for_agent("qwen"), "qwen2.5-coder:7b"
        )
        self.assertEqual(
            model_registry.default_model_for_agent("codex"), "gpt-5.3-codex"
        )
        self.assertEqual(
            model_registry.default_model_for_agent("gemini"), "gemini-2.5-flash"
        )
        self.assertEqual(
            model_registry.default_model_for_agent("claude"), "claude-sonnet"
        )
        self.assertEqual(
            model_registry.default_fallback_for_agent("gemini"),
            ("codex", "gpt-5.3-codex"),
        )

    def test_invalid_model_and_effort_combinations_are_rejected(self) -> None:
        self.assertFalse(
            model_registry.is_supported_model_for_agent("gemini", "gpt-5.5")
        )
        self.assertFalse(
            model_registry.is_supported_effort_for_model(
                "gemini", "gemini-2.5-flash", "xhigh"
            )
        )
        self.assertEqual(
            model_registry.supported_efforts_for_model("codex", "unknown-model"),
            (),
        )

    def test_registry_only_codex_labels_are_not_executable(self) -> None:
        registry_only_models = (
            "gpt-5.5",
            "gpt-5.4",
            "gpt-5.3",
            *model_registry.CODEX_LOWER_TIER_PLACEHOLDERS,
        )

        for model in registry_only_models:
            with self.subTest(model=model):
                self.assertTrue(
                    model_registry.is_supported_model_for_agent("codex", model)
                )
                self.assertFalse(
                    model_registry.is_executable_model_for_agent("codex", model)
                )

    def test_current_codex_default_is_executable(self) -> None:
        self.assertTrue(
            model_registry.is_executable_model_for_agent("codex", "gpt-5.3-codex")
        )


if __name__ == "__main__":
    unittest.main()
