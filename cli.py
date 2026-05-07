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

from core import charter
from core import lane_session
from core import lanes
from core import local_intents
from core import model_registry
from core import planner
from core import review
from core import self_build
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
    "charter",
    "lanes",
    "route",
    "shell",
    "review",
    "review-commit",
    "self-build",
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
    lanes_show_parser = lanes_subparsers.add_parser(
        "show",
        help="Show lane sessions, or details for one session.",
    )
    lanes_show_parser.add_argument("session", nargs="?", help="Lane session id.")
    lanes_status_parser = lanes_subparsers.add_parser(
        "status",
        help="Show compact status for one lane session.",
    )
    lanes_status_parser.add_argument("session", help="Lane session id.")
    lanes_run_parser = lanes_subparsers.add_parser(
        "run",
        help="Mark the next lane for an agent as running and print its manual command hint.",
    )
    lanes_run_parser.add_argument(
        "agent",
        choices=("codex", "gemini", "claude"),
        help="Agent lane to prepare.",
    )
    lanes_run_parser.add_argument("session", help="Lane session id.")

    charter_parser = subparsers.add_parser(
        "charter",
        help="Create and manage local project charter files.",
    )
    charter_subparsers = charter_parser.add_subparsers(
        dest="charter_command", required=True
    )
    charter_init_parser = charter_subparsers.add_parser(
        "init",
        help="Create missing charter files for a project.",
    )
    charter_init_parser.add_argument("project_name", help="Project name.")
    charter_status_parser = charter_subparsers.add_parser(
        "status",
        help="Show charter status for a project.",
    )
    charter_status_parser.add_argument("project_name", help="Project name.")
    charter_review_parser = charter_subparsers.add_parser(
        "review",
        help="Mark a project charter as under_review.",
    )
    charter_review_parser.add_argument("project_name", help="Project name.")
    charter_approve_parser = charter_subparsers.add_parser(
        "approve",
        help="Mark a project charter as approved.",
    )
    charter_approve_parser.add_argument("project_name", help="Project name.")
    charter_start_parser = charter_subparsers.add_parser(
        "start",
        help="Mark a project charter as implementation_started.",
    )
    charter_start_parser.add_argument("project_name", help="Project name.")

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
    route_parser.add_argument(
        "--auto-launch-codex-revision",
        action="store_true",
        help=(
            "After a revise review decision and approved revision prompt generation, "
            "launch Codex with the generated revision prompt. Does not commit or push."
        ),
    )
    route_parser.add_argument(
        "--allow-flash",
        action="store_true",
        help=(
            "Bypass the premium-model floor and accept Qwen's original choice "
            "even on M2/M3/H1/H2/H3 objectives. Use sparingly."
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
        "review", help="Ask Gemini to review a working-tree, commit, or range diff."
    )
    review_parser.add_argument("project_name", help="Project name from PROJECTS.md.")
    review_parser.add_argument("objective", help="Objective or review focus.")
    review_parser.add_argument(
        "--model",
        type=_gemini_model_argument,
        default=None,
        help="Gemini model for review. Defaults to dynamic policy.",
    )
    review_parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=DEFAULT_REVIEW_TIMEOUT_SECONDS,
        help="Gemini API timeout in seconds. Defaults to 300.",
    )
    review_source_group = review_parser.add_mutually_exclusive_group()
    review_source_group.add_argument(
        "--commit",
        help="Review one committed diff using git show <commit>.",
    )
    review_source_group.add_argument(
        "--range",
        dest="revision_range",
        help="Review a committed range using git diff <range>, for example HEAD~1..HEAD.",
    )
    review_parser.add_argument(
        "--auto-launch-claude",
        action="store_true",
        help=(
            "Future-safe escalation flag. Today Jarvis still prepares the "
            "Claude/Opus packet and prints the manual command instead of launching."
        ),
    )
    review_parser.add_argument(
        "--auto-launch-codex-revision",
        action="store_true",
        help=(
            "After a revise review decision and approved revision prompt generation, "
            "launch Codex with the generated revision prompt. Does not commit or push."
        ),
    )

    review_commit_parser = subparsers.add_parser(
        "review-commit",
        help="Shortcut for reviewing a committed Jarvis diff with Gemini.",
    )
    review_commit_parser.add_argument("commit", help="Commit to review, for example HEAD.")
    review_commit_parser.add_argument(
        "objective",
        nargs="?",
        default="Review the committed bugfix diff.",
        help="Optional review focus.",
    )
    review_commit_parser.add_argument(
        "--project",
        default=NATURAL_ONE_SHOT_PROJECT,
        help="Project name from PROJECTS.md. Defaults to jarvis.",
    )
    review_commit_parser.add_argument(
        "--model",
        type=_gemini_model_argument,
        default=None,
        help="Gemini model for review. Defaults to dynamic policy.",
    )
    review_commit_parser.add_argument(
        "--timeout",
        type=_positive_timeout,
        default=DEFAULT_REVIEW_TIMEOUT_SECONDS,
        help="Gemini API timeout in seconds. Defaults to 300.",
    )
    review_commit_parser.add_argument(
        "--auto-launch-claude",
        action="store_true",
        help=(
            "Future-safe escalation flag. Today Jarvis still prepares the "
            "Claude/Opus packet and prints the manual command instead of launching."
        ),
    )
    review_commit_parser.add_argument(
        "--auto-launch-codex-revision",
        action="store_true",
        help=(
            "After a revise review decision and approved revision prompt generation, "
            "launch Codex with the generated revision prompt. Does not commit or push."
        ),
    )

    self_build_parser = subparsers.add_parser(
        "self-build",
        help="Run one bounded Jarvis self-build loop without committing or pushing.",
    )
    self_build_parser.add_argument("objective", help="Self-build improvement objective.")
    self_build_parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Allow self-build to start when the working tree is already dirty.",
    )
    self_build_parser.add_argument(
        "--codex-timeout",
        type=_positive_timeout,
        default=900,
        help="Codex exec timeout in seconds. Defaults to 900.",
    )
    self_build_parser.add_argument(
        "--test-timeout",
        type=_positive_timeout,
        default=300,
        help="unittest timeout in seconds. Defaults to 300.",
    )
    self_build_parser.add_argument(
        "--review-timeout",
        type=_positive_timeout,
        default=DEFAULT_REVIEW_TIMEOUT_SECONDS,
        help="Gemini review timeout in seconds. Defaults to 300.",
    )

    return parser


