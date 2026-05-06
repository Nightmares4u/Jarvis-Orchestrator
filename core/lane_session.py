"""Persistent multi-lane session runner for Jarvis.

A LaneSession tracks the state of each lane in a plan across CLI invocations
so the user can step through lanes manually: run a lane's packet, mark it
done, then advance to the next unblocked lane. This module never auto-launches
agents and never calls external APIs; it is a state machine over lane status.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import json
import re
from typing import Iterable

from core import lanes
from core import state


SESSIONS_DIR = state.STATE_DIR / "sessions"

LANE_STATUS_PENDING = "pending"
LANE_STATUS_RUNNING = "running"
LANE_STATUS_DONE = "done"
LANE_STATUS_BLOCKED = "blocked"
VALID_LANE_STATUSES = (
    LANE_STATUS_PENDING,
    LANE_STATUS_RUNNING,
    LANE_STATUS_DONE,
    LANE_STATUS_BLOCKED,
)
_STATUS_ALIASES = {
    "ready": LANE_STATUS_PENDING,
    "in_progress": LANE_STATUS_RUNNING,
    "completed": LANE_STATUS_DONE,
    "skipped": LANE_STATUS_DONE,
}

SESSION_STATUS_ACTIVE = "active"
SESSION_STATUS_COMPLETED = "completed"
SESSION_STATUS_ABANDONED = "abandoned"


@dataclass
class LaneState:
    """Mutable per-lane status tracked inside a session."""

    lane_id: str
    agent: str
    model: str
    effort: str
    can_edit_files: bool
    parallel_safe: bool
    dependencies: tuple[str, ...]
    packet_path: str
    run_command_hint: str
    status: str = LANE_STATUS_PENDING
    notes: str = ""
    completed_at: str = ""

    def to_dict(self) -> dict:
        return {
            "lane_id": self.lane_id,
            "agent": self.agent,
            "model": self.model,
            "effort": self.effort,
            "can_edit_files": self.can_edit_files,
            "parallel_safe": self.parallel_safe,
            "dependencies": list(self.dependencies),
            "packet_path": self.packet_path,
            "run_command_hint": self.run_command_hint,
            "status": self.status,
            "notes": self.notes,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "LaneState":
        status = str(raw.get("status", LANE_STATUS_PENDING))
        status = _STATUS_ALIASES.get(status, status)
        if status not in VALID_LANE_STATUSES:
            status = LANE_STATUS_PENDING
        return cls(
            lane_id=str(raw.get("lane_id", "")),
            agent=str(raw.get("agent", "")),
            model=str(raw.get("model", "")),
            effort=str(raw.get("effort", "")),
            can_edit_files=bool(raw.get("can_edit_files", False)),
            parallel_safe=bool(raw.get("parallel_safe", True)),
            dependencies=tuple(raw.get("dependencies", []) or ()),
            packet_path=str(raw.get("packet_path", "")),
            run_command_hint=str(raw.get("run_command_hint", "")),
            status=status,
            notes=str(raw.get("notes", "")),
            completed_at=str(raw.get("completed_at", "")),
        )


@dataclass
class LaneSession:
    """A persistent record of a multi-lane run for one objective."""

    session_id: str
    project_name: str
    objective: str
    status: str
    created_at: str
    updated_at: str
    git_head: str
    charter_required: bool
    charter_status: str
    lanes: list[LaneState] = field(default_factory=list)
    conflicts: tuple[str, ...] = field(default_factory=tuple)
    history: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "project_name": self.project_name,
            "objective": self.objective,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "git_head": self.git_head,
            "charter_required": self.charter_required,
            "charter_status": self.charter_status,
            "lanes": [lane.to_dict() for lane in self.lanes],
            "conflicts": list(self.conflicts),
            "history": list(self.history),
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "LaneSession":
        return cls(
            session_id=str(raw.get("session_id", "")),
            project_name=str(raw.get("project_name", "")),
            objective=str(raw.get("objective", "")),
            status=str(raw.get("status", SESSION_STATUS_ACTIVE)),
            created_at=str(raw.get("created_at", "")),
            updated_at=str(raw.get("updated_at", "")),
            git_head=str(raw.get("git_head", "")),
            charter_required=bool(raw.get("charter_required", False)),
            charter_status=str(raw.get("charter_status", "")),
            lanes=[LaneState.from_dict(lane) for lane in raw.get("lanes", [])],
            conflicts=tuple(raw.get("conflicts", []) or ()),
            history=list(raw.get("history", []) or []),
        )


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned or "session"


def _git_head() -> str:
    try:
        import subprocess

        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(state.ROOT_DIR),
            text=True,
            check=False,
            capture_output=True,
            timeout=5,
        )
    except (FileNotFoundError, OSError):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


def _safe_relative(path: Path) -> str:
    try:
        return str(path.relative_to(state.ROOT_DIR))
    except ValueError:
        return str(path)


def session_path(session_id: str, *, sessions_dir: Path | None = None) -> Path:
    target = sessions_dir if sessions_dir is not None else SESSIONS_DIR
    return target / f"{session_id}.json"


def load_session(session_id: str, *, sessions_dir: Path | None = None) -> LaneSession:
    """Load a session by id. Raises FileNotFoundError if missing."""

    path = session_path(session_id, sessions_dir=sessions_dir)
    if not path.exists():
        raise FileNotFoundError(
            f"No lane session found at {_safe_relative(path)}."
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    return LaneSession.from_dict(raw)


def save_session(
    session: LaneSession, *, sessions_dir: Path | None = None
) -> Path:
    target_dir = sessions_dir if sessions_dir is not None else SESSIONS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{session.session_id}.json"
    session.updated_at = _now_iso()
    path.write_text(
        json.dumps(session.to_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def list_sessions(*, sessions_dir: Path | None = None) -> list[LaneSession]:
    target = sessions_dir if sessions_dir is not None else SESSIONS_DIR
    if not target.is_dir():
        return []
    sessions: list[LaneSession] = []
    for path in sorted(target.glob("*.json")):
        try:
            sessions.append(LaneSession.from_dict(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            continue
    return sessions


def _initial_lane_state(lane: lanes.Lane, packet_path: Path) -> LaneState:
    return LaneState(
        lane_id=lane.lane_id,
        agent=lane.agent,
        model=lane.model,
        effort=lane.effort,
        can_edit_files=lane.can_edit_files,
        parallel_safe=lane.parallel_safe,
        dependencies=tuple(lane.dependencies),
        packet_path=_safe_relative(packet_path),
        run_command_hint=lane.run_command_hint,
    )


def _build_session_id(project_name: str, objective: str, *, now: datetime | None = None) -> str:
    timestamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"{_slug(project_name)}-{timestamp}-{_slug(objective)[:32]}"


def create_session(
    plan: lanes.LanePlan,
    packet_paths: Iterable[Path],
    *,
    sessions_dir: Path | None = None,
    charter_required: bool = False,
    charter_status: str = "",
    session_id: str | None = None,
    now: datetime | None = None,
) -> LaneSession:
    """Create and persist a new lane session for an existing lane plan."""

    paths_by_lane = {
        path.name.rsplit("-packet.md", 1)[0].split("-")[-1]: path
        for path in packet_paths
    }
    lane_states: list[LaneState] = []
    for lane in plan.lanes:
        packet_path = paths_by_lane.get(lane.lane_id)
        if packet_path is None:
            packet_path = next(
                (
                    path
                    for path in packet_paths
                    if path.name.endswith(f"{lane.lane_id}-packet.md")
                ),
                None,
            )
        if packet_path is None:
            packet_path = state.STATE_DIR / "runs" / f"{lane.lane_id}-packet.md"
        lane_states.append(_initial_lane_state(lane, packet_path))

    session = LaneSession(
        session_id=session_id or _build_session_id(plan.project_name, plan.original_user_objective, now=now),
        project_name=plan.project_name,
        objective=plan.original_user_objective,
        status=SESSION_STATUS_ACTIVE,
        created_at=_now_iso(),
        updated_at=_now_iso(),
        git_head=_git_head(),
        charter_required=charter_required,
        charter_status=charter_status,
        lanes=lane_states,
        conflicts=plan.conflicts,
        history=[f"created at {_now_iso()}"],
    )
    _refresh_blocks(session)
    save_session(session, sessions_dir=sessions_dir)
    return session


def _refresh_blocks(session: LaneSession) -> None:
    """Mark lanes whose dependencies are unmet as blocked, otherwise pending."""

    completed_ids = {
        lane.lane_id for lane in session.lanes if lane.status == LANE_STATUS_DONE
    }
    for lane in session.lanes:
        if lane.status not in {LANE_STATUS_PENDING, LANE_STATUS_BLOCKED}:
            continue
        outstanding = [dep for dep in lane.dependencies if dep not in completed_ids]
        if outstanding:
            lane.status = LANE_STATUS_BLOCKED
            lane.notes = (
                f"Waiting on dependencies: {', '.join(outstanding)}."
            )
        else:
            lane.status = LANE_STATUS_PENDING
            lane.notes = ""


def next_ready_lane(session: LaneSession) -> LaneState | None:
    _refresh_blocks(session)
    for lane in session.lanes:
        if lane.status == LANE_STATUS_PENDING:
            return lane
    return None


def mark_lane_running(
    session: LaneSession, lane_id: str, *, sessions_dir: Path | None = None
) -> LaneState:
    lane = _find_lane(session, lane_id)
    _refresh_blocks(session)
    if lane.status == LANE_STATUS_DONE:
        raise ValueError(f"Lane {lane_id} is already done.")
    if lane.status == LANE_STATUS_BLOCKED:
        raise ValueError(
            f"Lane {lane_id} is blocked: {lane.notes or 'unmet dependencies'}."
        )
    lane.status = LANE_STATUS_RUNNING
    session.history.append(f"{_now_iso()} {lane_id} -> running")
    save_session(session, sessions_dir=sessions_dir)
    return lane


def mark_lane_in_progress(
    session: LaneSession, lane_id: str, *, sessions_dir: Path | None = None
) -> LaneState:
    """Backward-compatible alias for older callers."""

    return mark_lane_running(session, lane_id, sessions_dir=sessions_dir)


def complete_lane(
    session: LaneSession,
    lane_id: str,
    *,
    note: str = "",
    sessions_dir: Path | None = None,
) -> LaneState:
    lane = _find_lane(session, lane_id)
    lane.status = LANE_STATUS_DONE
    lane.completed_at = _now_iso()
    if note:
        lane.notes = note
    session.history.append(f"{_now_iso()} {lane_id} -> done")
    _refresh_blocks(session)
    if all(item.status == LANE_STATUS_DONE for item in session.lanes):
        session.status = SESSION_STATUS_COMPLETED
        session.history.append(f"{_now_iso()} session -> completed")
    save_session(session, sessions_dir=sessions_dir)
    return lane


def _find_lane(session: LaneSession, lane_id: str) -> LaneState:
    for lane in session.lanes:
        if lane.lane_id == lane_id:
            return lane
    raise KeyError(f"Unknown lane '{lane_id}' in session {session.session_id}.")


def format_session(session: LaneSession) -> str:
    """Return a human-readable summary of a lane session."""

    _refresh_blocks(session)
    lines = [
        f"Lane session: {session.session_id}",
        f"  project: {session.project_name}",
        f"  status: {session.status}",
        f"  created: {session.created_at}",
        f"  updated: {session.updated_at}",
    ]
    if session.git_head:
        lines.append(f"  git HEAD at create: {session.git_head}")
    if session.charter_required:
        lines.append(f"  charter status: {session.charter_status or 'unknown'}")
    if session.conflicts:
        lines.append("  conflicts:")
        lines.extend(f"    - {c}" for c in session.conflicts)
    lines.append("  lanes:")
    for lane in session.lanes:
        deps = ",".join(lane.dependencies) or "(none)"
        lines.append(
            f"    - {lane.lane_id} [{lane.status}] {lane.agent}/{lane.model} "
            f"effort={lane.effort} edits={lane.can_edit_files} deps={deps}"
        )
        if lane.packet_path:
            lines.append(f"        packet: {lane.packet_path}")
        if lane.run_command_hint:
            lines.append(f"        hint: {lane.run_command_hint}")
        if lane.notes:
            lines.append(f"        note: {lane.notes}")
    return "\n".join(lines)


def format_status(session: LaneSession) -> str:
    """Return a compact status view for a lane session."""

    _refresh_blocks(session)
    counts = {status: 0 for status in VALID_LANE_STATUSES}
    for lane in session.lanes:
        counts[lane.status] = counts.get(lane.status, 0) + 1
    next_lane = next_ready_lane(session)
    lines = [
        f"Lane session: {session.session_id}",
        f"  status: {session.status}",
        "  lanes: "
        + ", ".join(f"{status}={counts.get(status, 0)}" for status in VALID_LANE_STATUSES),
    ]
    if next_lane is not None:
        lines.append(f"  next: {next_lane.lane_id} ({next_lane.agent})")
        lines.append(f"  packet: {next_lane.packet_path}")
        lines.append(f"  hint: {next_lane.run_command_hint}")
    else:
        lines.append("  next: (none)")
    return "\n".join(lines)


def next_ready_lane_for_agent(session: LaneSession, agent: str) -> LaneState | None:
    """Return the next unblocked pending lane for an agent."""

    normalized = agent.strip().lower()
    _refresh_blocks(session)
    for lane in session.lanes:
        if lane.agent == normalized and lane.status == LANE_STATUS_PENDING:
            return lane
    return None
