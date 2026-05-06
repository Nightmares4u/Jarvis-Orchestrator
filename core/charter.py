"""Project charter files and approval gates for Jarvis.

The charter foundation is local-only. It creates durable planning files under
memory/projects/<project>/ and exposes a small status gate so implementation
lanes can be blocked until the user approves the project plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from core import planner
from core import state


STATUS_DRAFT = "draft"
STATUS_UNDER_REVIEW = "under_review"
STATUS_APPROVED = "approved"
STATUS_IMPLEMENTATION_STARTED = "implementation_started"
VALID_STATUSES = (
    STATUS_DRAFT,
    STATUS_UNDER_REVIEW,
    STATUS_APPROVED,
    STATUS_IMPLEMENTATION_STARTED,
)
APPROVED_OR_LATER = (STATUS_APPROVED, STATUS_IMPLEMENTATION_STARTED)

CHARTER_FILES = (
    "PROJECT_CHARTER.md",
    "CONSTRAINTS.md",
    "PRODUCT_REQUIREMENTS.md",
    "ARCHITECTURE_DECISIONS.md",
    "MVP_SCOPE.md",
    "IMPLEMENTATION_PLAN.md",
    "OPEN_QUESTIONS.md",
    "CURRENT_STATE.md",
)

HRM_TEMPLATE_SECTIONS = (
    "employees",
    "branches",
    "departments/teams",
    "roles/permissions",
    "attendance logs",
    "shifts",
    "late/absent rules",
    "leave basics",
    "payroll-ready summaries",
    "admin dashboard",
    "audit/history",
    "reporting",
)

IMPLEMENTATION_KEYWORDS = (
    "implement",
    "build",
    "code",
    "create",
    "add",
    "wire",
    "scaffold",
    "integrate",
    "migrate",
    "refactor",
    "rearchitect",
)


@dataclass(frozen=True)
class CharterSummary:
    """Summary of a project's local charter state."""

    project_name: str
    project_dir: Path
    status: str
    files: tuple[Path, ...]

    def to_dict(self) -> dict:
        return {
            "project_name": self.project_name,
            "project_dir": str(self.project_dir),
            "status": self.status,
            "files": [str(path) for path in self.files],
        }


def project_slug(project_name: str) -> str:
    """Return the memory directory slug for a project name."""

    try:
        project = state.get_project(project_name)
        raw_name = str(project.get("name", "") or project_name)
    except KeyError:
        raw_name = project_name
    slug = re.sub(r"[^a-z0-9]+", "-", raw_name.strip().lower()).strip("-")
    return slug or "project"


def project_dir(project_name: str, *, memory_root: Path | None = None) -> Path:
    root = memory_root if memory_root is not None else state.PROJECT_MEMORY_DIR
    return root / project_slug(project_name)


def _is_hrm_project(project_name: str) -> bool:
    return project_slug(project_name) == "hrm" or "hrm" in project_name.lower()


def _header(title: str, project_name: str) -> str:
    return f"# {title}\n\nProject: {project_name}\n\n"


def _project_charter(project_name: str) -> str:
    return (
        _header("Project Charter", project_name)
        + f"Status: {STATUS_DRAFT}\n\n"
        "## Purpose\n\n"
        "- Define the project outcome before serious implementation starts.\n\n"
        "## Approval Gate\n\n"
        "- Serious implementation lanes stay blocked until status is approved.\n"
    )


def _constraints(project_name: str) -> str:
    return (
        _header("Constraints", project_name)
        + "- Do not start broad implementation before the charter is approved.\n"
        "- Keep MVP scope explicit.\n"
        "- Record architecture decisions before irreversible work.\n"
    )


def _requirements(project_name: str) -> str:
    lines = [_header("Product Requirements", project_name)]
    if _is_hrm_project(project_name):
        lines.append("## HRM Template Sections\n\n")
        lines.extend(f"- {section}\n" for section in HRM_TEMPLATE_SECTIONS)
        lines.append("\n")
    lines.append("## Requirements\n\n- Draft requirements go here.\n")
    return "".join(lines)


def _architecture_decisions(project_name: str) -> str:
    return (
        _header("Architecture Decisions", project_name)
        + "## Decisions\n\n- Pending.\n\n## Rejected Options\n\n- Pending.\n"
    )


def _mvp_scope(project_name: str) -> str:
    return (
        _header("MVP Scope", project_name)
        + "## In Scope\n\n- Pending.\n\n## Out of Scope\n\n- Pending.\n"
    )


def _implementation_plan(project_name: str) -> str:
    return (
        _header("Implementation Plan", project_name)
        + "## Lanes\n\n- Pending charter approval.\n\n## Verification\n\n- Pending.\n"
    )


