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

from core import lanes
from core import model_registry
from core import review
from core import shell
from core import state
from core import usage
from core.agents import claude, codex, gemini, qwen


PLACEHOLDER_OBJECTIVE = "Placeholder objective: prepare context for the next approved task."
DEFAULT_GEMINI_TIMEOUT_SECONDS = 180
DEFAULT_REVIEW_TIMEOUT_SECONDS = 300
NATURAL_ONE_SHOT_PROJECT = "jarvis"
CLI_COMMANDS = {
    "status",
    "projects",
    "projects-detail",
    "doctor",
    "memory",
    "usage",
    "remember",
    "context",
    "task",
    "packet",
    "lanes",
    "route",
    "shell",
    "review",
}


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
    usage_parser = subparsers.add_parser(
        "usage",
        help="Show or update model-family usage pressure.",
    )
    usage_parser.add_argument(
        "usage_args",
        nargs="*",
        metavar="ARGS",
        help="No args shows usage. Use: set <family> <status> or mode <mode>.",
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

    lanes_parser = subparsers.add_parser(
        "lanes",
        help="Plan parallel-safe manual agent lanes and write lane packets.",
    )
    lanes_subparsers = lanes_parser.add_subparsers(
        dest="lanes_command", required=True
    )
    lanes_plan_parser = lanes_subparsers.add_parser(
        "plan",
        help="Create Codex/Gemini/Claude packet lanes without launching agents.",
    )
    lanes_plan_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    lanes_plan_parser.add_argument("objective", help="Written objective to decompose.")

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
    route_parser.add_argument(
        "--auto-launch-claude",
        action="store_true",
        help=(
            "Future-safe escalation flag. Today Jarvis still prepares the "
            "Claude/Opus packet and prints the manual command instead of launching."
        ),
    )

    subparsers.add_parser(
        "shell",
        help=(
            "Open the interactive Jarvis shell. Accepts natural-language "
            "objectives, runs planner classification, and prepares planner "
            "packets without calling paid APIs."
        ),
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
    review_parser.add_argument(
        "--auto-launch-claude",
        action="store_true",
        help=(
            "Future-safe escalation flag. Today Jarvis still prepares the "
            "Claude/Opus packet and prints the manual command instead of launching."
        ),
    )

    return parser


def _normalize_argv(argv: list[str] | None) -> list[str]:
    """Map natural CLI input to the existing route command."""

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return ["shell"]

    first = args[0]
    if first in CLI_COMMANDS or first.startswith("-"):
        return args

    objective = " ".join(args).strip()
    if not objective:
        return ["shell"]
    return ["route", NATURAL_ONE_SHOT_PROJECT, objective]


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
    objective_without_quotes = re.sub(
        r"(['\"`])(?:\\.|(?!\1).)*\1",
        " ",
        objective,
    )
    for agent in sorted(qwen.VALID_AGENTS):
        if re.search(
            rf"\buse\s+{re.escape(agent)}\b",
            objective_without_quotes,
            re.IGNORECASE,
        ):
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
    auto_launch_claude: bool = False,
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

    review_prompt = review.build_gemini_diff_review_prompt(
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
    return review.handle_gemini_review_decision(
        task_id=task_id,
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        route=route,
        output=output,
        git_context=git_context,
        codex_output=codex_output,
        auto_launch_claude=auto_launch_claude,
    )


def _review_current_diff(
    project_name: str,
    objective: str,
    model: str = gemini.DEFAULT_MODEL,
    timeout: int = DEFAULT_REVIEW_TIMEOUT_SECONDS,
    auto_launch_claude: bool = False,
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
    review_prompt = review.build_gemini_diff_review_prompt(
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
    return review.handle_gemini_review_decision(
        task_id=review_id,
        project_name=project.get("name", project_name),
        project_path=project_path,
        objective=objective,
        route=review_route,
        output=output,
        git_context=git_context,
        codex_output="Standalone review command; no new Codex execution in this run.",
        auto_launch_claude=auto_launch_claude,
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
    auto_launch_claude: bool = False,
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
        auto_launch_claude=auto_launch_claude,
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
    auto_launch_claude: bool = False,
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
        route = qwen.parse_route(raw_output, objective=objective)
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
            auto_launch_claude,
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
        f"{state.load_memory_context()}\n\n"
        f"{state.load_project_memory_context(project_name)}\n\n"
        "## Qwen Task Packet\n\n"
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
        auto_launch_claude=auto_launch_claude,
    )
    if review_returncode != 0:
        return review_returncode
    return returncode


def main(argv: list[str] | None = None) -> int:
    """Run the Jarvis CLI."""
    parser = _create_parser()
    args = parser.parse_args(_normalize_argv(argv))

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
        elif args.command == "usage":
            if not args.usage_args:
                print(usage.format_usage_state())
            elif len(args.usage_args) == 1 and args.usage_args[0].lower() == "mode":
                print(f"Usage governor mode: {usage.governor_mode()}")
            elif len(args.usage_args) == 2 and args.usage_args[0].lower() == "mode":
                try:
                    current = usage.save_usage_mode(args.usage_args[1])
                except ValueError as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    return 1
                print(f"Usage governor mode updated: {usage.governor_mode(current)}")
                print(usage.format_usage_state(current))
            elif len(args.usage_args) == 3 and args.usage_args[0].lower() == "set":
                try:
                    current = usage.save_usage_state(
                        {args.usage_args[1]: args.usage_args[2]}
                    )
                except ValueError as exc:
                    print(f"Error: {exc}", file=sys.stderr)
                    return 1
                family = args.usage_args[1].lower()
                status = args.usage_args[2].lower()
                print(f"Usage updated: {family}={status}")
                print(usage.format_usage_state(current))
            else:
                print(
                    "Error: usage expects no args, `usage mode [advisory|conservation|disabled]`, or `usage set <family> <status>`.",
                    file=sys.stderr,
                )
                return 1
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
        elif args.command == "lanes":
            if args.lanes_command == "plan":
                plan = lanes.plan_lanes(
                    args.objective,
                    project_name=args.project_name,
                )
                packet_paths = lanes.write_lane_packets(plan)
                print(lanes.format_lane_plan(plan, packet_paths))
                print(
                    "\nJarvis only generated packets and command hints; "
                    "no agents were launched."
                )
            else:
                parser.error(f"Unknown lanes command: {args.lanes_command}")
        elif args.command == "route":
            return _route_task(
                args.project_name,
                args.objective,
                args.show_prompt,
                args.dry_run_agent,
                args.timeout,
                args.review_after_codex,
                args.model,
                args.auto_launch_claude,
            )
        elif args.command == "shell":
            return shell.run_shell()
        elif args.command == "review":
            return _review_current_diff(
                args.project_name,
                args.objective,
                args.model,
                args.timeout,
                args.auto_launch_claude,
            )
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
