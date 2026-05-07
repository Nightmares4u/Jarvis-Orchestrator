"""Small step reporting packets for Jarvis work sessions.

Step reports are dependency-free records that make agent work audible without
starting any background automation. They are intended for session notes, lane
outputs, and future review packets.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any


def _now_utc() -> str:
    # Keep reports readable while preserving an explicit UTC offset.
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _as_tuple(values: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    if values is None:
        return ()
    return tuple(str(value) for value in values)


@dataclass(frozen=True)
class StepReport:
    """A durable record of one visible unit of agent work."""

    objective: str
    agent: str
    action: str
    result: str
    next_action: str
    files_touched: tuple[str, ...] = field(default_factory=tuple)
    tests_run: tuple[str, ...] = field(default_factory=tuple)
    blockers: tuple[str, ...] = field(default_factory=tuple)
    risks: tuple[str, ...] = field(default_factory=tuple)
    created_at: str = field(default_factory=_now_utc)

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "agent": self.agent,
            "action": self.action,
            "files_touched": list(self.files_touched),
            "tests_run": list(self.tests_run),
            "result": self.result,
            "blockers": list(self.blockers),
            "risks": list(self.risks),
            "next_action": self.next_action,
            "created_at": self.created_at,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    def to_markdown(self) -> str:
        lines = [
            "# Step Report",
            "",
            f"- Objective: {self.objective}",
            f"- Agent: {self.agent}",
            f"- Action: {self.action}",
            f"- Result: {self.result}",
            f"- Next action: {self.next_action}",
            f"- Created at: {self.created_at}",
            "",
            "## Files Touched",
            *_render_items(self.files_touched),
            "",
            "## Tests Run",
            *_render_items(self.tests_run),
            "",
            "## Blockers",
            *_render_items(self.blockers),
            "",
            "## Risks",
            *_render_items(self.risks),
        ]
        return "\n".join(lines).rstrip() + "\n"


def _render_items(items: tuple[str, ...]) -> list[str]:
    if not items:
        return ["- None"]
    return [f"- {item}" for item in items]


def create_step_report(
    *,
    objective: str,
    agent: str,
    action: str,
    result: str,
    next_action: str,
    files_touched: tuple[str, ...] | list[str] | None = None,
    tests_run: tuple[str, ...] | list[str] | None = None,
    blockers: tuple[str, ...] | list[str] | None = None,
    risks: tuple[str, ...] | list[str] | None = None,
    created_at: str | None = None,
) -> StepReport:
    """Create a normalized step report packet."""

    return StepReport(
        objective=objective,
        agent=agent,
        action=action,
        result=result,
        next_action=next_action,
        files_touched=_as_tuple(files_touched),
        tests_run=_as_tuple(tests_run),
        blockers=_as_tuple(blockers),
        risks=_as_tuple(risks),
        created_at=created_at or _now_utc(),
    )
