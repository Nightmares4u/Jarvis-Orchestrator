"""Tests for Jarvis frontier planner routing decisions and packet output."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core import planner


class PlannerDecisionTests(unittest.TestCase):
    USAGE_HEALTHY = {
        "mode": "advisory",
        "qwen": "healthy",
        "gemini": "abundant",
        "codex": "healthy",
        "claude": "healthy",
        "gpt": "unknown",
    }

    def test_small_obvious_code_task_does_not_need_planner(self) -> None:
        decision = planner.decide("Fix typo in homepage CTA copy", usage_state=self.USAGE_HEALTHY)

        self.assertFalse(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_NONE)
        self.assertEqual(decision.reasoning_effort, planner.EFFORT_NONE)
        self.assertEqual(decision.execution_agent_recommendation, "codex")

    def test_short_command_style_objective_does_not_need_planner(self) -> None:
        decision = planner.decide("Add a footer note under the B2B form", usage_state=self.USAGE_HEALTHY)

        self.assertFalse(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_NONE)

    def test_git_release_objective_routes_to_gpt_5_5(self) -> None:
        decision = planner.decide(
            "Plan the release branch strategy and tag workflow for v1.0",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertTrue(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
        self.assertIn(decision.reasoning_effort, {planner.EFFORT_HIGH, planner.EFFORT_XHIGH})
        self.assertIn("systems_planning", decision.triggers)

    def test_cli_routing_registry_objectives_route_to_gpt_5_5(self) -> None:
        for objective in (
            "Redesign the CLI subcommand structure for clarity",
            "Refactor the routing layer and model registry boundaries",
            "Define the test strategy for the orchestration pipeline",
        ):
            with self.subTest(objective=objective):
                decision = planner.decide(objective, usage_state=self.USAGE_HEALTHY)
                self.assertTrue(decision.planner_needed)
                self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)

    def test_frontend_design_objective_routes_to_opus_4_7(self) -> None:
        decision = planner.decide(
            "Redesign the frontend homepage layout and tighten the UX flow for a critical launch",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertTrue(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_OPUS_4_7)
        self.assertIn(
            decision.reasoning_effort,
            {planner.EFFORT_HIGH, planner.EFFORT_XHIGH, planner.EFFORT_MAX},
        )

    def test_broad_refactor_routes_to_opus_at_max_effort(self) -> None:
        decision = planner.decide(
            "Rearchitect the product UI design language across the entire frontend",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertTrue(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_OPUS_4_7)
        self.assertEqual(decision.impact_level, "H3")
        self.assertIn(decision.reasoning_effort, {planner.EFFORT_HIGH, planner.EFFORT_XHIGH})

    def test_vague_high_impact_prompt_triggers_planner(self) -> None:
        decision = planner.decide("Rebuild everything from scratch", usage_state=self.USAGE_HEALTHY)

        self.assertTrue(decision.planner_needed)
        self.assertIn("vague_high_impact", decision.triggers)
        self.assertIn(decision.planner_family, {planner.PLANNER_GPT_5_5, planner.PLANNER_OPUS_4_7})

    def test_planner_family_and_effort_are_in_allowed_sets(self) -> None:
        decision = planner.decide(
            "Plan v1.0 release strategy and CI pipeline",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertIn(decision.planner_family, planner.VALID_PLANNERS)
        self.assertIn(decision.reasoning_effort, planner.VALID_EFFORTS)

    def test_empty_objective_is_safe(self) -> None:
        decision = planner.decide("   ", usage_state=self.USAGE_HEALTHY)

        self.assertFalse(decision.planner_needed)
        self.assertEqual(decision.planner_family, planner.PLANNER_NONE)

    def test_impact_classification_covers_l0_to_h3(self) -> None:
        cases = {
            "Fix typo": "L0",
            "Plan a small low-risk label copy update": "L1",
            "Summarize the HRM context and prepare an audit packet": "M1",
            "Add a shell command and standard library tests": "M2",
            "Refactor the routing layer and model registry boundaries": "M3",
            "Plan a detailed architecture migration for usage policy and review flow with staged rollout and verification notes": "H1",
            "Plan release-critical git routing and CLI migration strategy": "H2",
            "Rearchitect the whole system routing architecture from scratch": "H3",
        }

        for objective, expected in cases.items():
            with self.subTest(objective=objective):
                self.assertEqual(planner.classify_impact(objective), expected)

    def test_gemini_selected_for_l1_and_m1_planning(self) -> None:
        for objective in (
            "Plan a small low-risk label copy update",
            "Summarize the HRM context and prepare an audit packet",
        ):
            with self.subTest(objective=objective):
                decision = planner.decide(objective, usage_state=self.USAGE_HEALTHY)
                self.assertEqual(decision.planner_family, planner.PLANNER_GEMINI)
                self.assertEqual(decision.planner_model, "gemini-2.5-flash")

    def test_codex_5_5_medium_selected_for_m2_planning(self) -> None:
        decision = planner.decide(
            "Add a shell command and standard library tests",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertEqual(decision.impact_level, "M2")
        self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
        self.assertEqual(decision.planner_effort, planner.EFFORT_MEDIUM)

    def test_codex_5_5_high_selected_for_m3_and_h1_planning(self) -> None:
        for objective in (
            "Refactor the routing layer and model registry boundaries",
            "Plan a detailed architecture migration for usage policy and review flow with staged rollout and verification notes",
        ):
            with self.subTest(objective=objective):
                decision = planner.decide(objective, usage_state=self.USAGE_HEALTHY)
                self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
                self.assertEqual(decision.planner_effort, planner.EFFORT_HIGH)

    def test_codex_5_5_xhigh_selected_for_h2_technical_planning(self) -> None:
        decision = planner.decide(
            "Plan release-critical git routing and CLI migration strategy",
            usage_state=self.USAGE_HEALTHY,
        )

        self.assertEqual(decision.impact_level, "H2")
        self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
        self.assertEqual(decision.planner_effort, planner.EFFORT_XHIGH)

    def test_opus_4_7_selected_for_h2_h3_frontend_product_planning(self) -> None:
        for objective in (
            "Redesign the frontend onboarding dashboard UX for critical launch",
            "Rearchitect the product UI design language across the entire frontend",
        ):
            with self.subTest(objective=objective):
                decision = planner.decide(objective, usage_state=self.USAGE_HEALTHY)
                self.assertEqual(decision.planner_family, planner.PLANNER_OPUS_4_7)
                self.assertEqual(decision.planner_model, "claude-opus-4.7")

    def test_advisory_claude_low_does_not_suppress_opus_for_design(self) -> None:
        low_claude = dict(self.USAGE_HEALTHY, claude="low")

        decision = planner.decide(
            "Redesign the frontend onboarding dashboard UX for critical launch",
            usage_state=low_claude,
        )

        self.assertEqual(decision.planner_family, planner.PLANNER_OPUS_4_7)
        self.assertIn("advisory mode keeps Opus", decision.conservation_notes)

    def test_advisory_codex_low_does_not_demote_m2_planning(self) -> None:
        decision = planner.decide(
            "Add a shell command and standard library tests",
            usage_state=dict(self.USAGE_HEALTHY, codex="low"),
        )

        self.assertEqual(decision.impact_level, "M2")
        self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
        self.assertNotIn("Execution strategy: staged", decision.conservation_notes)

    def test_conservation_claude_low_suppresses_opus_except_critical_design_cases(self) -> None:
        low_claude = dict(self.USAGE_HEALTHY, mode="conservation", claude="low")

        suppressed = planner.decide(
            "Improve the frontend page layout and product copy",
            usage_state=low_claude,
        )
        critical = planner.decide(
            "Redesign the frontend onboarding dashboard UX for critical launch",
            usage_state=low_claude,
        )

        self.assertNotEqual(suppressed.planner_family, planner.PLANNER_OPUS_4_7)
        self.assertEqual(critical.planner_family, planner.PLANNER_OPUS_4_7)
        self.assertIn("Claude usage is low", critical.conservation_notes)

    def test_conservation_codex_low_prefers_staged_execution_without_demoting_serious_planning(self) -> None:
        decision = planner.decide(
            "Add usage commands and update planner routing tests",
            usage_state=dict(self.USAGE_HEALTHY, mode="conservation", codex="low"),
        )

        self.assertEqual(decision.planner_family, planner.PLANNER_GPT_5_5)
        self.assertIn("staged", decision.conservation_notes)


class PlannerPacketTests(unittest.TestCase):
    def test_packet_contains_required_sections_and_fields(self) -> None:
        objective = "Plan the v1.0 release branch strategy and CLI cleanup"
        decision = planner.decide(objective, usage_state=PlannerDecisionTests.USAGE_HEALTHY)
        packet = planner.build_packet(
            objective,
            decision,
            project_name="jarvis",
            repo_status="clean",
            project_context="(no extra context)",
        )

        for section in planner.REQUIRED_PACKET_SECTIONS:
            with self.subTest(section=section):
                self.assertIn(section, packet)

        self.assertIn(objective, packet)
        self.assertIn(decision.planner_family, packet)
        self.assertIn(decision.reasoning_effort, packet)
        self.assertIn("Do not commit or push.", packet)
        self.assertIn("Do not install packages.", packet)
        self.assertIn("conservation_notes", packet)
        self.assertIn("expected_usage", packet)

    def test_write_packet_creates_file_under_runs_dir(self) -> None:
        objective = "Plan the routing refactor"
        decision = planner.decide(objective, usage_state=PlannerDecisionTests.USAGE_HEALTHY)
        packet = planner.build_packet(objective, decision, project_name="jarvis")

        with TemporaryDirectory() as tmp:
            target = planner.write_packet(packet, runs_dir=Path(tmp))

            self.assertTrue(target.exists())
            self.assertTrue(target.name.endswith("-planner.md"))
            self.assertIn("# Jarvis Planner Packet", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
