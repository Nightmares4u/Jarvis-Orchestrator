"""Interactive Jarvis shell.

A minimal local-first REPL that classifies natural-language objectives,
decides whether a frontier planner is needed, and either prepares a planner
packet or recommends the existing route command. The shell never calls paid
APIs on its own; existing CLI commands remain the surface for execution.
"""

from __future__ import annotations

import shlex
import sys
from dataclasses import dataclass
from typing import IO

from core import planner
from core import state


PROMPT = "jarvis> "
BANNER = (
    "Jarvis interactive shell (v1.0-alpha.3 foundation).\n"
    "Type 'help' for commands. Type 'exit' or 'quit' to leave."
)
HELP_TEXT = (
    "Commands:\n"
    "  help                 Show this help.\n"
    "  status               Print _ai_state/CURRENT_STATE.md.\n"
    "  use <project>        Set the active project for this session.\n"
    "  start <project> project\n"
    "                       Bootstrap a project session and show its memory.\n"
    "  project              Show the active project.\n"
    "  route <objective>    Show the equivalent `python3 cli.py route` command.\n"
    "  plan <objective>     Run planner classification and prepare a packet.\n"
    "  plan <<              Enter/paste a multi-line objective; end with '.'.\n"
    "  route <<             Enter/paste a multi-line objective; end with '.'.\n"
    "  <bare objective>     Same as 'plan <objective>'.\n"
    "  exit | quit          Leave the shell.\n"
)


@dataclass
class ParsedCommand:
    """A parsed shell input."""

    name: str
    argument: str = ""


SHELL_KEYWORDS = {
    "help",
    "status",
    "exit",
    "quit",
    "use",
    "start",
    "project",
    "route",
    "plan",
}
DEFAULT_MULTILINE_MARKER = "."
FALLBACK_MULTILINE_MARKERS = {"EOF", "END"}


def parse_command(line: str) -> ParsedCommand | None:
    """Parse a single shell input line into a command."""

    stripped = line.strip()
    if not stripped:
        return None

    head, _, tail = stripped.partition(" ")
    head_lower = head.lower()
    if head_lower in SHELL_KEYWORDS:
        return ParsedCommand(name=head_lower, argument=tail.strip())
    return ParsedCommand(name="objective", argument=stripped)


def _print(stdout: IO[str], message: str = "") -> None:
    print(message, file=stdout, flush=True)


def _format_route_command(project: str, objective: str) -> str:
    project_token = project or "<project>"
    return (
        f"python3 cli.py route {shlex.quote(project_token)} "
        f"{shlex.quote(objective)} --review-after-codex"
    )


def _handle_plan(
    objective: str,
    *,
    project_name: str,
    stdout: IO[str],
) -> None:
    if not objective:
        _print(stdout, "Error: plan requires an objective.")
        return

    decision = planner.decide(objective, project_name=project_name)
    _print(stdout, "Planner decision:")
    _print(stdout, f"  planner_needed: {decision.planner_needed}")
    _print(stdout, f"  planner_family: {decision.planner_family}")
    _print(stdout, f"  reasoning_effort: {decision.reasoning_effort}")
    _print(stdout, f"  execution: {decision.execution_agent_recommendation}")
    _print(stdout, f"  review: {decision.review_agent_recommendation}")
    _print(stdout, f"  confidence: {decision.confidence}")
    triggers = ", ".join(decision.triggers) if decision.triggers else "(none)"
    _print(stdout, f"  triggers: {triggers}")
    _print(stdout, f"  reason: {decision.reason}")

    if not decision.planner_needed:
        _print(
            stdout,
            "\nNo frontier planner needed. Suggested next step:\n  "
            + _format_route_command(project_name, objective),
        )
        return

    packet_text = planner.build_packet(
        objective,
        decision,
        project_name=project_name,
    )
    target = planner.write_packet(packet_text)
    try:
        relative = target.relative_to(state.ROOT_DIR)
    except ValueError:
        relative = target
    _print(stdout, f"\nPlanner packet prepared: {relative}")
    _print(
        stdout,
        f"Review the packet, then send it to {decision.planner_family} manually "
        "if you approve the spend. Jarvis will not call frontier models on its own.",
    )


