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

from core import state
from core.agents import claude, codex, gemini, qwen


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

    approval = input("\nLaunch chosen agent? y/N ").strip().lower()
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
            )
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
