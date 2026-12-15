---
title: Performance and Risk Metrics (Foundations & Pitfalls)
type: research
author: Sushmit
created: 2026-12-14
tags: [research, metrics, sharpe, sortino, drawdown, calmar, autocorrelation, r1, r2]
status: refined
sources:
  - citation: "Sharpe, W. F. (1994). The Sharpe Ratio. Journal of Portfolio Management, 21(1), 49-58."
    accessed: 2026-12-14
  - citation: "Lo, A. W. (2002). The Statistics of Sharpe Ratios. Financial Analysts Journal, 58(4), 36-52."
    accessed: 2026-12-14
  - citation: "Sortino, F. A., & Price, L. N. (1994). Performance Measurement in a Downside Risk Framework. Journal of Investing, 3(3), 59-64."
    accessed: 2026-12-14
  - citation: "Magdon-Ismail, M., & Atiya, A. F. (2004). Maximum Drawdown. Risk Magazine, 17(10), 99-102."
    accessed: 2026-12-14
requirements: [R1-METRICS, R2-METRICS]
---

# Performance and Risk Metrics (Foundations & Pitfalls)

## Summary

Performance metrics summarize strategy reward, tail/downside risk, capital efficiency, and trading intensity—yet every standard ratio rests on distributional assumptions that quantitative backtests routinely violate. In particular, annualizing Sharpe by $\sqrt{N_{\text{periods}}}$ assumes **IID returns** (violated by autocorrelation in trend/illiquid strategies per Lo 2002), while mixing arithmetic vs geometric returns, equities (`252`) vs crypto (`365`) trading calendars, or biased sample standard deviations creates silent distortions. QuantCheck standardizes exact definitions, calendar conventions, and statistical caveats across all evaluation engines.

## Mathematical Formulation

Let $\{r_t\}_{t=1}^T$ be periodic simple net returns at sampling frequency with $A$ periods per year ($A = 252$ for daily equities, $A = 365$ for daily 24/7 crypto, $A = 252 \times 390$ for 1-minute US equities, etc.). Let equity curve $E_t$ evolve from $E_0 > 0$ via $E_t = E_0 \prod_{i=1}^t (1 + r_i)$.

### 1. Compound Annual Growth Rate (CAGR)

Let $\tau_{\text{years}} = \frac{T}{A}$ (or exact calendar day fraction $(t_T - t_0)/365.25$):

$$
\text{CAGR} = \left(\frac{E_T}{E_0}\right)^{1 / \tau_{\text{years}}} - 1
$$

- **Edge case ($E_T \le 0$)**: If ruin occurs ($E_T \le 0$), $\text{CAGR} = -1.0$ ($-100\%$); never pass negative $E_T / E_0$ into a fractional power (produces `NaN` or complex numbers).

### 2. Annualized Sharpe Ratio

Given periodic risk-free rate $r_{f, t}$ (derived from annualized risk-free rate $R_f$ as $r_f = (1 + R_f)^{1/A} - 1 \approx R_f / A$), let excess returns be $d_t = r_t - r_{f, t}$:

$$
\widehat{\text{SR}}_{\text{period}} = \frac{\bar{d}}{s_d}, \qquad \bar{d} = \frac{1}{T}\sum_{t=1}^T d_t, \qquad s_d = \sqrt{\frac{1}{T - 1}\sum_{t=1}^T (d_t - \bar{d})^2}
$$

Assuming IID excess returns, the annualized Sharpe Ratio is:

$$
\widehat{\text{SR}}_{\text{ann}} = \sqrt{A} \cdot \frac{\bar{d}}{s_d}
$$

