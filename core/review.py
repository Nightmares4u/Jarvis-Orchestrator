"""Gemini review prompt, parser, and follow-up helpers for Jarvis."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from core import state
from core.agents import claude


GEMINI_REVIEW_DECISIONS = {"accept", "revise", "escalate", "reject"}
GEMINI_REVIEW_RISK_LEVELS = {"low", "medium", "high"}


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
    truncation_note = (
        "The git diff was truncated before review because it exceeded the "
        f"configured cap. Original diff length: "
        f"{git_context.get('original_diff_chars')} characters."
        if git_context.get("diff_truncated")
        else "The git diff was not truncated."
    )
    return (
        "# Jarvis v0.7 Gemini Review After Codex Execution\n\n"
        "You are Gemini reviewing Codex's completed changes for Project Jarvis.\n"
        "Review only the supplied git diff against the original objective. Do not "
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


def handle_gemini_review_decision(
    task_id: str,
    project_name: str,
    project_path: str,
    objective: str,
    route: dict,
    output: str,
    git_context: dict,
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
        print("Codex was not launched automatically in v0.7.")
        state.append_agent_log(
            f"Route {task_id}: Codex revision prompt saved to "
            f"_ai_state/runs/{prompt_path.name}; awaiting manual launch."
        )
        return 0

    if decision["decision"] == "escalate":
        upstream_notes = (
            "Gemini requested escalation after reviewing the Codex diff.\n\n"
            "## Gemini Structured Decision\n\n"
            f"```json\n{json.dumps(decision, indent=2, sort_keys=True)}\n```\n\n"
            "## Gemini Raw Review\n\n"
            f"{output.strip()}\n\n"
            "## Reviewed Git Diff\n\n"
            f"```diff\n{git_context.get('git_diff') or '(no diff)'}\n```"
            "\n\n"
            f"{git_context.get('untracked_file_contents') or '## Untracked/New File Contents'}"
        )
        escalation = claude.prepare_escalation(
            project_name=project_name,
            project_path=project_path,
            objective=objective,
            qwen_decision=route,
            upstream_notes=upstream_notes,
        )
        prompt_path = escalation["prompt_path"]
        try:
            display_prompt_path = prompt_path.relative_to(state.ROOT_DIR)
        except ValueError:
            display_prompt_path = prompt_path
        print("\nClaude escalation packet prepared (no automatic Claude execution).")
        print(f"Saved Claude prompt: {display_prompt_path}")
        print(f"Run manually: {escalation['launch_command']}")
        state.append_agent_log(
            f"Route {task_id}: Gemini requested escalation; Claude prompt saved to "
            f"_ai_state/runs/{prompt_path.name}."
        )
        return 0

    if decision["decision"] == "reject":
        print("\nReview rejected the execution. Stop and inspect the changes manually.")
        state.append_agent_log(
            f"Route {task_id}: Gemini rejected Codex execution; manual inspection required."
        )
        return 0

    return 0
