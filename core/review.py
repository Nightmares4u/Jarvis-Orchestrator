"""Gemini review prompt, parser, and follow-up helpers for Jarvis."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from datetime import datetime
from pathlib import Path

from core import state
from core.agents import claude, codex


GEMINI_REVIEW_DECISIONS = {"accept", "revise", "escalate", "reject"}
GEMINI_REVIEW_RISK_LEVELS = {"low", "medium", "high"}
MAX_CHANGED_FILES_BEFORE_ESCALATION = 5
HIGH_RISK_REVIEW_FILES = {
    "cli.py",
    "core/agents/qwen.py",
    "core/agents/codex.py",
    "core/agents/claude.py",
    "core/agents/gemini.py",
    "core/model_registry.py",
    "core/review.py",
    "core/state.py",
    "core/graph.py",
    "core/arbitration.py",
}
CORE_ARCHITECTURE_TERMS = {
    "agent",
    "arbitration",
    "architecture",
    "claude",
    "codex",
    "escalation",
    "gemini",
    "graph",
    "memory",
    "model registry",
    "provider",
    "qwen",
    "review",
    "route",
    "router",
    "routing",
    "state",
}
HIGH_RISK_DIFF_TERMS = {
    "api_key",
    "capture_output",
    "codex exec",
    "collect_project_git_review_context",
    "git status",
    "git diff",
    "google_api_key",
    "parse_gemini_review_decision",
    "parse_route",
    "pbcopy",
    "prepare_escalation",
    "run_gemini",
    "shlex",
    "subprocess",
    "urlopen",
    "urllib",
}
VERIFICATION_RISK_TERMS = {
    "could not run tests",
    "could not verify",
    "failing test",
    "no test coverage",
    "no tests were run",
    "not run",
    "not verified",
    "test failed",
    "tests failed",
    "unable to run tests",
    "verification failed",
    "verification missing",
}


@dataclass(frozen=True)
class EscalationPolicyDecision:
    """Deterministic local decision about whether Claude/Opus audit is required."""

    required: bool
    reasons: tuple[str, ...]
    changed_files: tuple[str, ...]
    audit_agent: str = "claude"
    audit_model: str = "claude-opus-4.7"


def build_gemini_diff_review_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    codex_output: str,
    git_context: dict,
) -> str:
    """Build the bounded Gemini review prompt for Codex changes."""
    qwen_decision = json.dumps(route, indent=2, sort_keys=True)
    changed_files = changed_files_from_git_context(git_context)
    changed_files_text = "\n".join(f"- {path}" for path in changed_files) or "- (none)"
    diff_source = str(git_context.get("review_diff_source") or "working tree")
    truncation_note = (
        "The staged/unstaged git diff packet was truncated before review "
        "because it exceeded the "
        f"configured cap. Original diff length: "
        f"{git_context.get('original_diff_chars')} characters."
        if git_context.get("diff_truncated")
        else "The staged/unstaged git diff packet was not truncated."
    )
    return (
        "# Jarvis v0.7 Gemini Review After Codex Execution\n\n"
        "You are Gemini reviewing Codex's completed changes for Project Jarvis.\n"
        "Review only the supplied staged diffs, unstaged diffs, and untracked "
        "file contents against the original objective. Do not "
        "suggest unrelated refactors or broaden the scope. Identify correctness "
        "issues, objective mismatches, regressions, missing verification, and "
        "specific follow-up fixes if needed.\n\n"
        "Return a concise human-readable review first. Then end your response with "
        "one final fenced JSON block using this exact schema:\n\n"
        "```json\n"
        "{\n"
        '  "decision": "accept | revise | escalate | reject",\n'
        '  "risk_level": "low | medium | high",\n'
        '  "reason": "concise reason for the decision",\n'
        '  "required_changes": ["specific required change, or empty array"],\n'
        '  "recommended_next_action": "specific next action for Jarvis/user"\n'
        "}\n"
        "```\n\n"
        "Decision meanings:\n"
        "- accept: the diff satisfies the objective and only needs human visual check.\n"
        "- revise: Codex should make scoped follow-up changes before acceptance.\n"
        "- escalate: the issue requires Claude-level architecture/debugging review.\n"
        "- reject: the execution should stop; the user should inspect manually.\n\n"
        f"{state.load_memory_context()}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Project\n\n"
        f"- Name: {project_name.strip()}\n"
        f"- Path: {project_path.strip()}\n\n"
        "## Review Diff Source\n\n"
        f"{diff_source}\n\n"
        "## Changed Files\n\n"
        f"{changed_files_text}\n\n"
        "## Qwen Route Decision\n\n"
        f"```json\n{qwen_decision}\n```\n\n"
        "## Codex Output\n\n"
        f"{codex_output.strip() or 'Codex final output was unavailable.'}\n\n"
        "## Git Status --short\n\n"
        f"```text\n{git_context.get('git_status_short') or '(clean)'}\n```\n\n"
        "## Git Diff --stat\n\n"
        f"```text\n{git_context.get('git_diff_stat') or '(no diff)'}\n```\n\n"
        "## Diff Truncation\n\n"
        f"{truncation_note}\n\n"
        f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        "\n\n"
        "## Git Diff\n\n"
        f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```\n"
    )


def parse_final_json_block(text: str) -> dict:
    """Parse the final fenced JSON object from a Gemini review."""
    blocks = re.findall(
        r"```(?:json)?\s*(\{.*?\})\s*```",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not blocks:
        raise ValueError("No fenced JSON object was found.")

    last_error = "No valid JSON object was found."
    for block in reversed(blocks):
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError as exc:
            last_error = f"Invalid JSON in fenced block: {exc}"
            continue
        if not isinstance(parsed, dict):
            last_error = "Final JSON block must contain an object."
            continue
        return parsed

    raise ValueError(last_error)


def parse_gemini_review_decision(review_text: str) -> dict:
    """Validate and normalize Gemini's structured review decision."""
    decision = parse_final_json_block(review_text)
    required_keys = {
        "decision",
        "risk_level",
        "reason",
        "required_changes",
        "recommended_next_action",
    }
    missing = sorted(required_keys - set(decision))
    if missing:
        raise ValueError(f"Decision JSON missing required keys: {', '.join(missing)}")

    normalized_decision = str(decision.get("decision", "")).strip().lower()
    risk_level = str(decision.get("risk_level", "")).strip().lower()
    if normalized_decision not in GEMINI_REVIEW_DECISIONS:
        raise ValueError(f"Unsupported review decision: {decision.get('decision')}")
    if risk_level not in GEMINI_REVIEW_RISK_LEVELS:
        raise ValueError(f"Unsupported review risk level: {decision.get('risk_level')}")

    reason = str(decision.get("reason", "")).strip()
    next_action = str(decision.get("recommended_next_action", "")).strip()
    required_changes = decision.get("required_changes")
    if not isinstance(required_changes, list):
        raise ValueError("required_changes must be a list.")

    clean_required_changes = [
        str(change).strip() for change in required_changes if str(change).strip()
    ]
    if not reason:
        raise ValueError("reason must be a non-empty string.")
    if not next_action:
        raise ValueError("recommended_next_action must be a non-empty string.")

    return {
        "decision": normalized_decision,
        "risk_level": risk_level,
        "reason": reason,
        "required_changes": clean_required_changes,
        "recommended_next_action": next_action,
    }


