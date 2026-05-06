"""Local natural-command intent detection for Jarvis.

These intents are handled inside Jarvis and must be detected before generic
model routing or planner classification.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class LocalIntent:
    """A local command parsed from a natural prompt."""

    command: str
    subcommand: str
    project_name: str

    def to_argv(self) -> list[str]:
        return [self.command, self.subcommand, self.project_name]

    def to_shell_argument(self) -> str:
        return f"{self.subcommand} {self.project_name}"


_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^start\s+planning\s+project\s+(.+)$", re.IGNORECASE), "init"),
    (re.compile(r"^start\s+project\s+planning\s+(.+)$", re.IGNORECASE), "init"),
    (re.compile(r"^plan\s+project\s+(.+)$", re.IGNORECASE), "init"),
    (re.compile(r"^create\s+project\s+charter\s+(.+)$", re.IGNORECASE), "init"),
    (re.compile(r"^project\s+charter\s+(.+)$", re.IGNORECASE), "status"),
    (re.compile(r"^approve\s+charter\s+(.+)$", re.IGNORECASE), "approve"),
    (re.compile(r"^start\s+implementation\s+(.+)$", re.IGNORECASE), "start"),
    (re.compile(r"^begin\s+implementation\s+(.+)$", re.IGNORECASE), "start"),
)


def parse_local_intent(text: str) -> LocalIntent | None:
    """Parse a local Jarvis intent from natural text, if one is present."""

    normalized = " ".join(text.strip().split())
    if not normalized:
        return None

    for pattern, subcommand in _PATTERNS:
        match = pattern.fullmatch(normalized)
        if not match:
            continue
        project_name = match.group(1).strip()
        if not project_name:
            return None
        return LocalIntent(
            command="charter",
            subcommand=subcommand,
            project_name=project_name,
        )

    return None