def _open_questions(project_name: str) -> str:
    return _header("Open Questions", project_name) + "- Pending.\n"


def _current_state(project_name: str) -> str:
    return (
        _header("Current State", project_name)
        + f"- Charter status: {STATUS_DRAFT}\n"
        "- Implementation has not started.\n"
    )


TEMPLATE_BUILDERS = {
    "PROJECT_CHARTER.md": _project_charter,
    "CONSTRAINTS.md": _constraints,
    "PRODUCT_REQUIREMENTS.md": _requirements,
    "ARCHITECTURE_DECISIONS.md": _architecture_decisions,
    "MVP_SCOPE.md": _mvp_scope,
    "IMPLEMENTATION_PLAN.md": _implementation_plan,
    "OPEN_QUESTIONS.md": _open_questions,
    "CURRENT_STATE.md": _current_state,
}


def ensure_project_charter(
    project_name: str,
    *,
    memory_root: Path | None = None,
) -> CharterSummary:
    """Create missing charter files and return current charter summary."""

    target_dir = project_dir(project_name, memory_root=memory_root)
    target_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    for filename in CHARTER_FILES:
        path = target_dir / filename
        if not path.exists():
            path.write_text(TEMPLATE_BUILDERS[filename](project_name), encoding="utf-8")
        created.append(path)
    return CharterSummary(
        project_name=project_name,
        project_dir=target_dir,
        status=get_status(project_name, memory_root=memory_root),
        files=tuple(created),
    )


def get_status(project_name: str, *, memory_root: Path | None = None) -> str:
    """Read charter status from PROJECT_CHARTER.md, defaulting to draft."""

    path = project_dir(project_name, memory_root=memory_root) / "PROJECT_CHARTER.md"
    if not path.exists():
        return STATUS_DRAFT
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^Status:\s*([a-z_]+)\s*$", text, re.MULTILINE)
    if not match:
        return STATUS_DRAFT
    status = match.group(1).strip().lower()
    return status if status in VALID_STATUSES else STATUS_DRAFT


def set_status(
    project_name: str,
    status: str,
    *,
    memory_root: Path | None = None,
) -> CharterSummary:
    """Set a charter status after ensuring the charter files exist."""

    normalized = status.strip().lower()
    if normalized not in VALID_STATUSES:
        raise ValueError(
            f"Unsupported charter status '{status}'. "
            f"Expected one of: {', '.join(VALID_STATUSES)}."
        )
    summary = ensure_project_charter(project_name, memory_root=memory_root)
    charter_path = summary.project_dir / "PROJECT_CHARTER.md"
    text = charter_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"^Status:\s*[a-z_]+\s*$", text, re.MULTILINE):
        text = re.sub(
            r"^Status:\s*[a-z_]+\s*$",
            f"Status: {normalized}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    else:
        text = text.rstrip() + f"\n\nStatus: {normalized}\n"
    charter_path.write_text(text, encoding="utf-8")

    current_path = summary.project_dir / "CURRENT_STATE.md"
    if current_path.exists():
        current_text = current_path.read_text(encoding="utf-8", errors="replace")
        current_text = re.sub(
            r"^- Charter status:\s*[a-z_]+\s*$",
            f"- Charter status: {normalized}",
            current_text,
            count=1,
            flags=re.MULTILINE,
        )
        current_path.write_text(current_text, encoding="utf-8")

    return CharterSummary(
        project_name=project_name,
        project_dir=summary.project_dir,
        status=normalized,
        files=summary.files,
    )


def is_approved(project_name: str, *, memory_root: Path | None = None) -> bool:
    return get_status(project_name, memory_root=memory_root) in APPROVED_OR_LATER


def requires_approved_charter(objective: str, *, project_name: str = "") -> bool:
    """Return whether an objective should be gated on charter approval."""

    text = objective.strip().lower()
    if not text:
        return False
    impact = planner.classify_impact(objective)
    serious = planner.IMPACT_LEVELS.index(impact) >= planner.IMPACT_LEVELS.index("M2")
    implementation = any(
        re.search(rf"\b{re.escape(keyword)}\b", text)
        for keyword in IMPLEMENTATION_KEYWORDS
    )
    hrm_project = _is_hrm_project(project_name) or any(
        token in text for token in ("hrm", "attendance", "employee", "payroll")
    )
    return implementation and (serious or hrm_project)


def block_reason(project_name: str, status: str) -> str:
    return (
        f"Project charter for {project_name} is {status or STATUS_DRAFT}; "
        "approve the charter before running serious implementation lanes."
    )
