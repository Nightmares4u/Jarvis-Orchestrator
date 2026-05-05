"""Claude escalation scaffold for Jarvis.

Claude is the nuclear-option worker for complex refactors, hard debugging,
and second-opinion architecture review. Jarvis does not launch Claude
automatically yet (v0.4.x). This module:

  1. Builds a complete escalation prompt (packet) for Claude.
  2. Saves the prompt to _ai_state/runs/YYYYMMDD-HHMMSS-claude-prompt.md.
  3. Returns the saved path and the manual launch command to print.

Execution automation is deferred until v0.6 (see _ai_state/ROADMAP.md).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shlex

from core import state


ROOT_DIR = Path(__file__).resolve().parents[2]
RUNS_DIR = ROOT_DIR / "_ai_state" / "runs"


CLAUDE_ESCALATION_RULES = [
    "You are being invoked as the Jarvis nuclear-option worker.",
    "Inspect the project before editing; do not assume structure.",
    "Limit changes to the original objective unless explicitly approved to broaden scope.",
    "Do not install packages.",
    "Do not commit or push.",
    "Do not modify _ai_state in the external project unless explicitly instructed.",
    "Do not touch .env or secrets.",
    "If the task requires more than ~5 file edits, stop and report a plan first.",
    "Report files changed, verification results, and final git status.",
]


def build_escalation_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    qwen_decision: dict | None = None,
    upstream_notes: str | None = None,
) -> str:
    """Build a complete Claude escalation packet.

    upstream_notes is optional context from a prior failed Codex run or a
    Gemini review that motivated the escalation.
    """
    safety_rules = "\n".join(f"- {rule}" for rule in CLAUDE_ESCALATION_RULES)

    decision_block = "No Qwen routing decision was provided."
    if qwen_decision:
        agent = str(qwen_decision.get("agent", "")).strip() or "Not provided."
        model = str(qwen_decision.get("model", "")).strip() or "Not provided."
        risk_level = str(qwen_decision.get("risk_level", "")).strip() or "Not provided."
        reason = str(qwen_decision.get("reason", "")).strip() or "Not provided."
        decision_block = (
            f"- Agent: {agent}\n- Model: {model}\n"
            f"- Risk level: {risk_level}\n- Reason: {reason}"
        )

    upstream_block = (
        f"## Upstream Notes\n\n{upstream_notes.strip()}\n\n"
        if upstream_notes and upstream_notes.strip()
        else ""
    )

    return (
        "# Jarvis Claude Escalation Packet\n\n"
        "You are Claude Code acting as the senior architecture / complex orchestration\n"
        "worker for Project Jarvis. Qwen has routed this task to you because it is\n"
        "considered complex, ambiguous, or previously failed for a lower-tier worker.\n\n"
        f"{state.load_memory_context()}\n\n"
        f"{state.load_project_memory_context(project_name)}\n\n"
        "## Target Project\n\n"
        f"- Project name: {project_name.strip()}\n"
        f"- Project path: {project_path.strip() or 'Not provided.'}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Qwen Routing Decision\n\n"
        f"{decision_block}\n\n"
        f"{upstream_block}"
        "## Execution Instructions\n\n"
        "- Read the relevant project files before proposing edits.\n"
        "- Prefer minimal, reversible changes.\n"
        "- If the requested work needs broader changes, stop and ask for approval.\n"
        "- Use git status before and after.\n\n"
        "## Strict Safety Rules\n\n"
        f"{safety_rules}\n"
    )


def save_escalation_prompt(prompt: str) -> Path:
    """Save the escalation prompt under _ai_state/runs/ and return the path."""
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = RUNS_DIR / f"{run_id}-claude-prompt.md"
    path.write_text(prompt.rstrip() + "\n", encoding="utf-8")
    return path


def manual_launch_command(project_path: str) -> str:
    """Return the command the user should run to launch Claude manually."""
    project_path = (project_path or "").strip()
    if not project_path:
        return "claude"
    return f"cd {shlex.quote(project_path)} && claude"


def prepare_escalation(
    project_name: str,
    project_path: str,
    objective: str,
    qwen_decision: dict | None = None,
    upstream_notes: str | None = None,
) -> dict:
    """Build, save, and describe a Claude escalation. No execution."""
    prompt = build_escalation_prompt(
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        qwen_decision=qwen_decision,
        upstream_notes=upstream_notes,
    )
    path = save_escalation_prompt(prompt)
    return {
        "prompt": prompt,
        "prompt_path": path,
        "launch_command": manual_launch_command(project_path),
    }
