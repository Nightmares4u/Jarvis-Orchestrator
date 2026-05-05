"""Frontier planner routing for Jarvis.

Decides whether an objective needs a frontier planner before execution and,
if so, which planner family and reasoning effort to recommend. Pure stdlib.
This module does not call any external APIs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

from core import state


PLANNER_GPT_5_5 = "gpt-5.5"
PLANNER_OPUS_4_7 = "claude-opus-4.7"
PLANNER_NONE = "none"

EFFORT_NONE = "none"
EFFORT_HIGH = "high"
EFFORT_XHIGH = "xhigh"
EFFORT_MAX = "max"

VALID_PLANNERS = (PLANNER_GPT_5_5, PLANNER_OPUS_4_7, PLANNER_NONE)
VALID_EFFORTS = (EFFORT_HIGH, EFFORT_XHIGH, EFFORT_MAX, EFFORT_NONE)


SYSTEMS_KEYWORDS = (
    "git",
    "branch",
    "merge",
    "rebase",
    "release",
    "tag",
    "version",
    "cli",
    "command line",
    "argparse",
    "subcommand",
    "routing",
    "router",
    "model registry",
    "registry",
    "safety",
    "policy",
    "test strategy",
    "test plan",
    "ci",
    "pipeline",
    "backend",
    "orchestration",
    "review pipeline",
    "process",
)

DESIGN_KEYWORDS = (
    "frontend",
    "front-end",
    "ui",
    "ux",
    "interface",
    "design",
    "redesign",
    "layout",
    "visual",
    "look and feel",
    "user experience",
    "product",
    "copy",
    "wording",
    "brand",
    "taste",
    "homepage",
    "landing page",
    "component",
    "page",
)

REFACTOR_KEYWORDS = (
    "refactor",
    "rewrite",
    "rearchitect",
    "re-architect",
    "architecture",
    "restructure",
    "redesign",
    "migrate",
    "migration",
)

SMALL_CODE_KEYWORDS = (
    "fix typo",
    "rename",
    "add a comment",
    "tweak",
    "small fix",
    "one-line",
    "one line",
    "update copy",
    "update text",
    "increment",
    "bump",
    "lint",
    "format",
)

HIGH_IMPACT_KEYWORDS = (
    "everything",
    "whole system",
    "entire codebase",
    "across the project",
    "across the repo",
    "redesign",
    "overhaul",
    "from scratch",
    "rebuild",
    "rethink",
    "next phase",
    "v1.0",
    "v2.0",
    "alpha",
    "beta",
    "ship",
    "launch",
)


@dataclass(frozen=True)
class PlannerDecision:
    """A structured decision about whether to invoke a frontier planner."""

    planner_needed: bool
    planner_family: str
    reasoning_effort: str
    reason: str
    execution_agent_recommendation: str
    review_agent_recommendation: str
    confidence: float = 0.0
    triggers: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return {
            "planner_needed": self.planner_needed,
            "planner_family": self.planner_family,
            "reasoning_effort": self.reasoning_effort,
            "reason": self.reason,
            "execution_agent_recommendation": self.execution_agent_recommendation,
            "review_agent_recommendation": self.review_agent_recommendation,
            "confidence": self.confidence,
            "triggers": list(self.triggers),
        }


def _contains_any(text: str, keywords: Iterable[str]) -> list[str]:
    matches = []
    for keyword in keywords:
        if re.search(rf"\b{re.escape(keyword)}\b", text):
            matches.append(keyword)
    return matches


def _word_count(objective: str) -> int:
    return len([w for w in re.split(r"\s+", objective.strip()) if w])


def _is_small_obvious_code_task(text: str, words: int) -> bool:
    if _contains_any(text, SMALL_CODE_KEYWORDS):
        return True
    if words <= 12 and re.search(r"\b(add|update|change|fix|remove)\b", text):
        if not _contains_any(text, REFACTOR_KEYWORDS):
            if not _contains_any(text, HIGH_IMPACT_KEYWORDS):
                return True
    return False


def decide(
    objective: str,
    *,
    project_name: str = "",
    repo_status: str = "",
) -> PlannerDecision:
    """Classify an objective and recommend a planner if one is needed."""

    text = objective.strip().lower()
    words = _word_count(objective)
    triggers: list[str] = []

    if not text:
        return PlannerDecision(
            planner_needed=False,
            planner_family=PLANNER_NONE,
            reasoning_effort=EFFORT_NONE,
            reason="Empty objective; nothing to plan.",
            execution_agent_recommendation="qwen",
            review_agent_recommendation="none",
            confidence=0.0,
            triggers=(),
        )

    systems_hits = _contains_any(text, SYSTEMS_KEYWORDS)
    design_hits = _contains_any(text, DESIGN_KEYWORDS)
    refactor_hits = _contains_any(text, REFACTOR_KEYWORDS)
    high_impact_hits = _contains_any(text, HIGH_IMPACT_KEYWORDS)

    if systems_hits:
        triggers.append("systems_planning")
    if design_hits:
        triggers.append("design_taste")
    if refactor_hits:
        triggers.append("refactor_or_architecture")
    if high_impact_hits:
        triggers.append("high_impact")
    if words <= 8 and (refactor_hits or high_impact_hits or systems_hits or design_hits):
        triggers.append("vague_high_impact")

    if _is_small_obvious_code_task(text, words) and not (
        refactor_hits or high_impact_hits
    ):
        return PlannerDecision(
            planner_needed=False,
            planner_family=PLANNER_NONE,
            reasoning_effort=EFFORT_NONE,
            reason=(
                "Small, obvious code change; route directly to Codex without a "
                "frontier planner."
            ),
            execution_agent_recommendation="codex",
            review_agent_recommendation="gemini",
            confidence=0.8,
            triggers=tuple(triggers),
        )

    if not (systems_hits or design_hits or refactor_hits or high_impact_hits):
        if words >= 25:
            triggers.append("long_detailed_prompt")
            return PlannerDecision(
                planner_needed=False,
                planner_family=PLANNER_NONE,
                reasoning_effort=EFFORT_NONE,
                reason=(
                    "Objective is detailed but does not match planner triggers; "
                    "route through normal Qwen pipeline."
                ),
                execution_agent_recommendation="codex",
                review_agent_recommendation="gemini",
                confidence=0.6,
                triggers=tuple(triggers),
            )
        return PlannerDecision(
            planner_needed=False,
            planner_family=PLANNER_NONE,
            reasoning_effort=EFFORT_NONE,
            reason=(
                "Objective looks routine; let Qwen route to the appropriate "
                "executor without a frontier planner."
            ),
            execution_agent_recommendation="codex",
            review_agent_recommendation="gemini",
            confidence=0.55,
            triggers=tuple(triggers),
        )

    design_weight = len(design_hits) + (1 if refactor_hits and not systems_hits else 0)
    systems_weight = len(systems_hits) + (1 if refactor_hits and systems_hits else 0)

    if design_weight > systems_weight:
        family = PLANNER_OPUS_4_7
        execution = "codex"
        review = "gemini"
        if refactor_hits or high_impact_hits or words >= 40:
            effort = EFFORT_MAX
        elif design_weight >= 2:
            effort = EFFORT_XHIGH
        else:
            effort = EFFORT_HIGH
        reason = (
            "Frontend/design/UX or broad architecture/refactor signals; "
            "Claude Opus 4.7 is the right planner for taste and product judgment."
        )
    else:
        family = PLANNER_GPT_5_5
        execution = "codex"
        review = "gemini"
        if high_impact_hits or refactor_hits or words >= 40:
            effort = EFFORT_XHIGH
        else:
            effort = EFFORT_HIGH
        reason = (
            "Systems/process signals (git, release, CLI, routing, registry, "
            "safety, or test strategy); GPT-5.5 is the right planner."
        )

    if "vague_high_impact" in triggers and effort == EFFORT_HIGH:
        effort = EFFORT_XHIGH

    confidence = min(
        0.95,
        0.5
        + 0.1 * len(systems_hits)
        + 0.1 * len(design_hits)
        + (0.1 if refactor_hits else 0.0)
        + (0.1 if high_impact_hits else 0.0),
    )

    return PlannerDecision(
        planner_needed=True,
        planner_family=family,
        reasoning_effort=effort,
        reason=reason,
        execution_agent_recommendation=execution,
        review_agent_recommendation=review,
        confidence=round(confidence, 2),
        triggers=tuple(triggers),
    )


PACKET_CONSTRAINTS = (
    "Do not commit or push.",
    "Keep CLI behavior backward compatible.",
    "Do not install packages.",
    "Do not call external APIs unless explicitly approved.",
    "Run tests where practical.",
)

PACKET_OUTPUT_FORMAT = (
    "Return a structured plan with:\n"
    "- Goal restatement\n"
    "- Assumptions and open questions\n"
    "- Step-by-step implementation plan\n"
    "- Files likely to change\n"
    "- Risks and mitigations\n"
    "- Verification plan (tests, manual checks)\n"
    "- Suggested follow-ups\n"
)


def build_packet(
    objective: str,
    decision: PlannerDecision,
    *,
    project_name: str = "",
    repo_status: str = "",
    project_context: str = "",
) -> str:
    """Build the markdown planner packet for the given objective and decision."""

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    triggers = ", ".join(decision.triggers) if decision.triggers else "(none)"

    constraints = "\n".join(f"- {item}" for item in PACKET_CONSTRAINTS)
    repo_block = repo_status.strip() or "(no repo status captured)"
    project_block = project_context.strip() or "(no project context captured)"
    project_memory_block = (
        state.load_project_memory_context(project_name)
        if project_name.strip()
        else "## Project Memory\n\nNo project was specified for project memory loading."
    )

    recommended_prompt = (
        f"You are acting as a senior frontier planner ({decision.planner_family} "
        f"at reasoning effort '{decision.reasoning_effort}') for Project Jarvis. "
        f"Plan the work for the objective below. Do not execute it. "
        f"Respect the constraints. Produce the structured plan in the requested "
        f"output format.\n\n"
        f"User objective:\n{objective.strip()}\n"
    )

    return (
        f"# Jarvis Planner Packet\n\n"
        f"- Generated: {timestamp}\n"
        f"- Project: {project_name or '(unspecified)'}\n"
        f"- Planner family: {decision.planner_family}\n"
        f"- Reasoning effort: {decision.reasoning_effort}\n"
        f"- Confidence: {decision.confidence}\n"
        f"- Triggers: {triggers}\n"
        f"- Execution recommendation: {decision.execution_agent_recommendation}\n"
        f"- Review recommendation: {decision.review_agent_recommendation}\n\n"
        f"## User Objective\n\n{objective.strip()}\n\n"
        f"## Decision Reason\n\n{decision.reason}\n\n"
        f"## Repo Status Summary\n\n{repo_block}\n\n"
        f"{project_memory_block}\n\n"
        f"## Project Context\n\n{project_block}\n\n"
        f"## Recommended Planner Prompt\n\n{recommended_prompt}\n"
        f"## Expected Output Format\n\n{PACKET_OUTPUT_FORMAT}\n"
        f"## Constraints\n\n{constraints}\n\n"
        f"## Next Step\n\n"
        f"Jarvis prepared this packet but did not call any frontier model. "
        f"Review the packet, then send it to {decision.planner_family} manually "
        f"if you approve the spend.\n"
    )


def write_packet(packet_text: str, *, runs_dir: Path | None = None) -> Path:
    """Write a planner packet to _ai_state/runs/ and return the file path."""

    target_dir = runs_dir if runs_dir is not None else state.STATE_DIR / "runs"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = datetime.now().strftime("%Y%m%d-%H%M%S") + "-planner.md"
    target = target_dir / filename
    target.write_text(packet_text, encoding="utf-8")
    return target


REQUIRED_PACKET_SECTIONS = (
    "## User Objective",
    "## Decision Reason",
    "## Repo Status Summary",
    "## Project Memory",
    "## Project Context",
    "## Recommended Planner Prompt",
    "## Expected Output Format",
    "## Constraints",
    "## Next Step",
)