def _handle_route(
    objective: str,
    *,
    project_name: str,
    stdout: IO[str],
) -> None:
    if not objective:
        _print(stdout, "Error: route requires an objective.")
        return
    if not project_name:
        _print(
            stdout,
            "No active project. Run `use <project>` first or run the route "
            "command directly with a project name.",
        )
    _print(
        stdout,
        "Run this command to execute through the existing route pipeline:\n  "
        + _format_route_command(project_name, objective),
    )


def _project_name_from_start_argument(argument: str) -> str:
    normalized = argument.strip()
    normalized = normalized.removeprefix("the ").strip()
    if normalized.lower().endswith(" project"):
        normalized = normalized[:-len(" project")].strip()
    return normalized


def _multiline_marker(argument: str) -> str | None:
    stripped = argument.strip()
    if stripped == "":
        return DEFAULT_MULTILINE_MARKER
    if not stripped.startswith("<<"):
        return None
    marker = stripped[2:].strip()
    return marker or DEFAULT_MULTILINE_MARKER


def _read_multiline_argument(
    *,
    command_name: str,
    marker: str,
    stdin: IO[str],
    stdout: IO[str],
) -> str:
    _print(
        stdout,
        f"Enter {command_name} objective. Finish with a line containing only "
        f"{marker!r}.",
    )
    lines: list[str] = []
    terminators = {marker, *FALLBACK_MULTILINE_MARKERS}

    while True:
        print("... ", end="", file=stdout, flush=True)
        line = stdin.readline()
        if not line:
            break
        value = line.rstrip("\n").rstrip("\r")
        if value.strip() in terminators:
            break
        lines.append(value)

    return "\n".join(lines).strip()


def run_shell(
    *,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
) -> int:
    """Run the interactive Jarvis shell. Returns exit code."""

    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout

    _print(stdout, BANNER)

    active_project = ""

    while True:
        try:
            print(PROMPT, end="", file=stdout, flush=True)
            line = stdin.readline()
        except KeyboardInterrupt:
            _print(stdout, "")
            continue

        if not line:
            _print(stdout, "")
            return 0

        command = parse_command(line)
        if command is None:
            continue

        if command.name in {"exit", "quit"}:
            _print(stdout, "Goodbye.")
            return 0
        if command.name == "help":
            _print(stdout, HELP_TEXT)
            continue
        if command.name == "status":
            try:
                _print(stdout, state.load_text(str(state.CURRENT_STATE_PATH)).rstrip())
            except (FileNotFoundError, OSError) as exc:
                _print(stdout, f"Error reading state: {exc}")
            continue
        if command.name in {"use", "start"}:
            project_name = (
                _project_name_from_start_argument(command.argument)
                if command.name == "start"
                else command.argument.strip()
            )
            if not project_name:
                _print(stdout, f"Error: {command.name} requires a project name.")
                continue
            try:
                project = state.get_project(project_name)
            except KeyError as exc:
                _print(stdout, f"Error: {exc}")
                continue
            active_project = str(project.get("name", project_name)).strip()
            _print(stdout, f"Active project: {active_project}")
            if command.name == "start":
                _print(stdout, state.load_project_memory_context(active_project))
            continue
        if command.name == "project":
            _print(stdout, f"Active project: {active_project or '(none)'}")
            continue
        if command.name == "route":
            objective = command.argument
            marker = _multiline_marker(objective)
            if marker is not None:
                objective = _read_multiline_argument(
                    command_name="route",
                    marker=marker,
                    stdin=stdin,
                    stdout=stdout,
                )
            _handle_route(
                objective,
                project_name=active_project,
                stdout=stdout,
            )
            continue
        if command.name == "plan":
            objective = command.argument
            marker = _multiline_marker(objective)
            if marker is not None:
                objective = _read_multiline_argument(
                    command_name="plan",
                    marker=marker,
                    stdin=stdin,
                    stdout=stdout,
                )
            _handle_plan(
                objective,
                project_name=active_project,
                stdout=stdout,
            )
            continue
        if command.name == "objective":
            _handle_plan(
                command.argument,
                project_name=active_project,
                stdout=stdout,
            )
            continue

        _print(stdout, f"Unknown command: {command.name}. Type 'help'.")
