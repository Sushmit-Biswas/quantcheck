# QuantCheck — Adversarial Backtesting Red Team & Strategy Auditor

**QuantCheck** is a deterministic, offline-first **Backtesting Red Team & Adversarial Strategy Auditing Platform**. Instead of flattering a trading strategy with frictionless same-bar fills and survivor-only data, QuantCheck subjects Python strategies to static AST/taint analysis, dynamic causal prefix perturbation, Point-in-Time (PIT) delisting liquidation, a 4-component market-impact cost model, Walk-Forward Optimization & CPCV Probability of Backtest Overfitting (PBO), Timothy Masters' OHLCV Monte Carlo Permutation Testing (MCPT), and Bailey & López de Prado's Deflated Sharpe Ratio (DSR).

> **Companion Project:** Strategies that survive QuantCheck's historical red-team audit graduate to **[PaperTrade Arena](https://github.com/Sushmit-Biswas/papertrade)** for microstructure-aware live forward testing with simulated L1/L2 order-book depth, queue priority, and latency jitter.

---

## Key Red-Team Capabilities

| Pillar | What QuantCheck Audits | Primary Module(s) |
| --- | --- | --- |
| **Dual-Regime Simulation** | Contrasts **Naive** (`delay=0` same-bar close, zero cost, survivor-only) vs. **Realistic** (`delay=1` next-bar open, full PIT constituent mask, forced `delisting_return` liquidation). | `engine/backtest.py` |
| **4-Component Cost & Impact** | Maker/taker fees, half-spread crossing, volatility-scaled slippage ($\alpha \sigma_{\text{bar}}$), and Almgren-Chriss square-root market impact ($Y \sigma \sqrt{Q/\text{ADV}}$) with 5% ADV caps, zero-liquidity guards, $0\times$–$5\times$ stress sweeps, and AUM capacity curves. | `engine/cost_impact.py` |
| **AST + Def-Use Taint Analyzer** | Pure-`ast.parse()` static detector across 6 rule families: negative `.shift(-k)` (with constant propagation), future `iloc[i+k]`, `center=True`/`bfill()`, pre-split `sklearn` `.fit()`, global reductions, and unsafe imports/builtins—with automatic `INFO` downgrade for label-only `y` shifts. | `redteam/ast_analyzer.py` |
| **Dynamic Causal Prefix Check** | Perturbs future bars $(t_0+1\dots T)$ at $25\%/50\%/75\%$ cutpoints and flags `DYNAMIC_CAUSAL_PREFIX_VIOLATION` if historical weights shift by $> 10^{-10}$. | `redteam/causal.py` |
| **Restricted Subprocess Sandbox** | Pre-spawn AST security gate + `python -I` isolated subprocess with scrubbed environment (zero `DATABASE_URL` / secrets), module allowlist, stripped dangerous builtins, and timeout/memory bounds. | `sandbox/runner.py` |
| **Overfitting & Significance** | Rolling/Anchored WFO, interval-aware `PurgedKFold` + embargo, 15-split CPCV PBO, Timothy Masters' candle-preserving synchronized OHLC MCPT, Lo (2002) autocorrelation-adjusted Sharpe, and periodic-unit DSR. | `redteam/{wfo,overfitting,mcpt,dsr}.py` |
| **Full-Stack Async Dashboard** | FastAPI + SQLAlchemy 2.0 + PostgreSQL 16 (`JSONB`) async `BackgroundTasks` API and React 18 + TypeScript + Tailwind + Recharts UI with `AuditReport v1.0.0` JSON/Markdown export. | `quantcheck/api/`, `frontend/` |

---

## Architecture Overview

