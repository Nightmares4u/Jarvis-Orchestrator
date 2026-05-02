"""Jarvis v0.1 command-line interface."""

from __future__ import annotations

import argparse
import sys

from core import state


PLACEHOLDER_OBJECTIVE = "Placeholder objective: prepare context for the next approved task."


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
        description="Jarvis v0.1 CLI for project state and context packets."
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

    return parser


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
        else:
            parser.error(f"Unknown command: {args.command}")
    except (FileNotFoundError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
