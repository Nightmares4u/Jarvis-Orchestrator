"""Jarvis command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from core import model_registry
from core import state
from core.agents import claude, codex, gemini, qwen


PLACEHOLDER_OBJECTIVE = "Placeholder objective: prepare context for the next approved task."
DEFAULT_GEMINI_TIMEOUT_SECONDS = 180
DEFAULT_REVIEW_TIMEOUT_SECONDS = 300
GEMINI_REVIEW_DECISIONS = {"accept", "revise", "escalate", "reject"}
GEMINI_REVIEW_RISK_LEVELS = {"low", "medium", "high"}


def _positive_timeout(value: str) -> int:
    try:
        timeout = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--timeout must be an integer.") from exc
    if timeout <= 0:
        raise argparse.ArgumentTypeError("--timeout must be greater than 0.")
    return timeout


def _gemini_model_argument(value: str) -> str:
    model = value.strip()
    if model not in model_registry.SUPPORTED_GEMINI_MODELS:
        supported = ", ".join(sorted(model_registry.SUPPORTED_GEMINI_MODELS))
        raise argparse.ArgumentTypeError(
            f"unsupported Gemini model '{model}'. Supported models: {supported}."
        )
    return model


def _print_projects() -> None:
    projects = state.load_project_registry()
    if not projects:
        print("No projects found in _ai_state/PROJECTS.md.")
        return

    for project in projects.values():
        print(state.format_project(project))
        print()


def _print_projects_detail() -> None:
    """Print project registry entries with path/status/purpose clearly."""
    projects = state.load_project_registry()
    if not projects:
        print("No projects found in _ai_state/PROJECTS.md.")
        return

    print(f"Jarvis project registry ({len(projects)} entries)\n")
    for index, project in enumerate(projects.values(), start=1):
        path = (project.get("path") or "").strip() or "(none)"
        status = (project.get("status") or "").strip() or "(none)"
        purpose = (project.get("purpose") or "").strip() or "(none)"
        path_obj = Path(path).expanduser() if path != "(none)" else None
        path_exists = bool(path_obj and path_obj.is_dir())
        exists_label = "exists" if path_exists else "missing"

        print(f"{index}. {project.get('name', '(unnamed)')}")
        print(f"   Path:    {path}  [{exists_label}]")
        print(f"   Status:  {status}")
        print(f"   Purpose: {purpose}")
        print()


def _which(command: str) -> str | None:
    """Return absolute path of a command, or None when missing."""
    return shutil.which(command)


def _check_ollama_reachable(timeout: float = 2.0) -> tuple[bool, str]:
    """Probe Ollama's /api/tags. Returns (ok, detail)."""
    try:
        request = urllib.request.Request("http://localhost:11434/api/tags")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        return False, f"unreachable ({exc.reason})"
    except (TimeoutError, OSError) as exc:
        return False, f"unreachable ({exc})"

    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return True, "reachable (non-JSON body)"

    models = data.get("models")
    if not isinstance(models, list):
        return True, "reachable (no models field)"

    names = [m.get("name", "") for m in models if isinstance(m, dict)]
    has_qwen = any(name.startswith("qwen2.5-coder:7b") for name in names)
    detail = f"reachable; {len(names)} models"
    if has_qwen:
        detail += "; qwen2.5-coder:7b present"
    else:
        detail += "; qwen2.5-coder:7b NOT present"
    return True, detail


def _git_status_short() -> tuple[bool, str]:
    """Return git porcelain status from the Jarvis repo root."""
    try:
        completed = subprocess.run(
            ["git", "status", "--porcelain", "--branch"],
            cwd=str(state.ROOT_DIR),
            text=True,
            check=False,
            capture_output=True,
            timeout=10,
        )
    except FileNotFoundError:
        return False, "git command not found"
    except subprocess.TimeoutExpired:
        return False, "git status timed out"

    if completed.returncode != 0:
        return False, completed.stderr.strip() or "git status failed"
    return True, completed.stdout.strip() or "(clean)"


def _print_doctor() -> int:
    """Run local Jarvis health checks. No paid APIs are called."""
    print("Jarvis doctor")
    print("=============")

    ok, detail = _check_ollama_reachable()
    print(f"- Ollama (http://localhost:11434): {'OK' if ok else 'FAIL'} - {detail}")

    codex_path = _which("codex")
    print(f"- codex CLI: {'OK' if codex_path else 'MISSING'} - {codex_path or 'not on PATH'}")

    gemini_path = _which("gemini")
    print(
        f"- gemini CLI: {'OK' if gemini_path else 'MISSING'} - "
        f"{gemini_path or 'not on PATH'}"
    )

    api_key_present = bool(os.environ.get("GOOGLE_API_KEY"))
    print(
        "- GOOGLE_API_KEY: "
        + ("present (not used by doctor)" if api_key_present else "missing")
    )

    git_ok, git_detail = _git_status_short()
    print(f"- Jarvis git status: {'OK' if git_ok else 'FAIL'}")
    for line in git_detail.splitlines() or ["(clean)"]:
        print(f"    {line}")

    print("\nNote: doctor does not call paid APIs and does not contact Gemini or OpenAI.")
    return 0


