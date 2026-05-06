"""Model defaults, variants, and reasoning tiers for Jarvis agents."""

from __future__ import annotations

from dataclasses import dataclass


EXECUTABLE_KIND_CLI = "cli"
EXECUTABLE_KIND_PACKET = "packet"
EXECUTABLE_KIND_NONE = "none"
VALID_EXECUTABLE_KINDS = (
    EXECUTABLE_KIND_CLI,
    EXECUTABLE_KIND_PACKET,
    EXECUTABLE_KIND_NONE,
)


@dataclass(frozen=True)
class ModelVariant:
    """A concrete registry target and its supported reasoning efforts."""

    name: str
    efforts: tuple[str, ...]
    note: str = ""
    executable: bool = True
    executable_kind: str = EXECUTABLE_KIND_CLI


@dataclass(frozen=True)
class AgentFamily:
    """A Jarvis agent family with its default model and variants."""

    name: str
    default_model: str
    default_effort: str
    variants: dict[str, ModelVariant]


CODEX_LOWER_TIER_PLACEHOLDERS = (
    "codex-lower-tier-1",
    "codex-lower-tier-2",
)

MODEL_REGISTRY = {
    "qwen": AgentFamily(
        name="qwen",
        default_model="qwen2.5-coder:7b",
        default_effort="medium",
        variants={
            "qwen2.5-coder:7b": ModelVariant(
                name="qwen2.5-coder:7b",
                efforts=("medium",),
                note="Local Ollama router and state writer.",
            ),
        },
    ),
    "codex": AgentFamily(
        name="codex",
        default_model="gpt-5.3-codex",
        default_effort="medium",
        variants={
            "gpt-5.5": ModelVariant(
                "gpt-5.5",
                ("medium", "high", "xhigh"),
                note="Premium planner; produced as a manual Codex packet, not auto-launched.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
            "gpt-5.4": ModelVariant(
                "gpt-5.4",
                ("medium", "high"),
                note="Premium planner packet; not auto-executable today.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
            "gpt-5.3": ModelVariant(
                "gpt-5.3",
                ("medium", "high"),
                note="Registry-only GPT target; surfaced as a manual packet only.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
            "gpt-5.3-codex": ModelVariant(
                "gpt-5.3-codex",
                ("medium", "high"),
                note="Current Codex CLI default label.",
                executable_kind=EXECUTABLE_KIND_CLI,
            ),
            CODEX_LOWER_TIER_PLACEHOLDERS[0]: ModelVariant(
                CODEX_LOWER_TIER_PLACEHOLDERS[0],
                ("low", "medium"),
                note="Configurable placeholder for a future lower-cost Codex target.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_NONE,
            ),
            CODEX_LOWER_TIER_PLACEHOLDERS[1]: ModelVariant(
                CODEX_LOWER_TIER_PLACEHOLDERS[1],
                ("low", "medium"),
                note="Configurable placeholder for a second future lower-cost Codex target.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_NONE,
            ),
        },
    ),
    "gemini": AgentFamily(
        name="gemini",
        default_model="gemini-2.5-flash",
        default_effort="medium",
        variants={
            "gemini-3-flash": ModelVariant(
                "gemini-3-flash",
                ("low", "medium"),
                note="Gemini 3 Flash label for low-risk docs/simple reviews.",
            ),
            "gemini-3": ModelVariant(
                "gemini-3",
                ("medium", "high"),
                note="Gemini 3 general label for simple review fallback.",
            ),
            "gemini-3.1-pro": ModelVariant(
                "gemini-3.1-pro", ("medium", "high", "xhigh")
            ),
            "gemini-3.1-pro-preview": ModelVariant(
                "gemini-3.1-pro-preview",
                ("medium", "high", "xhigh"),
                note="Backward-compatible preview label used by existing routes.",
            ),
            "gemini-2.5-pro": ModelVariant("gemini-2.5-pro", ("medium", "high")),
            "gemini-2.5-flash": ModelVariant(
                "gemini-2.5-flash", ("low", "medium")
            ),
        },
    ),
    "claude": AgentFamily(
        name="claude",
        default_model="claude-sonnet",
        default_effort="medium",
        variants={
            "claude-opus-4.7": ModelVariant(
                "claude-opus-4.7",
                ("medium", "high", "xhigh", "max"),
                note="Premium Opus planner/auditor; always emitted as a manual packet.",
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
            "claude-sonnet": ModelVariant(
                "claude-sonnet",
                ("medium", "high", "xhigh"),
                note="Sonnet escalation; produced as a manual Claude packet today.",
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
            "claude-opus": ModelVariant(
                "claude-opus",
                ("medium", "high", "xhigh", "max"),
                note="Backward-compatible Opus escalation label.",
                executable_kind=EXECUTABLE_KIND_PACKET,
            ),
        },
    ),
    "hermes": AgentFamily(
        name="hermes",
        default_model="hermes-agent",
        default_effort="medium",
        variants={
            "hermes-agent": ModelVariant(
                "hermes-agent",
                ("medium",),
                note="Future orchestrator placeholder; not invokable today.",
                executable=False,
                executable_kind=EXECUTABLE_KIND_NONE,
            ),
        },
    ),
}


DEFAULT_MODELS = {
    agent: family.default_model for agent, family in MODEL_REGISTRY.items()
}

DEFAULT_FALLBACKS = {
    "gemini": ("codex", "gpt-5.3-codex"),
    "codex": ("claude", "claude-sonnet"),
    "claude": ("codex", "gpt-5.3-codex"),
    "qwen": ("codex", "gpt-5.3-codex"),
    "hermes": ("codex", "gpt-5.3-codex"),
}

SUPPORTED_GEMINI_MODELS = {
    model for model in MODEL_REGISTRY["gemini"].variants
}

SUPPORTED_MODELS_BY_AGENT = {
    agent: set(family.variants) for agent, family in MODEL_REGISTRY.items()
}

EXECUTABLE_MODELS_BY_AGENT = {
    agent: {
        model for model, variant in family.variants.items() if variant.executable
    }
    for agent, family in MODEL_REGISTRY.items()
}


def default_model_for_agent(agent: str) -> str:
    """Return the default model label for a supported agent."""
    return DEFAULT_MODELS.get(agent.strip().lower(), "unspecified")


def default_effort_for_agent(agent: str) -> str:
    """Return the default reasoning effort for a supported agent."""
    family = MODEL_REGISTRY.get(agent.strip().lower())
    if not family:
        return "unspecified"
    return family.default_effort


def default_fallback_for_agent(agent: str) -> tuple[str, str]:
    """Return the default fallback agent and model for a supported agent."""
    return DEFAULT_FALLBACKS.get(agent.strip().lower(), ("none", "none"))


def is_supported_model_for_agent(agent: str, model: str) -> bool:
    """Return whether the model label is supported for the given agent."""
    supported_models = SUPPORTED_MODELS_BY_AGENT.get(agent.strip().lower())
    if not supported_models:
        return False
    return model.strip() in supported_models


def is_executable_model_for_agent(agent: str, model: str) -> bool:
    """Return whether the model label can be sent to today's execution surface."""
    executable_models = EXECUTABLE_MODELS_BY_AGENT.get(agent.strip().lower())
    if not executable_models:
        return False
    return model.strip() in executable_models


def supported_efforts_for_model(agent: str, model: str) -> tuple[str, ...]:
    """Return supported reasoning efforts for an agent/model pair."""
    family = MODEL_REGISTRY.get(agent.strip().lower())
    if not family:
        return ()
    variant = family.variants.get(model.strip())
    if not variant:
        return ()
    return variant.efforts


def is_supported_effort_for_model(agent: str, model: str, effort: str) -> bool:
    """Return whether an effort is valid for an agent/model pair."""
    return effort.strip().lower() in supported_efforts_for_model(agent, model)


def executable_kind_for_model(agent: str, model: str) -> str:
    """Return the executable kind for an agent/model pair ('cli', 'packet', 'none')."""
    family = MODEL_REGISTRY.get(agent.strip().lower())
    if not family:
        return EXECUTABLE_KIND_NONE
    variant = family.variants.get(model.strip())
    if not variant:
        return EXECUTABLE_KIND_NONE
    return variant.executable_kind