def print_gemini_review_decision(decision: dict) -> None:
    """Print Gemini's structured review decision in a stable human format."""
    print("\nReview decision:")
    print(f"- Decision: {decision['decision']}")
    print(f"- Risk level: {decision['risk_level']}")
    print(f"- Reason: {decision['reason']}")
    print("- Required changes:")
    if decision["required_changes"]:
        for change in decision["required_changes"]:
            print(f"  - {change}")
    else:
        print("  - (none)")
    print(f"- Recommended next action: {decision['recommended_next_action']}")


def _parse_status_changed_files(status_output: str) -> list[str]:
    """Return changed file paths from git status --short output."""
    files: list[str] = []
    for line in status_output.splitlines():
        if not line.strip() or line.startswith("ERROR:"):
            continue
        path = line[3:].strip() if len(line) > 3 else line.strip()
        if " -> " in path:
            path = path.rsplit(" -> ", 1)[1].strip()
        if path.startswith('"') and path.endswith('"'):
            path = path[1:-1]
        if path:
            files.append(path)
    return files


def _parse_diff_stat_changed_files(diff_stat: str) -> list[str]:
    """Return file paths from git diff --stat output when status is unavailable."""
    files: list[str] = []
    for line in diff_stat.splitlines():
        if "|" not in line or line.lstrip().startswith(("ERROR:", "files changed")):
            continue
        path = line.split("|", 1)[0].strip()
        if " => " in path:
            path = path.rsplit(" => ", 1)[1].strip()
        if path:
            files.append(path)
    return files