```text
React 18 + TypeScript + Recharts (frontend/)
        │  REST JSON (/api/*) via Nginx reverse proxy
        ▼
FastAPI + BackgroundTasks + SQLAlchemy 2.0 (backend/quantcheck/api & db)
        │  PostgreSQL 16 (JSONB) persistence
        ▼
Red-Team Audit Pipeline (redteam/report.py)
  ├─► Pure-AST & Def-Use Taint Gate (ast_analyzer.py)
  ├─► Isolated python -I Sandbox (sandbox/runner.py)
  ├─► Dual-Regime Backtest + 4-Part Cost/Impact + PIT Delisting (engine/)
  └─► Causal Prefix + Survivorship + WFO/CPCV PBO + Masters MCPT + DSR
```

Detailed diagrams, ER schema, and security boundaries: [`docs/design/architecture.md`](docs/design/architecture.md).

---

## Empirical 18-Strategy Benchmark Highlights

Executed reproducibly with `--seed 42 --n-permutations 200` (full matrix in [`docs/research-report.md`](docs/research-report.md) and [`resources/reports/benchmark_report.json`](resources/reports/benchmark_report.json)):

- **AST True Positive Rate (6/6 Leaky Strategies):** **100.0%** (`6/6` also caught dynamically by causal prefix perturbation)
- **AST False Positive Rate (6/6 Clean Causal Strategies):** **0.0%** (`0` `CRITICAL`/`HIGH` AST findings and `0` causal violations, including inside-fold Ridge ML with `LABEL_ONLY_FUTURE_SHIFT` cleanly downgraded to `INFO`)
- **Structural / Statistical Flaw Detection Rate (6/6 Flawed Strategies):** **100.0%**

Representative empirical findings from the benchmark suite:

| Strategy | Naive CAGR | Realistic CAGR | Key Red-Team Diagnosis |
| --- | ---: | ---: | --- |
| `leaky_neg_shift` | +4.05% | +266.02% | Caught by AST `LOOKAHEAD_NEGATIVE_SHIFT` (line 10) + `DYNAMIC_CAUSAL_PREFIX_VIOLATION` (`Sharpe 23.39` vs Lo `15.20`). |
| `flaw_high_turnover_cost` | +5,732,012.69% | -84.59% | 1-bar crypto mean reversion (`Sharpe 64.42` naive $\rightarrow$ `-5.86` realistic) erased by `$100,265.62` cost drag (`COST_DRAG_ERASES_ALPHA`). |
| `flaw_overfit_grid` | +184.14% | -1.52% | 16-combo oscillator collapses out-of-sample with CPCV **PBO = 86.67%** (`CPCV_HIGH_PBO`, `DSR_FAILED`). |
| `flaw_survivorship_dip` | -7.29% | -8.44% | Triggers `2` forced delisting liquidations and **+8.46%** survivor-only CAGR inflation (`MCPT p = 0.9453`). |
| `flaw_illiquid_altcoin` | -81.01% | -100.00% | Suffers **+68.08%** survivorship inflation, `$591,894.53` cost drag, and account ruin (`UNFILLABLE_ZERO_LIQUIDITY`). |
| `clean_xs_momentum` | +117.02% | -5.81% | Zero AST/causal bugs, yet realistic delay + PIT delistings + `$45,481.55` friction erase naive `Sharpe 4.92` to `-0.32`. |

Sample `AuditReport v1.0.0` exports are saved in [`resources/reports/sample_audit_report.md`](resources/reports/sample_audit_report.md) (`leaky_neg_shift` -> `FAIL`) and [`resources/reports/sample_pass_audit_report.md`](resources/reports/sample_pass_audit_report.md) (standalone [`resources/reference/`](resources/reference/README.md) `pass_regime_trend` -> `PASS`: CAGR `+8.70%`, Sharpe = Lo `1.98`, WFE `0.99`, MCPT `p = 0.0099`, DSR `1.0000`, `0` findings).

---

## Quickstart

### Option A: Docker Compose (Recommended Full Stack)

```bash
cp .env.example .env
docker compose up -d --build
```

- **Dashboard:** `http://localhost:3000`
- **Backend API & OpenAPI Docs:** `http://localhost:8000/docs` (`GET /api/health`)

### Option B: Local Python + Vite Development

