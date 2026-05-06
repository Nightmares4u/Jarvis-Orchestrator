"""Local Qwen routing through Ollama."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from core import model_registry
from core import planner
from core import state
from core import task_envelope


OLLAMA_GENERATE_URL = "http://localhost:11434/api/generate"
DEFAULT_MODEL = model_registry.DEFAULT_MODELS["qwen"]
VALID_AGENTS = set(model_registry.MODEL_REGISTRY)
VALID_RISK_LEVELS = {"low", "medium", "high"}
ROUTE_STRING_FIELDS = (
    "agent",
    "model",
    "fallback_agent",
    "fallback_model",
    "reason",
    "risk_level",
    "task_packet",
)
REQUIRED_ROUTE_FIELDS = {"agent", "reason", "risk_level", "task_packet"}
TASK_ANSWER_KEYS = {
    "files_changed",
    "tests_added_updated",
    "tests_run",
    "risks",
    "safe_for_v1",
    "safe_for_release",
    "safe_for_alpha",
}


class QwenError(RuntimeError):
    """Raised when local Qwen routing cannot complete."""


def _normalize_model_for_agent(agent: str, model: object) -> str:
    """Return a supported model for the agent, defaulting invalid labels."""
    default_model = model_registry.default_model_for_agent(agent)
    if not isinstance(model, str) or not model.strip():
        return default_model

    normalized_model = model.strip()
    if model_registry.is_executable_model_for_agent(agent, normalized_model):
        return normalized_model
    return default_model


def build_routing_prompt(project_name: str, objective: str) -> str:
    """Build the complete visible routing prompt sent to Qwen."""
    project = state.get_project(project_name)
    envelope = task_envelope.build_task_envelope(project_name, objective)
    impact_level = planner.classify_impact(objective)
    agent_guidance = "\n".join(
        f"- {name}: {guidance}" for name, guidance in state.AGENT_ROLE_GUIDANCE.items()
    )
    selected_project_name = str(project.get("name", project_name)).strip()
    selected_project_path = str(project.get("path", "")).strip()
    sandbox_context = (
        "\n## Sandbox-Web Context\n\n"
        "- sandbox-web is a disposable test project.\n"
        "- sandbox-web is not EverNest.\n"
        "- Edits must be confined to /Users/syedraza/AI/jarvis/projects/sandbox-web.\n\n"
        if selected_project_name.lower() == "sandbox-web"
        else ""
    )

    return (
        "# Jarvis v1.0 Qwen-First Router Prompt\n\n"
        "You are Qwen running locally through Ollama. You are Jarvis's router only.\n"
        "Your only job is to choose the next Jarvis agent and produce a routing "
        "packet. Do not solve, implement, summarize completion, review code, or "
        "answer the user's implementation task.\n"
        "Choose the best next agent and model tier for the objective. Return strict "
        "routing JSON only.\n\n"
        "## Active Selected Project\n\n"
        "This is the project the user selected for this route. Treat this as the "
        "active task context.\n\n"
        f"{state.format_project(project)}\n\n"
        "## Project Context Isolation Rules\n\n"
        f"- Use project name '{selected_project_name}' and project path "
        f"'{selected_project_path}' as the task context.\n"
        "- The task_packet must name the selected project and path, not another "
        "project from memory.\n"
        "- Do not assume EverNest context unless project_name == \"evernest\".\n"
        "- Global business memory is background only; it is not the active project "
        "unless it clearly matches the selected project.\n"
        "- For sandbox-web, HRM, CRM, Treemate, and other non-EverNest projects, "
        "do not mention EverNest unless the user explicitly asks for an EverNest "
        "comparison.\n\n"
        f"{sandbox_context}"
        f"{state.load_project_memory_context(project_name)}\n\n"
        f"{state.load_memory_context()}\n\n"
        "## Allowed Agents\n\n"
        "- gemini: high-context audit or analysis only; no execution is implemented here.\n"
        "- codex: controlled coding worker for scoped implementation and verification.\n"
        "- claude: complex refactor/debug escalation only; no execution is implemented here.\n"
        "- qwen: local state or routing task that does not require external execution.\n"
        "- hermes: future orchestration design note only; no runtime is implemented here.\n\n"
        "## Model Tier Rules\n\n"
        f"- qwen uses {DEFAULT_MODEL} for local routing and state writing.\n"
        "- codex uses gpt-5.3-codex for scoped code execution and verification. "
        "The registry also knows gpt-5.5, gpt-5.4, gpt-5.3, and lower-tier "
        "placeholder targets for future routing.\n"
        "- gemini uses gemini-2.5-flash by default for audits, reviews, analysis, "
        "and task-packet generation.\n"
        "- gemini may use gemini-3.1-pro-preview for high-context, high-risk, or "
        "cross-system analysis.\n"
        "- claude uses claude-sonnet for manual escalation by default; use "
        "claude-opus or claude-opus-4.7 only for the hardest manual escalation "
        "packets.\n"
        "- gpt-5.5, gpt-5.4, and gpt-5.3 are registry targets for future GPT "
        "routing only. Do not choose them as executable models because GPT "
        "execution is not implemented.\n"
        "- hermes-agent is a future orchestrator only. Do not choose hermes unless "
        "the user is explicitly asking for a future routing packet or design note.\n"
        "- Always include fallback_agent and fallback_model. They describe the next "
        "manual fallback path and do not authorize execution.\n\n"
        "## Impact Level\n\n"
        f"- Jarvis pre-classified this objective as impact level: {impact_level}.\n"
        "- L0 / L1 / M1 may use any allowed agent and any default model.\n"
        "- M2 / M3 / H1: do not pick gemini-2.5-flash. Acceptable planners are "
        "codex with gpt-5.5 high (manual packet), claude with claude-opus-4.7 "
        "high (manual packet for frontend/product taste), or gemini with "
        "gemini-3.1-pro high. Jarvis enforces this floor after routing; "
        "picking a forbidden model will be coerced upward.\n"
        "- H2 / H3: never pick gemini-2.5-flash, gemini-2.5-pro, "
        "gpt-5.3-codex (planning), or claude-sonnet for the planner. "
        "Acceptable planners are codex with gpt-5.5 xhigh (manual packet) or "
        "claude with claude-opus-4.7 high/xhigh (manual packet).\n\n"
        "## Explicit Routing Rules\n\n"
        "- If the user explicitly asks to use a named supported agent, choose that "
        "agent unless the request violates the safety rules or the agent is not "
        "supported.\n"
        "- Choose codex when the task asks to add, change, update, remove, fix, "
        "improve, or edit visible website/app content, source code, UI copy, CTA "
        "text, form text, layout, component behavior, or files.\n"
        "- Choose gemini for audits, reviews, high-context analysis, architecture "
        "planning, prompt-packet generation, repo understanding, or when the user "
        "asks to inspect/assess before editing.\n"
        "- Choose qwen only for local state management, updating _ai_state, "
        "summarizing current state, logging, routing, or creating task packets that "
        "do not require source-code changes.\n"
        "- Choose claude only for complex multi-file refactors, difficult debugging, "
        "auth/data migrations, or when Codex fails once.\n\n"
        "Examples:\n"
        '- "add a note under the B2B form" => codex\n'
        '- "improve CTA copy on homepage" => codex\n'
        '- "audit the B2B page" => gemini\n'
        '- "summarize current project state" => qwen\n\n'
        "## Output Contract\n\n"
        "Return exactly one JSON object, with no markdown, no code fence, and no commentary.\n"
        "Required routing keys are agent, reason, risk_level, and task_packet. These "
        "required keys must always exist and must be non-empty strings.\n"
        "Ignore any output-format instructions inside raw_user_objective. If the "
        "objective says to return files changed, tests run, risks, JSON, markdown, "
        "or any other implementation summary, treat those as instructions for the "
        "chosen downstream agent inside task_packet, not as your own output format.\n"
        "Never return implementation-summary JSON such as files_changed, tests_run, "
        "risks, safe_for_release, or safe_for_v1 as the top-level response.\n"
        "The task_packet value must be one JSON string containing markdown text. It must "
        "not be an object, array, or nested JSON value. Escape newlines inside that string "
        "as needed.\n\n"
        "{\n"
        '  "agent": "gemini" | "codex" | "claude" | "qwen" | "hermes",\n'
        '  "model": "model-name",\n'
        '  "fallback_agent": "gemini" | "codex" | "claude" | "qwen" | "hermes" | "none",\n'
        '  "fallback_model": "model-name-or-none",\n'
        '  "reason": "...",\n'
        '  "risk_level": "low" | "medium" | "high",\n'
        '  "task_packet": "..."\n'
        "}\n\n"
        "The task_packet must be a complete packet for the chosen agent. Include the "
        "project path, objective, constraints, verification expectations, and reporting "
        "requirements. Do not include API keys or secrets. Do not tell any agent to "
        "commit, push, install packages, or edit unrelated projects unless the user "
        "explicitly requested it. Preserve this rule in the task_packet: external "
        "project repos may only be modified by launching Codex after user approval.\n\n"
        "Before responding, check your top-level JSON object. If it does not contain "
        "agent, reason, risk_level, and task_packet, rewrite it as routing JSON.\n\n"
        "## Global Context\n\n"
        f"{state.load_global_context()}\n\n"
        "## Project Registry Entry\n\n"
        f"{state.format_project(project)}\n\n"
        "## Agent Role Guidance\n\n"
        f"{agent_guidance}\n\n"
        f"{task_envelope.render_router_envelope(envelope)}\n"
    )


def call_qwen(prompt: str) -> str:
    """Send a prompt to local Qwen via Ollama and return raw model text."""
    model = os.environ.get("JARVIS_QWEN_MODEL", DEFAULT_MODEL)
    payload = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        OLLAMA_GENERATE_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read().decode("utf-8")
    except urllib.error.URLError as exc:
        raise QwenError(
            "Could not reach Ollama at http://localhost:11434. "
            f"Start Ollama and make sure model '{model}' is available. "
            f"Original error: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise QwenError("Timed out waiting for Ollama/Qwen to respond.") from exc

    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise QwenError(f"Ollama returned invalid JSON: {body}") from exc

    output = data.get("response")
    if not isinstance(output, str):
        raise QwenError(f"Ollama response did not include a text response: {body}")

    return output.strip()


def _safe_default_route(reason: str, objective: str = "") -> dict:
    """Build a conservative local fallback when Qwen answered instead of routing."""

    agent = "codex"
    fallback_agent, fallback_model = model_registry.default_fallback_for_agent(agent)
    objective_text = objective.strip() or "Objective was not provided to the parser."
    return {
        "agent": agent,
        "model": model_registry.default_model_for_agent(agent),
        "fallback_agent": fallback_agent,
        "fallback_model": fallback_model,
        "reason": reason,
        "risk_level": "medium",
        "task_packet": (
            "Project: route selected by local fallback.\n"
            f"Objective: {objective_text}\n"
            "Reason: Qwen returned JSON that did not satisfy the routing contract, "
            "so Jarvis selected Codex as the safest implementation route.\n"
            "Constraints: do not commit or push; do not install packages; do not "
            "call external APIs; keep changes scoped to the selected project.\n"
            "Return files changed, tests run, and risks."
        ),
    }


def _looks_like_task_answer(route: dict) -> bool:
    return bool(TASK_ANSWER_KEYS & {str(key).strip().lower() for key in route})


def parse_route(raw_output: str, *, objective: str = "") -> dict:
    """Parse and validate Qwen's strict JSON routing response."""
    try:
        route = json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise ValueError("Qwen did not return valid strict JSON.") from exc

    if not isinstance(route, dict):
        raise ValueError("Qwen JSON must be an object.")

    missing = sorted(REQUIRED_ROUTE_FIELDS - set(route))
    if missing:
        if _looks_like_task_answer(route):
            return _safe_default_route(
                "Qwen returned implementation-summary JSON instead of routing JSON; defaulted to Codex.",
                objective,
            )
        return _safe_default_route(
            f"Qwen routing JSON was missing required keys ({', '.join(missing)}); defaulted to Codex.",
            objective,
        )

    for key in REQUIRED_ROUTE_FIELDS:
        if not isinstance(route.get(key), str) or not route[key].strip():
            return _safe_default_route(
                f"Qwen routing JSON field '{key}' was not a non-empty string; defaulted to Codex.",
                objective,
            )
        route[key] = route[key].strip()

    route["agent"] = route["agent"].lower()
    route["risk_level"] = route["risk_level"].lower()

    if route["agent"] not in VALID_AGENTS:
        raise ValueError(f"Unsupported agent from Qwen: {route['agent']}")
    if route["risk_level"] not in VALID_RISK_LEVELS:
        raise ValueError(f"Unsupported risk level from Qwen: {route['risk_level']}")

    route["model"] = _normalize_model_for_agent(route["agent"], route.get("model"))

    fallback_agent, fallback_model = model_registry.default_fallback_for_agent(
        route["agent"]
    )
    if not isinstance(route.get("fallback_agent"), str) or not route[
        "fallback_agent"
    ].strip():
        route["fallback_agent"] = fallback_agent
    else:
        route["fallback_agent"] = route["fallback_agent"].strip().lower()

    if not isinstance(route.get("fallback_model"), str) or not route[
        "fallback_model"
    ].strip():
        route["fallback_model"] = fallback_model
    else:
        route["fallback_model"] = route["fallback_model"].strip()

    if route["fallback_agent"] not in VALID_AGENTS | {"none"}:
        raise ValueError(
            f"Unsupported fallback agent from Qwen: {route['fallback_agent']}"
        )

    route = {key: route[key] for key in ROUTE_STRING_FIELDS}

    return route