def changed_files_from_git_context(git_context: dict) -> tuple[str, ...]:
    """Extract a stable changed-file list from collected git review context."""
    explicit_files = git_context.get("changed_files")
    if isinstance(explicit_files, (list, tuple)):
        files = [str(path).strip() for path in explicit_files if str(path).strip()]
    else:
        files = []
    files.extend(_parse_status_changed_files(git_context.get("git_status_short") or ""))
    files.extend(_parse_diff_stat_changed_files(git_context.get("git_diff_stat") or ""))

    seen = set()
    ordered = []
    for path in files:
        if path not in seen:
            seen.add(path)
            ordered.append(path)
    return tuple(ordered)


def _touches_high_risk_file(changed_files: tuple[str, ...]) -> bool:
    return any(path in HIGH_RISK_REVIEW_FILES for path in changed_files)


def _required_changes_touch_core_architecture(required_changes: list[str]) -> bool:
    if not required_changes:
        return False
    text = " ".join(required_changes).lower()
    return any(term in text for term in CORE_ARCHITECTURE_TERMS)


def _diff_touches_high_risk_behavior(git_context: dict) -> bool:
    diff_text = (git_context.get("git_diff") or "").lower()
    if not diff_text:
        return False
    return any(term in diff_text for term in HIGH_RISK_DIFF_TERMS)


def _verification_is_missing_or_failed(decision: dict, codex_output: str) -> bool:
    text = " ".join(
        [
            codex_output,
            decision.get("reason", ""),
            decision.get("recommended_next_action", ""),
            " ".join(decision.get("required_changes", [])),
        ]
    ).lower()
    if not text.strip():
        return False
    return any(term in text for term in VERIFICATION_RISK_TERMS)


def evaluate_codex_escalation_policy(
    decision: dict,
    git_context: dict,
    codex_output: str = "",
) -> EscalationPolicyDecision:
    """Evaluate whether a reviewed Codex change needs Claude/Opus audit."""
    changed_files = changed_files_from_git_context(git_context)
    reasons: list[str] = []

    if decision["decision"] == "escalate":
        reasons.append("Gemini decision is escalate.")
    if decision["risk_level"] in {"medium", "high"}:
        reasons.append(f"Gemini risk level is {decision['risk_level']}.")
    if _required_changes_touch_core_architecture(decision["required_changes"]):
        reasons.append("Gemini required changes touch core architecture.")
    if _touches_high_risk_file(changed_files):
        high_risk_files = [
            path for path in changed_files if path in HIGH_RISK_REVIEW_FILES
        ]
        reasons.append(
            "Diff touches high-risk Jarvis file(s): "
            + ", ".join(high_risk_files)
            + "."
        )
    if _diff_touches_high_risk_behavior(git_context):
        reasons.append(
            "Diff changes routing, provider/API, shell, git, review, state, or safety behavior."
        )
    if len(changed_files) > MAX_CHANGED_FILES_BEFORE_ESCALATION:
        reasons.append(
            f"Changed file count is {len(changed_files)}, above the "
            f"{MAX_CHANGED_FILES_BEFORE_ESCALATION}-file threshold."
        )
    if _verification_is_missing_or_failed(decision, codex_output):
        reasons.append("Tests or verification failed, were missing, or could not be run.")

    return EscalationPolicyDecision(
        required=bool(reasons),
        reasons=tuple(reasons),
        changed_files=changed_files,
    )


def print_escalation_policy_decision(policy: EscalationPolicyDecision) -> None:
    """Print the local escalation decision in a stable human format."""
    print("\nAutomatic escalation policy:")
    print(f"- Escalation required: {'yes' if policy.required else 'no'}")
    print(f"- Audit target: {policy.audit_agent} / {policy.audit_model}")
    print("- Changed files:")
    if policy.changed_files:
        for path in policy.changed_files[:10]:
            print(f"  - {path}")
        if len(policy.changed_files) > 10:
            print(f"  - [... {len(policy.changed_files) - 10} more files]")
    else:
        print("  - (none)")
    print("- Escalation reasons:")
    if policy.reasons:
        for reason in policy.reasons:
            print(f"  - {reason}")
    else:
        print("  - (none)")