def _normalize_argv(argv: list[str] | None) -> list[str]:
    """Map natural CLI input to local commands or the existing route command."""

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return ["shell"]

    first = args[0]
    if first in CLI_COMMANDS or first.startswith("-"):
        return args

    objective = " ".join(args).strip()
    if not objective:
        return ["shell"]
    intent = local_intents.parse_local_intent(objective)
    if intent is not None:
        return intent.to_argv()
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


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(state.ROOT_DIR))
    except ValueError:
        return str(path)


def _print_charter_summary(summary: charter.CharterSummary) -> None:
    print(f"Project charter: {summary.project_name}")
    print(f"Status: {summary.status}")
    print(f"Directory: {_display_path(summary.project_dir)}")
    print("Files:")
    for path in summary.files:
        print(f"  - {_display_path(path)}")


def _handle_charter_command(args: argparse.Namespace) -> int:
    if args.charter_command == "init":
        summary = charter.ensure_project_charter(args.project_name)
        _print_charter_summary(summary)
        return 0
    if args.charter_command == "status":
        summary = charter.ensure_project_charter(args.project_name)
        _print_charter_summary(summary)
        return 0
    if args.charter_command == "review":
        summary = charter.set_status(args.project_name, charter.STATUS_UNDER_REVIEW)
        _print_charter_summary(summary)
        return 0
    if args.charter_command == "approve":
        summary = charter.set_status(args.project_name, charter.STATUS_APPROVED)
        _print_charter_summary(summary)
        return 0
    if args.charter_command == "start":
        summary = charter.set_status(
            args.project_name,
            charter.STATUS_IMPLEMENTATION_STARTED,
        )
        _print_charter_summary(summary)
        return 0
    raise ValueError(f"Unknown charter command: {args.charter_command}")


def _handle_lanes_plan(project_name: str, objective: str) -> int:
    plan = lanes.plan_lanes(
        objective,
        project_name=project_name,
    )
    charter_required = charter.requires_approved_charter(
        objective,
        project_name=project_name,
    )
    charter_status = charter.get_status(project_name)
    if charter_required:
        charter.ensure_project_charter(project_name)

    packet_paths = lanes.write_lane_packets(plan)
    session = lane_session.create_session(
        plan,
        packet_paths,
        charter_required=charter_required,
        charter_status=charter_status,
    )
    print(lanes.format_lane_plan(plan, packet_paths))
    print(f"\nLane session saved: {session.session_id}")
    print(f"Manifest: {_display_path(lane_session.session_path(session.session_id))}")
    if charter_required and charter_status not in charter.APPROVED_OR_LATER:
        print(f"Implementation gate: {charter.block_reason(project_name, charter_status)}")
    print(
        "\nJarvis only generated packets, a session manifest, and command hints; "
        "no agents were launched."
    )
    return 0


