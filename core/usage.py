"""Usage pressure state for Jarvis model families.

This module is deliberately file-based and stdlib-only. It records broad
capacity pressure so routing can conserve scarce premium models without
pretending that cheaper planning is always safer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Mapping

from core import state


VALID_USAGE_STATUSES = (
    "abundant",
    "healthy",
    "medium",
    "low",
    "exhausted",
    "unknown",
)

DEFAULT_USAGE_STATE = {
    "qwen": "healthy",
    "gemini": "abundant",
    "codex": "unknown",
    "claude": "unknown",
    "gpt": "unknown",
}

USAGE_STATE_PATH = state.STATE_DIR / "USAGE_STATE.json"


def _normalize_status(value: object) -> str:
    status = str(value or "").strip().lower()
    if status in VALID_USAGE_STATUSES:
        return status
    return "unknown"


def _normalize_family(value: str) -> str:
    family = value.strip().lower()
    if not family:
        raise ValueError("Usage family cannot be empty.")
    return family


def load_usage_state(path: Path | None = None) -> dict[str, str]:
    """Load usage state, merging missing/invalid fields with defaults."""

    target = path if path is not None else USAGE_STATE_PATH
    loaded: dict[str, object] = {}
    try:
        if target.is_file():
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                loaded = raw
    except (OSError, json.JSONDecodeError):
        loaded = {}

    merged = dict(DEFAULT_USAGE_STATE)
    for family, status in loaded.items():
        if family == "updated_at":
            continue
        normalized_family = str(family).strip().lower()
        if not normalized_family:
            continue
        merged[normalized_family] = _normalize_status(status)
    return merged


def save_usage_state(
    updates: Mapping[str, str],
    *,
    path: Path | None = None,
) -> dict[str, str]:
    """Apply updates, persist the usage state, and return the saved state."""

    target = path if path is not None else USAGE_STATE_PATH
    current = load_usage_state(target)
    for family, status in updates.items():
        normalized_family = _normalize_family(str(family))
        normalized_status = _normalize_status(status)
        if str(status).strip().lower() not in VALID_USAGE_STATUSES:
            raise ValueError(
                f"Unsupported usage status '{status}'. "
                f"Expected one of: {', '.join(VALID_USAGE_STATUSES)}."
            )
        current[normalized_family] = normalized_status

    payload = dict(sorted(current.items()))
    payload["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return current


def format_usage_state(usage_state: Mapping[str, str] | None = None) -> str:
    """Return a compact human-readable usage pressure summary."""

    current = dict(usage_state) if usage_state is not None else load_usage_state()
    lines = ["Usage state:"]
    for family in sorted(current):
        lines.append(f"  {family}: {current[family]}")
    return "\n".join(lines)
