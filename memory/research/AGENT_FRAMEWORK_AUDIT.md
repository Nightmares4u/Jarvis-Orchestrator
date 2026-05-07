# Agent Framework Audit

Jarvis reviewed ideas from JCode, Hermes Agent, and OpenClaw as design
references. These systems should not become runtime dependencies for Jarvis.

## JCode

- Useful ideas: tiered safety, step reporting, session discipline, and future
  swarm/worktree patterns.
- Copy now: simple safety tiers and step reports.
- Defer: swarm execution, worktree automation, and broad parallel scheduling.

## Hermes Agent

- Useful ideas: delegate_task, skill curation, and Kanban-style durable queues.
- Copy now: lightweight skill registry scaffold and a durable HRM planning board.
- Defer: runtime delegation API, queue workers, and autonomous task execution.

## OpenClaw

- Useful ideas: memory flush before compaction, isolated workspaces, and plugin
  discipline.
- Copy now: structured memory flush packets and plugin-dependency restraint.
- Defer: workspace isolation machinery and plugin runtime policy enforcement.

## What To Copy Now

- Dependency-free step reports.
- Dependency-free memory flush packets.
- Documentation-only safety tiers.
- HRM planning Kanban board.
- Lightweight skill registry format.

## What To Defer

- LangGraph or graph runtime integration.
- Hermes-style delegate_task execution.
- Background daemons or autonomous workers.
- Swarm/worktree automation.
- Full permission engine.

## What To Avoid

- Adding JCode, Hermes Agent, or OpenClaw as runtime dependencies.
- Copying large code blocks from outside systems.
- Hidden autonomous execution.
- External API calls without explicit user approval.
- Automatic commits, pushes, package installs, or main-branch changes.
