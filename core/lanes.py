"""Multi-lane packet planning for Jarvis.

This module decomposes one objective into parallel-safe agent lanes and writes
manual prompt packets. It does not launch agents or call external APIs.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
import re
import shlex
from typing import Any, Iterable

from core import model_registry
from core import planner
from core import state


SUPPORTED_AGENTS = ("codex", "gemini", "claude", "qwen")

DEFAULT_CONSTRAINTS = (
    "Do not auto-launch Codex, Gemini, Claude, or Qwen.",
    "Do not call external APIs.",
    "Do not install packages.",
    "Do not commit or push.",
    "Respect allowed_files and forbidden_files.",
    "Stop and report if the task needs files outside this lane.",
)

CODE_EXTENSIONS = (
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".css",
    ".html",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".sh",
)

DOC_EXTENSIONS = (".md", ".mdx", ".txt", ".rst")

DOCS_ONLY_KEYWORDS = (
    "docs",
    "documentation",
    "readme",
    "memory",
    "notes",
    "checklist",
    "changelog",
    "summary",
    "summarize",
    "document",
)

CODE_KEYWORDS = (
    "implement",
    "fix",
    "code",
    "test",
    "tests",
    "cli",
    "shell",
    "module",
    "function",
    "class",
    "routing",
    "planner",
    "refactor",
    "bug",
)

HIGH_RISK_KEYWORDS = (
    "high-risk",
    "high risk",
    "critical",
    "release-critical",
    "architecture",
    "architectural",
    "audit",
    "core",
    "routing",
    "orchestration",
    "multi-agent",
    "planner",
    "v1.0",
    "alpha",
    "refactor",
    "rearchitect",
    "redesign",
)


@dataclass(frozen=True)
class Lane:
    """A single manual agent packet lane."""

    lane_id: str
    agent: str
    objective: str
    allowed_files: tuple[str, ...] = field(default_factory=tuple)
    forbidden_files: tuple[str, ...] = field(default_factory=tuple)
    dependencies: tuple[str, ...] = field(default_factory=tuple)
    expected_output: str = ""
    can_edit_files: bool = False
    parallel_safe: bool = True
    run_command_hint: str = ""
    model: str = ""
    effort: str = ""
    constraints: tuple[str, ...] = DEFAULT_CONSTRAINTS
    safety_notes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        normalized_agent = self.agent.strip().lower()
        if normalized_agent not in SUPPORTED_AGENTS:
            raise ValueError(
                f"Unsupported lane agent '{self.agent}'. "
                f"Supported agents: {', '.join(SUPPORTED_AGENTS)}."
            )
        object.__setattr__(self, "agent", normalized_agent)

        if not self.model:
            object.__setattr__(
                self, "model", model_registry.default_model_for_agent(normalized_agent)
            )
        if not self.effort:
            object.__setattr__(
                self,
                "effort",
                model_registry.default_effort_for_agent(normalized_agent),
            )
        if not self.run_command_hint:
            object.__setattr__(
                self, "run_command_hint", default_run_command_hint(normalized_agent)
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "lane_id": self.lane_id,
            "agent": self.agent,
            "model": self.model,
            "effort": self.effort,
            "objective": self.objective,
            "allowed_files": list(self.allowed_files),
            "forbidden_files": list(self.forbidden_files),
            "dependencies": list(self.dependencies),
            "expected_output": self.expected_output,
            "can_edit_files": self.can_edit_files,
            "parallel_safe": self.parallel_safe,
            "run_command_hint": self.run_command_hint,
            "constraints": list(self.constraints),
            "safety_notes": list(self.safety_notes),
        }


@dataclass(frozen=True)
class LanePlan:
    """A complete lane plan for one user objective."""

    original_user_objective: str
    project_name: str
    lanes: tuple[Lane, ...]
    conflicts: tuple[str, ...] = field(default_factory=tuple)

    @property
    def parallel_safe(self) -> bool:
        return not self.conflicts and all(lane.parallel_safe for lane in self.lanes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_user_objective": self.original_user_objective,
            "project_name": self.project_name,
            "parallel_safe": self.parallel_safe,
            "conflicts": list(self.conflicts),
            "lanes": [lane.to_dict() for lane in self.lanes],
        }


def default_run_command_hint(agent: str) -> str:
    """Return the manual command hint for a lane agent."""

    normalized = agent.strip().lower()
    if normalized == "codex":
        return "codex  # paste this lane packet manually"
    if normalized == "gemini":
        return "gemini  # paste this lane packet manually; do not call API from Jarvis"
    if normalized == "claude":
        return "claude  # paste this audit packet manually only after approval"
    if normalized == "qwen":
        return "python3 cli.py route jarvis <objective> --dry-run-agent"
    return f"{normalized}  # paste this lane packet manually"


def _contains_any(text: str, keywords: Iterable[str]) -> bool:
    return any(re.search(rf"\b{re.escape(keyword)}\b", text) for keyword in keywords)


def _is_docs_only_objective(text: str) -> bool:
    return _contains_any(text, DOCS_ONLY_KEYWORDS) and not _contains_any(
        text, CODE_KEYWORDS
    )


def _is_hrm_or_attendance_objective(text: str) -> bool:
    return _contains_any(text, ("hrm", "attendance", "employee", "employees"))


def _needs_claude_audit(objective: str, project_name: str) -> bool:
    text = objective.strip().lower()
    if not text:
        return False

    decision = planner.decide(
        objective,
        project_name=project_name,
        usage_state={
            "mode": "advisory",
            "qwen": "healthy",
            "gemini": "abundant",
            "codex": "healthy",
            "claude": "healthy",
            "gpt": "unknown",
        },
    )
    serious_impact = decision.impact_level in {"M3", "H1", "H2", "H3"}
    project_is_jarvis = project_name.strip().lower() == "jarvis"
    high_risk_terms = _contains_any(text, HIGH_RISK_KEYWORDS)
    if project_is_jarvis and high_risk_terms and _contains_any(
        text,
        (
            "routing",
            "router",
            "core",
            "architecture",
            "orchestration",
            "planner",
            "safety",
        ),
    ):
        return True
    return serious_impact and (project_is_jarvis or high_risk_terms)


def _codex_implementation_lane(objective: str) -> Lane:
    return Lane(
        lane_id="codex_implementation",
        agent="codex",
        objective=(
            "Implement the code and tests needed for the user objective. "
            "Keep edits scoped and report verification."
        ),
        allowed_files=("core/**", "tests/**", "cli.py", "jarvis"),
        forbidden_files=("memory/**", "_ai_state/**", ".env", ".env.*"),
        expected_output=(
            "Files changed, tests run, implementation notes, and any blocked scope."
        ),
        can_edit_files=True,
        run_command_hint="codex  # paste _ai_state/runs/<lane-packet>.md manually",
    )


def _gemini_docs_memory_lane(objective: str) -> Lane:
    return Lane(
        lane_id="gemini_docs_memory",
        agent="gemini",
        objective=(
            "Update documentation, memory, checklists, or task notes relevant "
            "to the objective without touching source code."
        ),
        allowed_files=("memory/**", "_ai_state/*.md", "README.md", "docs/**"),
        forbidden_files=("core/**", "tests/**", "cli.py", "jarvis", ".env", ".env.*"),
        expected_output=(
            "Documentation or memory updates, checklist notes, and open questions."
        ),
        can_edit_files=True,
        run_command_hint="gemini  # paste _ai_state/runs/<lane-packet>.md manually",
    )


def _gemini_review_lane(objective: str) -> Lane:
    return Lane(
        lane_id="gemini_review",
        agent="gemini",
        objective=(
            "Review the Codex implementation lane output and resulting diff. "
            "Do not edit files; produce findings and approval/blocking notes."
        ),
        allowed_files=("git diff", "test output", "codex_implementation report"),
        forbidden_files=(".env", ".env.*", "secrets/**"),
        dependencies=("codex_implementation",),
        expected_output=(
            "Prioritized review findings, test gaps, and whether the lane is acceptable."
        ),
        can_edit_files=False,
        run_command_hint="gemini  # paste Codex output plus this review packet manually",
    )


def _claude_architecture_audit_lane(objective: str) -> Lane:
    return Lane(
        lane_id="claude_architecture_audit",
        agent="claude",
        model="claude-opus-4.7",
        effort="high",
        objective=(
            "Audit the architecture, routing, and safety implications of the "
            "objective. Do not edit files by default; return a plan and risks."
        ),
        allowed_files=("core/**", "tests/**", "cli.py", "jarvis", "memory/**"),
        forbidden_files=(".env", ".env.*", "secrets/**"),
        dependencies=(),
        expected_output=(
            "Architecture audit, risks, sequencing advice, and files that should not overlap."
        ),
        can_edit_files=False,
        run_command_hint="claude  # paste _ai_state/runs/<lane-packet>.md manually",
    )


def _editable_files(lane: Lane) -> set[str]:
    return set(lane.allowed_files) if lane.can_edit_files else set()


def _is_codex_owned_path(file_path: str) -> bool:
    if file_path in {"cli.py", "jarvis"}:
        return True
    if file_path.startswith(("core/", "tests/", "src/", "app/", "lib/")):
        return True
    if file_path.endswith(CODE_EXTENSIONS) and not file_path.endswith(DOC_EXTENSIONS):
        return True
    return any(token in file_path for token in ("**/*.py", "**/*.ts", "**/*.tsx"))


def _is_gemini_owned_path(file_path: str) -> bool:
    if file_path.startswith(("memory/", "docs/", "_ai_state/")):
        return True
    if file_path in {"README.md", "CHANGELOG.md", "checklist.md"}:
        return True
    if file_path.endswith(DOC_EXTENSIONS):
        return True
    return any(token in file_path.lower() for token in ("doc", "memory", "checklist"))


def detect_lane_conflicts(lanes: Iterable[Lane]) -> tuple[str, ...]:
    """Return conflict descriptions for lane ownership and parallel safety."""

    conflicts: list[str] = []
    editable_by_file: dict[str, str] = {}

    for lane in lanes:
        if lane.can_edit_files and lane.agent == "claude":
            conflicts.append(
                f"{lane.lane_id} is a Claude lane with file edits enabled; "
                "Claude lanes are audit/plan only by default."
            )

        if lane.can_edit_files and lane.agent == "codex":
            for file_path in lane.allowed_files:
                if not _is_codex_owned_path(file_path):
                    conflicts.append(
                        f"{lane.lane_id} lets Codex edit non-code ownership path {file_path}."
                    )

        if lane.can_edit_files and lane.agent == "gemini":
            for file_path in lane.allowed_files:
                if not _is_gemini_owned_path(file_path):
                    conflicts.append(
                        f"{lane.lane_id} lets Gemini edit non-doc ownership path {file_path}."
                    )

        for file_path in sorted(_editable_files(lane)):
            previous_lane_id = editable_by_file.get(file_path)
            if previous_lane_id:
                conflicts.append(
                    f"{previous_lane_id} and {lane.lane_id} both edit {file_path}."
                )
            else:
                editable_by_file[file_path] = lane.lane_id

    return tuple(dict.fromkeys(conflicts))


def apply_parallel_safety(lanes: Iterable[Lane]) -> tuple[tuple[Lane, ...], tuple[str, ...]]:
    """Mark lanes unsafe when edit ownership or same-file conflicts exist."""

    lane_tuple = tuple(lanes)
    conflicts = detect_lane_conflicts(lane_tuple)
    if not conflicts:
        return lane_tuple, ()

    reason = " ".join(conflicts)
    updated = tuple(
        replace(lane, parallel_safe=False, safety_notes=lane.safety_notes + (reason,))
        for lane in lane_tuple
    )
    return updated, conflicts


def plan_lanes(objective: str, *, project_name: str = "jarvis") -> LanePlan:
    """Plan parallel-safe manual lanes for a user objective."""

    normalized_objective = objective.strip()
    text = normalized_objective.lower()
    if not normalized_objective:
        lane = Lane(
            lane_id="qwen_intake",
            agent="qwen",
            objective="Ask the user for a non-empty objective before planning lanes.",
            allowed_files=(),
            forbidden_files=(".env", ".env.*"),
            expected_output="Clarifying question for the missing objective.",
            can_edit_files=False,
            parallel_safe=True,
        )
        return LanePlan(normalized_objective, project_name, (lane,), ())

    if _is_docs_only_objective(text):
        lanes: tuple[Lane, ...] = (_gemini_docs_memory_lane(normalized_objective),)
    else:
        lanes = (
            _codex_implementation_lane(normalized_objective),
            _gemini_docs_memory_lane(normalized_objective),
            _gemini_review_lane(normalized_objective),
        )

    if _is_hrm_or_attendance_objective(text):
        lanes = tuple(
            replace(
                lane,
                objective=(
                    lane.objective
                    + " Treat HRM/attendance context as project-specific and avoid broad assumptions."
                ),
            )
            for lane in lanes
        )

    if _needs_claude_audit(normalized_objective, project_name):
        lanes = lanes + (_claude_architecture_audit_lane(normalized_objective),)

    checked_lanes, conflicts = apply_parallel_safety(lanes)
    return LanePlan(
        original_user_objective=normalized_objective,
        project_name=project_name,
        lanes=checked_lanes,
        conflicts=conflicts,
    )


def build_lane_packet(
    lane: Lane,
    *,
    original_user_objective: str,
    project_name: str = "jarvis",
) -> str:
    """Render a lane packet as markdown."""

    constraints = "\n".join(f"- {item}" for item in lane.constraints)
    allowed_files = "\n".join(f"- {item}" for item in lane.allowed_files) or "- (none)"
    forbidden_files = (
        "\n".join(f"- {item}" for item in lane.forbidden_files) or "- (none)"
    )
    dependencies = "\n".join(f"- {item}" for item in lane.dependencies) or "- (none)"
    safety_notes = "\n".join(f"- {item}" for item in lane.safety_notes) or "- (none)"

    return (
        "# Jarvis Lane Packet\n\n"
        f"- Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- Project: {project_name}\n"
        f"- Lane ID: {lane.lane_id}\n"
        f"- Agent: {lane.agent}\n"
        f"- Model: {lane.model}\n"
        f"- Effort: {lane.effort}\n"
        f"- Can edit files: {lane.can_edit_files}\n"
        f"- Parallel safe: {lane.parallel_safe}\n\n"
        "## Original User Objective\n\n"
        f"{original_user_objective.strip()}\n\n"
        "## Lane Objective\n\n"
        f"{lane.objective.strip()}\n\n"
        "## Agent / Model / Effort\n\n"
        f"- agent: {lane.agent}\n"
        f"- model: {lane.model}\n"
        f"- effort: {lane.effort}\n\n"
        "## Allowed Files\n\n"
        f"{allowed_files}\n\n"
        "## Forbidden Files\n\n"
        f"{forbidden_files}\n\n"
        "## Dependencies\n\n"
        f"{dependencies}\n\n"
        "## Constraints\n\n"
        f"{constraints}\n\n"
        "## Expected Output\n\n"
        f"{lane.expected_output.strip()}\n\n"
        "## Parallel Safety Notes\n\n"
        f"{safety_notes}\n\n"
        "## Run Command Hint\n\n"
        f"{lane.run_command_hint}\n"
    )


def write_lane_packets(plan: LanePlan, *, runs_dir: Path | None = None) -> list[Path]:
    """Write all lane packets under _ai_state/runs/ and return their paths."""

    target_dir = runs_dir if runs_dir is not None else state.STATE_DIR / "runs"
    target_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    paths: list[Path] = []

    for lane in plan.lanes:
        filename = f"{timestamp}-{lane.lane_id}-packet.md"
        path = target_dir / filename
        packet = build_lane_packet(
            lane,
            original_user_objective=plan.original_user_objective,
            project_name=plan.project_name,
        )
        path.write_text(packet.rstrip() + "\n", encoding="utf-8")
        paths.append(path)

    return paths


def format_lane_plan(plan: LanePlan, packet_paths: Iterable[Path] = ()) -> str:
    """Return a readable CLI summary for a lane plan."""

    path_by_lane = {path.name.split("-", 2)[-1]: path for path in packet_paths}
    lines = [
        "Lane plan:",
        f"  project: {plan.project_name}",
        f"  parallel_safe: {plan.parallel_safe}",
    ]
    if plan.conflicts:
        lines.append("  conflicts:")
        lines.extend(f"    - {conflict}" for conflict in plan.conflicts)
    lines.append("  lanes:")
    for lane in plan.lanes:
        packet_path = next(
            (
                path
                for key, path in path_by_lane.items()
                if key == f"{lane.lane_id}-packet.md"
            ),
            None,
        )
        display_path = ""
        if packet_path is not None:
            try:
                display_path = str(packet_path.relative_to(state.ROOT_DIR))
            except ValueError:
                display_path = str(packet_path)
        lines.append(
            "    - "
            f"{lane.lane_id}: {lane.agent}/{lane.model} effort={lane.effort} "
            f"edit={lane.can_edit_files} parallel_safe={lane.parallel_safe}"
        )
        if display_path:
            lines.append(f"      packet: {display_path}")
        lines.append(f"      hint: {lane.run_command_hint}")
    return "\n".join(lines)


def command_hint_for_cli(project_name: str, objective: str) -> str:
    """Return the command to regenerate a lane plan."""

    return (
        "python3 cli.py lanes plan "
        f"{shlex.quote(project_name)} {shlex.quote(objective.strip())}"
    )
