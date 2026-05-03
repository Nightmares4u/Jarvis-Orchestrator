# Model Routing

Jarvis routes by agent family first, then model variant, then reasoning effort.
Qwen is the local dispatcher and must return both the selected model and the
fallback model in every route.

## Registry Terms

- Agent family: the execution surface Jarvis is choosing, such as `qwen`,
  `codex`, `gemini`, or `claude`.
- Model variant: the concrete target inside a family, such as
  `gemini-2.5-flash`, `gpt-5.3-codex`, or `claude-sonnet`.
- Reasoning effort: the allowed depth tier for that variant, such as `low`,
  `medium`, `high`, `xhigh`, or `max`.

Some variants are registry targets only. They describe where v1.0 routing can
point later, but the local CLI or provider may not support every label yet. The
registry is foundation work for v1.0 routing intelligence, not permission to
call new external APIs.

## Default Tiers

- Qwen: `qwen2.5-coder:7b` for local routing, state summaries, and task-packet drafting.
- Codex: `gpt-5.3-codex` for scoped code execution, file edits, verification, and CLI work.
- Gemini Flash: `gemini-2.5-flash` for normal audits, reviews, repo analysis, and task-packet generation.
- Gemini 3.1 Pro: `gemini-3.1-pro-preview` for high-context or higher-risk audits where Flash is likely to miss structure, nuance, or cross-file reasoning.
- GPT-5.5 Medium: reserved future tier for product reasoning, implementation planning, and review where GPT execution is explicitly approved.
- GPT-5.5 High: reserved future tier for hard architecture, migration planning, or high-risk reasoning where GPT execution is explicitly approved.
- Claude Sonnet: manual escalation tier for complex multi-file refactors, difficult debugging, and second-opinion architecture review.
- Claude Opus: manual escalation tier for the hardest debugging, broad refactors, or decisions with large blast radius.
- Hermes Agent: future orchestrator tier only. Do not route execution to Hermes until the runtime exists.

## Registered Variants

- Qwen: `qwen2.5-coder:7b` with `medium`.
- Codex/OpenAI-compatible: `gpt-5.5` with `medium`, `high`, `xhigh`;
  `gpt-5.4` with `medium`, `high`; `gpt-5.3` with `medium`, `high`;
  `gpt-5.3-codex` with `medium`, `high`; and two lower-tier placeholders,
  `codex-lower-tier-1` and `codex-lower-tier-2`, with `low`, `medium`.
- Gemini: `gemini-3.1-pro` with `medium`, `high`, `xhigh`;
  `gemini-3.1-pro-preview` with `medium`, `high`, `xhigh`;
  `gemini-2.5-pro` with `medium`, `high`; `gemini-2.5-flash` with `low`,
  `medium`.
- Claude: `claude-opus-4.7` with `medium`, `high`, `xhigh`, `max`;
  `claude-sonnet` with `medium`, `high`, `xhigh`; `claude-opus` with
  `medium`, `high`, `xhigh`, `max`.

## Routing Rules

- Choose the agent that matches the work surface; choose the cheapest sufficient model inside that agent.
- Use `gemini-2.5-flash` as Gemini default unless the objective explicitly asks for deep architecture review, broad repo analysis, or high-risk judgment.
- Use `gemini-3.1-pro-preview` for high-context Gemini work, especially architecture review, cross-system analysis, long documents, or ambiguity that could cause bad execution.
- Use Codex for visible website/app edits, source changes, tests, scripts, and verification.
- Use Claude Sonnet/Opus only as a manual escalation. Jarvis must prepare a packet and must not automatically execute Claude.
- Do not implement GPT execution until the user explicitly approves that runtime.
- Always include `fallback_agent` and `fallback_model`. Fallbacks are operational labels, not permission to execute.

## Default Fallbacks

- Gemini Flash -> Codex / `gpt-5.3-codex` when analysis produces an implementation packet.
- Gemini 3.1 Pro -> Claude Sonnet when the review finds high-risk architecture or debugging work.
- Codex -> Claude Sonnet when Codex fails or the requested change broadens into a complex refactor.
- Claude Sonnet -> Codex when escalation produces a scoped implementation packet.
- Claude Opus -> Claude Sonnet for a cheaper second pass, or Codex for execution after a clear packet.
- Qwen -> Codex when the state/routing request becomes an execution task.
- Hermes Agent -> Codex until Hermes execution exists.
