# Software Requirements Specification (SRS) — QuantCheck

- **Version:** 1.0.0
- **Status:** Accepted
- **Scope:** QuantCheck Full-Stack Adversarial Backtesting Red Team & Strategy Auditor

---

## 1. Purpose & Scope

**QuantCheck** is an offline-first, deterministic adversarial strategy auditing platform for quantitative trading research. Rather than acting as another optimistic backtester, QuantCheck red-teams Python trading strategies across both equities/ETFs (with point-in-time constituent intervals and delisting events) and 24/7 crypto markets, exposing lookahead bias, data leakage, survivorship distortion, transaction-cost illusion, overfitting, and non-normal multiple-testing inflation.

QuantCheck also serves as the historical validation gate preceding live paper-trading forward testing in its companion project, **PaperTrade Arena**.

---

## 2. High-Level Requirements Mapping (R1–R5)

| Req ID | Title | Summary |
| --- | --- | --- |
| **R1** | Solo Workspace, Deep Research & Repository | Solo-adapted `brain/`, `agents/`, `resources/`, `docs/` structure; 7 deep domain research notes; `validate_brain.py` traceability; clean public GitHub repository; PaperTrade Arena starter workspace. |
| **R2** | Core Backtest, Cost & Market Impact Engine | Deterministic NumPy/Pandas engine for equities (`252`) and crypto (`365`) OHLCV data, PIT constituent masks, forced delisting liquidation, 4-component cost/market-impact model, cost stress sweeps, AUM capacity curves, and full risk/performance metrics. |
| **R3** | Red-Team Leak Detection & Statistical Validation | Pure-AST + def-use taint analyzer (6 rule families), dynamic causal prefix invariance perturbation test, survivorship-bias delta audit, anchored/rolling WFO, PurgedKFold + embargo, CPCV PBO, Timothy Masters' OHLC MCPT, and Bailey & López de Prado Deflated Sharpe Ratio (DSR). |
| **R4** | End-to-End Application Stack & Dashboard | FastAPI + SQLAlchemy 2.0 + PostgreSQL 16 (`JSONB`) async `BackgroundTasks` API, React 18 + TypeScript + Vite + Tailwind + Recharts dashboard, Docker Compose orchestration, and reproducible JSON/Markdown report export (`AuditReport v1.0.0`). |
| **R5** | Synthetic Verification Suite & Benchmark | Deterministic synthetic datasets (`equities_pit_sample`, `crypto_24x7_sample`), 18-strategy benchmark corpus (6 clean, 6 AST-leaky, 6 structurally/statistically flawed), automated `pytest` + `vitest` verification, and reproducible empirical research report. |

---

## 3. Functional Requirements (FR)

### 3.1 Data & Point-in-Time Contracts
- **FR-1.1**: Validate uploaded and built-in OHLCV CSV/Parquet files for UTC tz-aware timestamps (`pd.DatetimeTZDtype`), strictly ascending timestamps per `asset_id`, positive OHLC bounds ($L_t \le \min(O_t, C_t) \le \max(O_t, C_t) \le H_t$), and non-negative `volume`, `adv`, and `spread_bps`.
- **FR-1.2**: Support Point-in-Time (PIT) universe tables (`valid_from`, `valid_to`, `is_delisted`, `delisting_date`, `delisting_return`, `delisting_reason`) keyed by immutable `asset_id` so ticker reuse never merges distinct histories.
- **FR-1.3**: Provide deterministic synthetic datasets (`equities_pit_sample`, `crypto_24x7_sample`) generated from explicit `SeedSequence` seeds with delisted tickers, weekend crypto liquidity contraction, and zero-ADV halt bars.

### 3.2 Backtest, Friction & Metrics Engine
- **FR-2.1**: Execute strategies in two contrasting regimes: **Naive** (same-bar close execution `delay=0`, zero costs, survivor-only universe) vs. **Realistic** (next-bar open execution `delay=1`, full PIT universe mask, forced delisting liquidation, and 4-part cost deduction).
- **FR-2.2**: Decompose every rebalance trade into explicit maker/taker fees, half-spread crossing cost, volatility-scaled slippage, and Almgren-Chriss square-root market impact ($I = m \cdot Y \cdot \sigma_{\text{bar}} \cdot \sqrt{Q_{\text{exec}} / \text{ADV}}$) subject to a participation cap ($\rho_{\max} = 5\%$ ADV) and zero-liquidity blocking (`UNFILLABLE_ZERO_LIQUIDITY`).
- **FR-2.3**: Produce cost stress-test sweeps ($m \in \{0, 1, 2, 5\}$) and AUM capacity curves ($\text{AUM} \in \{10^4, 10^5, 10^6, 10^7, 10^8\}$), reporting `capacity_ceiling_aum` where net Sharpe drops below `0.50`.
- **FR-2.4**: Compute CAGR, Annualized Sharpe, Lo (2002) autocorrelation-adjusted Sharpe (`sharpe_lo`), Sortino (MAR downside deviation over all $T$ bars), Max Drawdown & duration, Ulcer Index, Calmar, one-way daily/annual turnover, skewness, and Pearson kurtosis (`fisher=False`).

