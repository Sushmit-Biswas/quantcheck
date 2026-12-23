# QuantCheck Adversarial Audit Report — pass_regime_trend

- **Verdict**: **PASS**
- **Schema Version**: `1.0.0`
- **Audit ID**: `f654bae6-c776-40b6-917d-8594dcb55e38`
- **Strategy**: `pass_regime_trend` (`sha256:1c525ea12f1c`)
- **Dataset**: `pass_regime_dataset` (equities, A=252, `sha256:61b39af07e97`)
- **Cost Model**: `equities_large_cap` (multiplier=1.0x, capital=$100,000)
- **Seed**: `42` | **Generated**: `2026-12-23T08:56:53.647149+00:00`

## 1. Naive vs. Realistic Performance Comparison

| Metric | Naive (Same-Bar / Zero-Cost) | Realistic (Next-Open / PIT / 4-Part Costs) | Delta (Naive - Realistic) |
| --- | ---: | ---: | ---: |
| Total Return | 118.24% | 64.95% | 53.29% |
| CAGR | 13.89% | 8.70% | 5.19% |
| Sharpe Ratio | 2.958 | 1.979 | 0.979 |
| Lo (2002) Sharpe | 2.985 | 1.977 | — |
| Sortino Ratio | 4.844 | 3.054 | — |
| Max Drawdown | -3.83% | -4.09% | 0.26% |
| Calmar Ratio | 3.624 | 2.126 | — |
| Annualized Turnover | 3.98x | 3.94x | — |

## 2. Transaction Cost & Capacity Attribution

- **Total Cost Drag**: $5,279.89 (Fees: $617.90, Spread: $711.85, Slippage: $3,596.30, Market Impact: $353.84)
- **Gross vs. Net Return**: 71.75% -> 64.95%
- **Liquidity Events**: Unfillable=0, Participation-Capped=0
- **Capacity Ceiling (Sharpe < 0.5)**: Not breached up to $100M

## 3. Survivorship & Point-in-Time Audit

- **Delisted Assets in Dataset**: 1
- **Forced Delisting Liquidations**: 0
- **Survivor-Only CAGR vs. PIT CAGR**: 9.12% vs. 8.70% (Inflation: 0.42%)

## 4. Walk-Forward Optimization & Overfitting (WFO / PBO)

- **Mode**: `rolling` (5 folds)
- **IS Avg CAGR / OOS CAGR**: 9.11% / 9.01% (**WFE**: 0.989)
- **IS Avg Sharpe / OOS Sharpe**: 2.086 / 1.878 (**Degradation**: 0.901)
- **CPCV PBO**: N/A

## 5. Statistical Significance (Timothy Masters' MCPT & Deflated Sharpe Ratio)

- **MCPT**: Observed=1.979, p-value=0.0099 (0/100 exceedances), Null Mean=0.614, z=4.632
- **DSR**: Periodic SR=0.1247, Annualized SR=1.979, PSR(0)=1.0000, SR*=0.000, **DSR=1.0000** (N=1, Verdict: **PASS**)

## 6. Red-Team Findings (0)

No red-team issues detected.
