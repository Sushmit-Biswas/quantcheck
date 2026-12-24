# QuantCheck Testing & Verification Plan

- **Version:** 1.0.0
- **Status:** Active (M1–M5 Complete)

---

## 1. Test Policy

- **Offline & Deterministic**: Every automated test runs without live market APIs or secrets, using synthetic/pinned datasets in `resources/datasets/` and explicit `SeedSequence` RNG seeds.
- **Mathematical & Adversarial Parity**: Every bias detector and statistical formula in `brain/resources/` is verified with both positive analytic tests and red-team counterexamples (synthetic leaky strategies, delisted assets, non-normal skewed returns, zero-ADV halt bars).
- **JSON & Schema Discipline**: All API responses, `AuditReport v1.0.0` payloads, and benchmark outputs are checked for strict finite-JSON validity (`allow_nan=False`).
- **Vault & ADR Gate**: `python scripts/validate_brain.py` verifies zero broken wikilinks/local links, valid YAML frontmatter, and ADR-to-brain citations.

---

## 2. Verification Matrix (Research $\leftrightarrow$ Implementation $\leftrightarrow$ Tests)

| Capability | Reference Research Note | Automated Test Focus |
| --- | --- | --- |
| Data Contracts & Synthetic PIT Fixtures | [survivorship-and-selection-bias.md](../brain/resources/survivorship-and-selection-bias.md) | UTC tz-aware validation, OHLC monotonicity, ticker-reuse `asset_id` separation, weekend crypto liquidity contraction |
| Cost & Market Impact Engine | [transaction-costs-spread-slippage-impact.md](../brain/resources/transaction-costs-spread-slippage-impact.md) | Maker/taker fees, half-spread, vol slippage, $\sqrt{Q/\text{ADV}}$, 5% ADV cap, zero-ADV block, cost sweeps, AUM ceiling |
| Performance & Risk Metrics | [performance-and-risk-metrics.md](../brain/resources/performance-and-risk-metrics.md) | `252` vs `365`, Lo (2002) autocorrelation Sharpe, Sortino MAR, MDD/UI, Calmar, Turnover, zero-vol/zero-DD JSON guards |
| Lookahead AST + Dynamic Taint | [lookahead-bias-and-data-leakage.md](../brain/resources/lookahead-bias-and-data-leakage.md) | `.shift(-k)`, aliased constant shifts, `iloc[i+k]`, `center=True`, `bfill`, pre-split scalers, global stats, causal prefix invariance |
| Restricted Subprocess Sandbox | [lookahead-bias-and-data-leakage.md](../brain/resources/lookahead-bias-and-data-leakage.md) | Pre-spawn AST rejection, `-I` isolation, scrubbed `DATABASE_URL`, import allowlist, timeout enforcement |
| Survivorship & PIT Engine | [survivorship-and-selection-bias.md](../brain/resources/survivorship-and-selection-bias.md) | Forced `-100%` delisting liquidation, survivor-only vs PIT CAGR inflation, zero-delisting dataset warning |
| Walk-Forward & Purged CV / PBO | [walk-forward-and-purged-validation.md](../brain/resources/walk-forward-and-purged-validation.md) | Rolling/anchored WFO, WFE, label-interval `PurgedKFold` + embargo, 15-split CPCV PBO |
| Monte Carlo Permutation (MCPT) | [monte-carlo-permutation-testing.md](../brain/resources/monte-carlo-permutation-testing.md) | Masters' OHLC log-return decomposition, candle geometry invariants, multi-asset sync, $(k+1)/(M+1)$ $p$-value |
| Deflated Sharpe Ratio (DSR) | [deflated-sharpe-ratio.md](../brain/resources/deflated-sharpe-ratio.md) | Bailey & López de Prado (2014) benchmarks, Pearson kurtosis (`fisher=False`), $N=1$ branch, periodic units |

---

## 3. Automated Test Inventory

### 3.1 Backend Unit, Integration & Acceptance Suites (`backend/tests/` — 103 tests)