def build_policy_escalation_upstream_notes(
    objective: str,
    decision: dict,
    policy: EscalationPolicyDecision,
    git_context: dict,
    gemini_output: str,
    codex_output: str,
) -> str:
    """Build the detailed notes embedded inside the Claude/Opus audit packet."""
    decision_json = json.dumps(decision, indent=2, sort_keys=True)
    reasons = "\n".join(f"- {reason}" for reason in policy.reasons) or "- (none)"
    changed_files = "\n".join(f"- {path}" for path in policy.changed_files) or "- (none)"
    diff_summary = git_context.get("git_diff_stat") or "(no diff)"
    status = git_context.get("git_status_short") or "(clean)"
    diff = git_context.get("git_diff") or "(no diff)"
    return (
        "Automatic escalation policy determined that this Codex change needs a "
        "Claude/Opus audit before acceptance.\n\n"
        "## Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Changed Files\n\n"
        f"{changed_files}\n\n"
        "## Git Status --short\n\n"
        f"```text\n{status}\n```\n\n"
        "## Git Diff Summary\n\n"
        f"```text\n{diff_summary}\n```\n\n"
        "## Gemini Review Decision\n\n"
        f"```json\n{decision_json}\n```\n\n"
        "## Reason Escalation Was Triggered\n\n"
        f"{reasons}\n\n"
        "## Exact Claude/Opus Audit Prompt\n\n"
        "This saved packet is the exact Claude/Opus audit prompt. Audit the "
        "Codex diff against the original objective and Gemini review decision; "
        "do not implement changes unless the user explicitly approves execution.\n\n"
        "## Codex Output\n\n"
        f"{codex_output.strip() or 'Codex final output was unavailable.'}\n\n"
        "## Gemini Raw Review\n\n"
        f"{gemini_output.strip()}\n\n"
        f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        "\n\n"
        "## Reviewed Git Diff\n\n"
        f"```diff\n{diff}\n```"
    )


def prepare_policy_escalation(
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    decision: dict,
    policy: EscalationPolicyDecision,
    git_context: dict,
    gemini_output: str,
    codex_output: str,
) -> dict:
    """Create the Claude/Opus audit packet required by policy."""
    qwen_decision = dict(route)
    qwen_decision["agent"] = policy.audit_agent
    qwen_decision["model"] = policy.audit_model
    qwen_decision["reason"] = (
        "Automatic escalation policy requested Claude/Opus audit after Gemini review."
    )
    upstream_notes = build_policy_escalation_upstream_notes(
        objective=objective,
        decision=decision,
        policy=policy,
        git_context=git_context,
        gemini_output=gemini_output,
        codex_output=codex_output,
    )
    return claude.prepare_escalation(
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        qwen_decision=qwen_decision,
        upstream_notes=upstream_notes,
    )