```bash
# 1. Backend API (SQLite dev DB by default; seeds 2 datasets + 18 strategies on startup)
cd backend
python -m pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# 2. Frontend Dev Server (in a separate terminal)
cd frontend
npm install
npm run dev
```

### Run Verification & Benchmark Locally

```bash
# Second Brain & ADR validation
python scripts/validate_brain.py

# Backend tests (100 tests) & Ruff lint
cd backend
alembic upgrade head
pytest -v
ruff check .

# Frontend lint, Vitest (8 tests) & build
cd frontend
npm run lint
npm test
npm run build

# Reproduce the 18-strategy empirical benchmark
cd backend
python -m quantcheck.benchmark.runner --seed 42 --n-permutations 200 \
  --output-md ../docs/research-report.md \
  --output-json ../resources/reports/benchmark_report.json \
  --workers 4
```

---

## Repository Layout

```text
quantcheck/
├── backend/
│   ├── alembic.ini / alembic/       # Database schema migrations (PostgreSQL JSONB + SQLite)
│   ├── main.py                      # FastAPI ASGI entrypoint + lifespan seeding
│   ├── quantcheck/
│   │   ├── data/                    # OHLCV/PIT schemas, CSV/Parquet loaders, synthetic generators
│   │   ├── engine/                  # 4-part cost/impact model, metrics (Lo 2002), dual-regime backtest
│   │   ├── redteam/                 # AST/taint, causal prefix, survivorship, WFO/PBO, MCPT, DSR, AuditReport
│   │   ├── sandbox/                 # Pre-spawn AST gate + isolated python -I subprocess runner
│   │   ├── db/                      # SQLAlchemy 2.0 ORM (PG16 JSONB / SQLite), session, idempotent seed
│   │   ├── api/                     # Pydantic v2 DTOs, REST routes (/api/*), BackgroundTasks worker
│   │   └── benchmark/               # 18-strategy benchmark runner & report builder
│   └── tests/                       # 100 pytest unit, integration, migration & acceptance tests
├── frontend/
│   └── src/                         # React 18 + TS + Tailwind + Recharts dashboard & Vitest suite
├── resources/
│   ├── datasets/                    # equities_pit_sample + crypto_24x7_sample + generator
│   ├── strategies/                  # 18 benchmark strategies (clean, leaky, flawed) + manifest.json
│   ├── reference/                   # Standalone synthetic PASS fixture (pass_regime_dataset + trend)
│   └── reports/                     # benchmark_report.json + sample_{audit,pass_audit}_report.{json,md}
├── docs/
│   ├── srs/SRS.md                   # Software Requirements Specification (R1-R5, FR/NFR)
│   ├── adr/0001..0005.md            # Architecture Decision Records linked to brain/
│   ├── design/architecture.md       # Mermaid diagrams, module map, DB schema, security model
│   ├── testing.md                   # Full test inventory & verification commands
│   ├── traceability.md              # Requirement -> ADR -> Brain -> Module -> Test matrix
│   └── research-report.md           # Generated 18-strategy empirical benchmark report
├── brain/                           # Obsidian Second Brain vault (domain math, citations, session log)
├── agents/                          # Solo AI workflow prompts
├── scripts/validate_brain.py        # Automated vault & ADR citation validator
├── Dockerfile.backend / Dockerfile.frontend / docker-compose.yml / docker/nginx.conf
```

---

## Documentation & Second Brain

- **Engineering Docs:** [`docs/srs/SRS.md`](docs/srs/SRS.md) · [`docs/design/architecture.md`](docs/design/architecture.md) · [`docs/testing.md`](docs/testing.md) · [`docs/traceability.md`](docs/traceability.md)
- **ADRs:** [`docs/adr/`](docs/adr/0001-layered-architecture-and-provider-isolation.md) (`0001`–`0005`)
- **Domain Research Vault:** [`brain/index.md`](brain/index.md)
- **Companion Forward-Testing Sandbox:** [`Sushmit-Biswas/papertrade`](https://github.com/Sushmit-Biswas/papertrade)
