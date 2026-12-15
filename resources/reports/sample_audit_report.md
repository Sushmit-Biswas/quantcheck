# QuantCheck Adversarial Audit Report — leaky_neg_shift

- **Verdict**: **FAIL**
- **Schema Version**: `1.0.0`
- **Audit ID**: `b8929fb5-f406-4b59-b353-a5d00acc1aa0`
- **Strategy**: `leaky_neg_shift` (`sha256:a40768e9aec2`)
- **Dataset**: `equities_pit_sample` (equities, A=252, `sha256:ceb8ab908f21`)
- **Cost Model**: `equities_large_cap` (multiplier=1.0x, capital=$100,000)
- **Seed**: `42` | **Generated**: `2026-12-15T12:42:26.756840+00:00`

## 1. Naive vs. Realistic Performance Comparison

| Metric | Naive (Same-Bar / Zero-Cost) | Realistic (Next-Open / PIT / 4-Part Costs) | Delta (Naive - Realistic) |
| --- | ---: | ---: | ---: |
| Total Return | 21.94% | 65598.24% | -65576.30% |
| CAGR | 4.05% | 266.02% | -261.98% |
| Sharpe Ratio | 0.628 | 23.388 | -22.760 |
| Lo (2002) Sharpe | 0.642 | 15.196 | — |
| Sortino Ratio | 0.920 | 325.915 | — |
| Max Drawdown | -9.25% | -0.38% | -8.88% |
| Calmar Ratio | 0.437 | 708.079 | — |
| Annualized Turnover | 62.98x | 59.19x | — |

## 2. Transaction Cost & Capacity Attribution

- **Total Cost Drag**: $15,006,482.23 (Fees: $659,267.97, Spread: $1,061,435.84, Slippage: $4,846,110.59, Market Impact: $8,439,667.83)
- **Gross vs. Net Return**: 186187.91% -> 65598.24%
- **Liquidity Events**: Unfillable=2, Participation-Capped=801
- **Capacity Ceiling (Sharpe < 0.5)**: Not breached up to $100M

## 3. Survivorship & Point-in-Time Audit

- **Delisted Assets in Dataset**: 3
- **Forced Delisting Liquidations**: 0
- **Survivor-Only CAGR vs. PIT CAGR**: 261.40% vs. 266.02% (Inflation: -4.62%)

## 4. Walk-Forward Optimization & Overfitting (WFO / PBO)

- **Mode**: `rolling` (5 folds)
- **IS Avg CAGR / OOS CAGR**: 312.85% / 269.89% (**WFE**: 0.863)
- **IS Avg Sharpe / OOS Sharpe**: 23.609 / 15.456 (**Degradation**: 0.655)
- **CPCV PBO**: N/A

## 5. Statistical Significance (Timothy Masters' MCPT & Deflated Sharpe Ratio)

- **MCPT**: Observed=23.388, p-value=0.0100 (1/200 exceedances), Null Mean=22.307, z=2.881
- **DSR**: Periodic SR=1.4733, Annualized SR=23.388, PSR(0)=1.0000, SR*=0.000, **DSR=1.0000** (N=1, Verdict: **PASS**)

## 6. Red-Team Findings (4)

| Severity | Category | Rule ID | Line | Message |
| --- | --- | --- | ---: | --- |
| **CRITICAL** | `AST` | `LOOKAHEAD_NEGATIVE_SHIFT` | 10 | Negative .shift(-1) pulls future bars into current bar t. |
| **CRITICAL** | `CAUSAL` | `DYNAMIC_CAUSAL_PREFIX_VIOLATION` | — | Dynamic causal prefix invariance violated: perturbing bars after index 315 (2020-03-18T00:00:00+00:00) altered weights at earlier bar 315 (2020-03-18T00:00:00+00:00) by max \|Δw\| = 1.111e-01 (> 1.0e-10). |
| **HIGH** | `LIQUIDITY` | `LIQUIDITY_CONSTRAINTS_TRIGGERED` | — | Execution encountered 2 zero-liquidity unfillable bar(s) and 801 ADV participation-capped rebalance(s). |
| **HIGH** | `OVERFITTING` | `LO_AUTOCORRELATION_INFLATION` | — | Positive serial autocorrelation inflates annualized Sharpe (23.388) relative to Lo (2002) adjusted Sharpe (15.196) by 35.0%. |