def _create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Jarvis CLI for project state, context packets, and routing."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="Print _ai_state/CURRENT_STATE.md.")
    subparsers.add_parser("projects", help="Print parsed projects from PROJECTS.md.")
    subparsers.add_parser(
        "projects-detail",
        help="Print parsed project registry entries with path/status/purpose clearly.",
    )
    subparsers.add_parser(
        "doctor",
        help="Check local Jarvis dependencies (Ollama, Codex, Gemini CLI, env, git).",
    )
    subparsers.add_parser(
        "memory",
        help="Print the persistent memory context loaded from memory/.",
    )
    remember_parser = subparsers.add_parser(
        "remember",
        help="Append a timestamped note to memory/USER_NOTES.md.",
    )
    remember_parser.add_argument("note", help="Free-form text to remember.")

    context_parser = subparsers.add_parser(
        "context", help="Print a context packet with a placeholder objective."
    )
    context_parser.add_argument("project_name", help="Project name from PROJECTS.md.")

    task_parser = subparsers.add_parser(
        "task", help="Create a task, log it, and print a context packet."
    )
    task_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    task_parser.add_argument("objective", help="Written objective for this task.")

    packet_parser = subparsers.add_parser(
        "packet", help="Print a role-specific prompt packet."
    )
    packet_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    packet_parser.add_argument("objective", help="Written objective for this packet.")
    packet_parser.add_argument(
        "--agent",
        required=True,
        choices=sorted(state.AGENT_ROLE_GUIDANCE),
        help="Target agent role.",
    )

    route_parser = subparsers.add_parser(
        "route", help="Ask local Qwen to route an objective to the right agent."
    )
    route_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    route_parser.add_argument("objective", help="Written objective for this route.")
    route_parser.add_argument(
        "--show-prompt",
        action="store_true",
        help="Print the full routing prompt before sending it to Qwen.",
    )
    route_parser.add_argument(
        "--dry-run-agent",
        action="store_true",
        help=(
            "Route with Qwen and build the final agent prompt, but do not call "
            "Gemini or launch Codex."
        ),
    )
    route_parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=DEFAULT_GEMINI_TIMEOUT_SECONDS,
        help="Gemini API timeout in seconds. Defaults to 180.",
    )
    route_parser.add_argument(
        "--model",
        type=_gemini_model_argument,
        help=(
            "Override the Gemini model for Gemini execution or post-Codex review. "
            "Example: gemini-3.1-pro-preview."
        ),
    )
    review_group = route_parser.add_mutually_exclusive_group()
    review_group.add_argument(
        "--review-after-codex",
        dest="review_after_codex",
        action="store_true",
        default=None,
        help="Ask whether Gemini should review Codex changes after execution.",
    )
    review_group.add_argument(
        "--no-review-after-codex",
        dest="review_after_codex",
        action="store_false",
        help="Skip the post-Codex Gemini review prompt.",
    )

    review_parser = subparsers.add_parser(
        "review", help="Ask Gemini to review the current uncommitted project diff."
    )
    review_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    review_parser.add_argument("objective", help="Objective or review focus.")
    review_parser.add_argument(
        "--model",
        type=_gemini_model_argument,
        default=gemini.DEFAULT_MODEL,
        help="Gemini model for review. Defaults to gemini-2.5-flash.",
    )
    review_parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=DEFAULT_REVIEW_TIMEOUT_SECONDS,
        help="Gemini API timeout in seconds. Defaults to 300.",
    )

    return parser


def _build_final_agent_prompt(project_name: str, objective: str, route: dict) -> str:
    """Build the final prompt that would be sent to the selected agent."""
    if route["agent"] == "gemini":
        return (
            state.build_agent_execution_context(
                project_name,
                objective,
                "gemini",
                qwen_decision=route,
            )
            + "\n\n## Qwen Task Packet\n\n"
            + route["task_packet"]
        )
    return route["task_packet"]


