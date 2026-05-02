# Agent Lessons

Lessons learned about how each agent behaves inside Jarvis. Update this
file when an agent surprises you (good or bad).

## Qwen (router)

- Reliable JSON router when given the strict-JSON contract and
  temperature 0.
- Tends to over-route to Gemini for any wording that smells like
  "improve copy". Hard rule: **website/UI/copy edits route to Codex,
  not Gemini.** Gemini is for audits and reviews.
- Honors explicit "use <agent>" overrides; the CLI also enforces this.

## Gemini (audit / context)

- Strong when fed relevant project file context. Weak when given an
  abstract prompt — output goes generic and quotable.
- Always call with the bounded "Relevant Project Files" block from
  `state.load_relevant_project_context`.
- Used for audits, architecture review, and task-packet generation.
  Not for edits.

## Codex (execution)

- Default execution worker. Always invoked through `codex exec`
  (non-interactive), never the TUI.
- Keep edits scoped: ~3 files unless explicitly broadened.
- Honors safety rules in `CODEX_HANDOFF_SAFETY_RULES`.

## Claude (escalation)

- Nuclear-option worker for complex refactors, hard debugging, and
  second-opinion architecture.
- v0.4.x: scaffold only. Jarvis prepares the prompt and prints the
  manual launch command (`cd <project_path> && claude`). Execution
  automation is deferred to v0.6.
