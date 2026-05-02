"""Model defaults and routing tiers for Jarvis agents."""

from __future__ import annotations


DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "codex": "gpt-5.3-codex",
    "claude": "claude-sonnet",
    "qwen": "qwen2.5-coder:7b",
    "hermes": "hermes-agent",
}

DEFAULT_FALLBACKS = {
    "gemini": ("codex", "gpt-5.3-codex"),
    "codex": ("claude", "claude-sonnet"),
    "claude": ("codex", "gpt-5.3-codex"),
    "qwen": ("codex", "gpt-5.3-codex"),
    "hermes": ("codex", "gpt-5.3-codex"),
}

SUPPORTED_GEMINI_MODELS = {
    "gemini-2.5-flash",
    "gemini-3.1-pro-preview",
}

SUPPORTED_MODELS_BY_AGENT = {
    "gemini": SUPPORTED_GEMINI_MODELS,
    "codex": {"gpt-5.3-codex"},
    "claude": {"claude-sonnet", "claude-opus"},
    "qwen": {"qwen2.5-coder:7b"},
    "hermes": {"hermes-agent"},
}


def default_model_for_agent(agent: str) -> str:
    """Return the default model label for a supported agent."""
    return DEFAULT_MODELS.get(agent.strip().lower(), "unspecified")


def default_fallback_for_agent(agent: str) -> tuple[str, str]:
    """Return the default fallback agent and model for a supported agent."""
    return DEFAULT_FALLBACKS.get(agent.strip().lower(), ("none", "none"))


def is_supported_model_for_agent(agent: str, model: str) -> bool:
    """Return whether the model label is supported for the given agent."""
    supported_models = SUPPORTED_MODELS_BY_AGENT.get(agent.strip().lower())
    if not supported_models:
        return False
    return model.strip() in supported_models
