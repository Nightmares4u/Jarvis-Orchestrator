"""Coordinator primitives for Jarvis self-build sessions.

This module is deliberately dependency-free and packet-oriented. It does not
launch background workers or external agents; it only decides when a self-build
objective needs extra discipline and writes durable artifacts for that work.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
import shlex
from pathlib import Path
from typing import Any


INSPECT_ONLY = "inspect_only"
DOCS_ONLY = "docs_only"
IMPLEMENTATION = "implementation"
BUGFIX = "bugfix"
HIGH_RISK_CORE = "high_risk_core"
NEEDS_INVESTIGATION = "needs_investigation"
NEEDS_REVIEW = "needs_review"
NEEDS_MEMORY_FLUSH = "needs_memory_flush"

VALID_CLASSIFICATIONS = {
    INSPECT_ONLY,
    DOCS_ONLY,
    IMPLEMENTATION,
    BUGFIX,
    HIGH_RISK_CORE,
    NEEDS_INVESTIGATION,
    NEEDS_REVIEW,
    NEEDS_MEMORY_FLUSH,
}

VALID_DELEGATE_TYPES = {"investigator", "reviewer", "docs_memory"}
BOARD_COLUMNS = ("Todo", "Doing", "Blocked", "Review", "Done")


@dataclass(frozen=True)
class CoordinatorClassification:
    """Heuristic classification for a self-build objective."""

    objective: str
    categories: tuple[str, ...]
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def has(self, category: str) -> bool:
        return category in self.categories

    @property
    def needs_investigation(self) -> bool:
        return self.has(NEEDS_INVESTIGATION)

    @property
    def is_simple_direct(self) -> bool:
        return not self.needs_investigation and not self.has(INSPECT_ONLY)

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "categories": list(self.categories),
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class DelegatePacket:
    """Bounded manual subtask packet written under a self-build session."""

    delegate_id: str
    delegate_type: str
    objective: str
    reason: str
    packet_path: Path
    json_path: Path
    command_hint: str


@dataclass(frozen=True)
class CommandSafetyDecision:
    """Tiered safety classification for a shell command."""

    command: str
    tier: str
    allowed: bool
    requires_approval: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "tier": self.tier,
            "allowed": self.allowed,
            "requires_approval": self.requires_approval,
            "reasons": list(self.reasons),
        }


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def classify_objective(objective: str) -> CoordinatorClassification:
    """Classify a self-build objective into coordinator categories."""

    normalized = " ".join(objective.strip().split())
    if not normalized:
        raise ValueError("Coordinator objective must not be empty.")

    lower = normalized.lower()
    categories: list[str] = []
    reasons: list[str] = []

    if _looks_inspect_only(lower):
        categories.append(INSPECT_ONLY)
        reasons.append("Objective asks for inspection, analysis, audit, or review.")

    if _looks_docs_only(lower):
        categories.append(DOCS_ONLY)
        reasons.append("Objective appears limited to docs or memory text.")

    if _looks_bugfix(lower):
        categories.append(BUGFIX)
        reasons.append("Objective uses bugfix or failure language.")

    if not categories or BUGFIX in categories:
        categories.append(IMPLEMENTATION)
        reasons.append("Objective implies code execution or implementation.")
    elif DOCS_ONLY in categories and _has_code_change_language(lower):
        categories.append(IMPLEMENTATION)
        reasons.append("Docs objective also includes implementation language.")

    if _touches_high_risk_core(lower):
        categories.append(HIGH_RISK_CORE)
        reasons.append("Objective touches self-build orchestration or core routing.")

    if _is_vague(lower):
        categories.append(NEEDS_INVESTIGATION)
        reasons.append("Objective is vague or underspecified.")

    if HIGH_RISK_CORE in categories and NEEDS_INVESTIGATION not in categories:
        categories.append(NEEDS_INVESTIGATION)
        reasons.append("High-risk core changes need investigation before Codex.")

    if BUGFIX in categories and _mentions_unknown_failure(lower):
        categories.append(NEEDS_INVESTIGATION)
        reasons.append("Bugfix objective does not identify a specific failing test or file.")

    if INSPECT_ONLY not in categories:
        categories.append(NEEDS_REVIEW)
        categories.append(NEEDS_MEMORY_FLUSH)
        reasons.append("Self-build changes require review and memory flush packets.")
    else:
        categories.append(NEEDS_MEMORY_FLUSH)
        reasons.append("Inspection sessions still need memory flush packets.")

    deduped = tuple(dict.fromkeys(categories))
    return CoordinatorClassification(
        objective=normalized,
        categories=deduped,
        reasons=tuple(dict.fromkeys(reasons)),
    )


def _looks_inspect_only(lower: str) -> bool:
    inspect_terms = (
        "inspect",
        "investigate",
        "analyze",
        "analyse",
        "audit",
        "review",
        "summarize",
        "explain",
    )
    change_terms = ("implement", "add", "fix", "change", "update", "write", "create")
    return any(term in lower for term in inspect_terms) and not any(
        term in lower for term in change_terms
    )


def _looks_docs_only(lower: str) -> bool:
    docs_terms = (
        "doc",
        "docs",
        "readme",
        "memory",
        "policy",
        "charter",
        "notes",
        "markdown",
    )
    code_terms = (
        "code",
        "cli",
        "module",
        "function",
        "test",
        "self-build loop",
        "orchestration",
        "router",
        "routing",
    )
    return any(term in lower for term in docs_terms) and not any(
        term in lower for term in code_terms
    )


def _looks_bugfix(lower: str) -> bool:
    return any(
        term in lower
        for term in (
            "bug",
            "bugfix",
            "fix",
            "failing",
            "failure",
            "regression",
            "broken",
            "error",
            "traceback",
        )
    )


def _has_code_change_language(lower: str) -> bool:
    return any(
        term in lower for term in ("implement", "add", "fix", "wire", "refactor")
    )


def _touches_high_risk_core(lower: str) -> bool:
    high_risk_terms = (
        "self-build",
        "self build",
        "coordinator",
        "planner",
        "orchestration",
        "route",
        "routing",
        "qwen",
        "gemini",
        "codex",
        "claude",
        "agent",
        "safety",
        "permission",
        "memory flush",
        "compaction",
        "lane session",
        "model registry",
        "core/",
        "cli",
    )
    return any(term in lower for term in high_risk_terms)


def _is_vague(lower: str) -> bool:
    words = re.findall(r"[a-z0-9_/-]+", lower)
    if len(words) <= 3:
        return True
    vague_phrases = (
        "make jarvis better",
        "improve jarvis",
        "make it smarter",
        "vague",
        "ambiguous",
        "underspecified",
        "clean things up",
        "fix everything",
        "do the next step",
        "handle this",
        "smart self-build",
    )
    return any(phrase in lower for phrase in vague_phrases)


def _mentions_unknown_failure(lower: str) -> bool:
    specific_terms = (
        "test_",
        ".py",
        "traceback",
        "unittest",
        "assert",
        "line ",
        "module",
    )
    return not any(term in lower for term in specific_terms)


def create_board(session_dir: Path, objective: str) -> tuple[Path, Path]:
    """Create a self-build Kanban board in markdown and JSON."""

    session_dir = Path(session_dir)
    board = {
        "objective": objective.strip(),
        "created_at": _now_utc(),
        "columns": {
            "Todo": [
                "Classify objective",
                "Prepare review",
                "Prepare memory flush",
            ],
            "Doing": [],
            "Blocked": [],
            "Review": [],
            "Done": [],
        },
    }
    md_path = session_dir / "board.md"
    json_path = session_dir / "board.json"
    _write(md_path, render_board_markdown(board))
    _write(json_path, json.dumps(board, indent=2, sort_keys=True))
    return md_path, json_path


def render_board_markdown(board: dict[str, Any]) -> str:
    lines = [
        "# Self-Build Board",
        "",
        f"- Objective: {board.get('objective', '').strip()}",
        f"- Created at: {board.get('created_at', '')}",
        "",
    ]
    columns = board.get("columns", {})
    for column in BOARD_COLUMNS:
        lines.append(f"## {column}")
        items = columns.get(column) or []
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- None")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def create_delegate_task(
    *,
    session_dir: Path,
    delegate_type: str,
    objective: str,
    reason: str,
    context: str = "",
    command_hint: str | None = None,
) -> DelegatePacket:
    """Write a bounded manual delegate packet for a self-build session."""

    delegate_type = delegate_type.strip().lower()
    if delegate_type not in VALID_DELEGATE_TYPES:
        supported = ", ".join(sorted(VALID_DELEGATE_TYPES))
        raise ValueError(f"Unsupported delegate type '{delegate_type}'. Use: {supported}.")

    delegates_dir = Path(session_dir) / "delegates"
    delegates_dir.mkdir(parents=True, exist_ok=True)
    index = len(list(delegates_dir.glob("*.json"))) + 1
    delegate_id = f"{index:03d}-{delegate_type}"
    resolved_hint = command_hint or _default_delegate_command_hint(delegate_type)
    payload = {
        "delegate_id": delegate_id,
        "delegate_type": delegate_type,
        "objective": objective.strip(),
        "reason": reason.strip(),
        "context": context.strip(),
        "command_hint": resolved_hint,
        "created_at": _now_utc(),
        "auto_launch": False,
    }

    json_path = delegates_dir / f"{delegate_id}.json"
    packet_path = delegates_dir / f"{delegate_id}.md"
    _write(json_path, json.dumps(payload, indent=2, sort_keys=True))
    _write(packet_path, render_delegate_markdown(payload))
    return DelegatePacket(
        delegate_id=delegate_id,
        delegate_type=delegate_type,
        objective=payload["objective"],
        reason=payload["reason"],
        packet_path=packet_path,
        json_path=json_path,
        command_hint=resolved_hint,
    )


def _default_delegate_command_hint(delegate_type: str) -> str:
    if delegate_type == "investigator":
        return "Manual Gemini packet: inspect the objective and report risks before Codex."
    if delegate_type == "reviewer":
        return "Manual Gemini packet: review the diff and return accept/revise/reject/escalate."
    return "Manual docs_memory packet: update durable memory notes after human approval."


def render_delegate_markdown(payload: dict[str, Any]) -> str:
    context = payload.get("context") or "None"
    return (
        "# Self-Build Delegate Packet\n\n"
        f"- Delegate ID: {payload.get('delegate_id')}\n"
        f"- Type: {payload.get('delegate_type')}\n"
        f"- Auto-launch: {payload.get('auto_launch')}\n"
        f"- Created at: {payload.get('created_at')}\n\n"
        "## Objective\n\n"
        f"{payload.get('objective')}\n\n"
        "## Reason\n\n"
        f"{payload.get('reason')}\n\n"
        "## Context\n\n"
        f"{context}\n\n"
        "## Command Hint\n\n"
        f"{payload.get('command_hint')}\n"
    )


def classify_command_safety(command: str | list[str]) -> CommandSafetyDecision:
    """Classify a shell command using the current tiered safety policy."""

    if isinstance(command, list):
        tokens = [str(part) for part in command]
        command_text = " ".join(shlex.quote(part) for part in tokens)
    else:
        command_text = command.strip()
        try:
            tokens = shlex.split(command_text)
        except ValueError:
            return CommandSafetyDecision(
                command=command_text,
                tier="approval_required",
                allowed=False,
                requires_approval=True,
                reasons=("Command could not be parsed safely.",),
            )

    if not tokens:
        return CommandSafetyDecision(
            command=command_text,
            tier="approval_required",
            allowed=False,
            requires_approval=True,
            reasons=("Empty command.",),
        )

    reasons = _approval_required_reasons(tokens)
    if reasons:
        return CommandSafetyDecision(
            command=command_text,
            tier="approval_required",
            allowed=False,
            requires_approval=True,
            reasons=tuple(reasons),
        )

    if _is_auto_allowed_command(tokens):
        return CommandSafetyDecision(
            command=command_text,
            tier="auto_allowed",
            allowed=True,
            requires_approval=False,
            reasons=("Read/search/status/diff/test command is auto-allowed.",),
        )

    return CommandSafetyDecision(
        command=command_text,
        tier="approval_required",
        allowed=False,
        requires_approval=True,
        reasons=("Command is outside the current Tier 0 allowlist.",),
    )


def _approval_required_reasons(tokens: list[str]) -> list[str]:
    executable = tokens[0]
    joined = " ".join(tokens).lower()
    reasons: list[str] = []

    if executable in {"rm", "rmdir", "mv", "dd", "chmod", "chown", "sudo"}:
        reasons.append("Potentially destructive shell command.")
    if executable == "sed" and "-i" in tokens:
        reasons.append("In-place file edit requires approval.")
    if executable == "find" and any(part in tokens for part in ("-delete", "-exec")):
        reasons.append("find command can mutate files or execute commands.")
    if executable in {"curl", "wget", "ssh", "scp", "rsync"}:
        reasons.append("External network or remote system command.")
    if executable in {"pip", "pip3", "npm", "pnpm", "yarn", "brew"} and any(
        part in tokens for part in ("install", "add", "i")
    ):
        reasons.append("Package install requires approval.")
    if executable == "python3" and "-m" in tokens and "pip" in tokens and "install" in tokens:
        reasons.append("Package install requires approval.")
    if executable == "git" and len(tokens) > 1 and tokens[1] in {
        "commit",
        "push",
        "reset",
        "clean",
        "rebase",
        "merge",
    }:
        reasons.append(f"git {tokens[1]} requires approval.")
    if ">" in tokens or ">>" in tokens:
        reasons.append("Shell redirection can write files.")
    if any(secret in joined for secret in (".env", "secret", "credential", "token")):
        reasons.append("Command may touch secrets or credentials.")
    return reasons


def _is_auto_allowed_command(tokens: list[str]) -> bool:
    executable = tokens[0]
    if executable in {"ls", "pwd", "cat", "sed", "head", "tail", "wc", "find"}:
        return True
    if executable in {"rg", "grep"}:
        return True
    if executable == "git" and len(tokens) > 1 and tokens[1] in {
        "status",
        "diff",
        "show",
        "log",
        "branch",
    }:
        return True
    if executable == "python3" and tokens[1:4] == ["-m", "unittest", "discover"]:
        return True
    if executable == "python3" and len(tokens) >= 4 and tokens[1:3] == ["-m", "py_compile"]:
        return True
    return False


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
