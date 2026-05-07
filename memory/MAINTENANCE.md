# Maintenance

Jarvis should leave compact handoff summaries after changes that affect
routing, planning, memory, model usage, or HRM project setup.

Use `core.maintenance.build_summary(...)` to record:

- What changed
- Decisions made
- Files touched
- Tests run
- Risks
- Next action

The helper is intentionally file-based and stdlib-only. Summaries can be
written under `_ai_state/runs/` with `core.maintenance.write_summary(...)`.

For documentation-only updates, keep the summary limited to the changed file,
the verification command, and any remaining follow-up.

For HRM work, keep summaries focused on decisions and next action so future
tasks do not need the full prior conversation. Prefer short, factual bullets
over broad narrative.