def _print_agent_dry_run(agent_prompt: str, route: dict) -> None:
    """Print final agent prompt details without launching the agent."""
    includes_relevant_files = "## Relevant Project Files" in agent_prompt
    print("\n## Agent Dry Run")
    print(f"Selected agent: {route['agent']}")
    print(f"Selected model: {route['model']}")
    print(f"Fallback: {route['fallback_agent']} / {route['fallback_model']}")
    print(f"Approximate prompt character count: {len(agent_prompt)}")
    print(f"Relevant Project Files included: {includes_relevant_files}")
    print("\n## Final Agent Prompt")
    print(agent_prompt)
    print("## End Final Agent Prompt")


def _apply_explicit_agent_override(objective: str, route: dict) -> dict:
    """Respect explicit user requests to use a supported agent."""
    for agent in sorted(qwen.VALID_AGENTS):
        if re.search(rf"\buse\s+{re.escape(agent)}\b", objective, re.IGNORECASE):
            if route["agent"] == agent:
                return route
            overridden = dict(route)
            overridden["agent"] = agent
            overridden["model"] = model_registry.default_model_for_agent(agent)
            fallback_agent, fallback_model = model_registry.default_fallback_for_agent(
                agent
            )
            overridden["fallback_agent"] = fallback_agent
            overridden["fallback_model"] = fallback_model
            overridden["reason"] = (
                f"User explicitly requested {agent}; overriding Qwen route "
                f"from {route['agent']}. Original reason: {route['reason']}"
            )
            return overridden
    return route


def _effective_gemini_model(route: dict, model_override: str | None = None) -> str:
    """Return the Gemini model selected for execution."""
    if model_override and model_override.strip():
        return model_override.strip()
    if route.get("agent") == "gemini" and route.get("model"):
        return str(route["model"]).strip()
    return gemini.DEFAULT_MODEL


def _approval_prompt_for_agent(agent: str) -> str:
    """Return the execution approval prompt for the final selected agent."""
    normalized_agent = agent.strip().lower()
    if normalized_agent == "codex":
        return "Launch Codex? y/N"
    if normalized_agent == "gemini":
        return "Call Gemini API? y/N"
    if normalized_agent == "claude":
        return "Prepare Claude escalation packet? y/N"
    if normalized_agent == "qwen":
        return "Run Qwen state action? y/N"
    display_agent = normalized_agent.title() if normalized_agent else "selected agent"
    return f"Launch {display_agent}? y/N"


def _print_git_review_status(git_context: dict) -> None:
    """Print the collected target project git status after Codex execution."""
    print("\nPost-Codex project git status:")
    print(f"Project path: {git_context.get('project_path') or '(none)'}")
    if not git_context.get("is_git_project"):
        print(f"Git context unavailable: {git_context.get('error') or 'unknown error'}")
        return

    status = git_context.get("git_status_short") or "(clean)"
    diff_stat = git_context.get("git_diff_stat") or "(no diff)"
    print("\nGit status --short:")
    print(status)
    print("\nGit diff --stat:")
    print(diff_stat)
    if git_context.get("diff_truncated"):
        print(
            "\nNote: full diff was truncated for Gemini review "
            f"({git_context.get('original_diff_chars')} chars collected)."
        )
    if git_context.get("untracked_content_truncated"):
        print(
            "\nNote: untracked/new file contents were truncated for Gemini review "
            f"({git_context.get('original_untracked_content_chars')} chars collected)."
        )


