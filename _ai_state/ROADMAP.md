# Jarvis Roadmap

This file is the long-arc plan for Jarvis. It is **not** an implementation
queue — features below are intentionally not built yet. Each milestone has an
"add when" criterion so we do not build infrastructure ahead of the demand
that would justify it.

Status legend:

- `current` = shipped at the time this file was written
- `next` = the next planned increment
- `deferred` = on the roadmap but explicitly not now

---

## Currently shipped

- v0.1 — packet generation (`projects`, `context`, `task`, `packet`)
- v0.2 — Qwen-first routing through Ollama
- v0.3 — Gemini API execution for approved analysis tasks
- v0.3.2 — relevant project file loading scoped to the objective
- v0.4 — Gemini-to-Codex handoff
- v0.4.2 — non-interactive Codex execution via `codex exec`

The v0.4.x line is considered the calibration baseline. EverNest was used as
the calibration project. From now on, `projects/sandbox-web/` is the default
test surface; EverNest must not be touched without explicit approval.

---

## v0.5 — Memory layer (next)

Goal: give Jarvis enough cross-run memory that it stops re-discovering the same
facts about a project on every routing pass.

Scope:

- A small key/value store for per-project facts (file paths, brand context,
  prior failure notes) saved to `_ai_state/memory/<project>.md`.
- A `memory show <project>` and `memory note <project> "<fact>"` CLI surface.
- `build_agent_execution_context` reads project memory and adds it as a
  bounded section in agent prompts.
- No external services. Plain markdown files.

Add when:

- We notice we are re-typing the same context block for the same project
  more than twice across sessions, or
- An agent has misunderstood project intent at least once because Jarvis
  did not surface a known fact.

Out of scope: vector search, embeddings, semantic retrieval. Markdown-only.

---

## v0.6 — Claude escalation execution

Goal: turn the existing Claude escalation **scaffold** (v0.4.x — packet saved,
manual launch) into an actual non-interactive Claude run, mirroring the
`codex exec` shape.

Scope:

- Detect a usable `claude` CLI command (or SDK path) and a non-interactive run
  mode.
- Capture Claude output to `_ai_state/runs/YYYYMMDD-HHMMSS-claude-output.md`.
- Same approval prompt model as Codex (explicit y/N before launch).
- Honor strict safety rules in `core/agents/claude.py`.

Add when:

- A real task has been routed to Claude at least twice and the manual
  launch step is the actual bottleneck, AND
- The Claude CLI / SDK has a stable non-interactive entry point we can rely on.

Out of scope until v0.6 lands: parallel Codex+Claude runs, automatic
retry-with-Claude after a Codex failure.

---

## v0.7 — Gemini review after Codex edits

Goal: close the loop. After Codex completes an edit, optionally hand the diff
to Gemini for an independent review before the user merges.

Scope:

- Capture `git diff` from the project after Codex completes successfully.
- Build a Gemini review packet (objective + diff + project guardrails).
- Call Gemini with explicit user approval, save output to `_ai_state/runs/`.
- Surface the review summary inline before the user accepts the change.

Add when:

- Codex has produced at least one subtly-wrong edit that a human caught, and
- The user is willing to spend the Gemini API call per edit.

Out of scope: auto-revert on bad review, multi-round Codex/Gemini negotiation.

---

## v0.8 — LangGraph durable workflow

Goal: replace the linear `cli.py` route flow with a durable, resumable
state machine so a long workflow (audit -> plan -> edit -> review -> verify)
can survive a crash or interruption.

Scope:

- Introduce LangGraph as the orchestration layer.
- Each node = one agent action (qwen route, gemini audit, codex exec, claude
  escalate, gemini review).
- Persist node state to `_ai_state/graph/` so a run can be resumed.
- Retain every existing CLI command — LangGraph wraps them, not replaces them.

Add when:

- We have at least three multi-step flows that we run repeatedly and would
  benefit from resume-on-crash, and
- v0.5 (memory) and v0.7 (review) are stable, because they will be graph
  nodes.

Out of scope until v0.8: fanning out to multiple agents in parallel (still
violates the "no parallel edits" rule unless we explicitly relax it).

---

## v0.9 — Hermes Agent memory/preferences integration

Goal: give Jarvis a per-user preference and session layer that survives
across projects (tone, redlines, "always do X", "never do Y").

Scope:

- A Hermes-shaped client that reads and writes user-level preferences.
- Inject preferences into the global context block consumed by Qwen, Gemini,
  Codex, and Claude.
- `prefs show` / `prefs set` / `prefs forget` CLI surface, mirroring v0.5
  memory.

Add when:

- v0.5 project memory is in active use (otherwise we are building a memory
  layer on top of nothing), and
- We find ourselves repeating the same "do X / avoid Y" instruction across
  projects more than three times.

Out of scope until v0.9: cross-user / team-shared preferences.

---

## Things explicitly NOT on the roadmap

- Auto-commit / auto-push from any agent.
- Mass parallel agent runs.
- Any agent calling APIs without an explicit user `y` for that run.
- Replacing `cli.py` with a web UI.
- Removing the markdown-first state model (`_ai_state/*.md`).
