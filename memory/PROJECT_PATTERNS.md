# Project Patterns

Patterns that hold across Jarvis-managed projects. These are observations,
not rules — but they should bias agent behavior.

## Routing patterns

- Verbs `add | change | update | remove | fix | improve | edit` applied to
  visible content (pages, components, UI copy, CTA text, layout, files)
  → **Codex**.
- Verbs `audit | review | analyze | assess | inspect | plan | summarize
  | compare` over a project → **Gemini**.
- Verbs `refactor | debug | redesign | migrate` across multiple files
  or systems → **Claude** (escalation).
- State writes, logging, packet generation, "what is the current
  state of X" → **Qwen**.

## Edit patterns

- Static-web projects (sandbox-web): plain HTML/CSS/JS, no build step.
  Edits should be local to one file when possible.
- Next.js projects (e.g. EverNest, future HRM/CRM): work inside
  `src/app`, `src/components`, `src/data`. Avoid `node_modules`,
  `.next`, `dist`, `build`, `out`, `coverage`, `public`.
- Package-lock files are off-limits unless the objective explicitly
  mentions dependencies.

## Verification patterns

- Static web: open `index.html` or run `python3 -m http.server` and
  load the page. No test framework expected.
- Next.js: run the project's existing lint/test command if available;
  do not invent new tooling.
