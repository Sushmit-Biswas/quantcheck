# QuantCheck Empirical Research Report: 18-Strategy Adversarial Benchmark

## 1. Executive Summary

- **Generated At**: `2026-12-15T12:55:00.462276+00:00`
- **RNG Seed**: `42` | **MCPT Permutations**: `200`
- **Benchmark Corpus**: `18` strategies (`6` clean causal, `6` AST-leaky, `6` statistically/structurally flawed)
- **AST True Positive Rate (Leaky 6/6)**: **100.0%**
- **AST False Positive Rate (Clean 6/6)**: **0.0%**
- **Structural / Statistical Flaw Detection Rate (Flawed 6/6)**: **100.0%**

QuantCheck audits every strategy under two contrasting regimes:
1. **Naive Regime**: same-bar close execution (`delay=0`), zero transaction costs, and survivor-only universe filtering (`is_delisted == False`).
2. **Realistic Regime**: next-bar open execution (`delay=1`), full Point-in-Time (PIT) universe masks with forced delisting liquidations (`delisting_return`), and a 4-component cost/market-impact model (maker/taker fees, half-spread, volatility slippage, and Almgren-Chriss square-root impact with 5% ADV participation caps).

## 2. Full 18-Strategy Empirical Matrix

| Strategy | Group | Dataset | Verdict | Naive CAGR | Realistic CAGR | CAGR Drag | Naive SR | Realistic SR | Lo (2002) SR | MCPT p | DSR | AST Rules / Findings |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `clean_sma_cross` | `clean` | `equities_pit_sample` | **FAIL** | +6.31% | +0.16% | +6.16% | 0.93 | 0.06 | 0.06 | 0.4279 | 0.419 | `CPCV_HIGH_PBO, DSR_FAILED, FORCED_DELISTING_LIQUIDATION` |
| `clean_ts_momentum` | `clean` | `equities_pit_sample` | **FAIL** | +32.84% | -0.87% | +33.71% | 3.86 | -0.07 | -0.07 | 0.5323 | 0.392 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION` |
| `clean_vol_scaled_trend` | `clean` | `equities_pit_sample` | **FAIL** | +8.01% | +0.14% | +7.87% | 1.73 | 0.06 | 0.06 | 0.5025 | 0.549 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED` |
| `clean_expanding_zscore` | `clean` | `equities_pit_sample` | **FAIL** | +21.26% | +1.43% | +19.83% | 2.63 | 0.26 | 0.28 | 0.7363 | 0.720 | `DSR_FAILED, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING` |
| `clean_xs_momentum` | `clean` | `equities_pit_sample` | **FAIL** | +117.02% | -5.81% | +122.83% | 4.92 | -0.32 | -0.29 | 0.3483 | 0.236 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION` |
| `clean_inside_fold_ml` | `clean` | `equities_pit_sample` | **FAIL** | +0.41% | -2.04% | +2.46% | 0.09 | -0.27 | -0.24 | 0.1841 | 0.271 | `DSR_FAILED, LABEL_ONLY_FUTURE_SHIFT, LOW_AUM_CAPACITY_CEILING` |
| `leaky_neg_shift` | `leaky` | `equities_pit_sample` | **FAIL** | +4.05% | +266.02% | -261.98% | 0.63 | 23.39 | 15.20 | 0.0100 | 1.000 | `LOOKAHEAD_NEGATIVE_SHIFT` |
| `leaky_aliased_shift` | `leaky` | `equities_pit_sample` | **FAIL** | +3.30% | +262.60% | -259.30% | 0.54 | 23.54 | 15.33 | 0.0100 | 1.000 | `LOOKAHEAD_NEGATIVE_SHIFT` |
| `leaky_future_iloc` | `leaky` | `equities_pit_sample` | **FAIL** | +4.05% | +266.02% | -261.98% | 0.63 | 23.39 | 15.20 | 0.0100 | 1.000 | `LOOKAHEAD_FUTURE_INDEX` |
| `leaky_centered_rolling` | `leaky` | `equities_pit_sample` | **FAIL** | -38.85% | +64.62% | -103.47% | -7.65 | 7.46 | 7.66 | 0.7612 | 1.000 | `LOOKAHEAD_CENTERED_OR_BFILL` |
| `leaky_bfill_global` | `leaky` | `equities_pit_sample` | **FAIL** | +7.58% | -4.65% | +12.23% | 1.37 | -0.90 | -1.01 | 0.4428 | 0.022 | `LEAKAGE_GLOBAL_STATS, LOOKAHEAD_CENTERED_OR_BFILL` |
| `leaky_presplit_scaler` | `leaky` | `equities_pit_sample` | **FAIL** | +6.74% | -5.93% | +12.66% | 1.23 | -0.83 | -0.72 | 0.9851 | 0.011 | `LEAKAGE_PRESPLIT_FIT` |
| `flaw_survivorship_dip` | `flawed` | `equities_pit_sample` | **FAIL** | -7.29% | -8.44% | +1.16% | -4.05 | -1.13 | -0.82 | 0.9453 | 0.000 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LOW_AUM_CAPACITY_CEILING` |
| `flaw_high_turnover_cost` | `flawed` | `crypto_24x7_sample` | **FAIL** | +5732012.69% | -84.59% | +5732097.28% | 64.42 | -5.86 | -5.78 | 0.6119 | 0.000 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION` |
| `flaw_overfit_grid` | `flawed` | `equities_pit_sample` | **FAIL** | +184.14% | -1.52% | +185.66% | 13.37 | -0.10 | -0.10 | 0.0498 | 0.331 | `COST_DRAG_ERASES_ALPHA, CPCV_HIGH_PBO, DSR_FAILED` |
| `flaw_zero_edge_noise` | `flawed` | `equities_pit_sample` | **FAIL** | +8.20% | -22.80% | +30.99% | 1.16 | -3.29 | -3.55 | 0.7662 | 0.000 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION` |
| `flaw_illiquid_altcoin` | `flawed` | `crypto_24x7_sample` | **FAIL** | -81.01% | -100.00% | +18.99% | -2.49 | -1.67 | -1.72 | 0.9552 | 0.000 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED` |
| `flaw_autocorr_smoothed` | `flawed` | `equities_pit_sample` | **FAIL** | +6.39% | +0.24% | +6.14% | 1.31 | 0.07 | 0.07 | 0.5373 | 0.563 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED` |

