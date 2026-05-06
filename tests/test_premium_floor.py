"""Tests for high-impact planner floor enforcement."""

from __future__ import annotations

import unittest

import cli
from core import model_registry
from core import planner


class PremiumPlannerFloorTests(unittest.TestCase):
    def _route(self) -> dict:
        return {
            "agent": "gemini",
            "model": "gemini-2.5-flash",
            "fallback_agent": "codex",
            "fallback_model": "gpt-5.3-codex",
            "risk_level": "medium",
            "reason": "Qwen picked cheap planning.",
            "task_packet": "Plan the work.",
        }

    def test_blocks_flash_for_high_level_orchestration_planning(self) -> None:
        objective = (
            "Refactor orchestration routing shell state project architecture "
            "for alpha release"
        )

        route, floor = cli._apply_premium_floor(objective, self._route())

        self.assertTrue(floor.coerced)
        self.assertNotEqual(route["model"], "gemini-2.5-flash")
        self.assertEqual(route["agent"], "codex")
        self.assertEqual(route["model"], "gpt-5.5")
        self.assertEqual(floor.executable_kind, model_registry.EXECUTABLE_KIND_PACKET)

    def test_allow_flash_bypasses_only_when_explicit(self) -> None:
        objective = (
            "Refactor orchestration routing shell state project architecture "
            "for alpha release"
        )

        default_route, default_floor = cli._apply_premium_floor(
            objective,
            self._route(),
        )
        allowed_route, allowed_floor = cli._apply_premium_floor(
            objective,
            self._route(),
            allow_flash=True,
        )

        self.assertTrue(default_floor.coerced)
        self.assertEqual(default_route["model"], "gpt-5.5")
        self.assertFalse(allowed_floor.coerced)
        self.assertEqual(allowed_route["model"], "gemini-2.5-flash")

    def test_gemini_3_pro_is_allowed_for_high_level_planning(self) -> None:
        result = planner.enforce_premium_floor(
            "M3",
            "gemini",
            "gemini-3.1-pro",
            "high",
        )

        self.assertFalse(result.coerced)
        self.assertEqual(result.model, "gemini-3.1-pro")


if __name__ == "__main__":
    unittest.main()
