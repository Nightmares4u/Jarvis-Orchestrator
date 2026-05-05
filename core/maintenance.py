"""Maintenance summary helpers for Jarvis handoffs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from core import state


REQUIRED_MAINTENANCE_FIELDS = (
    "what_changed",
    "decisions_made",
    "files_touched",
    "tests_run",
    "risks",
    "next_action",
)


def _list_block(values: Iterable[str]) -> str:
    items = [str(value).strip() for value in values if str(value).strip()]
    if not items:
        return "- None recorded."
    return "\n".join(f"- {item}" for item in items)


def build_summary(
    *,
    what_changed: Iterable[str],
    decisions_made: Iterable[str],
    files_touched: Iterable[str],
    tests_run: Iterable[str],
    risks: Iterable[str],
    next_action: str,
) -> str:
    """Build a markdown maintenance summary with the required handoff fields."""

    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    next_step = next_action.strip() or "None recorded."
    return (
        "# Jarvis Maintenance Summary\n\n"
        f"- Generated: {timestamp}\n\n"
        "## What Changed\n\n"
        f"{_list_block(what_changed)}\n\n"
        "## Decisions Made\n\n"
        f"{_list_block(decisions_made)}\n\n"
        "## Files Touched\n\n"
        f"{_list_block(files_touched)}\n\n"
        "## Tests Run\n\n"
        f"{_list_block(tests_run)}\n\n"
        "## Risks\n\n"
        f"{_list_block(risks)}\n\n"
        "## Next Action\n\n"
        f"{next_step}\n"
    )


def write_summary(summary: str, *, runs_dir: Path | None = None) -> Path:
    """Write a maintenance summary under _ai_state/runs/."""

    target_dir = runs_dir if runs_dir is not None else state.STATE_DIR / "runs"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = datetime.now().strftime("%Y%m%d-%H%M%S") + "-maintenance.md"
    target = target_dir / filename
    target.write_text(summary, encoding="utf-8")
    return target
