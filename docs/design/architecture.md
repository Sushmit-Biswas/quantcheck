# QuantCheck System Architecture & Design

- **Version:** 1.0.0
- **ADRs:** [ADR-0001](../adr/0001-layered-architecture-and-provider-isolation.md), [ADR-0002](../adr/0002-cost-impact-model-and-pit-delisting.md), [ADR-0003](../adr/0003-ast-taint-and-causal-prefix-detection.md), [ADR-0004](../adr/0004-statistical-validation-wfo-mcpt-dsr.md), [ADR-0005](../adr/0005-restricted-subprocess-sandbox.md)

---

## 1. Layered Component Architecture

QuantCheck follows a strict 4-layer architecture with unidirectional dependencies (`data` $\leftarrow$ `engine`/`redteam`/`sandbox` $\leftarrow$ `db`/`api`/`benchmark` $\leftarrow$ `frontend`):

```mermaid
flowchart TB
    subgraph L4["Layer 4: Presentation (React 18 + Vite + Tailwind + Recharts)"]
        UI_Audit["AuditWorkspace.tsx"]
        UI_Cat["StrategyCatalog.tsx"]
        UI_Bench["BenchmarkSummary.tsx"]
        UI_Client["api/client.ts & types/audit.ts"]
        UI_Audit --> UI_Client
        UI_Cat --> UI_Client
        UI_Bench --> UI_Client
    end

    subgraph L3["Layer 3: Application, Persistence & Benchmark (FastAPI + SQLAlchemy 2.0)"]
        Nginx["Nginx Reverse Proxy (/api/* -> :8000)"]
        Routes["api/routes.py (REST Endpoints)"]
        Worker["api/worker.py (BackgroundTasks)"]
        Bench["benchmark/runner.py & report_builder.py"]
        ORM["db/models.py, session.py, seed.py"]
        PG[("PostgreSQL 16 (JSONB) / SQLite (Tests)")]
        Nginx --> Routes
        Routes --> Worker
        Routes --> ORM
        Worker --> Bench
        Worker --> ORM
        ORM --> PG
    end

    subgraph L2["Layer 2: Core Backtest Engine, Red-Team Validators & Sandbox"]
        AST["redteam/ast_analyzer.py"]
        Sandbox["sandbox/runner.py (python -I)"]
        Engine["engine/backtest.py, cost_impact.py, metrics.py"]
        Causal["redteam/causal.py"]
        Surv["redteam/survivorship.py"]
        WFO["redteam/wfo.py & overfitting.py"]
        MCPT["redteam/mcpt.py"]
        DSR["redteam/dsr.py"]
        Report["redteam/report.py (AuditReport v1.0.0)"]
        Report --> AST
        Report --> Sandbox
        Report --> Engine
        Report --> Causal
        Report --> Surv
        Report --> WFO
        Report --> MCPT
        Report --> DSR
    end

    subgraph L1["Layer 1: Data Contracts & Synthetic PIT Fixtures"]
        Schemas["data/schemas.py (DatasetBundle)"]
        Loader["data/loader.py (CSV/Parquet + PIT Mask)"]
        Synth["data/synthetic.py (Equities PIT & Crypto 24/7)"]
        Resources[("resources/datasets & strategies")]
        Loader --> Schemas
        Synth --> Schemas
        Resources --> Loader
    end

    UI_Client -->|HTTP JSON| Nginx
    Worker --> Report
    Bench --> Report
    Engine --> Schemas
    Report --> Schemas
```

---

## 2. Asynchronous Audit Execution Sequence

