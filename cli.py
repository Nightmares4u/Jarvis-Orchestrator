"""Jarvis command-line interface."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime

from core import state
from core.agents import codex, gemini, qwen


PLACEHOLDER_OBJECTIVE = "Placeholder objective: prepare context for the next approved task."
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 180


def _positive_timeout(value: str) -> int:
    try:
        timeout = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--timeout must be an integer.") from exc
    if timeout <= 0:
        raise argparse.ArgumentTypeError("--timeout must be greater than 0.")
    return timeout


def _print_projects() -> None:
    projects = state.load_project_registry()
    if not projects:
        print("No projects found in _ai_state/PROJECTS.md.")
        return

    for project in projects.values():
        print(state.format_project(project))
        print()


def _create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Jarvis CLI for project state, context packets, and routing."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="Print _ai_state/CURRENT_STATE.md.")
    subparsers.add_parser("projects", help="Print parsed projects from PROJECTS.md.")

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
            overridden["reason"] = (
                f"User explicitly requested {agent}; overriding Qwen route "
                f"from {route['agent']}. Original reason: {route['reason']}"
            )
            return overridden
    return route


def _launch_codex_after_gemini(
    task_id: str,
    project_name: str,
    objective: str,
    gemini_output: str,
) -> int:
    """Ask for explicit approval, then hand Gemini output to Codex."""
    approval = input("\nPass Gemini output to Codex? y/N ").strip().lower()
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
    return returncode


def _route_task(
    project_name: str,
    objective: str,
    show_prompt: bool = False,
    dry_run_agent: bool = False,
    timeout: int = DEFAULT_GEMINI_TIMEOUT_SECONDS,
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
    task_id = state.create_task(project_name, objective)
    state.append_agent_log(
        "Route "
        f"{task_id} for {project_name}: chose {route['agent']} "
        f"({route['risk_level']} risk). Reason: {route['reason']}"
    )

    print(f"Chosen agent: {route['agent']}")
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
        print(f"\nChosen Gemini model: {DEFAULT_GEMINI_MODEL}")
        approval = input("Call Gemini API? y/N ").strip().lower()
        if approval != "y":
            print("Gemini call skipped.")
            state.append_agent_log(f"Route {task_id}: Gemini call skipped by user.")
            return 0

        try:
            gemini_prompt = _build_final_agent_prompt(project_name, objective, route)
            print("Calling Gemini API...")
            print(f"Model: {DEFAULT_GEMINI_MODEL}")
            print(f"Timeout seconds: {timeout}")
            output = gemini.run_gemini(
                gemini_prompt, model=DEFAULT_GEMINI_MODEL, timeout=timeout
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
        return _launch_codex_after_gemini(task_id, project_name, objective, output)

    approval = input("\nLaunch chosen agent? y/N ").strip().lower()
    if approval != "y":
        print("Launch skipped.")
        state.append_agent_log(f"Route {task_id}: launch skipped by user.")
        return 0

    if route["agent"] != "codex":
        print(
            f"Launch for {route['agent']} is not implemented in Jarvis v0.3. "
            "Packet printed only."
        )
        state.append_agent_log(
            f"Route {task_id}: launch for {route['agent']} not implemented."
        )
        return 0

    project = state.get_project(project_name)
    project_path = project.get("path", "").strip()

    try:
        returncode = codex.launch(route["task_packet"], cwd=project_path or None)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        state.append_agent_log(f"Route {task_id}: Codex launch failed: {exc}")
        return 1

    state.append_agent_log(f"Route {task_id}: Codex prompt prepared for launch.")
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
            )
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
