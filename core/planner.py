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

from core import model_registry
from core import state
from core import usage


PLANNER_GPT_5_5 = "gpt-5.5"
PLANNER_OPUS_4_7 = "claude-opus-4.7"
PLANNER_GEMINI = "gemini"
PLANNER_NONE = "none"

EFFORT_NONE = "none"
EFFORT_LOW = "low"
EFFORT_MEDIUM = "medium"
EFFORT_HIGH = "high"
EFFORT_XHIGH = "xhigh"
EFFORT_MAX = "max"

VALID_PLANNERS = (PLANNER_GEMINI, PLANNER_GPT_5_5, PLANNER_OPUS_4_7, PLANNER_NONE)
VALID_EFFORTS = (
    EFFORT_LOW,
    EFFORT_MEDIUM,
    EFFORT_HIGH,
    EFFORT_XHIGH,
    EFFORT_MAX,
    EFFORT_NONE,
)

IMPACT_LEVELS = ("L0", "L1", "M1", "M2", "M3", "H1", "H2", "H3")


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
    "command",
    "shell",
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
    "test",
    "tests",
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
    "dashboard",
    "workflow",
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
    "urgent",
    "critical",
    "premium",
    "governor",
    "usage",
)

MEMORY_REVIEW_KEYWORDS = (
    "memory",
    "summary",
    "summaries",
    "compression",
    "compaction",
    "review",
    "audit",
    "packet",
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
    impact_level: str = "L0"
    domain_tags: tuple[str, ...] = field(default_factory=tuple)
    task_complexity: str = "trivial"
    prompt_quality: str = "thin"
    scope_size: str = "tiny"
    expected_agent_loops: str = "0-1"
    expected_usage: str = "minimal"
    planner_model: str = PLANNER_NONE
    planner_effort: str = EFFORT_NONE
    executor_agent: str = "qwen"
    executor_model: str = "qwen2.5-coder:7b"
    executor_effort: str = EFFORT_MEDIUM
    reviewer_agent: str = "none"
    reviewer_model: str = "none"
    escalation_policy: str = "No escalation expected."
    conservation_notes: str = "No premium usage expected."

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
            "impact_level": self.impact_level,
            "domain_tags": list(self.domain_tags),
            "task_complexity": self.task_complexity,
            "prompt_quality": self.prompt_quality,
            "scope_size": self.scope_size,
            "expected_agent_loops": self.expected_agent_loops,
            "expected_usage": self.expected_usage,
            "planner_model": self.planner_model,
            "planner_effort": self.planner_effort,
            "executor_agent": self.executor_agent,
            "executor_model": self.executor_model,
            "executor_effort": self.executor_effort,
            "reviewer_agent": self.reviewer_agent,
            "reviewer_model": self.reviewer_model,
            "escalation_policy": self.escalation_policy,
            "conservation_notes": self.conservation_notes,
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


def _domain_tags(
    text: str,
    *,
    systems_hits: list[str],
    design_hits: list[str],
    refactor_hits: list[str],
    high_impact_hits: list[str],
) -> tuple[str, ...]:
    tags: list[str] = []
    if systems_hits:
        tags.append("technical")
    if _contains_any(text, ("git", "branch", "merge", "rebase", "release", "tag")):
        tags.append("git")
    if _contains_any(text, ("cli", "command line", "argparse", "subcommand")):
        tags.append("cli")
    if _contains_any(text, ("routing", "router", "model registry", "registry")):
        tags.append("routing")
    if design_hits:
        tags.append("frontend_ui_ux_product")
    if refactor_hits:
        tags.append("refactor_architecture")
    if high_impact_hits:
        tags.append("high_impact")
    if _contains_any(text, MEMORY_REVIEW_KEYWORDS):
        tags.append("memory_review")
    if _contains_any(text, ("hrm", "human resource", "human resources")):
        tags.append("hrm")
    if not tags:
        tags.append("routine")
    return tuple(dict.fromkeys(tags))


def _prompt_quality(words: int, text: str) -> str:
    if not text.strip():
        return "empty"
    if words <= 8:
        return "thin"
    if words >= 45 or "\n" in text or "constraints:" in text:
        return "detailed"
    return "adequate"


def _scope_size(words: int, text: str) -> str:
    if _contains_any(
        text,
        (
            "whole system",
            "entire codebase",
            "across the project",
            "across the repo",
            "across the entire frontend",
            "entire frontend",
            "entire product",
            "from scratch",
            "everything",
        ),
    ):
        return "broad"
    if words >= 80:
        return "large"
    if words >= 35 or _contains_any(text, ("multiple", "multi-file", "across")):
        return "medium"
    if words >= 12:
        return "small"
    return "tiny"


def _task_complexity(impact_level: str, scope_size: str) -> str:
    if impact_level in {"H2", "H3"}:
        return "critical"
    if impact_level in {"M3", "H1"} or scope_size in {"large", "broad"}:
        return "high"
    if impact_level == "M2" or scope_size == "medium":
        return "medium"
    if impact_level in {"L1", "M1"}:
        return "low"
    return "trivial"


def _expected_loops(impact_level: str, scope_size: str) -> str:
    if impact_level in {"H2", "H3"} or scope_size == "broad":
        return "4+"
    if impact_level in {"M3", "H1"} or scope_size == "large":
        return "2-4"
    if impact_level in {"M1", "M2"} or scope_size in {"small", "medium"}:
        return "1-2"
    return "0-1"


def classify_impact(objective: str) -> str:
    """Classify an objective into the Jarvis L0-H3 impact scale."""

    text = objective.strip().lower()
    words = _word_count(objective)
    if not text:
        return "L0"

    systems_hits = _contains_any(text, SYSTEMS_KEYWORDS)
    design_hits = _contains_any(text, DESIGN_KEYWORDS)
    refactor_hits = _contains_any(text, REFACTOR_KEYWORDS)
    high_impact_hits = _contains_any(text, HIGH_IMPACT_KEYWORDS)
    scope = _scope_size(words, text)

    if _is_small_obvious_code_task(text, words) and not refactor_hits and not systems_hits:
        return "L1" if "plan" in text else "L0"

    if scope == "broad" and (refactor_hits or high_impact_hits):
        if systems_hits or design_hits or _contains_any(text, ("release-critical", "critical", "urgent")):
            return "H3"
        return "H2"

    if (
        _contains_any(text, ("release-critical", "critical", "urgent", "launch"))
        and (systems_hits or design_hits or refactor_hits)
    ):
        return "H2"

    if words >= 70 and (systems_hits or design_hits or refactor_hits or high_impact_hits):
        return "H1"

    if (
        refactor_hits
        and words >= 14
        and _contains_any(text, ("detailed", "policy", "review flow", "staged"))
    ):
        return "H1"

    if refactor_hits and (systems_hits or design_hits or scope in {"medium", "large"}):
        return "M3"

    if systems_hits and high_impact_hits:
        return "M3"

    if systems_hits or (design_hits and high_impact_hits):
        return "M2"

    if design_hits or _contains_any(text, MEMORY_REVIEW_KEYWORDS):
        return "M1" if words < 35 else "M2"

    if words >= 25:
        return "M1"
    if words >= 10:
        return "L1"
    return "L0"


def _is_frontend_product_heavy(domain_tags: tuple[str, ...]) -> bool:
    return "frontend_ui_ux_product" in domain_tags


def _planner_agent_for_model(planner_model: str) -> str:
    if planner_model == PLANNER_GEMINI:
        return "gemini"
    if planner_model == PLANNER_GPT_5_5:
        return "codex"
    if planner_model == PLANNER_OPUS_4_7:
        return "claude"
    return "none"


def _planner_model_label(planner_model: str) -> str:
    if planner_model == PLANNER_GEMINI:
        return model_registry.default_model_for_agent("gemini")
    return planner_model


def _base_planner_for_impact(
    impact_level: str,
    domain_tags: tuple[str, ...],
) -> tuple[str, str]:
    frontend_product = _is_frontend_product_heavy(domain_tags)
    technical = any(tag in domain_tags for tag in ("technical", "git", "cli", "routing"))

    if impact_level == "L0":
        return PLANNER_NONE, EFFORT_NONE
    if impact_level in {"L1", "M1"}:
        return PLANNER_GEMINI, EFFORT_LOW if impact_level == "L1" else EFFORT_MEDIUM
    if impact_level == "M2":
        return PLANNER_GPT_5_5, EFFORT_MEDIUM
    if impact_level in {"M3", "H1"}:
        return PLANNER_GPT_5_5, EFFORT_HIGH
    if impact_level == "H2":
        if frontend_product:
            return PLANNER_OPUS_4_7, EFFORT_HIGH
        return PLANNER_GPT_5_5, EFFORT_XHIGH if technical else EFFORT_HIGH
    if impact_level == "H3":
        if frontend_product:
            return PLANNER_OPUS_4_7, EFFORT_XHIGH
        return PLANNER_GPT_5_5, EFFORT_XHIGH
    return PLANNER_NONE, EFFORT_NONE


def _apply_usage_pressure(
    planner_model: str,
    effort: str,
    impact_level: str,
    domain_tags: tuple[str, ...],
    current_usage: dict[str, object],
) -> tuple[str, str, list[str], str]:
    notes: list[str] = []
    execution_strategy = "normal scoped execution"
    mode = usage.governor_mode(current_usage)
    frontend_product = _is_frontend_product_heavy(domain_tags)
    serious = IMPACT_LEVELS.index(impact_level) >= IMPACT_LEVELS.index("M2")

    if mode == "disabled":
        return (
            planner_model,
            effort,
            ["Usage governor is disabled; usage labels did not affect routing."],
            execution_strategy,
        )

    codex_pressure = str(current_usage.get("codex", "unknown"))
    claude_pressure = str(current_usage.get("claude", "unknown"))
    gemini_pressure = str(current_usage.get("gemini", "unknown"))

    if mode == "advisory":
        if codex_pressure in {"low", "exhausted"}:
            notes.append(
                f"Codex usage is {codex_pressure} from "
                f"{usage.usage_source(current_usage, 'codex')} state; advisory mode keeps Codex/GPT planner selection unchanged."
            )
        if claude_pressure in {"low", "exhausted"} and planner_model == PLANNER_OPUS_4_7:
            notes.append(
                f"Claude usage is {claude_pressure} from "
                f"{usage.usage_source(current_usage, 'claude')} state; advisory mode keeps Opus planner selection unchanged."
            )
        if gemini_pressure == "abundant":
            notes.append(
                "Gemini is abundant; use it for review, summaries, memory compaction, audit packets, and low-risk planning."
            )
        return planner_model, effort, notes, execution_strategy

    if codex_pressure == "low":
        execution_strategy = "staged execution with smaller Codex batches"
        notes.append(
            "Codex usage is low; keep M2+ planning premium when it prevents expensive rework, then execute in smaller stages."
        )

    if codex_pressure == "exhausted" and planner_model == PLANNER_GPT_5_5:
        notes.append(
            "Codex/GPT usage is exhausted; prepare the GPT-5.5 packet but require explicit manual approval before any spend."
        )

    if claude_pressure == "low" and planner_model == PLANNER_OPUS_4_7:
        critical_design = impact_level in {"H2", "H3"} and frontend_product
        if not critical_design:
            planner_model = PLANNER_GPT_5_5 if serious else PLANNER_GEMINI
            effort = EFFORT_HIGH if serious else EFFORT_MEDIUM
            notes.append(
                "Claude usage is low; Opus suppressed because this is not critical H2/H3 design/product work."
            )
        else:
            notes.append(
                "Claude usage is low, but H2/H3 design/product impact allows an Opus packet. Do not auto-launch it."
            )

    if claude_pressure == "exhausted" and planner_model == PLANNER_OPUS_4_7:
        planner_model = PLANNER_GPT_5_5 if serious else PLANNER_GEMINI
        effort = EFFORT_XHIGH if impact_level in {"H2", "H3"} else EFFORT_HIGH
        notes.append("Claude usage is exhausted; Opus replaced with non-Claude planning.")

    if gemini_pressure == "abundant":
        notes.append(
            "Gemini is abundant; use it for review, summaries, memory compaction, audit packets, and low-risk planning."
        )

    return planner_model, effort, notes, execution_strategy


def _expected_usage(
    planner_model: str,
    effort: str,
    executor_effort: str,
    reviewer_model: str,
    current_usage: dict[str, object],
) -> str:
    planner_agent = _planner_agent_for_model(planner_model)
    planner_label = "none" if planner_model == PLANNER_NONE else f"{planner_agent}/{_planner_model_label(planner_model)} {effort}"
    return (
        f"planner={planner_label}; "
        f"executor=codex/{model_registry.default_model_for_agent('codex')} {executor_effort}; "
        f"reviewer=gemini/{reviewer_model}; "
        f"mode={usage.governor_mode(current_usage)}; "
        f"pressure codex={current_usage.get('codex', 'unknown')}, "
        f"claude={current_usage.get('claude', 'unknown')}, "
        f"gemini={current_usage.get('gemini', 'unknown')}"
    )


def decide(
    objective: str,
    *,
    project_name: str = "",
    repo_status: str = "",
    usage_state: dict[str, object] | None = None,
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
            planner_model=PLANNER_NONE,
            planner_effort=EFFORT_NONE,
        )

    current_usage = (
        dict(usage_state) if usage_state is not None else usage.load_usage_state()
    )
    systems_hits = _contains_any(text, SYSTEMS_KEYWORDS)
    design_hits = _contains_any(text, DESIGN_KEYWORDS)
    refactor_hits = _contains_any(text, REFACTOR_KEYWORDS)
    high_impact_hits = _contains_any(text, HIGH_IMPACT_KEYWORDS)
    impact_level = classify_impact(objective)
    prompt_quality = _prompt_quality(words, objective)
    scope_size = _scope_size(words, text)
    domain_tags = _domain_tags(
        text,
        systems_hits=systems_hits,
        design_hits=design_hits,
        refactor_hits=refactor_hits,
        high_impact_hits=high_impact_hits,
    )
    task_complexity = _task_complexity(impact_level, scope_size)
    expected_agent_loops = _expected_loops(impact_level, scope_size)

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

    if words >= 25 and not (systems_hits or design_hits or refactor_hits or high_impact_hits):
        triggers.append("long_detailed_prompt")

    planner_model, effort = _base_planner_for_impact(impact_level, domain_tags)
    planner_model, effort, usage_notes, execution_strategy = _apply_usage_pressure(
        planner_model,
        effort,
        impact_level,
        domain_tags,
        current_usage,
    )

    confidence = min(
        0.95,
        0.5
        + 0.1 * len(systems_hits)
        + 0.1 * len(design_hits)
        + (0.1 if refactor_hits else 0.0)
        + (0.1 if high_impact_hits else 0.0),
    )
    if impact_level in {"L0", "L1", "M1"}:
        confidence = max(confidence, 0.65)
    if planner_model == PLANNER_NONE:
        confidence = max(confidence, 0.55)

    executor_effort = EFFORT_HIGH if impact_level in {"H1", "H2", "H3"} else EFFORT_MEDIUM
    reviewer_model = model_registry.default_model_for_agent("gemini")
    reviewer_agent = "gemini" if impact_level != "L0" else "none"

    if planner_model == PLANNER_NONE:
        reason = (
            "L0 trivial/routine work; no planner is needed. Route directly to "
            "the executor if execution is still required."
        )
        execution = "codex"
        review = reviewer_agent
    elif planner_model == PLANNER_GEMINI:
        reason = (
            f"{impact_level} low-risk planning; Gemini is the cheapest safe "
            "planner and can also produce summaries or audit packets."
        )
        execution = "codex"
        review = "gemini"
    elif planner_model == PLANNER_OPUS_4_7:
        reason = (
            f"{impact_level} frontend/UI/UX/product-heavy work; Opus 4.7 is "
            "the premium planner/auditor for taste, product feel, and high-impact design decisions."
        )
        execution = "codex"
        review = "gemini"
    else:
        reason = (
            f"{impact_level} technical/system planning; Codex 5.5 is the "
            "premium planner because bad planning would likely waste execution/debugging loops."
        )
        execution = "codex"
        review = "gemini"

    if planner_model == PLANNER_OPUS_4_7:
        escalation_policy = (
            "Prepare an Opus packet and warn before spend. Do not auto-launch Opus."
        )
    elif impact_level == "H3" and planner_model == PLANNER_GPT_5_5:
        escalation_policy = (
            "Use Codex 5.5 xhigh staged planning, require Gemini review, and prepare an Opus audit packet if the plan affects UX/product or broad architecture."
        )
    else:
        escalation_policy = (
            "Escalate only after repeated Codex failure, release-critical audit needs, or scope expansion."
        )

    conservation_notes = " ".join(usage_notes).strip()
    if not conservation_notes:
        conservation_notes = (
            "Choose the cheapest safe path; no scarce premium pressure changed the route."
        )
    if execution_strategy != "normal scoped execution":
        conservation_notes += f" Execution strategy: {execution_strategy}."

    planner_needed = planner_model != PLANNER_NONE

    return PlannerDecision(
        planner_needed=planner_needed,
        planner_family=planner_model,
        reasoning_effort=effort,
        reason=reason,
        execution_agent_recommendation=execution,
        review_agent_recommendation=review,
        confidence=round(confidence, 2),
        triggers=tuple(triggers),
        impact_level=impact_level,
        domain_tags=domain_tags,
        task_complexity=task_complexity,
        prompt_quality=prompt_quality,
        scope_size=scope_size,
        expected_agent_loops=expected_agent_loops,
        expected_usage=_expected_usage(
            planner_model,
            effort,
            executor_effort,
            reviewer_model,
            current_usage,
        ),
        planner_model=_planner_model_label(planner_model),
        planner_effort=effort,
        executor_agent="codex" if execution == "codex" else execution,
        executor_model=model_registry.default_model_for_agent("codex")
        if execution == "codex"
        else model_registry.default_model_for_agent("qwen"),
        executor_effort=executor_effort,
        reviewer_agent=reviewer_agent,
        reviewer_model=reviewer_model if reviewer_agent == "gemini" else "none",
        escalation_policy=escalation_policy,
        conservation_notes=conservation_notes,
    )


PREMIUM_FLOOR_LEVELS = ("M2", "M3", "H1", "H2", "H3")
PREMIUM_FLOOR_FORBIDDEN_GEMINI = ("gemini-2.5-flash", "gemini-2.5-pro")
PREMIUM_FLOOR_FORBIDDEN_CODEX = ("gpt-5.3-codex",)


@dataclass(frozen=True)
class PremiumFloorResult:
    """Outcome of premium floor enforcement on a (agent, model, effort) triple."""

    agent: str
    model: str
    effort: str
    executable_kind: str
    coerced: bool
    reason: str
    original_agent: str = ""
    original_model: str = ""
    original_effort: str = ""

    def as_dict(self) -> dict:
        return {
            "agent": self.agent,
            "model": self.model,
            "effort": self.effort,
            "executable_kind": self.executable_kind,
            "coerced": self.coerced,
            "reason": self.reason,
            "original_agent": self.original_agent,
            "original_model": self.original_model,
            "original_effort": self.original_effort,
        }


def _floor_target(impact_level: str, domain_tags: tuple[str, ...]) -> tuple[str, str, str]:
    """Pick the cheapest still-allowed (agent, model, effort) for a high-impact route."""

    frontend_product = "frontend_ui_ux_product" in domain_tags
    if impact_level == "M2":
        return "codex", "gpt-5.5", EFFORT_HIGH
    if impact_level in {"M3", "H1"}:
        return "codex", "gpt-5.5", EFFORT_HIGH
    if impact_level == "H2":
        if frontend_product:
            return "claude", "claude-opus-4.7", EFFORT_HIGH
        return "codex", "gpt-5.5", EFFORT_XHIGH
    if impact_level == "H3":
        if frontend_product:
            return "claude", "claude-opus-4.7", EFFORT_XHIGH
        return "codex", "gpt-5.5", EFFORT_XHIGH
    return "codex", "gpt-5.5", EFFORT_HIGH


def _violates_floor(impact_level: str, agent: str, model: str) -> bool:
    if impact_level not in PREMIUM_FLOOR_LEVELS:
        return False
    agent_norm = agent.strip().lower()
    model_norm = model.strip()
    if agent_norm == "gemini" and model_norm in PREMIUM_FLOOR_FORBIDDEN_GEMINI:
        # gemini-2.5-pro is allowed at M2 but not at M3+
        if impact_level == "M2" and model_norm == "gemini-2.5-pro":
            return False
        return True
    if agent_norm == "codex" and model_norm in PREMIUM_FLOOR_FORBIDDEN_CODEX:
        return True
    if agent_norm == "qwen":
        return True
    if agent_norm == "claude" and model_norm == "claude-sonnet" and impact_level in {"H2", "H3"}:
        return True
    return False


def enforce_premium_floor(
    impact_level: str,
    agent: str,
    model: str,
    effort: str = EFFORT_MEDIUM,
    domain_tags: tuple[str, ...] = (),
    *,
    allow_flash: bool = False,
) -> PremiumFloorResult:
    """Coerce (agent, model, effort) up to a premium floor when impact demands it.

    Returns the original triple unchanged for L0/L1/M1 or when the route already
    satisfies the floor. For M2+ routes that picked Gemini Flash, plain
    gpt-5.3-codex, or Qwen, this returns the cheapest still-allowed planner.
    """

    agent_norm = agent.strip().lower() or "qwen"
    model_norm = model.strip() or model_registry.default_model_for_agent(agent_norm)
    effort_norm = effort.strip().lower() or EFFORT_MEDIUM
    kind = model_registry.executable_kind_for_model(agent_norm, model_norm)

    if allow_flash or impact_level not in PREMIUM_FLOOR_LEVELS:
        return PremiumFloorResult(
            agent=agent_norm,
            model=model_norm,
            effort=effort_norm,
            executable_kind=kind or model_registry.EXECUTABLE_KIND_CLI,
            coerced=False,
            reason="No premium floor enforcement applied.",
        )

    if not _violates_floor(impact_level, agent_norm, model_norm):
        return PremiumFloorResult(
            agent=agent_norm,
            model=model_norm,
            effort=effort_norm,
            executable_kind=kind or model_registry.EXECUTABLE_KIND_CLI,
            coerced=False,
            reason=(
                f"Route already satisfies the {impact_level} premium floor."
            ),
        )

    target_agent, target_model, target_effort = _floor_target(impact_level, domain_tags)
    target_kind = model_registry.executable_kind_for_model(target_agent, target_model)
    return PremiumFloorResult(
        agent=target_agent,
        model=target_model,
        effort=target_effort,
        executable_kind=target_kind or model_registry.EXECUTABLE_KIND_PACKET,
        coerced=True,
        reason=(
            f"Premium floor enforced for {impact_level}: "
            f"{agent_norm}/{model_norm} {effort_norm} -> "
            f"{target_agent}/{target_model} {target_effort}."
        ),
        original_agent=agent_norm,
        original_model=model_norm,
        original_effort=effort_norm,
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
    "- impact_level\n"
    "- domain_tags\n"
    "- task_complexity\n"
    "- prompt_quality\n"
    "- scope_size\n"
    "- expected_agent_loops\n"
    "- expected_usage\n"
    "- planner_family\n"
    "- planner_model\n"
    "- planner_effort\n"
    "- executor_agent\n"
    "- executor_model\n"
    "- executor_effort\n"
    "- reviewer_agent\n"
    "- reviewer_model\n"
    "- escalation_policy\n"
    "- conservation_notes\n"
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
    domain_tags = ", ".join(decision.domain_tags) if decision.domain_tags else "(none)"

    constraints = "\n".join(f"- {item}" for item in PACKET_CONSTRAINTS)
    repo_block = repo_status.strip() or "(no repo status captured)"
    project_block = project_context.strip() or "(no project context captured)"
    project_memory_block = (
        state.load_project_memory_context(project_name)
        if project_name.strip()
        else "## Project Memory\n\nNo project was specified for project memory loading."
    )

    recommended_prompt = (
        f"You are acting as a senior frontier planner ({decision.planner_model} "
        f"at reasoning effort '{decision.planner_effort}') for Project Jarvis. "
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
        f"- Planner model: {decision.planner_model}\n"
        f"- Reasoning effort: {decision.reasoning_effort}\n"
        f"- Confidence: {decision.confidence}\n"
        f"- Triggers: {triggers}\n"
        f"- Execution recommendation: {decision.execution_agent_recommendation}\n"
        f"- Review recommendation: {decision.review_agent_recommendation}\n\n"
        f"## Planner Decision Summary\n\n"
        f"- impact_level: {decision.impact_level}\n"
        f"- domain_tags: {domain_tags}\n"
        f"- task_complexity: {decision.task_complexity}\n"
        f"- prompt_quality: {decision.prompt_quality}\n"
        f"- scope_size: {decision.scope_size}\n"
        f"- expected_agent_loops: {decision.expected_agent_loops}\n"
        f"- expected_usage: {decision.expected_usage}\n"
        f"- planner_family: {decision.planner_family}\n"
        f"- planner_model: {decision.planner_model}\n"
        f"- planner_effort: {decision.planner_effort}\n"
        f"- executor_agent: {decision.executor_agent}\n"
        f"- executor_model: {decision.executor_model}\n"
        f"- executor_effort: {decision.executor_effort}\n"
        f"- reviewer_agent: {decision.reviewer_agent}\n"
        f"- reviewer_model: {decision.reviewer_model}\n"
        f"- escalation_policy: {decision.escalation_policy}\n"
        f"- conservation_notes: {decision.conservation_notes}\n\n"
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
        f"Review the packet, then send it to {decision.planner_model} manually "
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
    "## Planner Decision Summary",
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