def _handle_lanes_show(session_id: str | None) -> int:
    if not session_id:
        sessions = lane_session.list_sessions()
        if not sessions:
            print("No lane sessions found.")
            return 0
        print("Lane sessions:")
        for session in sessions:
            print(
                f"  - {session.session_id} "
                f"[{session.status}] project={session.project_name} "
                f"updated={session.updated_at}"
            )
        return 0
    session = lane_session.load_session(session_id)
    print(lane_session.format_session(session))
    return 0


def _handle_lanes_status(session_id: str) -> int:
    session = lane_session.load_session(session_id)
    print(lane_session.format_status(session))
    return 0


def _handle_lanes_run(agent: str, session_id: str) -> int:
    session = lane_session.load_session(session_id)
    if session.charter_required:
        current_status = charter.get_status(session.project_name)
        if current_status != session.charter_status:
            session.charter_status = current_status
            lane_session.save_session(session)
    lane = lane_session.next_ready_lane_for_agent(session, agent)
    if lane is None:
        print(f"No pending unblocked {agent} lane found for session {session_id}.")
        print(lane_session.format_status(session))
        return 1

    if (
        session.charter_required
        and lane.can_edit_files
        and lane.agent == "codex"
        and session.charter_status not in charter.APPROVED_OR_LATER
    ):
        print(charter.block_reason(session.project_name, session.charter_status))
        print(f"Blocked lane: {lane.lane_id}")
        print(f"Packet: {lane.packet_path}")
        return 1

    lane_session.mark_lane_running(session, lane.lane_id)
    print(f"Lane marked running: {lane.lane_id}")
    print(f"Agent: {lane.agent}")
    print(f"Packet: {lane.packet_path}")
    print(f"Run manually: {lane.run_command_hint}")
    print("Jarvis did not launch the agent.")
    return 0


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

    print(f"Review diff source: {git_context.get('review_diff_source') or 'working tree'}")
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
    auto_launch_codex_revision: bool = False,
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
        auto_launch_codex_revision=auto_launch_codex_revision,
    )



def _resolve_review_model(git_context: dict, requested_model: str | None) -> str:
    if requested_model:
        return requested_model
    
    from core import review, model_registry
    changed_files = review.changed_files_from_git_context(git_context)
    
    high_risk_triggers = {
        "cli.py",
        "core/agents/qwen.py",
        "core/agents/gemini.py",
        "core/agents/codex.py",
        "core/agents/claude.py",
        "core/planner.py",
        "core/model_registry.py",
        "core/review.py",
        "core/state.py",
        "core/shell.py",
        "core/local_intents.py",
        "core/lane_session.py",
        "core/charter.py"
    }
    
    is_high_risk = any(f in high_risk_triggers for f in changed_files)
    is_docs_only = bool(changed_files) and all(f.endswith(".md") or f.endswith(".txt") for f in changed_files)
    
    if is_high_risk:
        if model_registry.is_executable_model_for_agent("gemini", "gemini-3.1-pro-preview"):
            return "gemini-3.1-pro-preview"
        return "gemini-3.1-pro"
    
    if is_docs_only:
        for candidate in (
            "gemini-3-flash",
            "gemini-3.1-flash",
            "gemini-3.0-flash",
            "gemini-3",
            "gemini-3.1-pro",
            "gemini-3.1-pro-preview",
        ):
            if model_registry.is_executable_model_for_agent("gemini", candidate):
                return candidate
        return "gemini-2.5-flash"
    
    return "gemini-3.1-pro"

