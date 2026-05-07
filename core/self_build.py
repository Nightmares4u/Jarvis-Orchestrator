"""Self-build loop MVP for Project Jarvis.

The loop is deliberately small and synchronous. It creates an auditable session,
launches Codex at most twice, runs the standard unittest command after each
Codex execution, asks Gemini for at most two reviews, and stops before any
commit or push.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
import shlex
import subprocess
from pathlib import Path
from typing import Callable

from core import coordinator
from core import memory_flush
from core import review
from core import state
from core import step_report
from core.agents import claude, gemini


DEFAULT_GEMINI_SELF_BUILD_MODEL = "gemini-3.1-pro-preview"
MAX_CODEX_LOOPS = 2
MAX_GEMINI_REVIEWS = 2


@dataclass(frozen=True)
class CommandResult:
    """Captured result from a subprocess-like command."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class RepoSafety:
    """Repository state captured before the self-build session starts."""

    branch: str
    status: str
    dirty: bool


class SelfBuildSafetyError(RuntimeError):
    """Raised when the repository is not safe for self-build automation."""

    def __init__(self, message: str, safety: RepoSafety):
        super().__init__(message)
        self.safety = safety


@dataclass
class SelfBuildResult:
    """Summary returned to the CLI after a self-build run."""

    session_dir: Path
    branch: str
    initial_git_status: str
    final_decision: str
    tests_result: str
    review_decision: str
    changed_files: tuple[str, ...] = field(default_factory=tuple)
    next_recommended_action: str = ""
    codex_loops: int = 0
    gemini_reviews: int = 0
    audit_packet_path: Path | None = None
    final_report_path: Path | None = None
    coordinator_categories: tuple[str, ...] = field(default_factory=tuple)
    delegate_paths: tuple[Path, ...] = field(default_factory=tuple)


CommandRunner = Callable[[list[str], Path, str | None, int | None], CommandResult]
GeminiReviewer = Callable[[str, str, int], str]
GitContextCollector = Callable[[Path, Path], dict]