### 3.3 Red-Team Static, Dynamic & Statistical Validators
- **FR-3.1**: Parse Python strategies with `ast.parse()` (without executing untrusted code) and run intra-procedural constant propagation + def-use taint analysis across 6 rule families: `LOOKAHEAD_NEGATIVE_SHIFT`, `LOOKAHEAD_FUTURE_INDEX`, `LOOKAHEAD_CENTERED_OR_BFILL`, `LEAKAGE_PRESPLIT_FIT`, `LEAKAGE_GLOBAL_STATS`, and `LEAKAGE_TARGET_OR_UNSAFE_SANDBOX`.
- **FR-3.2**: Exempt valid causal patterns (positive/zero shifts, backward `iloc[i-k]`, `rolling().mean()`, `expanding()`, `ewm()`, cross-sectional `axis=1`, post-split/inside-CV `Pipeline.fit`, and label-only negative shifts not flowing into features/signals).
- **FR-3.3**: Run dynamic causal prefix perturbation invariance tests across $t_0 \in \{\lfloor 0.25T \rfloor, \lfloor 0.50T \rfloor, \lfloor 0.75T \rfloor\}$ and emit `DYNAMIC_CAUSAL_PREFIX_VIOLATION` if historical weights change by $> 10^{-10}$.
- **FR-3.4**: Run survivorship audit (`survivor_only` vs. PIT CAGR delta and forced delisting count), Walk-Forward Optimization (`rolling` / `anchored` + WFE), `PurgedKFold` with embargo, CPCV Probability of Backtest Overfitting (PBO), Timothy Masters' OHLC log-return MCPT with Phipson-Smyth $p = (k+1)/(M+1)$, and Bailey & López de Prado periodic-unit Deflated Sharpe Ratio (DSR).
- **FR-3.5**: Emit unified `AuditReport v1.0.0` JSON and Markdown artifacts with overall verdict (`PASS` | `WARNING` | `FAIL`) and sorted, deduplicated `findings`.

### 3.4 Sandbox, Async API & Dashboard
- **FR-4.1**: Gate untrusted custom strategy code through AST security checks before spawning an isolated `python -I` subprocess with scrubbed environment, restricted `__import__` allowlist, stripped dangerous builtins, and wall-clock timeout / POSIX `RLIMIT_AS` bounds.
- **FR-4.2**: Expose REST endpoints under `/api/*` for health checks, dataset listing/CSV upload, strategy listing/creation, async audit launch (`202 Accepted` via FastAPI `BackgroundTasks`), audit polling, JSON/Markdown report download, and async 18-strategy benchmark execution.
- **FR-4.3**: Render interactive React views for strategy catalog/upload, async audit configuration and polling, side-by-side Naive vs. Realistic equity & drawdown curves, filterable red-team findings, cost/AUM sweeps, WFO/MCPT/DSR visualizations, and benchmark summaries.

---

## 4. Non-Functional Requirements (NFR)

- **NFR-1 (Offline Determinism)**: All engines, datasets, RNG streams (`SeedSequence`), tests, and benchmarks execute 100% offline with reproducible outputs and zero external market API keys.
- **NFR-2 (JSON & Numerical Safety)**: Never emit `NaN`, `Infinity`, or `-Infinity` in Python dicts, PostgreSQL `JSONB` columns, or HTTP JSON responses; return `None` (`null`) with explicit diagnostic booleans (`zero_volatility`, `no_downside_observations`, `zero_drawdown`, `ruin`, `low_sample_size`).
- **NFR-3 (Security & Secret Hygiene)**: Untrusted code never shares process memory or DB credentials with the FastAPI host; `.env` and credentials are excluded from version control.
- **NFR-4 (Traceability)**: Requirements R1–R5 trace bi-directionally through ADRs (`docs/adr/0001..0005.md`), Second Brain domain notes (`brain/resources/*.md`), implementation modules, and automated tests (`docs/traceability.md`).
