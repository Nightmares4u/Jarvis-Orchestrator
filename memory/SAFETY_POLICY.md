# Jarvis Safety Policy

Jarvis self-build work uses simple safety tiers. This file is policy and
configuration guidance only; it is not a full permission engine.

## Tier 0: Auto-Allowed

Jarvis may perform these actions during normal local work:

- read files
- list directories
- grep/search
- git status
- git diff
- view logs
- run safe tests

## Tier 1: Approval Required

Jarvis must get explicit approval before these actions:

- file edits
- deletes
- package installs
- external API calls
- git commit
- git push
- destructive shell commands
- touching main branch
- modifying secrets/env files

## Operating Notes

- Keep self-build changes small, auditable, and local-first.
- Do not auto-launch background agents or daemons.
- Do not add runtime dependencies for external agent frameworks.
- Prefer step reports, memory flushes, and durable planning files over hidden automation.
