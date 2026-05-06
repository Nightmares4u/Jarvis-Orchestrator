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
VALID_USAGE_MODES = ("advisory", "conservation", "disabled")
VALID_USAGE_SOURCES = ("manual", "detected", "assumed", "unknown")
USAGE_FAMILIES = ("qwen", "gemini", "codex", "claude", "gpt")

DEFAULT_USAGE_STATE = {
    "mode": "advisory",
    "qwen": "healthy",
    "gemini": "abundant",
    "codex": "unknown",
    "claude": "unknown",
    "gpt": "unknown",
    "remaining_percent": {
        "qwen": None,
        "gemini": None,
        "codex": None,
        "claude": None,
        "gpt": None,
    },
    "reset_at": {
        "qwen": None,
        "gemini": None,
        "codex": None,
        "claude": None,
        "gpt": None,
    },
    "source": {
        "qwen": "assumed",
        "gemini": "assumed",
        "codex": "unknown",
        "claude": "unknown",
        "gpt": "unknown",
    },
}

USAGE_STATE_PATH = state.STATE_DIR / "USAGE_STATE.json"


def _normalize_status(value: object) -> str:
    status = str(value or "").strip().lower()
    if status in VALID_USAGE_STATUSES:
        return status
    return "unknown"


def _normalize_mode(value: object) -> str:
    mode = str(value or "").strip().lower()
    if mode == "enforced":
        return "conservation"
    if mode in VALID_USAGE_MODES:
        return mode
    return "advisory"


def _normalize_source(value: object) -> str:
    source = str(value or "").strip().lower()
    if source in VALID_USAGE_SOURCES:
        return source
    return "unknown"


def _normalize_remaining_percent(value: object) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and 0 <= value <= 100:
        return value
    return None


def _normalize_optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_family(value: str) -> str:
    family = value.strip().lower()
    if not family:
        raise ValueError("Usage family cannot be empty.")
    return family


def _normalize_family_map(
    loaded: Mapping[str, object],
    key: str,
    normalizer,
) -> dict[str, object]:
    defaults = DEFAULT_USAGE_STATE[key]
    assert isinstance(defaults, dict)
    merged = dict(defaults)
    raw = loaded.get(key)
    if isinstance(raw, dict):
        for family, value in raw.items():
            normalized_family = str(family).strip().lower()
            if normalized_family:
                merged[normalized_family] = normalizer(value)
    return merged


def load_usage_state(path: Path | None = None) -> dict[str, object]:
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

    merged: dict[str, object] = dict(DEFAULT_USAGE_STATE)
    merged["mode"] = _normalize_mode(loaded.get("mode", DEFAULT_USAGE_STATE["mode"]))
    merged["remaining_percent"] = _normalize_family_map(
        loaded, "remaining_percent", _normalize_remaining_percent
    )
    merged["reset_at"] = _normalize_family_map(
        loaded, "reset_at", _normalize_optional_text
    )
    merged["source"] = _normalize_family_map(loaded, "source", _normalize_source)

    for family, status in loaded.items():
        if family in {"updated_at", "mode", "remaining_percent", "reset_at", "source"}:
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
) -> dict[str, object]:
    """Apply updates, persist the usage state, and return the saved state."""

    target = path if path is not None else USAGE_STATE_PATH
    current = load_usage_state(target)
    sources = dict(current.get("source", {}))
    for family, status in updates.items():
        normalized_family = _normalize_family(str(family))
        normalized_status = _normalize_status(status)
        if str(status).strip().lower() not in VALID_USAGE_STATUSES:
            raise ValueError(
                f"Unsupported usage status '{status}'. "
                f"Expected one of: {', '.join(VALID_USAGE_STATUSES)}."
            )
        current[normalized_family] = normalized_status
        sources[normalized_family] = "manual"

    current["source"] = sources

    payload = dict(sorted(current.items()))
    payload["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return current


def save_usage_mode(
    mode: str,
    *,
    path: Path | None = None,
) -> dict[str, object]:
    """Persist usage governor mode and return the saved state."""

    normalized_mode = _normalize_mode(mode)
    if str(mode).strip().lower() not in VALID_USAGE_MODES and str(
        mode
    ).strip().lower() != "enforced":
        raise ValueError(
            f"Unsupported usage mode '{mode}'. "
            f"Expected one of: {', '.join(VALID_USAGE_MODES)}."
        )

    target = path if path is not None else USAGE_STATE_PATH
    current = load_usage_state(target)
    current["mode"] = normalized_mode
    payload = dict(sorted(current.items()))
    payload["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return current


def governor_mode(usage_state: Mapping[str, object] | None = None) -> str:
    """Return the active usage governor mode."""

    current = dict(usage_state) if usage_state is not None else load_usage_state()
    return _normalize_mode(current.get("mode"))


def is_conservation_mode(usage_state: Mapping[str, object] | None = None) -> bool:
    """Return True when usage pressure is allowed to affect routing."""

    return governor_mode(usage_state) == "conservation"


def is_disabled_mode(usage_state: Mapping[str, object] | None = None) -> bool:
    """Return True when usage pressure should be ignored entirely."""

    return governor_mode(usage_state) == "disabled"


def usage_source(usage_state: Mapping[str, object], family: str) -> str:
    """Return source metadata for a usage family."""

    source_map = usage_state.get("source", {})
    if isinstance(source_map, Mapping):
        return _normalize_source(source_map.get(family))
    return "unknown"


def format_usage_state(usage_state: Mapping[str, object] | None = None) -> str:
    """Return a compact human-readable usage pressure summary."""

    current = dict(usage_state) if usage_state is not None else load_usage_state()
    mode = governor_mode(current)
    lines = ["Usage state:", f"  mode: {mode}"]
    for family in sorted(
        key
        for key in current
        if key
        not in {"mode", "remaining_percent", "reset_at", "source", "updated_at"}
    ):
        source = usage_source(current, family)
        lines.append(f"  {family}: {current[family]} (source: {source})")
    if mode == "advisory":
        lines.append("  note: manual low/exhausted labels are advisory only.")
    elif mode == "conservation":
        lines.append("  note: low/exhausted labels may affect routing.")
    else:
        lines.append("  note: usage governor disabled.")
    return "\n".join(lines)