def build_codex_revision_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    decision: dict,
    git_context: dict,
) -> str:
    """Build a saved-only Codex prompt for a Gemini-requested revision."""
    required_changes = "\n".join(
        f"- {change}" for change in decision["required_changes"]
    ) or "- Gemini did not list specific required changes; inspect the review reason."
    decision_json = json.dumps(decision, indent=2, sort_keys=True)
    return (
        "# Jarvis v0.7 Codex Revision Prompt\n\n"
        "You are Codex CLI acting as the controlled coding worker for Project Jarvis.\n"
        "Gemini reviewed the current project changes and requested a scoped revision.\n"
        "Do not broaden the work beyond the original objective and required changes.\n\n"
        f"{state.load_memory_context()}\n\n"
        "## Target Project\n\n"
        f"- Project name: {project_name.strip()}\n"
        f"- Project path: {project_path.strip()}\n\n"
        "## Original Objective\n\n"
        f"{objective.strip()}\n\n"
        "## Gemini Decision\n\n"
        f"```json\n{decision_json}\n```\n\n"
        "## Required Changes\n\n"
        f"{required_changes}\n\n"
        "## Current Git Status --short\n\n"
        f"```text\n{git_context.get('git_status_short') or '(clean)'}\n```\n\n"
        "## Current Git Diff --stat\n\n"
        f"```text\n{git_context.get('git_diff_stat') or '(no diff)'}\n```\n\n"
        f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        "\n\n"
        "## Current Git Diff\n\n"
        f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```\n\n"
        "## Revision Instructions\n\n"
        "- Make only the changes needed to satisfy Gemini's required changes.\n"
        "- Preserve unrelated behavior and existing user edits.\n"
        "- Do not install packages, commit, push, or call external APIs.\n"
        "- Verify with the project's existing lightweight checks when available.\n"
        "- Report files changed, verification, and final git status.\n"
    )


def save_codex_revision_prompt(
    project_name: str,
    project_path: str,
    objective: str,
    decision: dict,
    git_context: dict,
) -> Path:
    """Save a Codex revision prompt under _ai_state/runs/."""
    prompt = build_codex_revision_prompt(
        project_name=project_name,
        project_path=project_path,
        objective=objective,
        decision=decision,
        git_context=git_context,
    )
    run_filename = (
        f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-codex-revision-prompt.md"
    )
    run_path = state.STATE_DIR / "runs" / run_filename
    state.append_text(str(run_path), prompt.rstrip() + "\n")
    return run_path


def launch_codex_revision_prompt(
    prompt_path: Path,
    project_path: str,
    launcher=None,
) -> int:
    """Launch Codex with a previously saved revision prompt."""
    try:
        prompt = prompt_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Could not read Codex revision prompt {prompt_path}: {exc}") from exc

    print("\nAuto-launching Codex revision.")
    print(f"Prompt path: {prompt_path}")
    if launcher is None:
        launcher = codex.launch
    returncode = launcher(prompt, cwd=project_path or None)
    print(f"Codex revision command exited with code {returncode}.")
    return returncode


def handle_gemini_review_decision(
    task_id: str,
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    output: str,
    git_context: dict,
    codex_output: str = "",
    auto_launch_claude: bool = False,
    auto_launch_codex_revision: bool = False,
) -> int:
    """Parse Gemini's decision and perform the v0.7 follow-up action."""
    try:
        decision = parse_gemini_review_decision(output)
    except ValueError as exc:
        print(f"\nWarning: could not parse Gemini review decision JSON: {exc}")
        print("Raw Gemini review was saved; no automated follow-up action was taken.")
        state.append_agent_log(
            f"Route {task_id}: Gemini review decision parse failed: {exc}"
        )
        return 0

    print_gemini_review_decision(decision)
    state.append_agent_log(
        f"Route {task_id}: Gemini review decision={decision['decision']} "
        f"risk={decision['risk_level']}."
    )

    policy = evaluate_codex_escalation_policy(
        decision=decision,
        git_context=git_context,
        codex_output=codex_output,
    )
    print_escalation_policy_decision(policy)
    if policy.required:
        escalation = prepare_policy_escalation(
            project_name=project_name,
            project_path=project_path,
            objective=objective,
            route=route,
            decision=decision,
            policy=policy,
            git_context=git_context,
            gemini_output=output,
            codex_output=codex_output,
        )
        prompt_path = escalation["prompt_path"]
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path
        print("\nClaude/Opus audit packet prepared by policy.")
        print(f"Saved audit packet: {display_prompt_path}")
        print(f"Run manually: {escalation['launch_command']}")
        if auto_launch_claude:
            print(
                "Auto-launch Claude flag was set, but Claude execution automation "
                "is not implemented; packet preparation remains the safe default."
            )
        state.append_agent_log(
            f"Route {task_id}: automatic escalation required; Claude/Opus audit "
            f"packet saved to _ai_state/runs/{prompt_path.name}. Reasons: "
            f"{' | '.join(policy.reasons)}"
        )
    else:
        state.append_agent_log(
            f"Route {task_id}: automatic escalation not required after Gemini review."
        )

    if decision["decision"] == "accept":
        print("\nReview accepted. Ready for human visual check and commit.")
        return 0

    if decision["decision"] == "revise":
        approval = (
            input("\nRevision required. Generate a Codex revision prompt? y/N ")
            .strip()
            .lower()
        )
        if approval != "y":
            print("Codex revision prompt skipped.")
            state.append_agent_log(
                f"Route {task_id}: Codex revision prompt skipped by user."
            )
            return 0

        prompt_path = save_codex_revision_prompt(
            project_name=project_name,
            project_path=project_path,
            objective=objective,
            decision=decision,
            git_context=git_context,
        )
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path
        print(f"Codex revision prompt saved: {display_prompt_path}")
        if not auto_launch_codex_revision:
            print("Codex was not launched automatically.")
            state.append_agent_log(
                f"Route {task_id}: Codex revision prompt saved to "
                f"_ai_state/runs/{prompt_path.name}; awaiting manual launch."
            )
            return 0

        print("Auto-launch Codex revision flag enabled.")
        try:
            returncode = launch_codex_revision_prompt(
                prompt_path=prompt_path,
                project_path=project_path,
            )
        except RuntimeError as exc:
            print(f"Error: {exc}")
            state.append_agent_log(
                f"Route {task_id}: Codex revision auto-launch failed: {exc}"
            )
            return 1
        state.append_agent_log(
            f"Route {task_id}: Codex revision prompt saved to "
            f"_ai_state/runs/{prompt_path.name}; auto-launched Codex revision "
            f"with exit code {returncode}."
        )
        return returncode

    if decision["decision"] == "escalate":
        print("\nGemini requested escalation. Use the prepared audit packet above.")
        return 0

    if decision["decision"] == "reject":
        print("\nReview rejected the execution. Stop and inspect the changes manually.")
        state.append_agent_log(
            f"Route {task_id}: Gemini rejected Codex execution; manual inspection required."
        )
        return 0

    return 0
