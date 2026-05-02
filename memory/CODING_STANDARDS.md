# Coding Standards

- Python: standard library only inside Jarvis core. New third-party deps
  require explicit approval.
- Prefer small, composable functions. Keep modules under ~400 lines where
  practical.
- Do not introduce abstractions for hypothetical future requirements.
  Three similar lines beats a premature abstraction.
- No comments that restate what the code does. Only write a comment when
  the *why* is non-obvious.
- For UI/website edits, prefer minimal scoped diffs. Preserve existing
  behavior outside the requested change.
- For refactors, ask before broadening scope past ~3-5 files.
- Always run `git status` before and after a code change.
- Verification: when a lint or test command is already wired up in the
  target project, run it. Do not invent new verification tooling.
- No silent state writes. Every state change should be logged to
  `_ai_state/AGENT_LOG.md`.