def _review_current_diff(
    project_name: str,
    objective: str,
    model: str | None = None,
    timeout: int = DEFAULT_REVIEW_TIMEOUT_SECONDS,
    auto_launch_claude: bool = False,
    commit: str | None = None,
    revision_range: str | None = None,
    auto_launch_codex_revision: bool = False,
) -> int:
    """Review a project diff without launching Codex first."""
    project = state.get_project(project_name)
    project_path = project.get("path", "").strip()
    if commit:
        git_context = state.collect_project_git_commit_review_context(project_path, commit)
    elif revision_range:
        git_context = state.collect_project_git_range_review_context(
            project_path, revision_range
        )
    else:
        git_context = state.collect_project_git_review_context(project_path)
    _print_git_review_status(git_context)

    untracked_contents = git_context.get("untracked_file_contents") or ""
    has_untracked_contents = "### " in untracked_contents
    print(
        "\nUntracked/new file contents: "
        + ("included" if has_untracked_contents else "none")
    )

    diff_source = git_context.get("review_diff_source") or "current diff"
    approval = input(f"\nReview {diff_source} with Gemini? y/N ").strip().lower()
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

    resolved_model = _resolve_review_model(git_context, model)
    review_route = {
        "agent": "gemini",
        "model": resolved_model,
        "fallback_agent": "codex",
        "fallback_model": model_registry.default_model_for_agent("codex"),
        "risk_level": "medium",
        "reason": f"Standalone review of {diff_source}.",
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
        print(f"Calling Gemini API for {diff_source} review...")
        print(f"Model: {resolved_model}")
        print(f"Timeout seconds: {timeout}")
        output = gemini.run_gemini(review_prompt, model=resolved_model, timeout=timeout)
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
        auto_launch_codex_revision=auto_launch_codex_revision,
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
    auto_launch_codex_revision: bool = False,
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
        auto_launch_codex_revision=auto_launch_codex_revision,
    )
    if review_returncode != 0:
        return review_returncode
    return returncode


def _apply_premium_floor(
    objective: str,
    route: dict,
    *,
    allow_flash: bool = False,
) -> tuple[dict, planner.PremiumFloorResult]:
    """Coerce a Qwen route to satisfy the premium model floor for high-impact work."""

    impact_level = planner.classify_impact(objective)
    decision = planner.decide(objective)
    floor = planner.enforce_premium_floor(
        impact_level,
        route.get("agent", ""),
        route.get("model", ""),
        route.get(
            "effort",
            model_registry.default_effort_for_agent(route.get("agent", "")),
        ),
        domain_tags=decision.domain_tags,
        allow_flash=allow_flash,
    )
    if not floor.coerced:
        return route, floor

    coerced = dict(route)
    coerced["agent"] = floor.agent
    coerced["model"] = floor.model
    coerced["reason"] = (
        f"{floor.reason} Original Qwen reason: {route.get('reason', '').strip()}"
    ).strip()
    fallback_agent, fallback_model = model_registry.default_fallback_for_agent(
        floor.agent
    )
    coerced["fallback_agent"] = fallback_agent
    coerced["fallback_model"] = fallback_model
    return coerced, floor


def _emit_premium_floor_packet(
    project_name: str,
    objective: str,
    route: dict,
    floor: planner.PremiumFloorResult,
    task_id: str,
) -> int:
    """Save a planner packet for a packet-only premium model and exit cleanly."""

    impact_level = planner.classify_impact(objective)
    decision = planner.decide(objective, project_name=project_name)
    coerced_decision = planner.PlannerDecision(
        planner_needed=True,
        planner_family=floor.agent,
        reasoning_effort=floor.effort,
        reason=floor.reason,
        execution_agent_recommendation=floor.agent,
        review_agent_recommendation=decision.review_agent_recommendation,
        confidence=decision.confidence,
        triggers=decision.triggers,
        impact_level=impact_level,
        domain_tags=decision.domain_tags,
        task_complexity=decision.task_complexity,
        prompt_quality=decision.prompt_quality,
        scope_size=decision.scope_size,
        expected_agent_loops=decision.expected_agent_loops,
        expected_usage=decision.expected_usage,
        planner_model=floor.model,
        planner_effort=floor.effort,
        executor_agent=floor.agent,
        executor_model=floor.model,
        executor_effort=floor.effort,
        reviewer_agent=decision.reviewer_agent,
        reviewer_model=decision.reviewer_model,
        escalation_policy=(
            "Premium floor packet only. Do not auto-launch the planner. "
            "Review the packet, then send it to the chosen frontier model manually."
        ),
        conservation_notes=decision.conservation_notes,
    )
    packet_text = planner.build_packet(
        objective,
        coerced_decision,
        project_name=project_name,
    )
    packet_path = planner.write_packet(packet_text)
    try:
        display_path = packet_path.relative_to(state.ROOT_DIR)
    except ValueError:
        display_path = packet_path

    print(
        "\nPremium floor enforced: this objective requires a manual planner packet."
    )
    print(f"Impact level: {impact_level}")
    print(f"Planner: {floor.agent}/{floor.model} effort={floor.effort}")
    if floor.original_agent:
        print(
            f"Original Qwen choice: {floor.original_agent}/{floor.original_model} "
            f"(coerced upward)"
        )
    print(f"Packet saved: {display_path}")
    print("Jarvis did not call any frontier model. Review the packet, then "
          "launch the planner manually if you approve the spend.")
    state.append_agent_log(
        f"Route {task_id}: premium floor produced manual packet "
        f"{display_path} for {floor.agent}/{floor.model} {floor.effort}."
    )
    return 0