**Note on sample vs population std**: Use Bessel-corrected $T - 1$ (`ddof=1`) for $\widehat{\text{SR}}$ estimation (while noting Bailey & López de Prado 2014's DSR variance formula explicitly distinguishes sample size $T$).

### 3. Lo (2002) Autocorrelation Adjustment for Non-IID Returns

If periodic returns exhibit serial autocorrelation $\rho_k = \operatorname{Corr}(r_t, r_{t-k})$ (common in smoothed NAVs, illiquid assets, and momentum/carry strategies), naive $\sqrt{q}$ time aggregation overstates annualized Sharpe. Under covariance stationarity over aggregation horizon $q$ (e.g., $q = A$ for daily-to-annual, or $q = 12$ for monthly-to-annual), Lo (2002) derives the variance ratio adjustment:

$$
\text{SR}(q) = \eta(q) \cdot \text{SR}_{\text{period}}, \qquad \eta(q) = \frac{q}{\sqrt{q + 2 \sum_{k=1}^{q-1} (q - k)\rho_k}}
$$

- If $\rho_k = 0$ for all $k \ge 1$ (IID), $\eta(q) = \sqrt{q}$.
- If $\rho_k > 0$ (positive autocorrelation, e.g., smoothed pricing or trend persistence), $\eta(q) < \sqrt{q}$, meaning naive $\sqrt{A}$ **inflates** the apparent Sharpe Ratio.
- If $\rho_k < 0$ (mean reversion / bid-ask bounce), $\eta(q) > \sqrt{q}$.

### 4. Sortino Ratio (Downside Deviation Below MAR)

Sortino & Price (1994) penalize only volatility falling below a **Minimum Acceptable Return (MAR)** threshold $\tau_{\text{MAR}}$ (e.g., $0$ or $r_f$):

$$
\sigma_{\text{down}} = \sqrt{\frac{1}{T}\sum_{t=1}^T \left(\min(0,\; r_t - \tau_{\text{MAR}})\right)^2}
$$

*(Critical convention: the denominator averages over **all** $T$ observations, NOT only the $N_{\text{neg}}$ negative observations—averaging only over negative bars over-penalizes rare losses and breaks comparability!)*

$$
\text{Sortino}_{\text{ann}} = \sqrt{A} \cdot \frac{\bar{r} - \tau_{\text{MAR}}}{\sigma_{\text{down}}}
$$

### 5. Maximum Drawdown (MDD) & Drawdown Duration

Define running peak (high-water mark) $H_t = \max_{0 \le s \le t} E_s$. The underwater drawdown series at time $t$ is:

$$
D_t = \frac{E_t - H_t}{H_t} \le 0, \qquad \text{MDD} = \min_{0 \le t \le T} D_t \quad (\text{or } |\text{MDD}| \in [0, 1])
$$

- **Max Drawdown Duration**: Longest contiguous span $(t_{\text{rec}} - t_{\text{peak}})$ before $E_t$ strictly exceeds $H_{t_{\text{peak}}}$ (if unrecovered by $T$, duration is $T - t_{\text{peak}}$ and flagged `unrecovered = True`).
- **Ulcer Index**: $\text{UI} = \sqrt{\frac{1}{T}\sum_{t=1}^T D_t^2}$, capturing both depth and persistence of drawdowns.

### 6. Calmar Ratio

$$
\text{Calmar} = \frac{\text{CAGR}}{|\text{MDD}|}
$$

Typically measured over a 36-month rolling window in CTA/hedge-fund reporting, or full backtest span when $T < 3\text{ years}$ (clearly labeled with evaluation horizon).

### 7. Portfolio Turnover

Let $w_{i, t}^+$ be the portfolio weight of asset $i$ *after* price drift at the end of bar $t$ just prior to rebalancing (`post-drift weight`), and $w_{i, t}^{\text{target}}$ be the target weight after rebalance:

$$
\text{Turnover}_t = \frac{1}{2} \sum_{i=1}^N \left|w_{i, t}^{\text{target}} - w_{i, t}^+\right|
$$

(Factor $\frac{1}{2}$ represents one-way turnover for fully invested long-only portfolios; alternatively report **two-way dollar volume traded / average NAV**: $\text{Turnover}_{\text{2-way}, t} = \sum_i |w_{i, t}^{\text{target}} - w_{i, t}^+|$—always label whether one-way or two-way!). Annualized turnover is $\bar{\text{Turnover}}_{\text{period}} \times A$.

## Key Edge Cases & Failure Modes

| Edge Case | Failure Mode | Required Guard |
| --- | --- | --- |
| **Zero variance ($\sigma_d = 0$)** | Flat cash-only periods yield `0/0 = NaN` or `inf` Sharpe | Return `0.0` if $\bar{d} = 0$; return `null` (or capped sentinel with `zero_volatility=True` flag) if $\bar{d} \neq 0$ |
| **Zero downside deviation ($\sigma_{\text{down}} = 0$)** | Winning-only sample yields `inf` Sortino | Return `null` with `no_downside_observations=True` rather than `inf` (breaks JSON serialization!) |
| **Zero drawdown ($\text{MDD} = 0$)** | Monotonic equity curve yields `inf` Calmar | Return `null` with `zero_drawdown=True` |
| **Insufficient sample ($T \le 1$)** | Sample std (`ddof=1`) divides by $T - 1 = 0$ | Require $T \ge 2$ for volatility/Sharpe; mark $T < 30$ as `LOW_SAMPLE_SIZE` |
| **Calendar mismatch (`252` vs `365`)** | Comparing crypto strategy annualized at `252` against equity at `252` understates or distorts annualization by $\sqrt{365/252} \approx 1.204\times$ | Explicitly bind `annualization_factor` to asset class (`252` equities, `365` crypto, or timestamp-derived bars/year) |
| **Sparse/irregular trade logs** | Computing Sharpe only on trade-exit timestamps ignores idle holding days and overstates Sharpe | Resample strategy equity curve to a uniform calendar grid (zero return on flat days) before computing moments |

## Implementation Implications for QuantCheck

- **JSON-safe metric serialization**: Never emit IEEE `NaN` or `Infinity` in FastAPI JSON responses—map undefined ratios to `None` (`null`) alongside explicit diagnostic boolean flags.
- **Dual Sharpe reporting**: Compute both **Naive Annualized Sharpe** and **Lo (2002) Autocorrelation-Adjusted Sharpe** (using Newey-West / Bartlett weights up to lag $L$), flagging divergence $|\text{SR}_{\text{naive}} - \text{SR}_{\text{Lo}}| / |\text{SR}_{\text{naive}}| > 0.15$.
- **Higher moments for DSR**: Always compute sample skewness $\hat{\gamma}_3$ and Pearson kurtosis $\hat{\gamma}_4$ (not excess kurtosis—or convert cleanly via $\gamma_4 = \gamma_{4,\text{excess}} + 3$) on the same uniform return series so [[deflated-sharpe-ratio]] consumes exact consistent moments.

## Related
- [[deflated-sharpe-ratio]]
- [[lookahead-bias-and-data-leakage]]
- [[transaction-costs-spread-slippage-impact]]
- [[monte-carlo-permutation-testing]]
