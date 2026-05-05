# HRM Context

HRM is the internal human resources system for EN Consultants. It starts as an
operator-focused internal tool and may become a SaaS candidate later.

## Primary Users

- Syed Raza as owner/operator.
- EN Consultants management and HR staff.
- Future department leads who need controlled employee, attendance, leave, and payroll visibility.

## Product Direction

- Build incrementally inside Jarvis-managed workflows.
- Prefer a simple, auditable foundation over a broad platform rewrite.
- Keep the first useful version focused on internal EN Consultants operations.
- Preserve a path to SaaS only after the internal workflow is proven.

## Early Scope

- Employee profiles and employment status.
- Attendance and leave tracking.
- Basic payroll-ready records.
- Role-aware admin workflows.
- Clear audit trail for important HR changes.

## Constraints

- File-based Jarvis memory remains the planning source of truth.
- Do not introduce LangGraph, Hermes runtime, or a database-backed memory layer yet.
- Do not call paid or external APIs without explicit approval for that run.
