# ADR-0001: Layered Architecture, FastAPI BackgroundTasks & PostgreSQL 16 Persistence

- **Date:** 2026-12-14
- **Requirements:** R1, R4
- **Status:** Accepted

## Context

QuantCheck must execute multi-stage adversarial audits (AST parsing, sandboxed strategy evaluation, naive vs. realistic simulation, WFO/CPCV, and 200-permutation MCPT) asynchronously behind an HTTP API while keeping deployment simple for a solo-developer portfolio stack (Docker Compose + local dev/pytest without requiring a separate message broker or Redis cluster).

At the same time, the core backtest and red-team library must remain cleanly decoupled from HTTP and ORM concerns so benchmarks, CLI scripts, and unit tests can run directly against in-memory `DatasetBundle` objects without a running database daemon.

## Decision

1. **Four-Layer Architecture**: Organize the codebase into strictly layered packages with unidirectional dependencies:
   - **Layer 1 (`quantcheck.data`)**: Immutable `DatasetBundle` contracts, CSV/Parquet loaders, and synthetic generators.
   - **Layer 2 (`quantcheck.engine`, `quantcheck.redteam`, `quantcheck.sandbox`)**: Pure quantitative simulation, AST/taint static analysis, statistical validators, and isolated strategy execution. Zero FastAPI or SQLAlchemy imports.
   - **Layer 3 (`quantcheck.db`, `quantcheck.api`, `quantcheck.benchmark`)**: Synchronous SQLAlchemy 2.0 ORM (`Mapped` models using `JSON().with_variant(JSONB, "postgresql")`) + FastAPI REST endpoints + `BackgroundTasks` workers (`execute_audit_job`, `execute_benchmark_job`).
   - **Layer 4 (`frontend/`)**: React 18 + TypeScript + Vite SPA communicating solely over typed JSON DTOs under `/api/*`.
2. **Async Execution via FastAPI `BackgroundTasks` + DB State Machine**: `POST /api/audits` and `POST /api/benchmarks/run` persist a `PENDING` record immediately (`202 Accepted`), enqueue work in `BackgroundTasks`, transition through `RUNNING` -> `COMPLETED` | `FAILED`, and store the full sanitized `AuditReport v1.0.0` JSONB + normalized `findings` rows.
3. **Relative Resource Path Isolation**: `datasets.file_path` and `datasets.universe_path` are stored relative to `QUANTCHECK_RESOURCES_DIR` and validated with `.is_relative_to(root)` before loading.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| FastAPI `BackgroundTasks` + PostgreSQL 16 state | Zero extra broker containers; offline tests run with SQLite override; simple Docker Compose | Single-process worker pool; long runs share API container CPU |
| Celery + Redis + separate worker container | Distributed horizontal scaling and retry queues | Heavy operational boilerplate for a solo portfolio app; complicates offline `pytest` |
| Synchronous `POST /api/audits` | Simplest API route | Blocks HTTP connections for 5–20s during MCPT/WFO; risks Nginx gateway timeouts |

## Consequences

- `pytest` runs all API, DB, and worker lifecycle tests offline in seconds using SQLite (`sqlite+pysqlite://`), while Docker Compose runs PostgreSQL 16 with native `JSONB`.
- Upgrading to Celery/Dramatiq later only requires swapping `background_tasks.add_task(...)` in `api/routes.py` because `execute_audit_job` already accepts a `session_factory`.
- `quantcheck.engine` and `quantcheck.redteam` remain 100% reusable as a standalone Python library and CLI benchmark runner.

## Brain notes cited

- [Second Brain Method](../../brain/resources/second-brain-method.md)
- [Performance and Risk Metrics](../../brain/resources/performance-and-risk-metrics.md)