```mermaid
sequenceDiagram
    actor User
    participant UI as React Dashboard
    participant API as FastAPI (routes.py)
    participant DB as PostgreSQL 16
    participant BG as BackgroundTasks (worker.py)
    participant AST as AST Analyzer
    participant SBX as Sandbox (python -I)
    participant RT as Engine & Red-Team Pipeline

    User->>UI: Configure strategy, dataset, seed, permutations
    UI->>API: POST /api/audits (AuditCreate)
    API->>DB: INSERT audit_runs (status="PENDING")
    API->>BG: Enqueue execute_audit_job(audit_id)
    API-->>UI: 202 Accepted (AuditRunSummary)

    loop Poll every 1.5s
        UI->>API: GET /api/audits/{audit_id}
        API->>DB: SELECT audit_runs + findings
        API-->>UI: status="PENDING" | "RUNNING"
    end

    BG->>DB: UPDATE status="RUNNING", started_at=now()
    BG->>AST: analyze_strategy_ast(code)
    alt Unsafe sandbox import/builtin or syntax error
        BG->>DB: Persist CRITICAL findings + zero fallback verdict="FAIL"
    else Safe for sandbox
        BG->>SBX: execute_batch_in_sandbox (PIT + survivor-only weights)
        SBX-->>BG: Aligned weight matrices
        BG->>RT: Naive vs Realistic Backtest + 4-Part Costs + Sweeps
        BG->>RT: Dynamic Causal Prefix Perturbation (t0 = 25%, 50%, 75%)
        BG->>RT: Survivorship Audit + WFO/CPCV PBO + Masters MCPT + DSR
        RT-->>BG: AuditReport v1.0.0 JSON + Markdown + Findings
        BG->>DB: INSERT findings + UPDATE audit_runs (status="COMPLETED")
    end

    UI->>API: GET /api/audits/{audit_id}
    API-->>UI: 200 AuditRunDetail (equity curve, charts, findings, report)
    User->>UI: Export Report
    UI->>API: GET /api/audits/{audit_id}/report?format=json|markdown
```

---

## 3. Module Map (`backend/quantcheck/` & `frontend/src/`)

