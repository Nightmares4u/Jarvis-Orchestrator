# Jarvis Roadmap

This file is the long-arc plan for Jarvis. It is **not** an implementation
queue. Each milestone should stay small enough to verify before the next layer
is added.

Status legend:

- `shipped` = implemented on the development line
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
- v0.5 — persistent memory layer injected into Qwen, Gemini, Codex, and Claude packets
- v0.6 — Gemini review after Codex execution, including project git status/diff capture
- v0.7 — structured Gemini review decisions (`accept`, `revise`, `escalate`, `reject`)
- v0.8 — model registry and tiered routing metadata

The v0.4.x line was the calibration baseline. `projects/sandbox-web/` is the
default safe test surface; EverNest must not be touched without explicit
approval.

---

## v0.9 — Review Core Refactor And Parser Tests (next)

Goal: move the review-specific CLI helpers into a focused core module and add
tests around the structured decision parser before adding larger workflow
machinery.

Scope:

- Extract Gemini review prompt building, JSON decision parsing, and revision
  prompt construction from `cli.py` into `core/review.py`.
- Add parser tests for valid decisions, malformed JSON, missing keys, invalid
  decision values, and invalid risk levels.
- Keep the CLI behavior unchanged while reducing `cli.py` size.
- Keep all tests standard-library only unless explicitly approved otherwise.

Out of scope: changing agent routing behavior, launching Gemini in tests, or
adding new workflow infrastructure.

---

## v1.0 — LangGraph Durable Workflow

Goal: wrap the stable route -> execute -> review loop in a durable, resumable
workflow so longer tasks can survive interruption.

Scope:

- Introduce LangGraph as the orchestration layer.
- Each node = one agent action (Qwen route, Gemini audit/review, Codex exec,
  Claude escalation packet, review decision handling).
- Persist node state under `_ai_state/graph/` so a run can be resumed.
- Retain every existing CLI command; LangGraph wraps the stable commands, not
  replaces them.

Add when:

- v0.9 has review parser coverage, and
- the current linear flow has been exercised enough to know which states need
  durable recovery.

Out of scope until v1.0: fanning out to multiple agents in parallel. The
"no parallel edits" rule remains active unless explicitly relaxed.

---

## Later — Hermes Agent Memory/Preferences Integration

Goal: add a per-user preference and session layer after the review core is
tested and durable workflow boundaries are clearer.

Scope:

- A Hermes-shaped client that reads and writes user-level preferences.
- Inject preferences into the global context block consumed by Qwen, Gemini,
  Codex, and Claude.
- `prefs show` / `prefs set` / `prefs forget` CLI surface.

Add when:

- v0.9 review refactor/tests are complete, and
- v1.0 durable workflow design has identified where preferences should be
  loaded, mutated, and persisted.

Out of scope until then: cross-user / team-shared preferences.

---

## Things explicitly NOT on the roadmap

- Auto-commit / auto-push from any agent.
- Mass parallel agent runs.
- Any agent calling APIs without an explicit user `y` for that run.
- Replacing `cli.py` with a web UI.
- Removing the markdown-first state model (`_ai_state/*.md`).