def _build_gemini_diff_review_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    codex_output: str,
    git_context: dict,
) -> str:
    """Build the bounded Gemini review prompt for Codex changes."""
    qwen_decision = json.dumps(route, indent=2, sort_keys=True)
    truncation_note = (
        "The git diff was truncated before review because it exceeded the "
        f"configured cap. Original diff length: "
        f"{git_context.get('original_diff_chars')} characters."
        if git_context.get("diff_truncated")
        else "The git diff was not truncated."
    )
    return (
        "# Jarvis v0.7 Gemini Review After Codex Execution\n\n"
        "You are Gemini reviewing Codex's completed changes for Project Jarvis.\n"
        "Review only the supplied git diff against the original objective. Do not "
        "suggest unrelated refactors or broaden the scope. Identify correctness "
        "issues, objective mismatches, regressions, missing verification, and "
        "specific follow-up fixes if needed.\n\n"
        "Return a concise human-readable review first. Then end your response with "
        "one final fenced JSON block using this exact schema:\n\n"
        "```json\n"
        "{\n"
        '  "decision": "accept | revise | escalate | reject",\n'
        '  "risk_level": "low | medium | high",\n'
        '  "reason": "concise reason for the decision",\n'
        '  "required_changes": ["specific required change, or empty array"],\n'
        '  "recommended_next_action": "specific next action for Jarvis/user"\n'
        "}\n"
        "```\n\n"
        "Decision meanings:\n"
        "- accept: the diff satisfies the objective and only needs human visual check.\n"
        "- revise: Codex should make scoped follow-up changes before acceptance.\n"
        "- escalate: the issue requires Claude-level architecture/debugging review.\n"
        "- reject: the execution should stop; the user should inspect manually.\n\n"
        f"{state.load_memory_context()}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Project\n\n"
        f"- Name: {project_name.strip()}\n"
        f"- Path: {project_path.strip()}\n\n"
        "## Qwen Route Decision\n\n"
        f"```json\n{qwen_decision}\n```\n\n"
        "## Codex Output\n\n"
        f"{codex_output.strip() or 'Codex final output was unavailable.'}\n\n"
        "## Git Status --short\n\n"
        f"```text\n{git_context.get('git_status_short') or '(clean)'}\n```\n\n"
        "## Git Diff --stat\n\n"
        f"```text\n{git_context.get('git_diff_stat') or '(no diff)'}\n```\n\n"
        "## Diff Truncation\n\n"
        f"{truncation_note}\n\n"
        f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        "\n\n"
        "## Git Diff\n\n"
        f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```\n"
    )


def _parse_final_json_block(text: str) -> dict:
    """Parse the final fenced JSON object from a Gemini review."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if not blocks:
        raise ValueError("No fenced JSON object was found.")

    last_error = "No valid JSON object was found."
    for block in reversed(blocks):
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError as exc:
            last_error = f"Invalid JSON in fenced block: {exc}"
            continue
        if not isinstance(parsed, dict):
            last_error = "Final JSON block must contain an object."
            continue
        return parsed

    raise ValueError(last_error)


def _parse_gemini_review_decision(review_text: str) -> dict:
    """Validate and normalize Gemini's structured review decision."""
    decision = _parse_final_json_block(review_text)
    required_keys = {
        "decision",
        "risk_level",
        "reason",
        "required_changes",
        "recommended_next_action",
    }
    missing = sorted(required_keys - set(decision))
    if missing:
        raise ValueError(f"Decision JSON missing required keys: {', '.join(missing)}")

    normalized_decision = str(decision.get("decision", "")).strip().lower()
    risk_level = str(decision.get("risk_level", "")).strip().lower()
    if normalized_decision not in GEMINI_REVIEW_DECISIONS:
        raise ValueError(f"Unsupported review decision: {decision.get('decision')}")
    if risk_level not in GEMINI_REVIEW_RISK_LEVELS:
        raise ValueError(f"Unsupported review risk level: {decision.get('risk_level')}")

    reason = str(decision.get("reason", "")).strip()
    next_action = str(decision.get("recommended_next_action", "")).strip()
    required_changes = decision.get("required_changes")
    if not isinstance(required_changes, list):
        raise ValueError("required_changes must be a list.")

    clean_required_changes = [
        str(change).strip() for change in required_changes if str(change).strip()
    ]
    if not reason:
        raise ValueError("reason must be a non-empty string.")
    if not next_action:
        raise ValueError("recommended_next_action must be a non-empty string.")

    return {
        "decision": normalized_decision,
        "risk_level": risk_level,
        "reason": reason,
        "required_changes": clean_required_changes,
        "recommended_next_action": next_action,
    }


def _print_gemini_review_decision(decision: dict) -> None:
    """Print Gemini's structured review decision in a stable human format."""
    print("\nReview decision:")
    print(f"- Decision: {decision['decision']}")
    print(f"- Risk level: {decision['risk_level']}")
    print(f"- Reason: {decision['reason']}")
    print("- Required changes:")
    if decision["required_changes"]:
        for change in decision["required_changes"]:
            print(f"  - {change}")
    else:
        print("  - (none)")
    print(f"- Recommended next action: {decision['recommended_next_action']}")


def _build_codex_revision_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    decision: dict,
    git_context: dict,
) -> str:
    """Build a saved-only Codex prompt for a Gemini-requested revision."""
    required_changes = "\n".join(
        f"- {change}" for change in decision["required_changes"]
    ) or "- Gemini did not list specific required changes; inspect the review reason."
    decision_json = json.dumps(decision, indent=2, sort_keys=True)
    return (
        "# Jarvis v0.7 Codex Revision Prompt\n\n"
        "You are Codex CLI acting as the controlled coding worker for Project Jarvis.\n"
        "Gemini reviewed the current project changes and requested a scoped revision.\n"
        "Do not broaden the work beyond the original objective and required changes.\n\n"
        f"{state.load_memory_context()}\n\n"
        "## Target Project\n\n"
        f"- Project name: {project_name.strip()}\n"
        f"- Project path: {project_path.strip()}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Gemini Decision\n\n"
        f"```json\n{decision_json}\n```\n\n"
        "## Required Changes\n\n"
        f"{required_changes}\n\n"
        "## Current Git Status --short\n\n"
        f"```text\n{git_context.get('git_status_short') or '(clean)'}\n```\n\n"
        "## Current Git Diff --stat\n\n"
        f"```text\n{git_context.get('git_diff_stat') or '(no diff)'}\n```\n\n"
        f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        "\n\n"
        "## Current Git Diff\n\n"
        f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```\n\n"
        "## Revision Instructions\n\n"
        "- Make only the changes needed to satisfy Gemini's required changes.\n"
        "- Preserve unrelated behavior and existing user edits.\n"
        "- Do not install packages, commit, push, or call external APIs.\n"
        "- Verify with the project's existing lightweight checks when available.\n"
        "- Report files changed, verification, and final git status.\n"
    )


