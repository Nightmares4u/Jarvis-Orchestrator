# Planner Routing

Jarvis is evolving from a command-based orchestrator into a local-first AI
engineering shell. The shell decides whether a frontier planner is needed
before any execution happens. Planning is separated from execution on
purpose so paid frontier usage stays explicit and approved.

## Roles

- **Qwen (local, Ollama)**: dispatcher, state reader, and routing prompt
  builder. Qwen is *not* a planner.
- **Codex**: default code executor.
- **Gemini**: default reviewer/auditor.
- **Claude Sonnet**: manual escalation tier for refactors and second-opinion
  reviews.
- **Frontier planners**: only used for high-level planning packets.

## Frontier Planners (current set)

Planner targets in v1.0-alpha.5:

- `gemini-2.5-flash` for low-risk L1/M1 planning, summaries, audit packets,
  and memory/context compression when Gemini capacity is abundant.
- `gpt-5.5` for systems/process planning: git workflow, release strategy,
  branch strategy, CLI behavior, backend architecture, routing/model-registry
  logic, safety policy, and test strategy.
- `claude-opus-4.7` for design/taste planning: frontend, UX/interface,
  product behavior, broad architecture review, complex refactors.

Lower or older models are not planner targets yet. The structure stays
extensible so additional planner families and `medium`/`low` efforts can be
added later without churning callers.

## Reasoning Effort

Supported planner efforts: `low`, `medium`, `high`, `xhigh`, and `max` (Opus
only). L1/M1 planning can use Gemini low/medium. M2 technical planning uses
Codex 5.5 medium. M3/H1 uses high. H2/H3 can use xhigh when bad planning would
create costly rework.

## Decision Output

`core/planner.decide(...)` returns a `PlannerDecision` with:

- `planner_needed`
- `impact_level`
- `domain_tags`
- `task_complexity`
- `prompt_quality`
- `scope_size`
- `expected_agent_loops`
- `expected_usage`
- `planner_family` (one of `gemini`, `gpt-5.5`, `claude-opus-4.7`, `none`)
- `planner_model`
- `planner_effort`
- `reasoning_effort` (`high` / `xhigh` / `max` / `none`)
- `executor_agent`
- `executor_model`
- `executor_effort`
- `reviewer_agent`
- `reviewer_model`
- `escalation_policy`
- `conservation_notes`
- `reason`
- `execution_agent_recommendation`
- `review_agent_recommendation`
- `confidence`
- `triggers` (e.g. `systems_planning`, `design_taste`,
  `refactor_or_architecture`, `high_impact`, `vague_high_impact`)

## Planner Packet

When `planner_needed` is true, Jarvis writes a packet under
`_ai_state/runs/{timestamp}-planner.md`. Each packet contains the user
objective, repo status summary, project context, the recommended planner
prompt, the expected output format, and the standing constraints:

- Do not commit or push.
- Keep CLI behavior backward compatible.
- Do not install packages.
- Do not call external APIs unless explicitly approved.
- Run tests where practical.

## What Jarvis Does Not Do (Yet)

- Jarvis does not auto-call GPT-5.5 or Claude Opus. Paid frontier usage stays
  manual until the user explicitly approves auto-launch.
- LangGraph durable workflows and the Hermes memory/session shell are future
  layers, not part of this release.
- The interactive shell is a foundation, not full autonomy.

## Shell Surface

- `python3 cli.py shell` opens the interactive Jarvis shell.
- `./jarvis` is a thin launcher for the same shell.
- `python3 cli.py route ...` and the rest of the existing CLI are unchanged
  and remain the surface for execution.
