"""Memory flush packets for preserving durable Jarvis facts.

A memory flush is deliberately more structured than a summary. It captures
decisions, defects, changed files, lessons, project-memory updates, and the
next recommended action before compaction or session closure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from typing import Any


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _as_tuple(values: tuple[str, ...] | list[str] | None) -> tuple[str, ...]:
    if values is None:
        return ()
    return tuple(str(value) for value in values)


@dataclass(frozen=True)
class MemoryFlush:
    """Durable facts to preserve before context loss or session handoff."""

    durable_decisions: tuple[str, ...] = field(default_factory=tuple)
    bugs_discovered: tuple[str, ...] = field(default_factory=tuple)
    files_changed: tuple[str, ...] = field(default_factory=tuple)
    lessons_learned: tuple[str, ...] = field(default_factory=tuple)
    project_memory_updates: tuple[str, ...] = field(default_factory=tuple)
    next_recommended_action: str = ""
    created_at: str = field(default_factory=_now_utc)

    def to_dict(self) -> dict[str, Any]:
        return {
            "durable_decisions": list(self.durable_decisions),
            "bugs_discovered": list(self.bugs_discovered),
            "files_changed": list(self.files_changed),
            "lessons_learned": list(self.lessons_learned),
            "project_memory_updates": list(self.project_memory_updates),
            "next_recommended_action": self.next_recommended_action,
            "created_at": self.created_at,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    def to_markdown(self) -> str:
        lines = [
            "# Memory Flush",
            "",
            f"- Created at: {self.created_at}",
            f"- Next recommended action: {self.next_recommended_action or 'None'}",
            "",
            "## Durable Decisions",
            *_render_items(self.durable_decisions),
            "",
            "## Bugs Discovered",
            *_render_items(self.bugs_discovered),
            "",
            "## Files Changed",
            *_render_items(self.files_changed),
            "",
            "## Lessons Learned",
            *_render_items(self.lessons_learned),
            "",
            "## Project Memory Updates",
            *_render_items(self.project_memory_updates),
        ]
        return "\n".join(lines).rstrip() + "\n"


def _render_items(items: tuple[str, ...]) -> list[str]:
    if not items:
        return ["- None"]
    return [f"- {item}" for item in items]


def create_memory_flush(
    *,
    durable_decisions: tuple[str, ...] | list[str] | None = None,
    bugs_discovered: tuple[str, ...] | list[str] | None = None,
    files_changed: tuple[str, ...] | list[str] | None = None,
    lessons_learned: tuple[str, ...] | list[str] | None = None,
    project_memory_updates: tuple[str, ...] | list[str] | None = None,
    next_recommended_action: str = "",
    created_at: str | None = None,
) -> MemoryFlush:
    """Create a normalized memory flush packet."""

    return MemoryFlush(
        durable_decisions=_as_tuple(durable_decisions),
        bugs_discovered=_as_tuple(bugs_discovered),
        files_changed=_as_tuple(files_changed),
        lessons_learned=_as_tuple(lessons_learned),
        project_memory_updates=_as_tuple(project_memory_updates),
        next_recommended_action=next_recommended_action,
        created_at=created_at or _now_utc(),
    )
