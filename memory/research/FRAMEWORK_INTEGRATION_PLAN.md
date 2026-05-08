# Framework Integration Plan

## Goal

Turn the framework audit into a concrete Jarvis v1.0-alpha.11 integration
shape without importing JCode, Hermes Agent, or OpenClaw as runtime
dependencies.

Alpha.11 should make Jarvis more explicit about safety, handoffs, durable
progress, and memory preservation while staying markdown-first,
stdlib-only, and human-operated.

## Current Jarvis Baseline

Jarvis already has the right local primitives:

- `memory/SAFETY_POLICY.md` defines simple approval tiers.
- `core/step_report.py` writes dependency-free step reports.
- `core/memory_flush.py` writes dependency-free memory flush packets.
- `core/lane_session.py` persists lane status across invocations.
- `core/coordinator.py` can create a simple self-build board and manual
  delegate packets.
- `memory/skills/README.md` defines skills as documented procedures, not
  executable plugins.

The integration plan should strengthen these boundaries, not replace them.

## Source Lessons

### JCode

Use now:

- Two-tier action classification: auto-allowed versus approval-required.
- Visible session reports after agent work.
- Worktree/session ideas as vocabulary for isolation and attribution.

Do not use now:

- Swarm runtime.
- Worktree automation.
- Permission queue, notification backends, or background approval services.

Jarvis mapping:

- Keep `memory/SAFETY_POLICY.md` as policy.
- Add safety classification metadata to future run packets before adding any
  enforcement.
- Treat worktrees as a future manual isolation option, not a default.

### Hermes Agent

Use now:

- `delegate_task` as a pattern for bounded child work with restricted scope and
  summarized output.
- Kanban as a durable task-state pattern.
- Skills as progressive-disclosure documents.
- Curator as a review pattern for stale agent-authored skills.

Do not use now:

- Runtime subagent spawning.
- SQLite dispatcher, worker claim loops, heartbeats, or queue workers.
- Skill auto-install, shell interpolation, or background curation.

Jarvis mapping:

- Keep delegate packets manual and explicit.
- Keep the board markdown/JSON backed by files, not SQLite.
- Keep skills as documentation-only until Jarvis has a clearer plugin boundary.

### OpenClaw

Use now:

- Memory flush before compaction or handoff.
- Workspace isolation vocabulary: workspace, sandbox, host, trusted operator.
- Plugin discipline: manifest/config metadata should be inspectable without
  executing plugin code.
- Dependency discipline: installs happen only on explicit user command, not at
  startup.

Do not use now:

- Plugin runtime, capability registry, package manager integration, or sandbox
  backends.
- Active memory subagents.
- Multi-gateway or multi-tenant trust modeling.

Jarvis mapping:

- Keep `memory_flush` as the pre-compaction/handoff primitive.
- Document workspace boundaries before automating them.
- Treat plugins and skills as trusted local content; do not execute them
  implicitly.

## Alpha.11 Integration Shape

Alpha.11 should be a consolidation release with five concrete outcomes.

1. Safety tiers become part of every operating packet.

   Every self-build or lane packet should state whether the intended work is:

   - `auto_allowed`: read-only inspection, git status/diff, safe tests, local
     packet writing.
   - `approval_required`: code edits, deletes, package installs, external API
     calls, commits, pushes, secrets/env changes, deployment, or public/human
     communication.

   This is report metadata only. It should not become a permission engine in
   alpha.11.

2. Step reports become the canonical work-completion record.

   A completed agent lane should leave a step report with:

   - objective
   - agent/lane
   - action taken
   - files touched
   - tests run
   - blockers
   - risks
   - next action

   This copies JCode's reporting idea while staying inside Jarvis' existing
   `core/step_report.py`.

3. Memory flush becomes mandatory before handoff-heavy work closes.

   For self-build, review, and lane sessions, the final packet should include a
   memory flush or explicitly say why none was needed. The flush should capture
   decisions, discovered bugs, changed files, lessons, memory updates, and next
   action.

4. Manual delegation stays packet-based.

   Hermes-style delegation should stay as `delegates/*.md` and `delegates/*.json`
   packets. Jarvis should not spawn child agents automatically. A delegate packet
   is valid only if it includes:

   - delegate type
   - scoped objective
   - reason
   - context
   - command hint
   - `auto_launch: false`

5. Board state stays file-backed.

   Hermes Kanban is useful as a model, but alpha.11 should keep Jarvis boards
   simple: markdown for human review, JSON for machine state. No SQLite, worker
   claims, dispatch loops, or background daemons.

## Import Policy

Direct dependency decision:

- Direct dependencies from JCode, Hermes Agent, and OpenClaw: none.

Code port decision:

- Port only small, dependency-free shapes when they match existing Jarvis code.
- Do not copy large modules, runtime loops, or package/plugin infrastructure.
- Prefer native Jarvis dataclasses and markdown renderers.

Architecture pattern decision:

- Use the external repos as vocabulary and guardrail sources, not as runtime
  layers.

## Recommended Alpha.12 Prototype

Build one small prototype: **Safety Classified Step Reports**.

Scope:

- Add a stdlib-only action classifier that maps a small set of Jarvis actions to
  `auto_allowed` or `approval_required`.
- Add optional safety fields to the step report output:
  `safety_tier`, `safety_rationale`, and `approval_required_actions`.
- Wire the classifier into self-build report generation only.
- Add focused unit tests for classification and rendering.

Why this prototype:

- It is the smallest useful JCode import.
- It strengthens existing Jarvis reports without launching agents.
- It supports future Hermes-style delegation by making each handoff's safety
  state explicit.
- It aligns with OpenClaw's plugin/workspace discipline because it documents
  trust boundaries before enforcing them.

Out of scope for alpha.12:

- Permission queues.
- Notifications.
- Runtime subagent spawning.
- Worktree creation.
- Plugin execution.
- Any package install.

## Risks

- Safety labels can create false confidence if users read them as enforcement.
  Mitigation: call them report metadata until a real permission engine exists.
- Board state can drift if JSON and markdown are edited separately. Mitigation:
  treat JSON as source of truth if this grows beyond alpha.11.
- Manual delegate packets can become stale. Mitigation: include created time,
  objective, and context in every packet.
- Skills can become pseudo-plugins if procedures start asking for execution.
  Mitigation: keep `memory/skills` documentation-only and require explicit user
  approval for any execution layer.
- Worktree language can imply automation. Mitigation: document worktrees as a
  manual isolation option until Jarvis has ownership tracking.

## Non-Goals

- No JCode, Hermes Agent, or OpenClaw runtime dependency.
- No LangGraph integration in this increment.
- No background workers, daemons, or autonomous schedulers.
- No automatic commits, pushes, package installs, external API calls, or
  deployment.
- No plugin runtime or dynamic skill execution.