def _save_codex_revision_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    decision: dict,
    git_context: dict,
) -> Path:
    """Save a Codex revision prompt under _ai_state/runs/."""
    prompt = _build_codex_revision_prompt(
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        decision=decision,
        git_context=git_context,
    )
    run_filename = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-codex-revision-prompt.md"
    run_path = state.STATE_DIR / "runs" / run_filename
    state.append_text(str(run_path), prompt.rstrip() + "\n")
    return run_path


def _handle_gemini_review_decision(
    task_id: str,
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    output: str,
    git_context: dict,
) -> int:
    """Parse Gemini's decision and perform the v0.7 follow-up action."""
    try:
        decision = _parse_gemini_review_decision(output)
    except ValueError as exc:
        print(f"\nWarning: could not parse Gemini review decision JSON: {exc}")
        print("Raw Gemini review was saved; no automated follow-up action was taken.")
        state.append_agent_log(
            f"Route {task_id}: Gemini review decision parse failed: {exc}"
        )
        return 0

    _print_gemini_review_decision(decision)
    state.append_agent_log(
        f"Route {task_id}: Gemini review decision={decision['decision']} "
        f"risk={decision['risk_level']}."
    )

    if decision["decision"] == "accept":
        print("\nReview accepted. Ready for human visual check and commit.")
        return 0

    if decision["decision"] == "revise":
        approval = input("\nRevision required. Generate a Codex revision prompt? y/N ").strip().lower()
        if approval != "y":
            print("Codex revision prompt skipped.")
            state.append_agent_log(
                f"Route {task_id}: Codex revision prompt skipped by user."
            )
            return 0

        prompt_path = _save_codex_revision_prompt(
            project_name=project_name,
            project_path=project_path,
            objective=objective,
            decision=decision,
            git_context=git_context,
        )
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path
        print(f"Codex revision prompt saved: {display_prompt_path}")
        print("Codex was not launched automatically in v0.7.")
        state.append_agent_log(
            f"Route {task_id}: Codex revision prompt saved to "
            f"_ai_state/runs/{prompt_path.name}; awaiting manual launch."
        )
        return 0

    if decision["decision"] == "escalate":
        upstream_notes = (
            "Gemini requested escalation after reviewing the Codex diff.\n\n"
            "## Gemini Structured Decision\n\n"
            f"```json\n{json.dumps(decision, indent=2, sort_keys=True)}\n```\n\n"
            "## Gemini Raw Review\n\n"
            f"{output.strip()}\n\n"
            "## Reviewed Git Diff\n\n"
            f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```"
            "\n\n"
            f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        )
        escalation = claude.prepare_escalation(
            project_name=project_name,
            project_path=project_path,
            objective=objective,
            qwen_decision=route,
            upstream_notes=upstream_notes,
        )
        prompt_path = escalation["prompt_path"]
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path
        print("\nClaude escalation packet prepared (no automatic Claude execution).")
        print(f"Saved Claude prompt: {display_prompt_path}")
        print(f"Run manually: {escalation['launch_command']}")
        state.append_agent_log(
            f"Route {task_id}: Gemini requested escalation; Claude prompt saved to "
            f"_ai_state/runs/{prompt_path.name}."
        )
        return 0

    if decision["decision"] == "reject":
        print("\nReview rejected the execution. Stop and inspect the changes manually.")
        state.append_agent_log(
            f"Route {task_id}: Gemini rejected Codex execution; manual inspection required."
        )
        return 0

    return 0


def _maybe_review_codex_changes_with_gemini(
    task_id: str,
    project_name: str,
    objective: str,
    route: dict,
    project_path: str,
    codex_output: str,
    timeout: int,
    review_after_codex: bool | None,
    gemini_model: str,
) -> int:
    """Collect target diff and optionally ask Gemini to review Codex output."""
    git_context = state.collect_project_git_review_context(project_path)
    _print_git_review_status(git_context)

    if review_after_codex is False:
        state.append_agent_log(
            f"Route {task_id}: post-Codex Gemini review skipped by flag."
        )
        return 0

    approval = input("\nReview Codex changes with Gemini? y/N ").strip().lower()
    if approval != "y":
        print("Gemini review skipped.")
        state.append_agent_log(
            f"Route {task_id}: post-Codex Gemini review skipped by user."
        )
        return 0

    if not git_context.get("is_git_project"):
        print("Gemini review skipped because git context is unavailable.")
        state.append_agent_log(
            f"Route {task_id}: post-Codex Gemini review skipped; git context unavailable."
        )
        return 0

    review_prompt = _build_gemini_diff_review_prompt(
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        route=route,
        codex_output=codex_output,
        git_context=git_context,
    )

    try:
        print("Calling Gemini API for Codex diff review...")
        print(f"Model: {gemini_model}")
        print(f"Timeout seconds: {timeout}")
        output = gemini.run_gemini(review_prompt, model=gemini_model, timeout=timeout)
    except gemini.GeminiTimeoutError as exc:
        print(f"Gemini API timed out after {timeout} seconds.", file=sys.stderr)
        state.append_agent_log(
            f"Route {task_id}: post-Codex Gemini review timed out: {exc}"
        )
        return 1
    except gemini.GeminiError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        state.append_agent_log(
            f"Route {task_id}: post-Codex Gemini review failed: {exc}"
        )
        return 1

    run_filename = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-gemini-review.md"
    run_path = state.STATE_DIR / "runs" / run_filename
    state.append_text(str(run_path), output.rstrip() + "\n")
    state.append_agent_log(
        f"Route {task_id}: post-Codex Gemini review saved to "
        f"_ai_state/runs/{run_filename}."
    )

    print("\nGemini review:")
    print(output)
    return _handle_gemini_review_decision(
        task_id=task_id,
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        route=route,
        output=output,
        git_context=git_context,
    )


def _review_current_diff(
    project_name: str,
    objective: str,
    model: str = gemini.DEFAULT_MODEL,
    timeout: int = DEFAULT_REVIEW_TIMEOUT_SECONDS,
) -> int:
    """Review the current uncommitted project diff without launching Codex."""
    project = state.get_project(project_name)
    project_path = project.get("path", "").strip()
    git_context = state.collect_project_git_review_context(project_path)
    _print_git_review_status(git_context)

    untracked_contents = git_context.get("untracked_file_contents") or ""
    has_untracked_contents = "### " in untracked_contents
    print(
        "\nUntracked/new file contents: "
        + ("included" if has_untracked_contents else "none")
    )

    approval = input("\nReview current diff with Gemini? y/N ").strip().lower()
    if approval != "y":
        print("Gemini review skipped.")
        state.append_agent_log(
            f"Review for {project.get('name', project_name)} skipped by user."
        )
        return 0

    if not git_context.get("is_git_project"):
        print("Gemini review skipped because git context is unavailable.")
        state.append_agent_log(
            f"Review for {project.get('name', project_name)} skipped; "
            "git context unavailable."
        )
        return 0

    review_route = {
        "agent": "gemini",
        "model": model,
        "fallback_agent": "codex",
        "fallback_model": model_registry.default_model_for_agent("codex"),
        "risk_level": "medium",
        "reason": "Standalone review of the current uncommitted working tree diff.",
        "task_packet": objective.strip(),
    }
    review_prompt = _build_gemini_diff_review_prompt(
        project_name=project.get("name", project_name),
        project_path=project_path,
        objective=objective,
        route=review_route,
        codex_output="Standalone review command; no new Codex execution in this run.",
        git_context=git_context,
    )

    try:
        print("Calling Gemini API for current diff review...")
        print(f"Model: {model}")
        print(f"Timeout seconds: {timeout}")
        output = gemini.run_gemini(review_prompt, model=model, timeout=timeout)
    except gemini.GeminiTimeoutError as exc:
        print(f"Gemini API timed out after {timeout} seconds.", file=sys.stderr)
        state.append_agent_log(
            f"Review for {project.get('name', project_name)} timed out: {exc}"
        )
        return 1
    except gemini.GeminiError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        state.append_agent_log(
            f"Review for {project.get('name', project_name)} failed: {exc}"
        )
        return 1

    run_filename = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-gemini-review.md"
    run_path = state.STATE_DIR / "runs" / run_filename
    state.append_text(str(run_path), output.rstrip() + "\n")
    state.append_agent_log(
        f"Review for {project.get('name', project_name)} saved to "
        f"_ai_state/runs/{run_filename}."
    )

    print("\nGemini review:")
    print(output)
    review_id = f"review-{project.get('name', project_name)}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    return _handle_gemini_review_decision(
        task_id=review_id,
        project_name=project.get("name", project_name),
        project_path=project_path,
        objective=objective,
        route=review_route,
        output=output,
        git_context=git_context,
    )


def _launch_codex_after_gemini(
    task_id: str,
    project_name: str,
    objective: str,
    gemini_output: str,
    route: dict,
    timeout: int,
    review_after_codex: bool | None,
    gemini_model: str,
) -> int:
    """Ask for explicit approval, then hand Gemini output to Codex."""
    approval = input("\nLaunch Codex with Gemini output? y/N ").strip().lower()
    if approval != "y":
        print("Codex handoff skipped.")
        state.append_agent_log(
            f"Route {task_id}: Gemini-to-Codex handoff skipped by user."
        )
        return 0

    project = state.get_project(project_name)
    project_path = project.get("path", "").strip()
    codex_prompt = codex.build_gemini_handoff_prompt(
        project_name=project.get("name", project_name),
        project_path=project_path,
        objective=objective,
        gemini_output=gemini_output,
    )

    try:
        returncode = codex.launch(codex_prompt, cwd=project_path or None)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        state.append_agent_log(
            f"Route {task_id}: Gemini-to-Codex handoff failed: {exc}"
        )
        return 1

    state.append_agent_log(
        f"Route {task_id}: Gemini output handed to Codex; exited with code {returncode}."
    )
    review_returncode = _maybe_review_codex_changes_with_gemini(
        task_id=task_id,
        project_name=project.get("name", project_name),
        objective=objective,
        route=route,
        project_path=project_path,
        codex_output=codex.get_last_output(),
        timeout=timeout,
        review_after_codex=review_after_codex,
        gemini_model=gemini_model,
    )
    if review_returncode != 0:
        return review_returncode
    return returncode


def _route_task(
    project_name: str,
    objective: str,
    show_prompt: bool = False,
    dry_run_agent: bool = False,
    timeout: int = DEFAULT_GEMINI_TIMEOUT_SECONDS,
    review_after_codex: bool | None = None,
    model_override: str | None = None,
) -> int:
    """Run the Qwen-first routing workflow."""
    prompt = qwen.build_routing_prompt(project_name, objective)
    if show_prompt:
        print("## Routing Prompt Sent To Qwen")
        print(prompt)
        print("## End Routing Prompt")

    try:
        raw_output = qwen.call_qwen(prompt)
    except qwen.QwenError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        route = qwen.parse_route(raw_output)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("\nRaw Qwen output:")
        print(raw_output)
        state.append_agent_log(
            f"Route failed for {project_name}: Qwen returned invalid JSON."
        )
        return 1

    route = _apply_explicit_agent_override(objective, route)
    gemini_model = _effective_gemini_model(route, model_override)
    task_id = state.create_task(project_name, objective)
    state.append_agent_log(
        "Route "
        f"{task_id} for {project_name}: chose {route['agent']} "
        f"with model {route['model']} "
        f"(fallback {route['fallback_agent']} / {route['fallback_model']}; "
        f"{route['risk_level']} risk). Reason: {route['reason']}"
    )
    if model_override:
        state.append_agent_log(
            f"Route {task_id}: Gemini model override set to {gemini_model}."
        )

    print(f"Chosen agent: {route['agent']}")
    print(f"Chosen model: {route['model']}")
    print(f"Fallback: {route['fallback_agent']} / {route['fallback_model']}")
    if model_override:
        print(f"Gemini model override: {gemini_model}")
    print(f"Reason: {route['reason']}")
    print(f"Risk level: {route['risk_level']}")
    print("\nTask packet:")
    print(route["task_packet"])

    if dry_run_agent:
        agent_prompt = _build_final_agent_prompt(project_name, objective, route)
        _print_agent_dry_run(agent_prompt, route)
        state.append_agent_log(
            f"Route {task_id}: dry-run agent prompt built for {route['agent']}."
        )
        return 0

    if route["agent"] == "gemini":
        print(f"\nChosen Gemini model: {gemini_model}")
        approval = input(f"{_approval_prompt_for_agent(route['agent'])} ").strip().lower()
        if approval != "y":
            print("Gemini call skipped.")
            state.append_agent_log(f"Route {task_id}: Gemini call skipped by user.")
            return 0

        try:
            gemini_prompt = _build_final_agent_prompt(project_name, objective, route)
            print("Calling Gemini API...")
            print(f"Model: {gemini_model}")
            print(f"Timeout seconds: {timeout}")
            output = gemini.run_gemini(
                gemini_prompt, model=gemini_model, timeout=timeout
            )
        except gemini.GeminiTimeoutError as exc:
            print(f"Gemini API timed out after {timeout} seconds.", file=sys.stderr)
            state.append_agent_log(f"Route {task_id}: Gemini call timed out: {exc}")
            return 1
        except gemini.GeminiError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            state.append_agent_log(f"Route {task_id}: Gemini call failed: {exc}")
            return 1

        run_filename = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-gemini.md"
        run_path = state.STATE_DIR / "runs" / run_filename
        state.append_text(str(run_path), output + "\n")
        state.append_agent_log(
            f"Route {task_id}: Gemini output saved to _ai_state/runs/{run_filename}."
        )

        print("\nGemini output:")
        print(output)
        return _launch_codex_after_gemini(
            task_id,
            project_name,
            objective,
            output,
            route,
            timeout,
            review_after_codex,
            gemini_model,
        )

    if route["agent"] == "claude":
        project = state.get_project(project_name)
        project_path = project.get("path", "").strip()
        escalation = claude.prepare_escalation(
            project_name=project.get("name", project_name),
            project_path=project_path,
            objective=objective,
            qwen_decision=route,
        )
        prompt_path = escalation["prompt_path"]
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path

        print("\nClaude escalation prepared (no automatic execution).")
        print(f"Saved Claude prompt: {display_prompt_path}")
        print(f"Run manually: {escalation['launch_command']}")
        state.append_agent_log(
            f"Route {task_id}: Claude escalation prompt saved to "
            f"_ai_state/runs/{prompt_path.name}; awaiting manual launch."
        )
        return 0

    approval = input(f"\n{_approval_prompt_for_agent(route['agent'])} ").strip().lower()
    if approval != "y":
        print("Launch skipped.")
        state.append_agent_log(f"Route {task_id}: launch skipped by user.")
        return 0

    if route["agent"] != "codex":
        print(
            f"Launch for {route['agent']} is not implemented in Jarvis v0.4. "
            "Packet printed only."
        )
        state.append_agent_log(
            f"Route {task_id}: launch for {route['agent']} not implemented."
        )
        return 0

    project = state.get_project(project_name)
    project_path = project.get("path", "").strip()
    direct_codex_packet = (
        f"{state.load_memory_context()}\n\n## Qwen Task Packet\n\n"
        f"{route['task_packet']}"
    )

    try:
        returncode = codex.launch(direct_codex_packet, cwd=project_path or None)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        state.append_agent_log(f"Route {task_id}: Codex launch failed: {exc}")
        return 1

    state.append_agent_log(f"Route {task_id}: Codex prompt prepared for launch.")
    review_returncode = _maybe_review_codex_changes_with_gemini(
        task_id=task_id,
        project_name=project.get("name", project_name),
        objective=objective,
        route=route,
        project_path=project_path,
        codex_output=codex.get_last_output(),
        timeout=timeout,
        review_after_codex=review_after_codex,
        gemini_model=gemini_model,
    )
    if review_returncode != 0:
        return review_returncode
    return returncode


def main(argv: list[str] | None = None) -> int:
    """Run the Jarvis CLI."""
    parser = _create_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            print(state.load_text(str(state.CURRENT_STATE_PATH)).rstrip())
        elif args.command == "projects":
            _print_projects()
        elif args.command == "projects-detail":
            _print_projects_detail()
        elif args.command == "doctor":
            return _print_doctor()
        elif args.command == "memory":
            print(state.load_memory_context())
        elif args.command == "remember":
            try:
                timestamp = state.append_user_note(args.note)
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            display_path = state.USER_NOTES_PATH
            try:
                display_path = state.USER_NOTES_PATH.relative_to(state.ROOT_DIR)
            except ValueError:
                pass
            print(f"Remembered at {timestamp} -> {display_path}")
        elif args.command == "context":
            print(state.build_context_packet(args.project_name, PLACEHOLDER_OBJECTIVE))
        elif args.command == "task":
            task_id = state.create_task(args.project_name, args.objective)
            state.append_agent_log(
                f"Created task {task_id} for {args.project_name}: {args.objective}"
            )
            print(state.build_context_packet(args.project_name, args.objective))
        elif args.command == "packet":
            print(
                state.build_role_packet(args.project_name, args.objective, args.agent)
            )
        elif args.command == "route":
            return _route_task(
                args.project_name,
                args.objective,
                args.show_prompt,
                args.dry_run_agent,
                args.timeout,
                args.review_after_codex,
                args.model,
            )
        elif args.command == "review":
            return _review_current_diff(
                args.project_name,
                args.objective,
                args.model,
                args.timeout,
            )
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
