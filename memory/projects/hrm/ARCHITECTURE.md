# HRM Architecture

## Current State

No HRM application architecture is implemented yet. The repository currently
contains the project registry entry and this project memory foundation.

## Starting Assumptions

- HRM will be built as a web application unless a later approved plan says otherwise.
- The first implementation should keep the data model small and explicit.
- Authentication, authorization, and audit logging are high-risk areas and need a plan before implementation.

## Architecture Bias

- Start with a narrow vertical slice instead of a generic HR platform.
- Keep employee, attendance, leave, payroll, and audit concepts separable.
- Avoid third-party dependencies in Jarvis core.
- Prefer tests around routing, packet generation, and state loading before UI work starts.
