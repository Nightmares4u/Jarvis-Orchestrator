"""State and context helpers for the Jarvis CLI."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
STATE_DIR = ROOT_DIR / "_ai_state"

CONSTITUTION_PATH = STATE_DIR / "CONSTITUTION.md"
CURRENT_STATE_PATH = STATE_DIR / "CURRENT_STATE.md"
PROJECTS_PATH = STATE_DIR / "PROJECTS.md"
TASKS_PATH = STATE_DIR / "TASKS.md"
AGENT_LOG_PATH = STATE_DIR / "AGENT_LOG.md"


AGENT_ROLE_GUIDANCE = {
    "gemini": (
        "Gemini role: high-context audit, reasoning, document/repo analysis, "
        "and task-packet generation. Do not edit files or execute code."
    ),
    "codex": (
        "Codex role: controlled code execution for scoped implementation tasks. "
        "Avoid broad rewrites; inspect first, edit narrowly, verify, and report."
    ),
    "claude": (
        "Claude role: nuclear option for complex refactors, hard debugging, "
        "or second-opinion architecture review after escalation criteria are met."
    ),
    "qwen": (
        "Qwen role: local dispatcher and state writer. Log facts, preserve state, "
        "and do not make unsupported product or architecture judgments."
    ),
}


STRICT_SAFETY_RULES = [
    "User is final authority.",
    "No parallel edits.",
    "No silent state writes.",
    "No agent approves its own work.",
    "Every execution task needs a written objective.",
    "Every code change needs git status before and after.",
    "Do not use API keys unless the user explicitly authorizes it.",
    "Do not call Gemini, Claude, OpenAI, or Ollama unless the user explicitly authorizes it.",
    "Keep work scoped to the named project and written objective.",
]


def _timestamp() -> str:
    """Return a compact local timestamp for state entries."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _state_path(filename: str) -> Path:
    return STATE_DIR / filename


def load_text(path: str) -> str:
    """Load a UTF-8 text file, raising a readable error when it is missing."""
    file_path = Path(path).expanduser()
    if not file_path.is_absolute():
        file_path = ROOT_DIR / file_path

    try:
        return file_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Missing required file: {file_path}") from exc
    except OSError as exc:
        raise OSError(f"Could not read file {file_path}: {exc}") from exc


def append_text(path: str, content: str) -> None:
    """Append UTF-8 text to a file, creating parent directories when needed."""
    file_path = Path(path).expanduser()
    if not file_path.is_absolute():
        file_path = ROOT_DIR / file_path

    try:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open("a", encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        raise OSError(f"Could not append to file {file_path}: {exc}") from exc


def load_project_registry() -> dict:
    """Parse _ai_state/PROJECTS.md into a dictionary keyed by project name."""
    raw = load_text(str(PROJECTS_PATH))
    projects = {}
    current_name = None
    current_project = None

    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            current_name = stripped[3:].strip()
            if current_name:
                current_project = {
                    "name": current_name,
                    "path": "",
                    "status": "",
                    "purpose": "",
                }
                projects[current_name] = current_project
            continue

        if not current_project or ":" not in stripped:
            continue

        key, value = stripped.split(":", 1)
        normalized_key = key.strip().lower()
        if normalized_key in {"path", "status", "purpose"}:
            current_project[normalized_key] = value.strip()

    return projects


def get_project(project_name: str) -> dict:
    """Return a project registry entry or raise a readable unknown-project error."""
    projects = load_project_registry()
    key = project_name.strip()
    if key in projects:
        return projects[key]

    lowered = key.lower()
    for name, project in projects.items():
        if name.lower() == lowered:
            return project

    available = ", ".join(sorted(projects)) or "none"
    raise KeyError(f"Unknown project '{project_name}'. Available projects: {available}")


def load_global_context() -> str:
    """Combine the core Jarvis state files into one markdown context block."""
    sections = [
        ("CONSTITUTION.md", load_text(str(CONSTITUTION_PATH))),
        ("CURRENT_STATE.md", load_text(str(CURRENT_STATE_PATH))),
        ("PROJECTS.md", load_text(str(PROJECTS_PATH))),
    ]
    return "\n\n".join(f"## {title}\n\n{content.strip()}" for title, content in sections)


def create_task(project_name: str, objective: str) -> str:
    """Append a timestamped task entry and return the task identifier."""
    project = get_project(project_name)
    timestamp = _timestamp()
    task_id = f"{project['name']}-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    entry = (
        f"\n## {task_id}\n"
        f"Timestamp: {timestamp}\n"
        f"Project: {project['name']}\n"
        f"Objective: {objective.strip()}\n"
    )
    if not TASKS_PATH.exists():
        append_text(str(TASKS_PATH), "# Jarvis Tasks\n")
    append_text(str(TASKS_PATH), entry)
    return task_id


def append_agent_log(entry: str) -> None:
    """Append a timestamped entry to the Jarvis agent log."""
    if not AGENT_LOG_PATH.exists():
        append_text(str(AGENT_LOG_PATH), "# Jarvis Agent Log\n")
    append_text(str(AGENT_LOG_PATH), f"\n- {_timestamp()} - {entry.strip()}\n")


def format_project(project: dict) -> str:
    """Format one project registry entry for humans and packets."""
    return (
        f"- Name: {project.get('name', '')}\n"
        f"- Path: {project.get('path', '')}\n"
        f"- Status: {project.get('status', '')}\n"
        f"- Purpose: {project.get('purpose', '')}"
    )


def build_context_packet(project_name: str, objective: str) -> str:
    """Build a markdown packet with global context, project details, and rules."""
    project = get_project(project_name)
    roles = "\n".join(f"- {role}: {guidance}" for role, guidance in AGENT_ROLE_GUIDANCE.items())
    rules = "\n".join(f"- {rule}" for rule in STRICT_SAFETY_RULES)

    return (
        "# Jarvis Context Packet\n\n"
        "## Global Jarvis Context\n\n"
        f"{load_global_context()}\n\n"
        "## Project Registry Entry\n\n"
        f"{format_project(project)}\n\n"
        "## Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Recommended Agent Roles\n\n"
        f"{roles}\n\n"
        "## Strict Safety Rules\n\n"
        f"{rules}\n"
    )


def build_role_packet(project_name: str, objective: str, agent: str) -> str:
    """Build a role-specific prompt packet for one supported agent."""
    normalized_agent = agent.strip().lower()
    if normalized_agent not in AGENT_ROLE_GUIDANCE:
        available = ", ".join(sorted(AGENT_ROLE_GUIDANCE))
        raise KeyError(f"Unknown agent '{agent}'. Available agents: {available}")

    return (
        f"# Jarvis {normalized_agent.title()} Prompt Packet\n\n"
        "## Role Emphasis\n\n"
        f"{AGENT_ROLE_GUIDANCE[normalized_agent]}\n\n"
        f"{build_context_packet(project_name, objective)}"
    )
