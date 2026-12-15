---
title: Monte Carlo Permutation Testing (Timothy Masters' MCPT)
type: research
author: Sushmit
created: 2026-12-14
tags: [research, mcpt, monte-carlo, permutation-test, p-value, masters, r3]
status: refined
sources:
  - citation: "Masters, T. (2018). Assessing and Improving Prediction and Classification / Testing and Tuning Market Trading Systems: Algorithms in C++. Apress."
    accessed: 2026-12-14
  - citation: "Phipson, B., & Smyth, G. K. (2010). Permutation P-values Should Never Be Zero: Calculating Exact P-values When Permutations Are Randomly Drawn. Statistical Applications in Genetics and Molecular Biology, 9(1)."
    accessed: 2026-12-14
  - citation: "White, H. (2000). A Reality Check for Data Snooping. Econometrica, 68(5), 1097-1126."
    accessed: 2026-12-14
requirements: [R3-MCPT]
---

# Monte Carlo Permutation Testing (Timothy Masters' MCPT)

## Summary

**Monte Carlo Permutation Testing (MCPT)**, popularized for trading systems by Timothy Masters (2018), tests the null hypothesis $H_0$ that a trading strategy's observed performance arises from pure luck / data-mining noise rather than genuine temporal structure in price bars. Unlike naive trade-return shuffling (which destroys path dependence, position holding logic, and volatility clustering across multi-bar trades), Masters' MCPT permutes the **bar-to-bar log price changes** of the underlying market series, reconstructs realistic synthetic OHLC price paths that preserve marginal return distribution (mean, variance, skewness, kurtosis), and **re-runs the entire strategy (or optimizer)** on each synthetic market to compute a non-parametric empirical $p$-value.

## Mathematical Formulation

### 1. Log-Return Decomposition of OHLC Bars

Consider an OHLC price series $\{(O_t, H_t, L_t, C_t)\}_{t=0}^T$ with positive prices. Extract log-returns preserving intra-bar geometry relative to each bar's open $O_t$ and inter-bar overnight/session gaps relative to the prior close $C_{t-1}$:

For each bar $t \in \{1, \dots, T\}$:
- **Overnight / inter-bar gap log-return**:
  $$
  g_t = \ln\left(\frac{O_t}{C_{t-1}}\right)
  $$
- **Intra-bar log offsets relative to bar open $O_t$** (kept bundled together per bar $t$ so the OHLC candle shape $H_t \ge \max(O_t, C_t)$ and $L_t \le \min(O_t, C_t)$ remains valid!):
  $$
  \delta^H_t = \ln\left(\frac{H_t}{O_t}\right) \ge 0, \qquad
  \delta^L_t = \ln\left(\frac{L_t}{O_t}\right) \le 0, \qquad
  \delta^C_t = \ln\left(\frac{C_t}{O_t}\right)
  $$

*(For close-only series, simply set $r_t = \ln(C_t / C_{t-1})$.)*

### 2. Permutation & Synthetic Path Reconstruction

For each Monte Carlo replication $m \in \{1, \dots, M\}$ (typically $M \ge 1{,}000$, seeded for reproducibility):

1. Draw independent random permutations $\pi_g$ of $\{g_1, \dots, g_T\}$ and $\pi_b$ of the bundled intra-bar tuples $\{(\delta^H_t, \delta^L_t, \delta^C_t)\}_{t=1}^T$ (in 24/7 crypto or continuous bars where $O_t \approx C_{t-1}$, a single joint permutation $\pi$ of $(g_t, \delta^H_t, \delta^L_t, \delta^C_t)$ preserves exact bar-by-bar return distributions; shuffling $g_t$ separately from intra-bar tuples breaks fixed-gap/intraday correlation when sessions have distinct overnight vs intraday dynamics).
2. Fix initial bar anchor $O_0^* = O_0, C_0^* = C_0$ (and fix overall start-to-end drift if desired, though exact permutation of log-returns inherently preserves the exact cumulative log-return $\sum_{t=1}^T r_t = \ln(C_T/C_0)$—i.e., **total buy-and-hold drift is identically preserved**!).
3. Reconstruct synthetic OHLC series recursively for $t = 1, \dots, T$:
   $$
   O_t^{(m)} = C_{t-1}^{(m)} \cdot \exp\left(g_{\pi_g(t)}\right)
   $$
   $$
   H_t^{(m)} = O_t^{(m)} \cdot \exp\left(\delta^H_{\pi_b(t)}\right), \quad
   L_t^{(m)} = O_t^{(m)} \cdot \exp\left(\delta^L_{\pi_b(t)}\right), \quad
   C_t^{(m)} = O_t^{(m)} \cdot \exp\left(\delta^C_{\pi_b(t)}\right)
   $$

**Crucial invariant**: Every synthetic path $(O^{(m)}, H^{(m)}, L^{(m)}, C^{(m)})$ has:
- Identical starting and ending close prices ($C_0^{(m)} = C_0$, $C_T^{(m)} = C_T$ when intra-bar + gap sum is preserved),
- Identical marginal distribution of returns (exact mean, variance, skewness, heavy-tailed kurtosis),
- Valid candle ordering $L_t^{(m)} \le \min(O_t^{(m)}, C_t^{(m)}) \le \max(O_t^{(m)}, C_t^{(m)}) \le H_t^{(m)}$,
- Destroyed serial predictability / technical pattern timing.

### 3. In-Sample vs. Walk-Forward MCPT

- **In-Sample MCPT (fixed or re-optimized parameters)**: Tests whether the strategy + optimization rule finds patterns in the real series that beat randomized markets of identical drift and fat tails. If parameters were optimized on the real data, the *entire optimization search* must be re-executed on each permuted series $m$; otherwise IS-MCPT understates the null distribution!
- **Walk-Forward MCPT**: Fix the anchored/rolling WFO pipeline, permute the bars (or OOS-only blocks while preserving IS warm-up), re-run WFO on each permutation $m$, and collect OOS metric $S^{(m)}_{\text{OOS}}$.

### 4. Empirical $p$-Value Calculation

Let $S_{\text{obs}}$ be the observed strategy test statistic (e.g., profit factor, Sharpe ratio, net CAGR, or log total return) on the real dataset, and let $\{S^{(m)}\}_{m=1}^M$ be the test statistics across $M$ synthetic permutations. Let $k = \sum_{m=1}^M \mathbb{I}\left(S^{(m)} \ge S_{\text{obs}}\right)$ be the count of permuted runs matching or beating the real run.

- **Exact / Phipson-Smyth (2010) pseudocount estimator (recommended)**:
  $$
  p = \frac{k + 1}{M + 1}
  $$
  This treats the observed real dataset as 1 out of $M+1$ exchangeable draws under $H_0$, guaranteeing $p \ge \frac{1}{M+1} > 0$ (preventing invalid $p = 0.000$ under finite $M$ and maintaining exact Type I error calibration $\mathbb{P}(p \le \alpha) \le \alpha$).
- **Standard raw proportion** ($k / M$): Often cited in textbooks, can report $0.0$ when $k=0$; QuantCheck should report $(k+1)/(M+1)$ as primary `p_value` and optionally include raw `exceedances = k` and `permutations = M`.

## Key Edge Cases & Failure Modes

1. **Multi-asset cross-sectional correlation**: Permuting each asset $i \in \{1, \dots, N\}$ with an *independent* permutation $\pi_i$ destroys cross-sectional correlation (covariance matrix $\Sigma$) and artificially boosts diversification or pairs-trading nulls. **Fix**: For multi-asset universes, apply the **same bar-index permutation $\pi$ synchronously across all assets** at each timestamp $t$, preserving contemporaneous cross-asset correlations while destroying serial time structure!
2. **Volume & liquidity alignment**: If the strategy uses `volume` (e.g., VWAP or volume-breakout or [[transaction-costs-spread-slippage-impact]]), permute `volume[t]` bundled with bar $t$'s intra-bar tuple $(\delta^H_t, \delta^L_t, \delta^C_t, V_t)$ so volatility-volume coupling is preserved.
3. **Zero or non-positive prices**: Synthetic or unadjusted dividend-subtracted series with $P_t \le 0$ crash $\ln(P_t)$. Validate strict positivity $O_t, H_t, L_t, C_t > 0$ before log transform (or shift/reject invalid input).
4. **Serial autocorrelation / volatility clustering (Block Permutation)**: Simple i.i.d. bar permutation destroys GARCH volatility clustering. Providing an optional **stationary block bootstrap / block permutation** (block size $b$ chosen via Politis-White or regime span) tests robustness when volatility clustering matters.
5. **Compute cost**: Re-running full optimization over $M = 1{,}000$ permutations can be slow in pure Python loops. Vectorize strategy evaluation / support multiprocessing with deterministic `SeedSequence` child seeds.

## Implementation Implications for QuantCheck

- **Seeded Determinism**: Accept `seed: int` and derive per-permutation RNG streams via `np.random.SeedSequence(seed).spawn(M)` so results are 100% reproducible regardless of worker count.
- **Synchronous Multi-Asset & OHLCV-Bundled Permutation**: Keep `(g_t, delta_H_t, delta_L_t, delta_C_t, volume_t)` synchronized across assets on aligned timestamps.
- **Diagnostics Output**: Return `observed_stat`, `p_value = (k + 1) / (M + 1)`, `exceedances = k`, `n_permutations = M`, null quantiles (`p5`, `p50`, `p95`, `p99`), z-score vs null mean/std, and histogram bins for the React UI distribution chart.

## Related
- [[deflated-sharpe-ratio]]
- [[walk-forward-and-purged-validation]]
- [[performance-and-risk-metrics]]
- [[lookahead-bias-and-data-leakage]]