| Milestone | Test File | Tests | Scope Covered |
| --- | --- | ---: | --- |
| **M1** | `backend/tests/test_m1_data.py` | 6 | `AssetClass` annualization (`252`/`365`), Pydantic bar/universe validation, `equities_pit_sample` & `crypto_24x7_sample` determinism, Parquet round-trip |
| **M1** | `backend/tests/test_m1_cost_metrics.py` | 6 | Presets, 4-component hand-verified cost math, zero-ADV/participation guards, causal vol warm-up, metrics & Lo (2002) Sharpe |
| **M1** | `backend/tests/test_m1_backtest.py` | 4 | Next-open `delay=1` vs same-bar `delay=0`, forced delisting liquidation, zero-ADV halt handling, cost sweeps & AUM capacity ceiling |
| **M1** | `backend/tests/test_acceptance_m1.py` | 28 | Acceptance suite: dataset integrity, invalid OHLCV rejection, exact cost/impact arithmetic, JSON-safe edge-case metrics, PIT vs survivor-only |
| **M2** | `backend/tests/test_m2_ast_sandbox.py` | 4 | All 6 AST/taint rules + clean exemptions, 18-strategy manifest TPR/FPR, sandbox security gate & `-I` execution, dynamic causal prefix check |
| **M2** | `backend/tests/test_m2_validators.py` | 5 | Survivorship audit, `PurgedKFold` overlap purge & embargo, WFO & CPCV PBO, Masters' MCPT candle invariants, exact periodic DSR |
| **M2** | `backend/tests/test_m2_report_strategies.py` | 2 | Full sandboxed `run_full_audit` on equities & crypto, plus detection across all 6 `flaw_*` strategies |
| **M2** | `backend/tests/test_acceptance_m2.py` | 24 | Acceptance suite: 6/6 clean FPR=0%, 6/6 leaky TPR=100%, label-only downgrade, obfuscated AST variants, sandbox escapes, finite JSON report |
| **M3** | `backend/tests/test_m3_api_db.py` | 4 | DB seed idempotency, strategy/dataset upload validation & 400/409 errors, async audit polling & JSON/Markdown export, benchmark endpoints |
| **M3** | `backend/tests/test_m3_benchmark.py` | 2 | `run_benchmark_suite` & CLI report outputs (`benchmark_report.json`, `research-report.md`), cross-run seed determinism |
| **M3** | `backend/tests/test_acceptance_m3.py` | 7 | Acceptance suite: `/api/health`, seeded catalog (2 datasets + 18 strategies), 404/409 error contracts, full async audit + benchmark E2E |
| **DB** | `backend/tests/test_migrations.py` | 2 | Alembic `upgrade`/`downgrade` round-trip, ORM metadata drift check (`alembic check`), and offline PostgreSQL `JSONB` DDL verification |
| **Cfg** | `backend/tests/test_config.py` | 4 | `Settings.CORS_ORIGINS` `NoDecode` parsing for comma-separated, JSON-array, whitespace, and empty env values |
| **Ref** | `backend/tests/test_pass_reference.py` | 1 | Standalone synthetic `PASS` reference strategy (`pass_regime_trend`) audited end-to-end inside `python -I` sandbox (`verdict == "PASS"`, 0 findings) |
| **API** | `backend/tests/test_graduation_bundle.py` | 1 | `GET /api/audits/{id}/graduation-bundle` 404/409/200 contracts and finite-JSON PaperTrade Arena handoff payload |
| **Data** | `backend/tests/test_importers.py` | 3 | Offline Yahoo (`Adj Close` + delisting), Stooq CLI, and headerless Binance kline CSV importers into PIT `DatasetBundle` |

### 3.2 Frontend Component & Integration Tests (`frontend/src/__tests__/` — 8 tests)

| Milestone | Test File | Tests | Scope Covered |
| --- | --- | ---: | --- |
| **M4** | `frontend/src/__tests__/components.test.tsx` | 5 | `EquityCurveChart`, `DrawdownChart`, `FindingsPanel` category/severity/search filters, nullable metrics (`null` without `NaN`), `ReportViewer` & export |
| **M4** | `frontend/src/__tests__/auditFlow.test.tsx` | 3 | `apiClient` `ApiError` handling, async `AuditWorkspace` `PENDING` $\rightarrow$ `RUNNING` $\rightarrow$ `COMPLETED` polling, `BenchmarkSummary` trigger & table |

---

## 4. Verification Commands

```bash
# 1. Second Brain & ADR Traceability Gate
python scripts/validate_brain.py

# 2. Backend Tests & Ruff Lint
cd backend
pytest -v
ruff check .

# 3. Frontend Lint, Vitest & Production Build
cd frontend
npm run lint
npm test
npm run build

# 4. Reproducible 18-Strategy Empirical Benchmark
cd backend
python -m quantcheck.benchmark.runner --seed 42 --n-permutations 200 \
  --output-md ../docs/research-report.md \
  --output-json ../resources/reports/benchmark_report.json \
  --workers 4
```
