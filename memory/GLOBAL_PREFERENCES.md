# Global Preferences

- Default to minimal copy-paste; prefer scripted, repeatable flows.
- Do not call external paid APIs without an explicit `y` for that specific run.
- Codex is the default execution worker — use `codex exec`, not the
  interactive TUI.
- Gemini must receive relevant project file context. Generic Gemini output
  without file grounding is considered a regression.
- Claude is the nuclear option: complex multi-file refactors, hard debugging,
  second-opinion architecture review. Not for routine edits.
- Qwen is local dispatcher and state writer. It does not invent product
  judgments.
- Never commit, push, or install packages from inside an agent run unless
  the user explicitly asked for it.
- Never modify external project repos (e.g. EverNest) without an explicit
  routed task and approval.
- Markdown-first state. Never replace `_ai_state/*.md` or `memory/*.md`
  with a database without explicit approval.
