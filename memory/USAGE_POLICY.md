# Usage Policy

Jarvis chooses the cheapest safe model path, not simply the cheapest model.
Planning is premium when bad planning would cause expensive execution,
debugging, or design rework.

## Usage State

Usage pressure is stored in `_ai_state/USAGE_STATE.json`.

Supported governor modes:

- `advisory` (default): manual usage labels are displayed, included in
  planner packets, and may add warnings, but they do not suppress Codex,
  Opus, or GPT planner selection by themselves.
- `conservation`: low/exhausted usage labels may affect routing and execution
  strategy.
- `disabled`: ignore usage labels for planner routing and conservation notes.

Supported statuses:

- `abundant`
- `healthy`
- `medium`
- `low`
- `exhausted`
- `unknown`

Default state:

- `qwen`: `healthy`
- `gemini`: `abundant`
- `codex`: `unknown`
- `claude`: `unknown`
- `gpt`: `unknown`
- `mode`: `advisory`

`remaining_percent`, `reset_at`, and `source` fields are metadata for future
telemetry. Today, Jarvis does not have real Codex or Claude quota telemetry.
Manual status does not equal actual quota; it is an operator note unless
conservation mode is enabled or future detected telemetry is available.

## Roles

- Qwen: local dispatcher and state reader only.
- Gemini: abundant layer for low-risk planning, review, summaries, memory
  compaction, audit packets, and context compression.
- Codex 5.5: main medium/high technical planner and controlled executor.
- Opus 4.7: premium planner/auditor for frontend/UI/UX, product feel, broad
  architecture, high-risk refactors, and high-impact decisions.

## Planning Policy

- L0/L1: no planner or Gemini planner.
- M1: Gemini planner.
- M2: Codex 5.5 medium planner.
- M3/H1: Codex 5.5 high planner.
- H2 technical/system/git/CLI/routing: Codex 5.5 high/xhigh planner.
- H2/H3 frontend/UI/UX/product-heavy: Opus 4.7 high/xhigh planner.
- H3 technical strategy: Codex 5.5 xhigh planner, staged execution, Gemini
  review, and an Opus audit packet when broad architecture or product feel is
  at stake.

## Conservation Rules

These rules only affect planner selection when usage mode is `conservation`.
In the default `advisory` mode, they are warnings only.

- If Codex is low, still allow Codex planning for M2+ when bad planning would
  likely waste more loops, then execute in smaller staged batches.
- If Claude is low, suppress Opus except for H2/H3, frontend/UX/product
  critical work, repeated Codex failure, or release-critical audit.
- If Gemini is abundant, use Gemini heavily for review, memory, summaries,
  packet generation, and low-risk planning.
- Never silently spend Claude, Opus, or GPT usage. Prepare a packet and warn.

## Commands

- `python3 cli.py usage`
- `python3 cli.py usage mode`
- `python3 cli.py usage mode advisory`
- `python3 cli.py usage mode conservation`
- `python3 cli.py usage mode disabled`
- `python3 cli.py usage set claude low`
- `python3 cli.py usage set claude healthy`
- `python3 cli.py usage set codex low`
- `python3 cli.py usage set codex healthy`
- `python3 cli.py usage set gemini abundant`

The interactive shell supports the same `usage`, `usage mode ...`, and
`usage set ...` commands.
