# Model Routing

Jarvis v0.8 routes by agent first, then model tier. Qwen is the local dispatcher
and must return both the selected model and the fallback model in every route.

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

