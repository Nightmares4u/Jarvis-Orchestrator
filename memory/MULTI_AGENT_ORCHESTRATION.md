# Multi-Agent Orchestration (v1.0-alpha.7)

## 1. Purpose
The Multi-Agent Orchestration layer allows Jarvis to decompose a single high-level user objective into specialized, parallel "lanes" of execution. This transition from a linear command-based workflow to a multi-lane interface increases development velocity while maintaining strict safety boundaries and Human-in-the-Loop (HITL) oversight.

## 2. Natural Prompt Interface
The Natural Prompt Interface serves as the entry point for all multi-lane operations. Instead of requiring the user to specify which agent to run, Jarvis accepts a high-level objective in natural language.

1. **Objective Capture**: The user provides a goal (e.g., "Add a search feature to the employee dashboard").
2. **Decomposition**: Qwen analyzes the prompt and breaks it down into technical requirements, documentation needs, and architectural implications.
3. **Lane Mapping**: Qwen assigns these sub-tasks to the appropriate lanes (Codex, Gemini, Claude) based on the roles defined below.
4. **Lane Orchestration**: The `lanes` command group manages the execution and synchronization of these tasks.

## 3. Agent Lanes
Each agent family is assigned a specific "lane" based on its strengths:

| Lane | Agent Family | Primary Responsibilities |
| :--- | :--- | :--- |
| **Implementation** | **Codex** | Source code modification, unit test creation, CLI execution, and local verification. |
| **Analysis & Memory** | **Gemini** | Documentation, planning packets, architecture review, project memory updates (`memory/`), and context compression. |
| **Architecture & Design** | **Claude/Opus** | Complex refactors, UI/UX design, second-opinion audits, and high-risk debugging packets. |
| **State & Routing** | **Qwen** | Local task decomposition, session state tracking, and routing prompt construction. |

## 3. File Ownership Rules
To prevent collisions and maintain a clean audit trail, lanes follow strict ownership boundaries:

- **Codex Lane**: Owns application source code (`src/`, `app/`, etc.), test suites, and temporary execution scripts.
- **Gemini Lane**: Owns the `memory/` directory, documentation files (`*.md`), and `_ai_state/` planning/audit packets.
- **Claude Lane**: Owns design specifications and refactor-proposal documents. It does not write to `src/` directly; it produces packets for Codex execution.
- **Qwen Lane**: Owns `_ai_state/AGENT_LOG.md` and internal session metadata.

## 4. Conflict Detection Rules
1. **Locking**: If a lane is actively editing a file, that file is "locked" to other lanes.
2. **Dependency Mapping**: Qwen must identify if a task in Lane A depends on the output of Lane B (e.g., Codex cannot implement a feature until Gemini has drafted the validation criteria).
3. **Reconciliation**: Any changes to shared configuration or core architecture must be reconciled by the Gemini lane and approved by the user before execution proceeds.

## 5. Safe Parallel Examples
- **Codex** implements a new utility function while **Gemini** updates the project's `TASKS.md` and `PROJECT_PATTERNS.md` to reflect the new addition.
- **Claude** drafts a refactor proposal for the frontend while **Codex** fixes a bug in the backend API.
- **Qwen** summarizes the current run state while **Gemini** performs a cross-file audit of a recently completed feature.

## 6. Unsafe Parallel Examples
- **Codex** and **Claude** both attempting to modify the same core module in `src/` simultaneously.
- **Gemini** updating `memory/ARCHITECTURE.md` while **Claude** is actively drafting a design packet that contradicts the existing architecture.
- **Codex** running a test suite that relies on a database schema that **Claude** is currently proposing to change.

## 7. Suggested Shell Commands
The orchestration is managed via the `lanes` command group:

- `lanes plan "<objective>"`: Decomposes the objective into parallel lane tasks.
- `lanes show`: Displays a dashboard of active lanes, their status, and any file locks.
- `lanes run codex`: Triggers the execution of the pending Implementation lane tasks.
- `lanes run gemini`: Triggers the pending Analysis & Memory lane tasks.
- `lanes run claude`: Generates the Architecture/Design packet for manual approval.
- `lanes review`: Aggregates the output of all completed lanes for a final user audit.

## 8. HRM-Focused Examples
**Objective**: "Implement the first employee profile data model and update project memory."

- **Lane 1 (Codex)**: Create `projects/hrm/models.py` with the `Employee` class and associated unit tests.
- **Lane 2 (Gemini)**: Update `memory/projects/hrm/TASKS.md` and `DECISIONS.md` with the new model structure.
- **Lane 3 (Claude)**: Audit the model design for scalability toward the future SaaS goal outlined in `HRM_CONTEXT.md`.
- **Lane 4 (Qwen)**: Track the progress and update `AGENT_LOG.md`.

## 9. What Not to Automate (Yet)
- **Auto-Commit**: Git commits and pushes must remain manual user actions.
- **Claude Execution**: Due to cost and complexity, Claude/Opus should only produce packets; it should never modify `src/` without an explicit `lanes run codex` step following its review.
- **Conflict Resolution**: Jarvis should flag conflicts but never "guess" the resolution without human input.

## 10. Path to LangGraph
This multi-lane structure serves as the logical blueprint for future LangGraph integration. By defining clear roles, ownership, and "handshake" protocols (packets), we are preparing the system to transition from linear scripts to a directed acyclic graph (DAG) of specialized nodes. Each lane represents a node type, and the routing rules define the edges and state transitions that LangGraph will eventually manage.
