# ADR-0005: Restricted Subprocess Sandbox (`python -I`, Env Scrubbing & Pre-Spawn AST Gate)

- **Date:** 2026-12-14
- **Requirements:** R3, R4
- **Status:** Accepted

## Context

QuantCheck allows users to submit arbitrary Python strategy code through the REST API (`POST /api/strategies`) and React editor and execute it against historical datasets during audits, dynamic causal prefix perturbation checks, WFO folds, and MCPT runs. Executing untrusted Python directly via `exec()` in the FastAPI process would expose `DATABASE_URL`, filesystem contents, network sockets, and host memory to arbitrary code execution.

## Decision

Enforce defense-in-depth isolation in `backend/quantcheck/sandbox/runner.py` for all untrusted strategy executions:

1. **Pre-Spawn AST Security Gate**: Run `analyze_strategy_ast()` before spawning any subprocess. Reject forbidden imports (`os`, `sys`, `subprocess`, `socket`, `pathlib`, `shutil`, `requests`, `urllib`, `http`, `ctypes`, `importlib`, `pickle`, etc.) and dangerous builtins (`eval`, `exec`, `compile`, `open`, `__import__`) with `SandboxSecurityError`.
2. **Isolated Subprocess (`python -I`) + Scrubbed Environment**:
   - Spawn `subprocess.run([sys.executable, "-I", worker_script, bootstrap_json], ...)` in an isolated `tempfile.TemporaryDirectory`.
   - Scrub environment variables (`PYTHONNOUSERSITE=1`, `PYTHONDONTWRITEBYTECODE=1`; zero DB URLs or secrets), preserving only minimal OS/DLL variables (`SYSTEMROOT`, `TEMP`, `TMP`, `PATH`, `WINDIR` on Windows; `PATH`, `TMPDIR` on POSIX).
   - Pass explicit `sys_path` entries (backend root + active environment `site-packages`) via `bootstrap.json` because `-I` ignores `PYTHONPATH` and user site directories.
3. **In-Worker Import & Builtin Hardening + Resource Limits**:
   - Replace `__import__` with `safe_import` restricted to `ALLOWED_MODULES` (`math`, `statistics`, `numpy`, `pandas`, `scipy`, `sklearn`, `typing`, `dataclasses`, etc.) and strip `eval`/`exec`/`compile`/`open` from `__builtins__`.
   - Enforce wall-clock `timeout_s` (`SandboxTimeoutError`) and POSIX `resource.setrlimit(RLIMIT_AS, ...)` memory caps (gracefully skipped on Windows).
   - Exchange inputs and aligned weights via temporary Parquet files (`ohlcv.parquet`, `pit.parquet`, `weights.parquet`) and batch multiple evaluations (`execute_batch_in_sandbox`) in one subprocess when evaluating clean + survivor-only or causal-prefix runs.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Pre-spawn AST gate + `python -I` subprocess + scrubbed env + import allowlist | Cross-platform (Windows dev + Linux Docker); zero external daemon/socket; batchable Parquet IPC reduces spawn overhead | Not a kernel-level seccomp/VM boundary against C-extension exploits (mitigated by module allowlist + Docker container isolation) |
| In-process `exec()` with restricted globals | Zero subprocess overhead | Vulnerable to Python object-graph escapes (`__subclasses__`), infinite loops hanging the FastAPI event loop, and unrestricted RAM growth |
| Per-audit ephemeral Docker container | Strong kernel/cgroups isolation | Requires Docker-in-Docker socket access (`docker.sock`), weakening container security and failing in unit tests |

## Consequences

- Custom uploaded strategies execute completely isolated from FastAPI's memory space, SQLAlchemy sessions, and `DATABASE_URL`.
- Timed-out or runaway strategies are cleanly terminated by `subprocess.run(..., timeout=...)` and marked `FAILED` in `audit_runs` without crashing the API server.
- Batching evaluations per subprocess keeps sandboxed full audits fast while preserving full process isolation between audits.

## Brain notes cited

- [Look-Ahead Bias and Data Leakage](../../brain/resources/lookahead-bias-and-data-leakage.md)
- [Second Brain Method](../../brain/resources/second-brain-method.md)
