# Lane Orchestration Usage Guide

## 1. How to Use Lane Planning
Lane planning replaces manual model selection with a natural prompt interface. When you provide a single high-level objective, Jarvis automatically decomposes it into specialized parallel tasks. Use `lanes plan "<objective>"` to map out the required work across different agent families before any execution begins.

## 2. Lane Roles
Each lane is optimized for specific workloads to maximize speed and safety:
- **Codex Lane**: Implementation. Writes and edits source code, builds tests, and executes CLI commands.
- **Gemini Lane**: Analysis & Memory. Updates `memory/`, writes documentation, runs routine code reviews, and handles planning packets.
- **Claude Lane**: Architecture & Design. Reserved for high-risk audits, complex refactor proposals, and deep design decisions. Only produces packets; does not auto-execute.
- **Qwen Lane**: State & Routing. Runs locally to parse the initial prompt, track session state, and distribute tasks to the other lanes.

## 3. Safe Parallel Workflow
Safe parallelization occurs when lanes operate on strictly distinct boundaries:
- Codex writing `src/` logic while Gemini simultaneously updates `memory/TASKS.md`.
- Qwen drafting the next state summary while Claude prepares a refactoring packet for user review.

## 4. Unsafe Conflicts
Conflicts occur when lanes attempt overlapping operations without explicit synchronization:
- Codex and Claude trying to modify the same core application logic simultaneously.
- Gemini updating architecture memory while Claude is actively drafting a contradictory design.
- Codex executing unit tests on a database schema that is currently being modified.

## 5. HRM Example: Attendance Calculator
**Objective**: "Build an attendance calculator for EN Consultants."
- **Qwen Lane**: Decomposes the prompt and updates `AGENT_LOG.md`.
- **Codex Lane**: Implements `calculator.py` and writes the `test_calculator.py` suite.
- **Gemini Lane**: Updates `memory/projects/hrm/TASKS.md` and generates user documentation.
- **Claude Lane**: (Optional) Audits the data structures for compliance with future payroll scaling.

## 6. Recommended Human Workflow
For a safe, human-in-the-loop (HITL) engineering cycle, follow this sequence:
1. **Plan Lanes**: Run `lanes plan "<objective>"` to review the proposed task distribution.
2. **Run Implementation**: Execute `lanes run codex` to implement the source code and tests.
3. **Run Docs/Review**: Execute `lanes run gemini` to update memory and perform a standard audit.
4. **Run Audit (Conditional)**: Execute `lanes run claude` *only* if the objective involves high-risk architecture or complex refactoring.
5. **Reconcile and Commit**: Review the aggregate output, resolve any locked files via `lanes review`, and manually commit the changes via git.