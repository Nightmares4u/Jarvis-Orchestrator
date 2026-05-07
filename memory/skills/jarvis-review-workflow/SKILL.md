# Jarvis Review Workflow

## Name

jarvis-review-workflow

## Purpose

Provide a repeatable local review procedure for Jarvis changes before the user
decides whether to accept, revise, commit, or defer the work.

## When To Use

- Before marking a Jarvis self-build task complete.
- After changing core routing, lane, memory, model-selection, or safety logic.
- When a user asks for a review or release-readiness check.

## Inputs

- User objective.
- Files changed.
- Relevant tests.
- Known constraints and approvals.

## Procedure

1. Read the changed files and nearby tests.
2. Check whether the implementation matches the user objective.
3. Look for regressions, missing tests, unsafe side effects, and hidden automation.
4. Run the narrow relevant tests, then the full standard unittest suite when feasible.
5. Produce a step report with files touched, tests run, result, risks, and next action.

## Outputs

- Findings ordered by severity.
- Tests run and result.
- Remaining risks or follow-ups.
- Suggested next action.

## Safety Notes

- Do not commit or push during review unless the user explicitly approves.
- Do not call external APIs during review.
- Do not install packages during review.
- Treat file edits, deletes, secrets/env changes, and main-branch changes as Tier 1 approval-required actions.