| Package / Path | Responsibility |
| --- | --- |
| `quantcheck/config.py` | Pydantic `BaseSettings` (`DATABASE_URL`, `QUANTCHECK_RESOURCES_DIR`, `SANDBOX_TIMEOUT_S`, `SANDBOX_MEMORY_MB`, `CORS_ORIGINS`). |
| `quantcheck/data/` | `schemas.py` (`AssetClass`, `OHLCVBar`, `UniverseInterval`, `DatasetBundle`), `loader.py` (strict schema & UTC validation, PIT mask builder), `synthetic.py` (seeded equities PIT + crypto 24/7 generators). |
| `quantcheck/engine/` | `cost_impact.py` (4 presets, 4-component cost/impact model, participation caps, zero-ADV guard), `metrics.py` (CAGR, Sharpe, Lo 2002 Sharpe, Sortino, MDD/UI, Calmar, Turnover, skewness, Pearson kurtosis), `backtest.py` (`run_backtest`, forced delisting liquidation, `compare_naive_vs_realistic`, stress & AUM sweeps). |
| `quantcheck/redteam/` | `ast_analyzer.py` (pure-AST + intra-procedural constant/taint tracking), `causal.py` (future-bar perturbation invariance), `survivorship.py`, `wfo.py` (rolling/anchored WFO + `PurgedKFold`), `overfitting.py` (CSCV/CPCV PBO), `mcpt.py` (Timothy Masters' OHLC log-return permutation), `dsr.py` (periodic-unit PSR/SR*/DSR), `report.py` (`run_full_audit`, `sanitize_json`, Markdown renderer). |
| `quantcheck/sandbox/` | `runner.py` (pre-spawn AST gate, isolated `python -I` worker, scrubbed env, module allowlist, POSIX `RLIMIT_AS`, Parquet IPC). |
| `quantcheck/db/` | `models.py` (5 ORM models with `JSONB` on PostgreSQL / `JSON` on SQLite), `session.py`, `seed.py` (idempotent seeding of 2 datasets + 18 strategies). |
| `backend/alembic/` | Alembic schema migrations (`env.py`, `versions/0001_initial_schema.py`) supporting PostgreSQL 16 `JSONB` and SQLite batch mode; verified against ORM metadata in `tests/test_migrations.py`. |
| `quantcheck/api/` | `schemas.py` (JSON-safe Pydantic v2 DTOs), `routes.py` (12 `/api/*` endpoints), `worker.py` (async `BackgroundTasks` handlers). |
| `quantcheck/benchmark/` | `runner.py` (18-strategy parallel benchmark CLI & suite), `report_builder.py` (`docs/research-report.md` + `resources/reports/benchmark_report.json`). |
| `frontend/src/` | `pages/` (`AuditWorkspace`, `StrategyCatalog`, `BenchmarkSummary`), `components/` (`EquityCurveChart`, `DrawdownChart`, `FindingsPanel`, `CostAttributionPanel`, `StatisticalValidationPanel`, `ReportViewer`, `StrategyUploadModal`), `api/client.ts`, `types/audit.ts`. |

---

## 4. Database Schema (`quantcheck/db/models.py`)

```mermaid
erDiagram
    STRATEGIES ||--o{ AUDIT_RUNS : "evaluated in"
    DATASETS ||--o{ AUDIT_RUNS : "tested against"
    AUDIT_RUNS ||--o{ FINDINGS : "produces"

    STRATEGIES {
        string id PK "UUID String(36)"
        string name UK
        text description
        text code
        string code_sha256
        string strategy_type "custom | builtin_*"
        jsonb default_params
        datetime created_at
    }

    DATASETS {
        string id PK "UUID String(36)"
        string name UK
        string asset_class "equities | crypto"
        int annualization_factor "252 | 365"
        string file_path "relative to RESOURCES_DIR"
        string universe_path "nullable relative path"
        int n_assets
        int n_bars
        int delisted_count
        string date_start
        string date_end
        string sha256
        datetime created_at
    }

    AUDIT_RUNS {
        string id PK "UUID String(36)"
        string strategy_id FK
        string dataset_id FK
        string status "PENDING | RUNNING | COMPLETED | FAILED"
        string verdict "PASS | WARNING | FAIL | null"
        jsonb config
        jsonb report_json "AuditReport v1.0.0"
        text report_markdown
        text error_message
        datetime created_at
        datetime started_at
        datetime completed_at
    }

    FINDINGS {
        string id PK "UUID String(36)"
        string audit_run_id FK
        string category "AST | CAUSAL | SURVIVORSHIP | OVERFITTING | MCPT | DSR | LIQUIDITY"
        string rule_id
        string severity "CRITICAL | HIGH | MEDIUM | LOW | INFO"
        int line "nullable"
        int col "nullable"
        text snippet "nullable"
        text message
        text remediation
    }

    BENCHMARK_RUNS {
        string id PK "UUID String(36)"
        string status "PENDING | RUNNING | COMPLETED | FAILED"
        int seed
        int n_permutations
        int total_strategies
        int clean_count
        int leaky_count
        int flawed_count
        float true_positive_rate
        float false_positive_rate
        jsonb summary_json
        text markdown_report
        text error_message
        datetime created_at
        datetime started_at
        datetime completed_at
    }
```

---

## 5. Security & Numerical Boundaries

1. **Untrusted Strategy Isolation**:
   - Every user-submitted Python strategy is parsed with `ast.parse()` first; any forbidden import or builtin (`os`, `sys`, `subprocess`, `socket`, `eval`, `exec`, `open`, etc.) aborts before process spawn.
   - Custom strategies run strictly in `python -I` subprocesses (`execute_batch_in_sandbox`) with scrubbed environment variables (zero `DATABASE_URL` or secrets), restricted `__import__` allowlist, stripped builtins, isolated `TemporaryDirectory`, wall-clock `timeout_s`, and POSIX `RLIMIT_AS`.
2. **Path Traversal Protection**:
   - Uploaded dataset slugs are sanitized and verified with `.is_relative_to(uploads_root)`.
   - `worker.py` verifies every DB-stored dataset path resolves inside `QUANTCHECK_RESOURCES_DIR` before opening.
3. **JSON & Numerical Hygiene**:
   - All outputs pass through `sanitize_json()` (`allow_nan=False` on serialization), converting any non-finite float to `None` (`null`) alongside explicit metric flags (`zero_volatility`, `no_downside_observations`, `zero_drawdown`, `ruin`, `low_sample_size`).
4. **Reverse Proxy & Docker Isolation**:
   - PostgreSQL (`postgres:16-alpine`) is internal to the Docker Compose network with no host port published; Nginx proxies `/api/*` (25 MB upload limit) to `backend:8000` and serves the built Vite SPA.
