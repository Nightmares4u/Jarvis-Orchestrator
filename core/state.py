"""State and context helpers for the Jarvis CLI."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import subprocess


ROOT_DIR = Path(__file__).resolve().parents[1]
STATE_DIR = ROOT_DIR / "_ai_state"
MEMORY_DIR = ROOT_DIR / "memory"
PROJECT_MEMORY_DIR = MEMORY_DIR / "projects"
MEMORY_FILES = [
    "USER_PROFILE.md",
    "GLOBAL_PREFERENCES.md",
    "CODING_STANDARDS.md",
    "BUSINESS_CONTEXT.md",
    "AGENT_LESSONS.md",
    "PROJECT_PATTERNS.md",
    "MODEL_ROUTING.md",
    "USAGE_POLICY.md",
    "MAINTENANCE.md",
    "USER_NOTES.md",
]
PROJECT_MEMORY_FILES = [
    "{slug_upper}_CONTEXT.md",
    "ARCHITECTURE.md",
    "DECISIONS.md",
    "TASKS.md",
    "CURRENT_STATE.md",
]
USER_NOTES_PATH = MEMORY_DIR / "USER_NOTES.md"
MAX_MEMORY_CONTEXT_CHARS = 20000
MAX_PROJECT_MEMORY_CONTEXT_CHARS = 20000
MAX_GEMINI_REVIEW_DIFF_CHARS = 60000
MAX_GEMINI_REVIEW_UNTRACKED_CHARS = 40000

CONSTITUTION_PATH = STATE_DIR / "CONSTITUTION.md"
CURRENT_STATE_PATH = STATE_DIR / "CURRENT_STATE.md"
PROJECTS_PATH = STATE_DIR / "PROJECTS.md"
TASKS_PATH = STATE_DIR / "TASKS.md"
AGENT_LOG_PATH = STATE_DIR / "AGENT_LOG.md"
EXTERNAL_PROJECT_STATE_FILES = [
    "CURRENT_STATE.md",
    "PLANS.md",
    "DECISIONS.md",
    "TASKS.md",
    "AGENT_LOG.md",
]
ALLOWED_PROJECT_CONTEXT_EXTENSIONS = {
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".md",
    ".mdx",
    ".json",
    ".css",
    ".txt",
}
ALLOWED_REVIEW_UNTRACKED_EXTENSIONS = {
    ".py",
    ".md",
    ".txt",
    ".json",
    ".toml",
    ".yaml",
    ".yml",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".css",
    ".html",
}
EXCLUDED_PROJECT_CONTEXT_PARTS = {
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "out",
    "coverage",
    "public",
}
EXCLUDED_REVIEW_UNTRACKED_PARTS = {
    "__pycache__",
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    "out",
}
EXCLUDED_REVIEW_UNTRACKED_NAMES = {
    "id_ed25519",
    "id_rsa",
}
MAX_PROJECT_CONTEXT_FILE_BYTES = 250 * 1024
PROJECT_CONTEXT_PREFERRED_PREFIXES = (
    "evernest/src/app",
    "evernest/src/components",
    "evernest/src/data",
    "src/app",
    "src/components",
    "src/data",
)
OBJECTIVE_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "this",
    "that",
    "section",
    "copy",
    "improve",
    "update",
    "change",
    "make",
    "page",
    "pages",
}
EVERNEST_RELEVANCE_KEYWORDS = {
    "b2b",
    "partner",
    "partners",
    "partnership",
    "partnerships",
    "consultant",
    "consultants",
    "agent",
    "agents",
    "referral",
    "referrals",
    "recruiter",
    "recruitment",
    "institution",
    "university",
    "universities",
}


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
    "hermes": (
        "Hermes role: future orchestration layer. Prepare design notes only; "
        "runtime execution is not implemented."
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


EVERNEST_BUSINESS_CONTEXT = """\
- Legal company name: EN Consultants (Pvt) Ltd.
- Public/trading brand: EverNest Consultants.
- Business type: study visa, immigration, academic recruitment, and education consultancy.
- B2B partners are education consultants, visa agents, immigration consultants, recruiters, and sub-agents.
- The B2B/partner section must not mention homeowners, plumbing, property managers, real estate agents, repairs, or home services.
- Brand tone: premium, institutional, trustworthy, red/blue, conversion-focused, not overhyped.
- Focus B2B copy on education consultants, sub-agents, visa/immigration partners, student recruitment, university access, application processing, and case referrals.
"""


GEMINI_CONTEXT_GUARDRAILS = [
    "Do not invent unrelated industries.",
    "If business context is unclear, ask for clarification instead of assuming.",
    (
        "For EverNest, never frame partners as homeowners, plumbers, real estate "
        "agents, property managers, repairs, or home services."
    ),
    (
        "For EverNest B2B copy, focus on education consultants, sub-agents, "
        "visa/immigration partners, student recruitment, university access, "
        "application processing, and case referrals."
    ),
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


def _load_optional_text(path: Path) -> str | None:
    """Return UTF-8 file contents when available, otherwise None."""
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8")
    except OSError:
        return None
    return None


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


def load_memory_context(max_chars: int = MAX_MEMORY_CONTEXT_CHARS) -> str:
    """Load and combine persistent memory files into one bounded markdown block.

    Returns a single string suitable for injection into agent prompts. Files
    that are missing or empty are skipped. The combined output is truncated to
    max_chars and a truncation notice is appended.
    """
    if not MEMORY_DIR.is_dir():
        return "## Persistent Memory\n\nNo memory directory present at memory/."

    sections: list[str] = ["## Persistent Memory"]
    used_chars = len(sections[0]) + 2
    truncated = False
    found_any = False

    for filename in MEMORY_FILES:
        path = MEMORY_DIR / filename
        content = _load_optional_text(path)
        if content is None:
            continue
        body = content.strip()
        if not body:
            continue

        found_any = True
        header = f"\n\n### memory/{filename}\n\n"
        remaining = max_chars - used_chars - len(header)
        if remaining <= 0:
            truncated = True
            break

        if len(body) > remaining:
            body = body[:remaining].rstrip()
            truncated = True

        section = f"{header}{body}"
        sections.append(section)
        used_chars += len(section)

        if truncated:
            break

    if not found_any:
        return (
            "## Persistent Memory\n\nNo readable memory files found in memory/."
        )

    if truncated:
        sections.append(
            "\n\n_Memory truncated because combined size exceeded the context cap._"
        )

    return "".join(sections)


def _project_memory_slug(project_name: str, project: dict) -> str:
    raw_name = str(project.get("name", "") or project_name).strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", raw_name).strip("-")
    return slug or "project"


def _project_memory_file_order(slug: str) -> list[str]:
    slug_upper = slug.upper().replace("-", "_")
    preferred = [
        filename.format(slug_upper=slug_upper) for filename in PROJECT_MEMORY_FILES
    ]
    return preferred


def load_project_memory_context(
    project_name: str,
    max_chars: int = MAX_PROJECT_MEMORY_CONTEXT_CHARS,
) -> str:
    """Load bounded project-specific memory from memory/projects/<project>/."""
    project = get_project(project_name)
    slug = _project_memory_slug(project_name, project)
    project_memory_dir = PROJECT_MEMORY_DIR / slug

    if not project_memory_dir.is_dir():
        return (
            "## Project Memory\n\n"
            f"No project memory directory present at memory/projects/{slug}."
        )

    preferred = _project_memory_file_order(slug)
    preferred_set = set(preferred)
    extra_files = sorted(
        path.name
        for path in project_memory_dir.glob("*.md")
        if path.name not in preferred_set
    )
    ordered_files = preferred + extra_files

    sections: list[str] = [f"## Project Memory: {project.get('name', project_name)}"]
    used_chars = len(sections[0]) + 2
    found_any = False
    truncated = False

    for filename in ordered_files:
        path = project_memory_dir / filename
        content = _load_optional_text(path)
        if content is None:
            continue
        body = content.strip()
        if not body:
            continue

        found_any = True
        header = f"\n\n### memory/projects/{slug}/{filename}\n\n"
        remaining = max_chars - used_chars - len(header)
        if remaining <= 0:
            truncated = True
            break

        if len(body) > remaining:
            body = body[:remaining].rstrip()
            truncated = True

        section = f"{header}{body}"
        sections.append(section)
        used_chars += len(section)

        if truncated:
            break

    if not found_any:
        return (
            f"## Project Memory: {project.get('name', project_name)}\n\n"
            f"No readable project memory files found in memory/projects/{slug}."
        )

    if truncated:
        sections.append(
            "\n\n_Project memory truncated because combined size exceeded the context cap._"
        )

    return "".join(sections)


def append_user_note(note: str) -> str:
    """Append a timestamped user note to memory/USER_NOTES.md."""
    text = note.strip()
    if not text:
        raise ValueError("Cannot remember an empty note.")

    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    if not USER_NOTES_PATH.exists():
        USER_NOTES_PATH.write_text(
            "# User Notes\n\n"
            "Free-form, timestamped notes the user has explicitly asked Jarvis to "
            "remember. Append-only.\n",
            encoding="utf-8",
        )

    timestamp = _timestamp()
    entry = f"\n- {timestamp} - {text}\n"
    with USER_NOTES_PATH.open("a", encoding="utf-8") as handle:
        handle.write(entry)
    return timestamp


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


def _run_project_git_command(project_path: Path, command: list[str]) -> tuple[bool, str]:
    """Run a bounded git command in a target project and return text output."""
    try:
        completed = subprocess.run(
            command,
            cwd=str(project_path),
            text=True,
            check=False,
            capture_output=True,
            timeout=20,
        )
    except FileNotFoundError:
        return False, "git command not found"
    except subprocess.TimeoutExpired:
        return False, f"{' '.join(command)} timed out"
    except OSError as exc:
        return False, str(exc)

    output = completed.stdout.rstrip()
    if completed.returncode != 0:
        detail = completed.stderr.strip() or output or "git command failed"
        return False, detail
    return True, output


def _empty_git_review_context(project_path: str, error: str) -> dict:
    return {
        "project_path": project_path,
        "is_git_project": False,
        "error": error,
        "review_diff_source": "unavailable",
        "changed_files": [],
        "git_status_short": "",
        "git_diff_stat": "",
        "git_diff": "",
        "unstaged_git_diff_stat": "",
        "unstaged_git_diff": "",
        "staged_git_diff_stat": "",
        "staged_git_diff": "",
        "diff_truncated": False,
        "original_diff_chars": 0,
        "untracked_file_contents": "## Untracked/New File Contents\n\n(none)",
        "untracked_content_truncated": False,
        "original_untracked_content_chars": 0,
    }


def _is_excluded_review_secret_path(path: Path) -> bool:
    lowered_name = path.name.lower()
    lowered_parts = [part.lower() for part in path.parts]
    if lowered_name == ".env" or lowered_name.startswith(".env."):
        return True
    if lowered_name in EXCLUDED_REVIEW_UNTRACKED_NAMES:
        return True
    if lowered_name.startswith("secrets."):
        return True
    if lowered_name.endswith((".pem", ".key")):
        return True
    if any("secret" in part or "credentials" in part for part in lowered_parts):
        return True
    return False


def _is_allowed_review_file(path: Path) -> bool:
    if _is_excluded_review_secret_path(path):
        return False
    if any(part in EXCLUDED_REVIEW_UNTRACKED_PARTS for part in path.parts):
        return False
    return True


def _is_allowed_review_untracked_file(path: Path) -> bool:
    return (
        _is_allowed_review_file(path)
        and path.suffix.lower() in ALLOWED_REVIEW_UNTRACKED_EXTENSIONS
    )


def _status_relative_path(line: str) -> str:
    if len(line) >= 3 and line[2] == " ":
        raw_relative_path = line[3:].strip()
    else:
        raw_relative_path = line[2:].strip()
    if not raw_relative_path:
        return ""
    if raw_relative_path.startswith('"') and raw_relative_path.endswith('"'):
        raw_relative_path = raw_relative_path[1:-1]
    if " -> " in raw_relative_path:
        raw_relative_path = raw_relative_path.rsplit(" -> ", 1)[1].strip()
    return raw_relative_path


def _iter_untracked_review_files(project_path: Path, status_output: str):
    for line in status_output.splitlines():
        if not line.startswith("?? "):
            continue

        raw_relative_path = _status_relative_path(line)
        if not raw_relative_path:
            continue

        candidate = project_path / raw_relative_path
        if candidate.is_dir():
            stack = [candidate]
            while stack:
                directory = stack.pop()
                try:
                    children = list(directory.iterdir())
                except OSError:
                    continue
                for child in children:
                    if child.name in EXCLUDED_REVIEW_UNTRACKED_PARTS:
                        continue
                    if child.is_dir():
                        stack.append(child)
                    elif child.is_file() and _is_allowed_review_untracked_file(child):
                        yield child
            continue

        if candidate.is_file() and _is_allowed_review_untracked_file(candidate):
            yield candidate


def _load_untracked_file_contents(
    project_path: Path,
    status_output: str,
    max_chars: int,
) -> dict:
    sections = ["## Untracked/New File Contents"]
    used_chars = len(sections[0]) + 2
    original_chars = 0
    truncated = False
    found_any = False
    seen_paths: set[str] = set()

    for path in _iter_untracked_review_files(project_path, status_output):
        relative_path = _safe_relative_path(path, project_path)
        if relative_path in seen_paths:
            continue
        seen_paths.add(relative_path)

        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        found_any = True
        language = _project_context_language(relative_path)
        header = f"\n\n### {relative_path}\n\n```{language}\n"
        footer = "\n```"
        file_body = content.strip()
        original_chars += len(header) + len(file_body) + len(footer)
        remaining = max_chars - used_chars - len(header) - len(footer)
        if remaining <= 0:
            truncated = True
            break

        if len(file_body) > remaining:
            file_body = file_body[:remaining].rstrip()
            truncated = True

        section = f"{header}{file_body}{footer}"
        sections.append(section)
        used_chars += len(section)
        if truncated:
            break

    if not found_any:
        sections.append("\n\n(none)")

    if truncated:
        sections.append(
            "\n\n_Untracked/new file contents truncated because they exceeded the context cap._"
        )

    return {
        "untracked_file_contents": "".join(sections),
        "untracked_content_truncated": truncated,
        "original_untracked_content_chars": original_chars,
    }


def _status_review_diff_paths(status_output: str, staged: bool) -> list[str]:
    paths: list[str] = []
    seen_paths: set[str] = set()

    for line in status_output.splitlines():
        if len(line) < 3 or line.startswith("?? "):
            continue

        index_status = line[0]
        worktree_status = line[1]
        if staged:
            if index_status == " ":
                continue
        elif worktree_status == " ":
            continue

        relative_path = _status_relative_path(line)
        if not relative_path or not _is_allowed_review_file(Path(relative_path)):
            continue
        if relative_path in seen_paths:
            continue
        seen_paths.add(relative_path)
        paths.append(relative_path)

    return paths


def _status_changed_review_paths(status_output: str) -> list[str]:
    paths: list[str] = []
    seen_paths: set[str] = set()

    for line in status_output.splitlines():
        if len(line) < 3:
            continue

        relative_path = _status_relative_path(line)
        if not relative_path or not _is_allowed_review_file(Path(relative_path)):
            continue
        if relative_path in seen_paths:
            continue
        seen_paths.add(relative_path)
        paths.append(relative_path)

    return paths


def _collect_git_diff(
    project_path: Path,
    status_output: str,
    staged: bool,
) -> tuple[str, str]:
    paths = _status_review_diff_paths(status_output, staged=staged)
    if not paths:
        return "", ""

    diff_command = ["git", "diff"]
    stat_command = ["git", "diff", "--stat"]
    if staged:
        diff_command.append("--cached")
        stat_command.append("--cached")
    diff_command.extend(["--", *paths])
    stat_command.extend(["--", *paths])

    stat_ok, stat_output = _run_project_git_command(project_path, stat_command)
    diff_ok, diff_output = _run_project_git_command(project_path, diff_command)

    rendered_stat = stat_output if stat_ok else f"ERROR: {stat_output}"
    rendered_diff = diff_output if diff_ok else f"ERROR: {diff_output}"
    return rendered_stat, rendered_diff


def _format_labeled_diff(unstaged_diff: str, staged_diff: str) -> str:
    return (
        "## Unstaged Git Diff\n\n"
        f"```diff\n{unstaged_diff or '(no unstaged diff)'}\n```\n\n"
        "## Staged Git Diff\n\n"
        f"```diff\n{staged_diff or '(no staged diff)'}\n```"
    )


def _format_labeled_diff_stat(unstaged_stat: str, staged_stat: str) -> str:
    return (
        "## Unstaged Git Diff --stat\n\n"
        f"{unstaged_stat or '(no unstaged diff)'}\n\n"
        "## Staged Git Diff --stat\n\n"
        f"{staged_stat or '(no staged diff)'}"
    )


def collect_project_git_review_context(
    project_path: str,
    max_diff_chars: int = MAX_GEMINI_REVIEW_DIFF_CHARS,
    max_untracked_chars: int = MAX_GEMINI_REVIEW_UNTRACKED_CHARS,
) -> dict:
    """Collect bounded git status and diff context for post-Codex review.

    Non-git and missing project paths are returned as structured errors so the
    route flow can print a useful status without crashing.
    """
    raw_path = project_path.strip()
    if not raw_path:
        return _empty_git_review_context("", "No project path was provided.")

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = ROOT_DIR / path

    context = {
        "project_path": str(path),
        "is_git_project": False,
        "error": "",
        "review_diff_source": "working tree",
        "changed_files": [],
        "git_status_short": "",
        "git_diff_stat": "",
        "git_diff": "",
        "unstaged_git_diff_stat": "",
        "unstaged_git_diff": "",
        "staged_git_diff_stat": "",
        "staged_git_diff": "",
        "diff_truncated": False,
        "original_diff_chars": 0,
        "untracked_file_contents": "## Untracked/New File Contents\n\n(none)",
        "untracked_content_truncated": False,
        "original_untracked_content_chars": 0,
    }

    if not path.is_dir():
        return _empty_git_review_context(
            str(path), f"Project path does not exist or is not a directory: {path}"
        )

    ok, inside_work_tree = _run_project_git_command(
        path, ["git", "rev-parse", "--is-inside-work-tree"]
    )
    if not ok or inside_work_tree.strip().lower() != "true":
        error = (
            inside_work_tree
            if not ok
            else f"Not a git work tree: {path}"
        )
        return _empty_git_review_context(str(path), error)

    context["is_git_project"] = True

    status_ok, status_output = _run_project_git_command(
        path, ["git", "status", "--short", "--", "."]
    )
    context["git_status_short"] = status_output if status_ok else f"ERROR: {status_output}"
    if status_ok:
        context["changed_files"] = _status_changed_review_paths(status_output)
        context.update(
            _load_untracked_file_contents(path, status_output, max_untracked_chars)
        )

    if not status_ok:
        context["git_diff_stat"] = f"ERROR: {status_output}"
        context["git_diff"] = f"ERROR: {status_output}"
        return context

    unstaged_stat, unstaged_diff = _collect_git_diff(
        path, status_output, staged=False
    )
    staged_stat, staged_diff = _collect_git_diff(path, status_output, staged=True)
    context["unstaged_git_diff_stat"] = unstaged_stat
    context["unstaged_git_diff"] = unstaged_diff
    context["staged_git_diff_stat"] = staged_stat
    context["staged_git_diff"] = staged_diff
    context["git_diff_stat"] = _format_labeled_diff_stat(unstaged_stat, staged_stat)

    diff_output = _format_labeled_diff(unstaged_diff, staged_diff)
    context["original_diff_chars"] = len(diff_output)
    if len(diff_output) > max_diff_chars:
        context["git_diff"] = (
            diff_output[:max_diff_chars].rstrip()
            + "\n\n[TRUNCATED: git diff exceeded "
            f"{max_diff_chars} characters; original length was {len(diff_output)}.]"
        )
        context["diff_truncated"] = True
    else:
        context["git_diff"] = diff_output

    return context


def _resolve_review_project_path(project_path: str) -> tuple[Path | None, dict | None]:
    raw_path = project_path.strip()
    if not raw_path:
        return None, _empty_git_review_context("", "No project path was provided.")

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = ROOT_DIR / path

    if not path.is_dir():
        return None, _empty_git_review_context(
            str(path), f"Project path does not exist or is not a directory: {path}"
        )

    ok, inside_work_tree = _run_project_git_command(
        path, ["git", "rev-parse", "--is-inside-work-tree"]
    )
    if not ok or inside_work_tree.strip().lower() != "true":
        error = inside_work_tree if not ok else f"Not a git work tree: {path}"
        return None, _empty_git_review_context(str(path), error)

    return path, None


def _dedupe_allowed_changed_files(paths: str) -> list[str]:
    changed_files: list[str] = []
    seen_paths: set[str] = set()
    for line in paths.splitlines():
        path = line.strip()
        if not path or not _is_allowed_review_file(Path(path)):
            continue
        if path in seen_paths:
            continue
        seen_paths.add(path)
        changed_files.append(path)
    return changed_files


def _format_changed_files(changed_files: list[str]) -> str:
    return "\n".join(f" M {path}" for path in changed_files)


def _truncate_review_diff(diff_output: str, max_diff_chars: int) -> tuple[str, bool, int]:
    original_chars = len(diff_output)
    if original_chars > max_diff_chars:
        return (
            diff_output[:max_diff_chars].rstrip()
            + "\n\n[TRUNCATED: git diff exceeded "
            f"{max_diff_chars} characters; original length was {original_chars}.]",
            True,
            original_chars,
        )
    return diff_output, False, original_chars


def _committed_diff_context(
    path: Path,
    source_label: str,
    changed_files: list[str],
    stat_output: str,
    diff_output: str,
    max_diff_chars: int,
) -> dict:
    diff, diff_truncated, original_diff_chars = _truncate_review_diff(
        diff_output, max_diff_chars
    )
    return {
        "project_path": str(path),
        "is_git_project": True,
        "error": "",
        "review_diff_source": source_label,
        "changed_files": changed_files,
        "git_status_short": _format_changed_files(changed_files),
        "git_diff_stat": stat_output,
        "git_diff": diff,
        "unstaged_git_diff_stat": "",
        "unstaged_git_diff": "",
        "staged_git_diff_stat": "",
        "staged_git_diff": "",
        "diff_truncated": diff_truncated,
        "original_diff_chars": original_diff_chars,
        "untracked_file_contents": "## Untracked/New File Contents\n\n(none)",
        "untracked_content_truncated": False,
        "original_untracked_content_chars": 0,
    }


def collect_project_git_commit_review_context(
    project_path: str,
    commit: str,
    max_diff_chars: int = MAX_GEMINI_REVIEW_DIFF_CHARS,
) -> dict:
    """Collect review context for one committed diff using git show."""
    path, error_context = _resolve_review_project_path(project_path)
    if error_context is not None:
        return error_context
    assert path is not None

    commit_ref = commit.strip()
    if not commit_ref:
        return _empty_git_review_context(str(path), "No commit was provided.")

    names_ok, names_output = _run_project_git_command(
        path,
        ["git", "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", commit_ref],
    )
    if not names_ok:
        return _empty_git_review_context(str(path), names_output)

    changed_files = _dedupe_allowed_changed_files(names_output)
    if not changed_files:
        return _committed_diff_context(
            path=path,
            source_label=f"commit {commit_ref}",
            changed_files=[],
            stat_output="(no reviewable files)",
            diff_output="(no reviewable diff)",
            max_diff_chars=max_diff_chars,
        )
    pathspec = ["--", *changed_files] if changed_files else ["--"]
    stat_ok, stat_output = _run_project_git_command(
        path,
        ["git", "show", "--stat", "--format=short", "--find-renames", commit_ref, *pathspec],
    )
    diff_ok, diff_output = _run_project_git_command(
        path,
        ["git", "show", "--patch", "--format=fuller", "--find-renames", commit_ref, *pathspec],
    )
    rendered_stat = stat_output if stat_ok else f"ERROR: {stat_output}"
    rendered_diff = diff_output if diff_ok else f"ERROR: {diff_output}"
    return _committed_diff_context(
        path=path,
        source_label=f"commit {commit_ref}",
        changed_files=changed_files,
        stat_output=rendered_stat,
        diff_output=rendered_diff,
        max_diff_chars=max_diff_chars,
    )


def collect_project_git_range_review_context(
    project_path: str,
    revision_range: str,
    max_diff_chars: int = MAX_GEMINI_REVIEW_DIFF_CHARS,
) -> dict:
    """Collect review context for a committed range using git diff A..B."""
    path, error_context = _resolve_review_project_path(project_path)
    if error_context is not None:
        return error_context
    assert path is not None

    range_ref = revision_range.strip()
    if not range_ref:
        return _empty_git_review_context(str(path), "No revision range was provided.")

    names_ok, names_output = _run_project_git_command(
        path, ["git", "diff", "--name-only", range_ref, "--"]
    )
    if not names_ok:
        return _empty_git_review_context(str(path), names_output)

    changed_files = _dedupe_allowed_changed_files(names_output)
    if not changed_files:
        return _committed_diff_context(
            path=path,
            source_label=f"range {range_ref}",
            changed_files=[],
            stat_output="(no reviewable files)",
            diff_output="(no reviewable diff)",
            max_diff_chars=max_diff_chars,
        )
    pathspec = ["--", *changed_files] if changed_files else ["--"]
    stat_ok, stat_output = _run_project_git_command(
        path, ["git", "diff", "--stat", "--find-renames", range_ref, *pathspec]
    )
    diff_ok, diff_output = _run_project_git_command(
        path, ["git", "diff", "--find-renames", range_ref, *pathspec]
    )
    rendered_stat = stat_output if stat_ok else f"ERROR: {stat_output}"
    rendered_diff = diff_output if diff_ok else f"ERROR: {diff_output}"
    return _committed_diff_context(
        path=path,
        source_label=f"range {range_ref}",
        changed_files=changed_files,
        stat_output=rendered_stat,
        diff_output=rendered_diff,
        max_diff_chars=max_diff_chars,
    )


def format_project(project: dict) -> str:
    """Format one project registry entry for humans and packets."""
    return (
        f"- Name: {project.get('name', '')}\n"
        f"- Path: {project.get('path', '')}\n"
        f"- Status: {project.get('status', '')}\n"
        f"- Purpose: {project.get('purpose', '')}"
    )


def _project_path(project: dict) -> Path | None:
    raw_path = project.get("path", "").strip()
    if not raw_path:
        return None

    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = ROOT_DIR / path
    return path


def _is_external_project_path(project_path: Path) -> bool:
    try:
        project_path.resolve().relative_to(ROOT_DIR.resolve())
    except ValueError:
        return True
    except OSError:
        return True
    return False


def _format_external_project_state(project: dict) -> str:
    project_path = _project_path(project)
    if not project_path or not _is_external_project_path(project_path):
        return "No external project _ai_state files loaded."

    external_state_dir = project_path / "_ai_state"
    sections = []
    for filename in EXTERNAL_PROJECT_STATE_FILES:
        content = _load_optional_text(external_state_dir / filename)
        if content is not None:
            sections.append(f"### {filename}\n\n{content.strip()}")

    if not sections:
        return f"No external project _ai_state files found at {external_state_dir}."

    return "\n\n".join(sections)


def _format_qwen_decision(qwen_decision: dict | None) -> str:
    if not qwen_decision:
        return "No Qwen routing decision was provided."

    reason = str(qwen_decision.get("reason", "")).strip() or "Not provided."
    risk_level = str(qwen_decision.get("risk_level", "")).strip() or "Not provided."
    agent = str(qwen_decision.get("agent", "")).strip() or "Not provided."
    return f"- Agent: {agent}\n- Risk level: {risk_level}\n- Reason: {reason}"


def _is_evernest_project(project_name: str, project: dict) -> bool:
    haystack = " ".join(
        [
            project_name,
            str(project.get("name", "")),
            str(project.get("path", "")),
            str(project.get("purpose", "")),
        ]
    ).lower()
    return "evernest" in haystack


def _objective_mentions_dependency(objective: str) -> bool:
    lowered = objective.lower()
    return any(word in lowered for word in ("dependency", "dependencies", "package"))


def _extract_relevance_keywords(project_name: str, project: dict, objective: str) -> set[str]:
    keywords = {
        match.group(0).lower()
        for match in re.finditer(r"[a-zA-Z0-9]+", objective)
        if len(match.group(0)) >= 3 and match.group(0).lower() not in OBJECTIVE_STOPWORDS
    }
    if _is_evernest_project(project_name, project):
        keywords.update(EVERNEST_RELEVANCE_KEYWORDS)
    return keywords


def _is_allowed_project_context_file(path: Path, objective: str) -> bool:
    if path.suffix.lower() not in ALLOWED_PROJECT_CONTEXT_EXTENSIONS:
        return False
    if path.name == "package-lock.json" and not _objective_mentions_dependency(objective):
        return False
    if any(part in EXCLUDED_PROJECT_CONTEXT_PARTS for part in path.parts):
        return False
    try:
        if path.stat().st_size > MAX_PROJECT_CONTEXT_FILE_BYTES:
            return False
    except OSError:
        return False
    return True


def _safe_relative_path(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _project_context_language(path: str) -> str:
    suffix = Path(path).suffix.lower().lstrip(".")
    if suffix == "tsx":
        return "tsx"
    if suffix == "ts":
        return "ts"
    if suffix == "jsx":
        return "jsx"
    if suffix == "js":
        return "js"
    if suffix in {"md", "mdx"}:
        return "md"
    if suffix == "json":
        return "json"
    if suffix == "css":
        return "css"
    return "text"


def _score_project_file(relative_path: str, content: str, keywords: set[str]) -> int:
    path_lower = relative_path.lower()
    filename_lower = Path(relative_path).name.lower()
    content_lower = content.lower()
    score = 0

    for keyword in keywords:
        if keyword in filename_lower:
            score += 90
        if keyword in path_lower:
            score += 45
        matches = content_lower.count(keyword)
        if matches:
            score += min(matches, 8) * 3

    for prefix in PROJECT_CONTEXT_PREFERRED_PREFIXES:
        if path_lower.startswith(prefix):
            score += 25

    if "/sections/" in path_lower:
        score += 40
    if "b2b" in path_lower:
        score += 220
    if "b2b" in filename_lower:
        score += 520
    if "b2b-partnerships" in path_lower:
        score += 220
    if "partner" in path_lower or "partnership" in path_lower:
        score += 90

    return score


def _iter_project_context_candidates(project_root: Path, objective: str):
    stack = [project_root]
    while stack:
        directory = stack.pop()
        try:
            children = list(directory.iterdir())
        except OSError:
            continue

        for path in children:
            if path.name in EXCLUDED_PROJECT_CONTEXT_PARTS:
                continue
            if path.is_dir():
                stack.append(path)
                continue
            if path.is_file() and _is_allowed_project_context_file(path, objective):
                yield path


def find_relevant_project_files(
    project_name: str, objective: str, max_files: int = 12
) -> list[str]:
    """Return relevant readable project files for an objective, relative to project root."""
    project = get_project(project_name)
    project_root = _project_path(project)
    if not project_root or not project_root.exists():
        return []

    keywords = _extract_relevance_keywords(project_name, project, objective)
    scored_files = []
    for path in _iter_project_context_candidates(project_root, objective):
        relative_path = _safe_relative_path(path, project_root)
        content = _load_optional_text(path)
        if content is None:
            continue
        score = _score_project_file(relative_path, content, keywords)
        if score > 0:
            scored_files.append((score, len(relative_path), relative_path))

    scored_files.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [relative_path for _, _, relative_path in scored_files[:max_files]]


def load_relevant_project_context(
    project_name: str, objective: str, max_chars: int = 60000
) -> str:
    """Load bounded source context from relevant project files for an agent prompt."""
    project = get_project(project_name)
    project_root = _project_path(project)
    if not project_root or not project_root.exists():
        return "## Relevant Project Files\n\nNo project path was available for source context."

    files = find_relevant_project_files(project_name, objective)
    if not files:
        return "## Relevant Project Files\n\nNo relevant project source files were found."

    sections = ["## Relevant Project Files"]
    used_chars = len(sections[0]) + 2
    truncated = False

    for relative_path in files:
        path = project_root / relative_path
        content = _load_optional_text(path)
        if content is None:
            continue

        language = _project_context_language(relative_path)
        header = f"\n\n### {relative_path}\n\n```{language}\n"
        footer = "\n```"
        remaining = max_chars - used_chars - len(header) - len(footer)
        if remaining <= 0:
            truncated = True
            break

        file_content = content.strip()
        if len(file_content) > remaining:
            file_content = file_content[:remaining].rstrip()
            truncated = True

        section = f"{header}{file_content}{footer}"
        sections.append(section)
        used_chars += len(section)

        if truncated:
            break

    if truncated:
        sections.append(
            "\n\n_Context truncated because relevant project files exceeded the context cap._"
        )

    return "".join(sections)


def build_agent_execution_context(
    project_name: str,
    objective: str,
    agent: str,
    qwen_decision: dict | None = None,
) -> str:
    """Build enriched execution context for an approved downstream agent call."""
    project = get_project(project_name)
    normalized_agent = agent.strip().lower()
    role_guidance = AGENT_ROLE_GUIDANCE.get(
        normalized_agent,
        f"{normalized_agent} role: follow Jarvis safety rules and the user objective.",
    )
    guardrails = "\n".join(f"- {rule}" for rule in GEMINI_CONTEXT_GUARDRAILS)
    safety_rules = "\n".join(f"- {rule}" for rule in STRICT_SAFETY_RULES)
    evernest_context = (
        f"\n\n## EverNest Business Context\n\n{EVERNEST_BUSINESS_CONTEXT.strip()}"
        if _is_evernest_project(project_name, project)
        else ""
    )

    return (
        "# Jarvis Agent Execution Context\n\n"
        "## Target Agent\n\n"
        f"- Agent: {normalized_agent}\n"
        f"- Role guidance: {role_guidance}\n\n"
        "## Global Jarvis Constitution\n\n"
        f"{load_text(str(CONSTITUTION_PATH)).strip()}\n\n"
        f"{load_memory_context()}\n\n"
        f"{load_project_memory_context(project_name)}\n\n"
        "## Project Registry Entry\n\n"
        f"{format_project(project)}\n\n"
        "## Original User Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Qwen Routing Decision\n\n"
        f"{_format_qwen_decision(qwen_decision)}\n\n"
        "## Project-Specific External _ai_state\n\n"
        f"{_format_external_project_state(project)}"
        f"{evernest_context}\n\n"
        f"{load_relevant_project_context(project_name, objective)}\n\n"
        "## Gemini Context Guardrails\n\n"
        f"{guardrails}\n\n"
        "## Strict Safety Rules\n\n"
        f"{safety_rules}\n"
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
        f"{load_project_memory_context(project_name)}\n\n"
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
