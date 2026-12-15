# ADR-0004: Statistical Validation Suite — WFO/PurgedKFold/PBO, Masters' MCPT & Periodic-Unit DSR

- **Date:** 2026-12-14
- **Requirements:** R3, R5
- **Status:** Accepted

## Context

Even strategies free of AST lookahead and transaction-cost bugs frequently fail live deployment because of parameter overfitting, serial return correlation, overlapping label leakage in cross-validation, or selection bias across multiple tested configurations. QuantCheck needs rigorous, non-parametric and parametric out-of-sample tests that operate deterministically and safely on finite, potentially non-normal financial return series.

## Decision

Implement four complementary statistical validators in `backend/quantcheck/redteam/`:

1. **Walk-Forward Optimization, PurgedKFold & CPCV PBO (`wfo.py`, `overfitting.py`)**:
   - Support both `rolling` and `anchored` WFO splits, optimizing `param_grid` strictly in-sample and stitching out-of-sample segments to compute Walk-Forward Efficiency ($\text{WFE}_{\text{ret}}$) and Sharpe degradation.
   - Implement interval-aware `PurgedKFold` that purges training samples overlapping test label intervals `[t_start, t_end]` and applies a post-test embargo $\Delta_{\text{emb}}$.
   - Compute Combinatorial Purged Cross-Validation (CPCV, $N=6, k=2 \implies 15$ splits) Probability of Backtest Overfitting (PBO) across parameter trial returns, flagging `PBO > 0.50`.
2. **Timothy Masters' OHLCV Monte Carlo Permutation Testing (`mcpt.py`)**:
   - Decompose OHLCV series into overnight gaps $g_t = \ln(O_t / C_{t-1})$ and bundled intra-bar tuples $(\delta^H_t, \delta^L_t, \delta^C_t, V_t)$ relative to $O_t$.
   - Permute intra-bar tuples and gaps separately (preserving valid candle geometry $L_t \le \min(O_t, C_t) \le \max(O_t, C_t) \le H_t$ and cross-asset synchronization via identical permutation $\pi$ across assets) using `SeedSequence(seed).spawn(n_permutations)`.
   - Compute Phipson-Smyth $p = (k + 1) / (M + 1)$ (`200` permutations interactive default; configurable up to `1000+`).
3. **Deflated Sharpe Ratio in Periodic Units (`dsr.py`)**:
   - Implement Bailey & López de Prado (2012, 2014) strictly in **periodic** Sharpe units ($\widehat{\text{SR}} = \widehat{\text{SR}}_{\text{ann}} / \sqrt{A}$), using **Pearson kurtosis** ($\hat{\gamma}_4$, `fisher=False`) and sample skewness $\hat{\gamma}_3$.
   - Guard $N \le 1$ by setting $\widehat{\text{SR}}^* = 0.0$ (avoiding $\Phi^{-1}(0)$ singularities) and guard the denominator variance floor at $10^{-12}$.
   - Classify verdicts as `PASS` ($\ge 0.95$), `BORDERLINE` ($[0.80, 0.95)$), `FAIL` ($< 0.80$), or `INSUFFICIENT_DATA`.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| WFO + PurgedKFold/PBO + Masters' OHLC MCPT + periodic DSR | Separates parameter overfitting (PBO/WFE), pattern-timing skill vs. drift (MCPT), and multiple-testing inflation (DSR) | Higher compute cost (~1–3s per strategy for 200 permutations) |
| Naive bar-return bootstrap + annualized DSR | Faster and simpler | Breaks OHLC intraday geometry; annualized DSR formula creates $\sqrt{252}$ unit-mismatch errors |
| Standard k-fold CV without purging | Standard sklearn utility | Leaks overlapping forward labels between train and test folds |

## Consequences

- Multi-asset strategies are tested against a realistic synchronized null that preserves cross-sectional correlation and volatility clustering.
- Periodic-unit DSR matches Bailey & López de Prado (2014) benchmarks exactly and accounts for negative skewness / fat-tail kurtosis common in trading returns.
- Interactive audits remain responsive (~seconds) at `n_permutations=200`, while CLI research benchmarks can scale permutations and worker processes.

## Brain notes cited

- [Walk-Forward and Purged Validation](../../brain/resources/walk-forward-and-purged-validation.md)
- [Monte Carlo Permutation Testing](../../brain/resources/monte-carlo-permutation-testing.md)
- [Deflated Sharpe Ratio](../../brain/resources/deflated-sharpe-ratio.md)
