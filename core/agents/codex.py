"""Codex CLI launcher for approved Jarvis tasks."""

from __future__ import annotations

import os
import shlex
import subprocess
from datetime import datetime
from pathlib import Path

from core import state


DEFAULT_CODEX_COMMAND = "codex"
DEFAULT_CODEX_TIMEOUT_SECONDS = 900
ROOT_DIR = Path(__file__).resolve().parents[2]
RUNS_DIR = ROOT_DIR / "_ai_state" / "runs"
LAST_RUN: dict[str, str] = {}


CODEX_HANDOFF_SAFETY_RULES = [
    "Do not modify more than 3 files unless explicitly approved.",
    "Do not install packages.",
    "Do not run npm audit fix.",
    "Do not commit or push.",
    "Do not touch .env or secrets.",
    "Do not modify _ai_state in the external project unless explicitly instructed.",
    "Run lint/test command only if relevant and already available.",
    "Report files changed, lint/test result, and final git status.",
]


def build_gemini_handoff_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    gemini_output: str,
) -> str:
    """Build the approved Gemini-to-Codex execution prompt."""
    safety_rules = "\n".join(f"- {rule}" for rule in CODEX_HANDOFF_SAFETY_RULES)
    return (
        "# Jarvis v0.4 Gemini-to-Codex Handoff\n\n"
        "You are Codex CLI acting as the controlled coding worker for Project Jarvis.\n"
        "The user approved passing Gemini's output to Codex for scoped execution.\n\n"
        f"{state.load_memory_context()}\n\n"
        f"{state.load_project_memory_context(project_name)}\n\n"
        "## Target Project\n\n"
        f"- Project name: {project_name.strip()}\n"
        f"- Project path: {project_path.strip()}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Gemini Output\n\n"
        f"{gemini_output.strip()}\n\n"
        "## Execution Instructions\n\n"
        "- Treat Gemini's output as implementation guidance, not as permission to broaden scope.\n"
        "- Inspect the target project before editing.\n"
        "- Keep the work limited to the original objective.\n"
        "- Preserve existing behavior outside the requested change.\n"
        "- If the requested work requires broader edits than allowed, stop and ask for approval.\n\n"
        "## Strict Safety Rules\n\n"
        f"{safety_rules}\n"
    )


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT_DIR))
    except ValueError:
        return str(path)


def _copy_to_clipboard(text: str) -> bool:
    try:
        completed = subprocess.run(
            ["pbcopy"],
            input=text,
            text=True,
            check=False,
            capture_output=True,
        )
    except FileNotFoundError:
        print("Warning: pbcopy was not found; prompt was not copied to clipboard.")
        return False
    except OSError as exc:
        print(f"Warning: could not copy prompt to clipboard with pbcopy: {exc}")
        return False

    if completed.returncode != 0:
        details = completed.stderr.strip()
        if details:
            print(f"Warning: pbcopy failed: {details}")
        else:
            print(f"Warning: pbcopy failed with exit code {completed.returncode}.")
        return False

    return True


def _command_string(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def get_last_output() -> str:
    """Return the final response text from the most recent Codex run."""
    output_path = LAST_RUN.get("output_path")
    if not output_path:
        return ""

    try:
        return Path(output_path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _codex_exec_unavailable(completed: subprocess.CompletedProcess[str]) -> bool:
    output = f"{completed.stdout}\n{completed.stderr}".lower()
    unavailable_markers = (
        "unrecognized subcommand",
        "unknown subcommand",
        "invalid subcommand",
        "no such subcommand",
        "unrecognized command",
        "unknown command",
        "invalid command",
    )
    return completed.returncode != 0 and any(
        marker in output and "exec" in output for marker in unavailable_markers
    )


def _fallback_to_clipboard(
    task_packet: str,
    command_text: str,
    prompt_path: Path,
    working_dir: Path,
) -> int:
    copied = _copy_to_clipboard(task_packet)
    run_command = f"cd {shlex.quote(str(working_dir))} && {command_text}"

    print("Codex exec subcommand appears unavailable; falling back to manual launch.")
    print(f"Codex prompt saved to: {_display_path(prompt_path)}")
    if copied:
        print("Codex prompt copied to clipboard.")
    print(f"Run: {run_command}")
    print("Then paste the clipboard into Codex.")
    return 0


def launch(
    task_packet: str,
    cwd: str | Path | None = None,
    timeout: int = DEFAULT_CODEX_TIMEOUT_SECONDS,
) -> int:
    """Run Codex CLI in non-interactive exec mode."""
    command_text = os.environ.get("JARVIS_CODEX_COMMAND", DEFAULT_CODEX_COMMAND)
    command = shlex.split(command_text)
    if not command:
        raise RuntimeError("JARVIS_CODEX_COMMAND resolved to an empty command.")

    working_dir = Path(cwd).expanduser() if cwd is not None else Path.cwd()
    if working_dir is not None and not working_dir.is_dir():
        raise RuntimeError(f"Codex working directory does not exist: {working_dir}")

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    prompt_path = RUNS_DIR / f"{run_id}-codex-prompt.md"
    output_path = RUNS_DIR / f"{run_id}-codex-output.md"
    LAST_RUN.clear()
    LAST_RUN.update(
        {
            "run_id": run_id,
            "prompt_path": str(prompt_path),
            "output_path": str(output_path),
        }
    )
    try:
        prompt_path.write_text(task_packet.rstrip() + "\n", encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Could not save Codex prompt to {prompt_path}: {exc}") from exc

    exec_command = command + [
        "--ask-for-approval",
        "on-request",
        "exec",
        "--cd",
        str(working_dir),
        "--sandbox",
        "workspace-write",
        "--output-last-message",
        str(output_path),
        "-",
    ]

    print(f"Codex prompt saved to: {_display_path(prompt_path)}")
    print(f"Codex final response path: {_display_path(output_path)}")
    print(f"Running: {_command_string(exec_command)}")
    print(f"Timeout seconds: {timeout}")

    try:
        completed = subprocess.run(
            exec_command,
            input=task_packet,
            text=True,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Codex CLI command not found: {command[0]}. "
            "Set JARVIS_CODEX_COMMAND if your Codex executable uses another name."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        if exc.stdout:
            print("\nCodex stdout before timeout:")
            print(exc.stdout.rstrip())
        if exc.stderr:
            print("\nCodex stderr before timeout:")
            print(exc.stderr.rstrip())
        raise RuntimeError(f"Codex exec timed out after {timeout} seconds.") from exc

    if completed.stdout:
        print("\nCodex stdout:")
        print(completed.stdout.rstrip())
    if completed.stderr:
        print("\nCodex stderr:")
        print(completed.stderr.rstrip())

    if _codex_exec_unavailable(completed):
        return _fallback_to_clipboard(task_packet, command_text, prompt_path, working_dir)

    if completed.returncode == 0:
        print("Codex exec completed successfully.")
    else:
        print(f"Codex exec exited with code {completed.returncode}.")

    print(f"Codex prompt saved to: {_display_path(prompt_path)}")
    if output_path.exists():
        print(f"Codex final response saved to: {_display_path(output_path)}")
    else:
        print(f"Warning: Codex final response was not written to {_display_path(output_path)}.")

    return completed.returncode
