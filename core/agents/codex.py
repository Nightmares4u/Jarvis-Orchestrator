"""Codex CLI launcher for approved Jarvis tasks."""

from __future__ import annotations

import os
import shlex
import subprocess


DEFAULT_CODEX_COMMAND = "codex"


def launch(task_packet: str) -> int:
    """Launch Codex CLI and pass the task packet on stdin."""
    command_text = os.environ.get("JARVIS_CODEX_COMMAND", DEFAULT_CODEX_COMMAND)
    command = shlex.split(command_text)
    if not command:
        raise RuntimeError("JARVIS_CODEX_COMMAND resolved to an empty command.")

    try:
        completed = subprocess.run(command, input=task_packet, text=True, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Codex CLI command not found: {command[0]}. "
            "Set JARVIS_CODEX_COMMAND if your Codex executable uses another name."
        ) from exc

    return completed.returncode
