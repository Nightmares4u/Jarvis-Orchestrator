# Jarvis Skill Registry

This directory is a planning scaffold for future Jarvis-native skills. Skills
are documented procedures, not executable plugins.

## Skill Format

Each skill should live in `memory/skills/<skill-name>/SKILL.md` and include:

- Name
- Purpose
- When to use
- Inputs
- Procedure
- Outputs
- Safety notes

## Current Scope

- Skills are documentation only.
- Jarvis does not auto-discover or execute skills yet.
- Any future execution layer must respect `memory/SAFETY_POLICY.md`.

## Adding A Skill

1. Create a directory with a stable lowercase slug.
2. Add `SKILL.md` using the required sections.
3. Keep procedures local-first and dependency-free unless explicitly approved.
4. Record risks and approval requirements in Safety notes.