def run_subprocess(
    command: list[str],
    cwd: Path,
    input_text: str | None = None,
    timeout: int | None = None,
) -> CommandResult:
    """Run one command and capture stdout/stderr for session files.

    Tests replace this function through the ``runner`` argument to avoid
    launching Codex, git, or unittest.
    """

    try:
        completed = subprocess.run(
            command,
            cwd=str(cwd),
            input=input_text,
            text=True,
            check=False,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        return CommandResult(127, "", str(exc))
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""
        return CommandResult(
            124,
            stdout,
            stderr or f"Command timed out after {timeout} seconds.",
        )
    return CommandResult(completed.returncode, completed.stdout, completed.stderr)


def _run(
    runner: CommandRunner,
    command: list[str],
    cwd: Path,
    input_text: str | None = None,
    timeout: int | None = None,
) -> CommandResult:
    return runner(command, cwd, input_text, timeout)


def check_repo_safety(
    root_dir: Path = state.ROOT_DIR,
    *,
    allow_dirty: bool = False,
    runner: CommandRunner = run_subprocess,
) -> RepoSafety:
    """Refuse unsafe self-build starts before writing session files."""

    root_dir = Path(root_dir)
    branch_result = _run(
        runner,
        ["git", "branch", "--show-current"],
        root_dir,
        timeout=10,
    )
    branch = branch_result.stdout.strip() or "(detached)"

    status_result = _run(
        runner,
        ["git", "status", "--short", "--branch"],
        root_dir,
        timeout=10,
    )
    status = status_result.stdout.strip() or status_result.stderr.strip() or "(clean)"

    dirty_result = _run(
        runner,
        ["git", "status", "--porcelain"],
        root_dir,
        timeout=10,
    )
    dirty = bool(dirty_result.stdout.strip())
    safety = RepoSafety(branch=branch, status=status, dirty=dirty)
    if (
        branch_result.returncode != 0
        or status_result.returncode != 0
        or dirty_result.returncode != 0
    ):
        raise SelfBuildSafetyError(
            "Could not verify git branch/status for self-build safety.",
            safety,
        )

    if branch in {"main", "master"}:
        raise SelfBuildSafetyError(
            "Refusing self-build on main/master. Switch to dev or a feature branch.",
            safety,
        )
    if dirty and not allow_dirty:
        raise SelfBuildSafetyError(
            "Working tree is dirty. Re-run with --allow-dirty to proceed.",
            safety,
        )
    return safety


def create_session_dir(
    objective: str,
    *,
    root_dir: Path = state.ROOT_DIR,
    session_id: str | None = None,
    now: datetime | None = None,
) -> Path:
    """Create and return ``_ai_state/self_build/<timestamp-slug>/``."""

    root_dir = Path(root_dir)
    if session_id is None:
        current = now or datetime.now(timezone.utc)
        timestamp = current.strftime("%Y%m%d-%H%M%S")
        slug = _slugify(objective)[:48] or "objective"
        session_id = f"{timestamp}-{slug}"
    session_dir = root_dir / "_ai_state" / "self_build" / session_id
    session_dir.mkdir(parents=True, exist_ok=False)
    return session_dir


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug or "objective"


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def _write_coordinator_startup_artifacts(
    *,
    objective: str,
    session_dir: Path,
) -> tuple[coordinator.CoordinatorClassification, tuple[Path, ...]]:
    classification = coordinator.classify_objective(objective)
    _write(
        session_dir / "coordinator_classification.json",
        json.dumps(classification.to_dict(), indent=2, sort_keys=True),
    )
    coordinator.create_board(session_dir, objective)

    delegate_paths: list[Path] = []
    if classification.needs_investigation:
        delegate = coordinator.create_delegate_task(
            session_dir=session_dir,
            delegate_type="investigator",
            objective=objective,
            reason="Coordinator requires investigation before Codex implementation.",
            context=(
                "Review the objective for scope, core-orchestration risk, likely "
                "files, and test strategy. Return a concise packet; do not edit "
                "files or launch another agent."
            ),
        )
        delegate_paths.extend([delegate.packet_path, delegate.json_path])
    return classification, tuple(delegate_paths)


def _build_coordinator_preflight(
    classification: coordinator.CoordinatorClassification | None,
) -> str:
    if not classification or not classification.needs_investigation:
        return ""

    categories = "\n".join(
        f"- {category}" for category in classification.categories
    )
    reasons = "\n".join(f"- {reason}" for reason in classification.reasons)
    return (
        "## Coordinator Preflight\n\n"
        "This objective was classified as needing investigation before broad "
        "implementation. Treat the request as high-risk or underspecified until "
        "the smallest safe change is clear.\n\n"
        "Categories:\n"
        f"{categories}\n\n"
        "Reasons:\n"
        f"{reasons}\n\n"
        "Extra guardrails:\n"
        "- Narrow the objective to one auditable behavior before editing.\n"
        "- Avoid broad routing, agent, safety, or architecture rewrites.\n"
        "- If the safe scope cannot be identified, stop and report a blocker.\n\n"
    )


def build_codex_prompt(
    objective: str,
    classification: coordinator.CoordinatorClassification | None = None,
) -> str:
    """Build the first Codex prompt for the self-build objective."""

    return (
        "# Project Jarvis Self-Build Codex Prompt\n\n"
        "You are Codex running inside Project Jarvis for one scoped self-build task.\n"
        "Implement the smallest auditable change that satisfies the objective.\n\n"
        "## Objective\n\n"
        f"{objective.strip()}\n\n"
        f"{_build_coordinator_preflight(classification)}"
        "## Safety Constraints\n\n"
        "- Do not commit or push.\n"
        "- Do not install packages.\n"
        "- Do not call external APIs.\n"
        "- Keep CLI behavior backward compatible.\n"
        "- Keep the implementation small and auditable.\n"
        "- Prefer standard-library tests.\n"
        "- Run `python3 -m unittest discover` before reporting completion.\n\n"
        "## Required Final Response\n\n"
        "- Files changed.\n"
        "- Tests run and result.\n"
        "- Any risks or follow-ups.\n"
    )


def build_test_fix_prompt(objective: str, tests_output: str) -> str:
    """Build the second Codex prompt when the first unittest run fails."""

    return (
        "# Project Jarvis Self-Build Test Fix Prompt\n\n"
        "The previous Codex loop completed, but `python3 -m unittest discover` failed.\n"
        "Make only the smallest fix needed to make the standard test suite pass.\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Failed Test Output\n\n"
        f"```text\n{tests_output.strip() or '(no test output)'}\n```\n\n"
        "## Safety Constraints\n\n"
        "- Do not commit or push.\n"
        "- Do not install packages.\n"
        "- Do not call external APIs.\n"
        "- Keep CLI behavior backward compatible.\n"
        "- Run `python3 -m unittest discover` before reporting completion.\n"
    )


def build_revision_prompt(
    objective: str,
    decision: dict,
    git_context: dict,
    *,
    project_path: Path = state.ROOT_DIR,
) -> str:
    """Build the second Codex prompt from a Gemini revise decision."""

    base_prompt = review.build_codex_revision_prompt(
        project_name="jarvis",
        project_path=str(project_path),
        objective=objective,
        decision=decision,
        git_context=git_context,
    )
    return (
        f"{base_prompt.rstrip()}\n"
        "- Do not call external APIs.\n"
        "- Run `python3 -m unittest discover` before reporting completion.\n"
    )


def _codex_command(root_dir: Path) -> list[str]:
    command_text = "codex"
    return shlex.split(command_text) + [
        "exec",
        "--cd",
        str(root_dir),
        "--sandbox",
        "workspace-write",
        "-",
    ]


def _render_command_output(command: list[str], result: CommandResult) -> str:
    return (
        f"$ {' '.join(shlex.quote(part) for part in command)}\n"
        f"exit_code={result.returncode}\n\n"
        "## stdout\n\n"
        f"{result.stdout.rstrip() or '(empty)'}\n\n"
        "## stderr\n\n"
        f"{result.stderr.rstrip() or '(empty)'}\n"
    )


def _run_codex_loop(
    *,
    loop_number: int,
    prompt: str,
    root_dir: Path,
    session_dir: Path,
    runner: CommandRunner,
    timeout: int,
) -> tuple[CommandResult, str]:
    _write(session_dir / f"codex_prompt_{loop_number}.md", prompt)
    command = _codex_command(root_dir)
    result = _run(runner, command, root_dir, input_text=prompt, timeout=timeout)
    rendered = _render_command_output(command, result)
    _write(session_dir / f"codex_output_{loop_number}.txt", rendered)
    return result, rendered


def _run_tests(
    *,
    loop_number: int,
    root_dir: Path,
    session_dir: Path,
    runner: CommandRunner,
    timeout: int,
) -> tuple[CommandResult, str]:
    command = ["python3", "-m", "unittest", "discover"]
    result = _run(runner, command, root_dir, timeout=timeout)
    rendered = _render_command_output(command, result)
    _write(session_dir / f"tests_{loop_number}.txt", rendered)
    return result, rendered


def _default_gemini_reviewer(prompt: str, model: str, timeout: int) -> str:
    return gemini.run_gemini(prompt, model=model, timeout=timeout)


def collect_review_context(root_dir: Path, session_dir: Path) -> dict:
    """Collect working-tree diff while excluding self-build session artifacts."""

    git_context = state.collect_project_git_review_context(str(root_dir))
    return _filter_self_build_artifacts(git_context, root_dir, session_dir)


def _is_self_build_artifact_path(path: str) -> bool:
    normalized = path.replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.rstrip("/")
    return normalized == "_ai_state/self_build" or normalized.startswith(
        "_ai_state/self_build/"
    )


def _filter_self_build_changed_files(paths: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(path for path in paths if not _is_self_build_artifact_path(path))


def _filter_self_build_artifacts(
    git_context: dict,
    root_dir: Path,
    session_dir: Path,
) -> dict:
    filtered = dict(git_context)
    try:
        session_prefix = session_dir.relative_to(root_dir).as_posix().rstrip("/") + "/"
    except ValueError:
        session_prefix = "_ai_state/self_build/"

    def keep(path: str) -> bool:
        normalized = path.replace("\\", "/")
        return not (
            normalized.startswith(session_prefix)
            or _is_self_build_artifact_path(normalized)
        )

    filtered["changed_files"] = [
        path for path in git_context.get("changed_files", []) if keep(str(path))
    ]
    status_lines = []
    for line in (git_context.get("git_status_short") or "").splitlines():
        relative = line[3:].strip() if len(line) > 3 else line.strip()
        if keep(relative):
            status_lines.append(line)
    filtered["git_status_short"] = "\n".join(status_lines)

    untracked = git_context.get("untracked_file_contents") or ""
    if "### " in untracked:
        parts = re.split(r"(?=\n\n### )", untracked)
        kept_parts = [parts[0]]
        for part in parts[1:]:
            header = part.splitlines()[2] if len(part.splitlines()) > 2 else ""
            path = header.removeprefix("### ").strip()
            if keep(path):
                kept_parts.append(part)
        filtered["untracked_file_contents"] = (
            "".join(kept_parts).rstrip() or "## Untracked/New File Contents\n\n(none)"
        )
    return filtered


def _review_route(model: str) -> dict:
    return {
        "agent": "codex",
        "model": "gpt-5.3-codex",
        "fallback_agent": "gemini",
        "fallback_model": model,
        "risk_level": "medium",
        "reason": "Jarvis self-build loop execution.",
        "task_packet": "Self-build objective executed by Codex.",
    }


def _run_gemini_review(
    *,
    loop_number: int,
    objective: str,
    codex_output: str,
    tests_output: str,
    git_context: dict,
    session_dir: Path,
    root_dir: Path,
    reviewer: GeminiReviewer,
    model: str,
    timeout: int,
) -> tuple[str, dict]:
    combined_codex_output = (
        f"{codex_output.rstrip()}\n\n"
        "## Standard Test Run\n\n"
        f"{tests_output.rstrip()}"
    )
    prompt = review.build_gemini_diff_review_prompt(
        project_name="jarvis",
        project_path=str(root_dir),
        objective=objective,
        route=_review_route(model),
        codex_output=combined_codex_output,
        git_context=git_context,
    )
    _write(session_dir / f"review_prompt_{loop_number}.md", prompt)
    output = reviewer(prompt, model, timeout)
    _write(session_dir / f"review_result_{loop_number}.md", output)
    decision = review.parse_gemini_review_decision(output)
    return output, decision


def _prepare_audit_packet(
    *,
    objective: str,
    decision: dict,
    review_output: str,
    git_context: dict,
    codex_output: str,
    session_dir: Path,
    root_dir: Path,
) -> Path:
    notes = review.build_policy_escalation_upstream_notes(
        objective=objective,
        decision=decision,
        policy=review.EscalationPolicyDecision(
            required=True,
            reasons=(
                "Self-build stopped for "
                f"{decision['decision']} / {decision['risk_level']}.",
            ),
            changed_files=_filter_self_build_changed_files(
                review.changed_files_from_git_context(git_context)
            ),
        ),
        git_context=git_context,
        gemini_output=review_output,
        codex_output=codex_output,
    )
    prompt = claude.build_escalation_prompt(
        project_name="jarvis",
        project_path=str(root_dir),
        objective=objective,
        qwen_decision={
            "agent": "claude",
            "model": "claude-opus-4.7",
            "risk_level": decision["risk_level"],
            "reason": "Jarvis self-build Gemini review requested audit.",
        },
        upstream_notes=notes,
    )
    path = session_dir / "claude_audit_packet.md"
    _write(path, prompt)
    return path


def run_self_build(
    objective: str,
    *,
    root_dir: Path = state.ROOT_DIR,
    allow_dirty: bool = False,
    runner: CommandRunner = run_subprocess,
    reviewer: GeminiReviewer = _default_gemini_reviewer,
    git_context_collector: GitContextCollector = collect_review_context,
    session_id: str | None = None,
    codex_timeout: int = 900,
    test_timeout: int = 300,
    review_timeout: int = 300,
    gemini_model: str = DEFAULT_GEMINI_SELF_BUILD_MODEL,
) -> SelfBuildResult:
    """Run one Jarvis self-build objective end-to-end without committing."""

    objective = objective.strip()
    if not objective:
        raise ValueError("Self-build objective must not be empty.")

    root_dir = Path(root_dir)
    safety = check_repo_safety(root_dir, allow_dirty=allow_dirty, runner=runner)
    session_dir = create_session_dir(
        objective,
        root_dir=root_dir,
        session_id=session_id,
    )
    _write(session_dir / "objective.md", f"# Objective\n\n{objective}")
    classification, delegate_paths = _write_coordinator_startup_artifacts(
        objective=objective,
        session_dir=session_dir,
    )

    prompt = build_codex_prompt(objective, classification)
    codex_loops = 0
    gemini_reviews = 0
    tests_result = "not_run"
    review_decision = "not_run"
    final_decision = "unknown"
    next_action = "Review the self-build session."
    changed_files: tuple[str, ...] = ()
    audit_packet_path: Path | None = None
    blockers: list[str] = []
    risks: list[str] = []

    for loop_number in range(1, MAX_CODEX_LOOPS + 1):
        codex_loops += 1
        codex_result, codex_output = _run_codex_loop(
            loop_number=loop_number,
            prompt=prompt,
            root_dir=root_dir,
            session_dir=session_dir,
            runner=runner,
            timeout=codex_timeout,
        )
        tests_result_obj, tests_output = _run_tests(
            loop_number=loop_number,
            root_dir=root_dir,
            session_dir=session_dir,
            runner=runner,
            timeout=test_timeout,
        )
        tests_result = "pass" if tests_result_obj.returncode == 0 else "fail"

        git_context = git_context_collector(root_dir, session_dir)
        changed_files = _filter_self_build_changed_files(
            review.changed_files_from_git_context(git_context)
        )

        try:
            review_output, decision = _run_gemini_review(
                loop_number=loop_number,
                objective=objective,
                codex_output=codex_output,
                tests_output=tests_output,
                git_context=git_context,
                session_dir=session_dir,
                root_dir=root_dir,
                reviewer=reviewer,
                model=gemini_model,
                timeout=review_timeout,
            )
            gemini_reviews += 1
            review_decision = decision["decision"]
        except ValueError as exc:
            final_decision = "reject"
            review_decision = "parse_failed"
            blockers.append(f"Could not parse Gemini review decision: {exc}")
            next_action = "Inspect the raw Gemini review result and working tree manually."
            break

        if decision["decision"] == "escalate" or decision["risk_level"] == "high":
            audit_packet_path = _prepare_audit_packet(
                objective=objective,
                decision=decision,
                review_output=review_output,
                git_context=git_context,
                codex_output=codex_output,
                session_dir=session_dir,
                root_dir=root_dir,
            )
            final_decision = "escalate"
            risks.append("Gemini review requested escalation or reported high risk.")
            next_action = f"Review the Claude/Opus audit packet at {audit_packet_path}."
            break

        if decision["decision"] == "reject":
            final_decision = "reject"
            blockers.append(decision["reason"])
            next_action = decision["recommended_next_action"]
            break

        if tests_result == "fail":
            if codex_loops < MAX_CODEX_LOOPS:
                prompt = build_test_fix_prompt(objective, tests_output)
                continue
            final_decision = "revise"
            blockers.append("Standard unittest suite still fails after max Codex loops.")
            next_action = "Inspect failing tests and decide whether to run a manual fix."
            break

        if decision["decision"] == "accept":
            final_decision = "accept"
            next_action = "Human review, then commit if the diff is acceptable."
            break

        if decision["decision"] == "revise":
            if codex_loops < MAX_CODEX_LOOPS:
                prompt = build_revision_prompt(
                    objective,
                    decision,
                    git_context,
                    project_path=root_dir,
                )
                continue
            final_decision = "revise"
            blockers.append("Gemini still requested revision after max Codex loops.")
            next_action = decision["recommended_next_action"]
            break

        if codex_result.returncode != 0:
            risks.append(
                f"Codex loop {loop_number} exited with {codex_result.returncode}."
            )

    if final_decision == "unknown":
        final_decision = "revise"
        blockers.append("Self-build loop reached its configured limit.")

    result = SelfBuildResult(
        session_dir=session_dir,
        branch=safety.branch,
        initial_git_status=safety.status,
        final_decision=final_decision,
        tests_result=tests_result,
        review_decision=review_decision,
        changed_files=changed_files,
        next_recommended_action=next_action,
        codex_loops=codex_loops,
        gemini_reviews=gemini_reviews,
        audit_packet_path=audit_packet_path,
        coordinator_categories=classification.categories,
        delegate_paths=delegate_paths,
    )
    final_report_path = write_final_report(
        result,
        objective=objective,
        blockers=tuple(blockers),
        risks=tuple(risks),
    )
    result.final_report_path = final_report_path
    write_operating_packets(result, objective=objective, blockers=blockers, risks=risks)
    return result


def write_final_report(
    result: SelfBuildResult,
    *,
    objective: str,
    blockers: tuple[str, ...] = (),
    risks: tuple[str, ...] = (),
) -> Path:
    changed_files = "\n".join(f"- {path}" for path in result.changed_files) or "- (none)"
    blockers_text = "\n".join(f"- {item}" for item in blockers) or "- None"
    risks_text = "\n".join(f"- {item}" for item in risks) or "- None"
    audit_text = str(result.audit_packet_path) if result.audit_packet_path else "None"
    categories_text = (
        "\n".join(f"- {category}" for category in result.coordinator_categories)
        or "- None"
    )
    delegates = []
    for path in result.delegate_paths:
        try:
            delegates.append(path.relative_to(result.session_dir).as_posix())
        except ValueError:
            delegates.append(path.name)
    delegates_text = "\n".join(f"- {path}" for path in delegates) or "- None"
    report = (
        "# Jarvis Self-Build Final Report\n\n"
        f"- Objective: {objective}\n"
        f"- Branch: {result.branch}\n"
        f"- Final decision: {result.final_decision}\n"
        f"- Tests result: {result.tests_result}\n"
        f"- Review decision: {result.review_decision}\n"
        f"- Codex loops: {result.codex_loops}/{MAX_CODEX_LOOPS}\n"
        f"- Gemini reviews: {result.gemini_reviews}/{MAX_GEMINI_REVIEWS}\n"
        f"- Audit packet: {audit_text}\n"
        f"- Next recommended action: {result.next_recommended_action}\n\n"
        "## Initial Git Status\n\n"
        f"```text\n{result.initial_git_status}\n```\n\n"
        "## Changed Files\n\n"
        f"{changed_files}\n\n"
        "## Coordinator Classification\n\n"
        f"{categories_text}\n\n"
        "## Delegate Packets\n\n"
        f"{delegates_text}\n\n"
        "## Blockers\n\n"
        f"{blockers_text}\n\n"
        "## Risks\n\n"
        f"{risks_text}\n\n"
        "## Commit Guardrail\n\n"
        "Jarvis did not commit or push. Commit only after human review.\n"
    )
    path = result.session_dir / "final_report.md"
    _write(path, report)
    return path


def write_operating_packets(
    result: SelfBuildResult,
    *,
    objective: str,
    blockers: list[str],
    risks: list[str],
) -> None:
    tests = [
        f"python3 -m unittest discover ({result.tests_result})",
    ]
    report = step_report.create_step_report(
        objective=objective,
        agent="jarvis-self-build",
        action="Ran Codex, unittest, Gemini review self-build loop.",
        result=result.final_decision,
        next_action=result.next_recommended_action,
        files_touched=list(result.changed_files),
        tests_run=tests,
        blockers=blockers,
        risks=risks,
    )
    _write(result.session_dir / "step_report.md", report.to_markdown())
    _write(result.session_dir / "step_report.json", report.to_json())

    flush = memory_flush.create_memory_flush(
        durable_decisions=[
            "Self-build loop stops before commit or push.",
            f"Final self-build decision: {result.final_decision}.",
        ],
        bugs_discovered=blockers,
        files_changed=list(result.changed_files),
        lessons_learned=risks,
        project_memory_updates=[],
        next_recommended_action=result.next_recommended_action,
    )
    _write(result.session_dir / "memory_flush.md", flush.to_markdown())
    _write(result.session_dir / "memory_flush.json", flush.to_json())


def format_cli_summary(result: SelfBuildResult) -> str:
    """Return the required final CLI summary."""

    changed_files = (
        "\n".join(f"  - {path}" for path in result.changed_files) or "  - (none)"
    )
    commit_files = " ".join(shlex.quote(path) for path in result.changed_files)
    commit_hint = (
        f"git add {commit_files} && git commit -m "
        f"{shlex.quote('Jarvis self-build update')}"
        if result.changed_files
        else "git status"
    )
    lines = [
        "Jarvis self-build complete.",
        f"Session folder: {result.session_dir}",
        "Coordinator categories: "
        + (", ".join(result.coordinator_categories) or "(none)"),
        f"Final decision: {result.final_decision}",
        f"Tests result: {result.tests_result}",
        f"Review decision: {result.review_decision}",
        "Changed files:",
        changed_files,
        f"Next recommended action: {result.next_recommended_action}",
        f"Commit command suggestion (not run): {commit_hint}",
    ]
    if result.audit_packet_path:
        lines.insert(-1, f"Claude/Opus audit packet: {result.audit_packet_path}")
    return "\n".join(lines)


def result_to_json(result: SelfBuildResult) -> str:
    """Serialize a result for tests or future shell integrations."""

    return json.dumps(
        {
            "session_dir": str(result.session_dir),
            "branch": result.branch,
            "final_decision": result.final_decision,
            "tests_result": result.tests_result,
            "review_decision": result.review_decision,
            "changed_files": list(result.changed_files),
            "next_recommended_action": result.next_recommended_action,
            "codex_loops": result.codex_loops,
            "gemini_reviews": result.gemini_reviews,
            "audit_packet_path": str(result.audit_packet_path)
            if result.audit_packet_path
            else None,
        },
        indent=2,
        sort_keys=True,
    )