def _route_task(
    project_name: str,
    objective: str,
    show_prompt: bool = False,
    dry_run_agent: bool = False,
    timeout: int = DEFAULT_GEMINI_TIMEOUT_SECONDS,
    review_after_codex: bool | None = None,
    model_override: str | None = None,
    auto_launch_claude: bool = False,
    auto_launch_codex_revision: bool = False,
    allow_flash: bool = False,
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
    route, floor = _apply_premium_floor(objective, route, allow_flash=allow_flash)
    gemini_model = _effective_gemini_model(route, model_override)
    task_id = state.create_task(project_name, objective)
    state.append_agent_log(
        "Route "
        f"{task_id} for {project_name}: chose {route['agent']} "
        f"with model {route['model']} "
        f"(fallback {route['fallback_agent']} / {route['fallback_model']}; "
        f"{route['risk_level']} risk). Reason: {route['reason']}"
    )
    if floor.coerced:
        state.append_agent_log(
            f"Route {task_id}: premium floor coerced "
            f"{floor.original_agent}/{floor.original_model} -> "
            f"{floor.agent}/{floor.model} {floor.effort}."
        )
    if model_override:
        state.append_agent_log(
            f"Route {task_id}: Gemini model override set to {gemini_model}."
        )

    print(f"Chosen agent: {route['agent']}")
    print(f"Chosen model: {route['model']}")
    print(f"Fallback: {route['fallback_agent']} / {route['fallback_model']}")
    if floor.coerced:
        print(
            f"Premium floor: coerced from "
            f"{floor.original_agent}/{floor.original_model} to "
            f"{floor.agent}/{floor.model} effort={floor.effort}."
        )
    if model_override:
        print(f"Gemini model override: {gemini_model}")
    print(f"Reason: {route['reason']}")
    print(f"Risk level: {route['risk_level']}")
    print("\nTask packet:")
    print(route["task_packet"])

    if floor.coerced and floor.executable_kind == model_registry.EXECUTABLE_KIND_PACKET:
        return _emit_premium_floor_packet(
            project_name, objective, route, floor, task_id
        )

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
            auto_launch_codex_revision,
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
        auto_launch_codex_revision=auto_launch_codex_revision,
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
        elif args.command == "charter":
            return _handle_charter_command(args)
        elif args.command == "lanes":
            if args.lanes_command == "plan":
                return _handle_lanes_plan(args.project_name, args.objective)
            if args.lanes_command == "show":
                return _handle_lanes_show(args.session)
            if args.lanes_command == "status":
                return _handle_lanes_status(args.session)
            if args.lanes_command == "run":
                return _handle_lanes_run(args.agent, args.session)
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
                args.auto_launch_codex_revision,
                args.allow_flash,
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
                args.commit,
                args.revision_range,
                args.auto_launch_codex_revision,
            )
        elif args.command == "review-commit":
            return _review_current_diff(
                args.project,
                args.objective,
                args.model,
                args.timeout,
                args.auto_launch_claude,
                args.commit,
                None,
                args.auto_launch_codex_revision,
            )
        elif args.command == "self-build":
            try:
                result = self_build.run_self_build(
                    args.objective,
                    allow_dirty=args.allow_dirty,
                    codex_timeout=args.codex_timeout,
                    test_timeout=args.test_timeout,
                    review_timeout=args.review_timeout,
                )
            except self_build.SelfBuildSafetyError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                print(f"Current branch: {exc.safety.branch}")
                print("Git status:")
                print(exc.safety.status)
                return 1
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            print(self_build.format_cli_summary(result))
            return 0
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