## 3. Group-Level Diagnostics

### 3.1 Clean Causal Strategies (Zero False Positives Target)

| Strategy | AST Critical/High | Causal Violations | Cost Drag ($) | Capacity Ceiling | WFO WFE | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `clean_sma_cross` | 0 | 0 | $5880.37 | $10,000 | -2.41 | **FAIL** |
| `clean_ts_momentum` | 0 | 0 | $13682.67 | $10,000 | 4.57 | **FAIL** |
| `clean_vol_scaled_trend` | 0 | 0 | $4032.94 | $10,000 | -2.05 | **FAIL** |
| `clean_expanding_zscore` | 0 | 0 | $5842.38 | $10,000 | -1.28 | **FAIL** |
| `clean_xs_momentum` | 0 | 0 | $45481.55 | $10,000 | 0.68 | **FAIL** |
| `clean_inside_fold_ml` | 0 | 0 | $32335.58 | $10,000 | 1.28 | **FAIL** |

### 3.2 AST-Detectable Lookahead & Leakage Strategies (100% Recall Target)

| Strategy | Expected AST Rule(s) | Detected AST Rule(s) | Dynamic Causal Violation | Detected |
| --- | --- | --- | --- | --- |
| `leaky_neg_shift` | `LOOKAHEAD_NEGATIVE_SHIFT` | `LOOKAHEAD_NEGATIVE_SHIFT` | Yes | **YES** |
| `leaky_aliased_shift` | `LOOKAHEAD_NEGATIVE_SHIFT` | `LOOKAHEAD_NEGATIVE_SHIFT` | Yes | **YES** |
| `leaky_future_iloc` | `LOOKAHEAD_FUTURE_INDEX` | `LOOKAHEAD_FUTURE_INDEX` | Yes | **YES** |
| `leaky_centered_rolling` | `LOOKAHEAD_CENTERED_OR_BFILL` | `LOOKAHEAD_CENTERED_OR_BFILL` | Yes | **YES** |
| `leaky_bfill_global` | `LOOKAHEAD_CENTERED_OR_BFILL, LEAKAGE_GLOBAL_STATS` | `LEAKAGE_GLOBAL_STATS, LOOKAHEAD_CENTERED_OR_BFILL` | Yes | **YES** |
| `leaky_presplit_scaler` | `LEAKAGE_PRESPLIT_FIT` | `LEAKAGE_PRESPLIT_FIT` | Yes | **YES** |

### 3.3 Structural & Statistical Flaw Strategies

| Strategy | Dataset | Forced Liquidations | Survivorship Inflation | Cost Drag ($) | PBO | MCPT p | Key Triggered Rules |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `flaw_survivorship_dip` | `equities_pit_sample` | 2 | +8.46% | $4221.66 | N/A | 0.9453 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LOW_AUM_CAPACITY_CEILING, LO_AUTOCORRELATION_INFLATION, MCPT_INSIGNIFICANT_EDGE, SURVIVORSHIP_BIAS_INFLATION` |
| `flaw_high_turnover_cost` | `crypto_24x7_sample` | 2 | +2.34% | $100265.62 | N/A | 0.6119 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING, MCPT_INSIGNIFICANT_EDGE, SURVIVORSHIP_BIAS_INFLATION` |
| `flaw_overfit_grid` | `equities_pit_sample` | 2 | -6.17% | $34441.16 | 86.67% | 0.0498 | `COST_DRAG_ERASES_ALPHA, CPCV_HIGH_PBO, DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING, WFO_HIGH_EFFICIENCY_ANOMALY` |
| `flaw_zero_edge_noise` | `equities_pit_sample` | 2 | +3.28% | $65697.65 | N/A | 0.7662 | `COST_DRAG_ERASES_ALPHA, DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING, MCPT_INSIGNIFICANT_EDGE, SURVIVORSHIP_BIAS_INFLATION` |
| `flaw_illiquid_altcoin` | `crypto_24x7_sample` | 2 | +68.08% | $591894.53 | N/A | 0.9552 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING, MCPT_INSIGNIFICANT_EDGE, SURVIVORSHIP_BIAS_INFLATION` |
| `flaw_autocorr_smoothed` | `equities_pit_sample` | 3 | -2.57% | $4304.94 | N/A | 0.5373 | `DSR_FAILED, FORCED_DELISTING_LIQUIDATION, LIQUIDITY_CONSTRAINTS_TRIGGERED, LOW_AUM_CAPACITY_CEILING, MCPT_INSIGNIFICANT_EDGE, WFO_HIGH_EFFICIENCY_ANOMALY` |

## 4. Reproducibility

```bash
cd backend
python -m quantcheck.benchmark.runner --seed 42 --n-permutations 200 \
  --output-md ../docs/research-report.md \
  --output-json ../resources/reports/benchmark_report.json
```
