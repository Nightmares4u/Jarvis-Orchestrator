# Framework Import Candidates

This file classifies concrete ideas from JCode, Hermes Agent, and OpenClaw for
Jarvis alpha.11 planning.

Classification key:

- `direct dependency`: import/use the external package or runtime as-is.
- `code port`: reimplement a small dependency-free slice in Jarvis style.
- `architecture pattern only`: copy the design idea, not the code.
- `defer`: good idea, not for alpha.11/alpha.12.
- `avoid`: conflicts with Jarvis safety, dependency, or scope rules.

## Summary

Direct dependency candidates: none.

Jarvis should treat all three repos as research references. The useful imports
are mostly small data shapes and operating rules, not runtime code.

## JCode Candidates

| Candidate | Classification | Jarvis Use | Rationale |
| --- | --- | --- | --- |
| Safety tiers | code port | Add report-level `auto_allowed` / `approval_required` classification. | Small, high-value, matches `memory/SAFETY_POLICY.md`; no need for JCode runtime. |
| Safety review queue | defer | Later permission queue if Jarvis runs unattended. | Requires persistent approvals, notification UX, and blocking semantics. Too much for alpha.11. |
| Step/session reports | code port | Continue strengthening `core/step_report.py` as canonical work summary. | Jarvis already has a compatible dependency-free implementation. |
| Transcript-level action logs | defer | Future detailed action ledger per self-build/lane session. | Useful, but alpha.11 only needs summary reports. |
| Session IDs and session cards | architecture pattern only | Keep lane/self-build sessions named and resumable. | Jarvis already has `_ai_state/sessions`; no need for JCode storage code. |
| Worktree as safe edit boundary | architecture pattern only | Document worktrees as a future manual isolation option for risky work. | Good vocabulary, but Jarvis must not auto-create or manage worktrees yet. |
| Agent-native VCS lanes and maintenance packets | architecture pattern only | Use "lane" and "maintenance packet" concepts for future local-delta tracking. | Too broad for alpha.11; useful for design language. |
| Swarm coordinator/worktree manager runtime | defer | Revisit only after lane sessions and safety reports are stable. | Parallel execution and integration ownership are not ready. |
| Swarm communication channels and lifecycle notifications | defer | Future multi-agent UI/state model. | Jarvis currently uses manual packets, not live agent messaging. |
| Notification backends for approvals | avoid | Do not add email/SMS/webhook approval channels now. | Adds external effects and a security surface before there is a permission engine. |
| Ambient unattended operations | avoid | Keep Jarvis user-driven. | Conflicts with current no-background-automation rule. |

## Hermes Agent Candidates

| Candidate | Classification | Jarvis Use | Rationale |
| --- | --- | --- | --- |
| `delegate_task` scoped child-work model | architecture pattern only | Keep manual delegate packets with scope, reason, context, command hint, and `auto_launch: false`. | The pattern is valuable; the runtime is intentionally out of scope. |
| Delegate blocked-tool list | code port | Encode blocked capabilities in packet safety notes, not runtime enforcement. | Small idea: no nested delegation, no memory writes, no user interaction, no side-effect tools for delegated work. |
| Delegate active-subagent registry | defer | Consider only if Jarvis later supports live subagents. | Requires runtime process/thread management. |
| Delegate approval auto-deny default | architecture pattern only | Future child-agent policy should default to deny dangerous actions. | No subagent runtime exists yet. |
| Kanban task states | code port | Keep simple `Todo`, `Doing`, `Blocked`, `Review`, `Done` board states. | Jarvis already has file-backed boards; a small state vocabulary is enough. |
| SQLite Kanban database | defer | Revisit when boards need concurrent writers or many tasks. | Current file-backed board is simpler and auditable. |
| Worker claim TTL / heartbeat | defer | Future queue-worker safety. | Requires dispatcher semantics and background workers. |
| Worker task ownership enforcement | architecture pattern only | Future lane workers must only mutate their assigned lane/task. | Useful rule, but no runtime worker mutation layer in alpha.11. |
| Skills metadata and progressive disclosure | code port | Keep `memory/skills/<skill>/SKILL.md` with required sections and on-demand reading. | Matches Jarvis' existing skill scaffold. |
| Skill environment setup metadata | defer | Future skill readiness checks. | Useful later, but risks turning docs into executable plugins. |
| Inline shell in skills | avoid | Do not run commands embedded in skill documents. | Violates Jarvis plugin discipline and explicit execution policy. |
| Skill hub install/update | avoid | No remote skill install in alpha.11. | Adds network, trust, and dependency concerns. |
| Curator status/report model | architecture pattern only | Future skill hygiene report for stale Jarvis-authored skills. | Good review workflow, but not a background agent. |
| Curator background review and archive | defer | Manual dry-run first if ever added. | Background mutation and skill moves are too heavy now. |
| Cross-profile shared Kanban | avoid | Jarvis is single-workspace for now. | Adds multi-profile complexity without current need. |

## OpenClaw Candidates

| Candidate | Classification | Jarvis Use | Rationale |
| --- | --- | --- | --- |
| Memory flush before compaction | code port | Keep and promote `core/memory_flush.py` as mandatory handoff packet. | Jarvis already has a compatible implementation. |
| Plain markdown memory files | architecture pattern only | Continue markdown-first `memory/` and `_ai_state/` state. | Aligns with Jarvis existing design. |
| Daily memory log model | defer | Consider per-day session notes later. | Useful, but not required for alpha.11. |
| Active memory subagent | avoid | Do not add hidden pre-reply agents. | Conflicts with explicit, user-visible operation. |
| Workspace as default cwd, not hard sandbox | architecture pattern only | Document Jarvis workspace assumptions and risks. | Good warning language for future docs. |
| Sandbox modes and backends | defer | Revisit if Jarvis runs untrusted code or agents. | Docker/SSH/OpenShell machinery is too large. |
| Workspace isolation under sandbox root | architecture pattern only | Future lane isolation design. | Useful concept, no runtime now. |
| Plugin manifest metadata before runtime load | architecture pattern only | Future plugin/skill metadata should be inspectable without execution. | Strong safety rule for Jarvis plugins. |
| Strict plugin config schema | defer | Add only when Jarvis has real plugins. | Premature for documentation-only skills. |
| Plugin dependency resolution at install/update only | architecture pattern only | If Jarvis ever installs plugins, never install at startup. | Good discipline without code import. |
| Plugin package manager flows | avoid | Do not add npm/git plugin installation. | Violates no-dependencies/no-installs direction for alpha.11. |
| Trusted plugin threat model | architecture pattern only | Treat local skills/plugins as trusted local code if execution is ever added. | Helps avoid false security claims. |
| Multi-gateway trust model | avoid | Not relevant to Jarvis alpha.11. | Adds unnecessary multi-tenant assumptions. |
| Memory wiki / LanceDB backends | defer | Revisit only after baseline memory flush and markdown memory settle. | Adds dependencies and extra indexing surfaces. |

## Candidate Decisions By Category

### Direct Dependency

None.

Jarvis should not add JCode, Hermes Agent, OpenClaw, LangGraph, SQLite queues,
plugin package managers, sandbox runtimes, or memory-vector backends for this
increment.

### Code Port

Small, safe candidates:

- JCode-style safety tier labels.
- JCode-style step/session report fields.
- Hermes-style bounded Kanban states.
- Hermes-style skill document metadata.
- OpenClaw-style memory flush packet discipline.

Porting rule: implement with local Jarvis dataclasses, markdown/JSON renderers,
and standard-library tests only.

### Architecture Pattern Only

Use as design vocabulary:

- JCode lane/worktree/session discipline.
- JCode maintenance packets for local deltas.
- Hermes delegation boundaries and blocked-child-tool thinking.
- Hermes worker task ownership rule.
- Hermes curator as a manual review pattern.
- OpenClaw workspace/sandbox/trusted-operator language.
- OpenClaw plugin manifest/control-plane separation.
- OpenClaw install-time dependency discipline.

### Defer

Revisit after alpha.12:

- Permission queue.
- Detailed transcript ledger.
- Worktree automation.
- Swarm runtime.
- SQLite Kanban and worker dispatcher.
- Skill readiness checks.
- Manual curator dry-run.
- Sandbox backends.
- Strict plugin schemas.
- Daily memory logs.

### Avoid

Do not import:

- Runtime subagent spawning.
- Hidden active-memory subagents.
- Background daemons or cron-like workers.
- Email/SMS/webhook approval backends.
- Remote skill/plugin install.
- Inline shell execution from skill files.
- Package-manager activity at startup.
- Plugin runtime loading.
- Multi-tenant gateway assumptions.
- Automatic commits, pushes, deployments, external API calls, or public/human
  communication.

## Recommended Alpha.12

Prototype **Safety Classified Step Reports**.

This should be the next increment because it imports the most useful external
idea with the lowest blast radius:

- It is stdlib-only.
- It extends an existing Jarvis primitive.
- It improves human review.
- It does not create autonomous execution.
- It prepares delegate packets and lane sessions for stricter safety later.

Minimum acceptance criteria:

- Classifier maps known local actions to `auto_allowed` or `approval_required`.
- Self-build step reports include safety tier metadata.
- Approval-required items are listed explicitly.
- Existing report format remains readable.
- Unit tests cover classifier defaults and report rendering.
