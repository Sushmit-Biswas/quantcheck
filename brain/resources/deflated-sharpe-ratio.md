---
title: Probabilistic and Deflated Sharpe Ratio (Bailey & López de Prado 2012, 2014)
type: research
author: Sushmit
created: 2026-12-14
tags: [research, dsr, psr, deflated-sharpe-ratio, multiple-testing, extreme-value-theory, r2, r3]
status: refined
sources:
  - citation: "Bailey, D. H., & López de Prado, M. (2012). The Sharpe Ratio Efficient Frontier. Journal of Risk, 15(2), 3-44."
    accessed: 2026-12-14
  - citation: "Bailey, D. H., & López de Prado, M. (2014). The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality. Journal of Portfolio Management, 40(5), 94-107."
    accessed: 2026-12-14
  - citation: "López de Prado, M. (2018). Advances in Financial Machine Learning. Wiley. Chapter 14 (Backtest Statistics)."
    accessed: 2026-12-14
requirements: [R2-DSR, R3-DSR]
---

# Probabilistic and Deflated Sharpe Ratio (Bailey & López de Prado 2012, 2014)

## Summary

Evaluating dozens or thousands of parameter combinations, indicators, or model architectures on the same finite dataset guarantees that *some* random strategy achieves a high apparent Sharpe Ratio purely by chance (**selection bias / multiple testing**). Moreover, financial returns exhibit negative skewness and fat tails (high kurtosis), invalidating normal-theory Sharpe confidence intervals. **Probabilistic Sharpe Ratio (PSR)** corrects for finite sample length $T$, skewness $\hat{\gamma}_3$, and kurtosis $\hat{\gamma}_4$ against a fixed benchmark $\text{SR}_0$. **Deflated Sharpe Ratio (DSR)** generalizes PSR by replacing $\text{SR}_0$ with the **expected maximum Sharpe Ratio $\widehat{\text{SR}}^*$** from $N$ independent (or effective) trials via Extreme Value Theory.

## Mathematical Formulation

Let all Sharpe Ratios ($\widehat{\text{SR}}$, $\text{SR}_0$, $\widehat{\text{SR}}^*$) and variance terms be expressed on **consistent time units** (e.g., **per-bar / periodic**, or **annualized** consistently across both numerator and standard deviation!). In Bailey & López de Prado (2012, 2014), the formulas are derived on **periodic (non-annualized) returns** of length $T$, and because annualization scales both $\widehat{\text{SR}}$ and $\sigma(\widehat{\text{SR}})$ by $\sqrt{A}$, the resulting $z$-score and probability are **invariant to annualization**, provided you never mix annualized $\widehat{\text{SR}}$ with periodic $\widehat{\text{SR}}^*$! Computing PSR/DSR strictly on **periodic** Sharpe Ratios (converting $\widehat{\text{SR}}_{\text{ann}} / \sqrt{A}$ if needed) eliminates unit-mismatch bugs.

### 1. Higher Moments (Non-Normality Parameters)

Given periodic excess returns $\{r_t\}_{t=1}^T$ with mean $\bar{r}$ and standard deviation $\hat{\sigma}$:

- **Skewness**:
  $$
  \hat{\gamma}_3 = \frac{\frac{1}{T}\sum_{t=1}^T (r_t - \bar{r})^3}{\hat{\sigma}^3}
  $$
- **Pearson Kurtosis** ($\gamma_4 = 3$ for a Normal distribution; **NOT** excess kurtosis $\gamma_4 - 3$!):
  $$
  \hat{\gamma}_4 = \frac{\frac{1}{T}\sum_{t=1}^T (r_t - \bar{r})^4}{\hat{\sigma}^4}
  $$
  *(Critical warning: `scipy.stats.kurtosis(r, fisher=True)` returns **excess** kurtosis where Normal $= 0$. You MUST pass `fisher=False`—or add `+ 3.0`—when computing $\hat{\gamma}_4$ for PSR/DSR!)*

### 2. Probabilistic Sharpe Ratio (PSR, Bailey & López de Prado 2012)

Under non-Normal IID returns, the asymptotic standard deviation of the sample periodic Sharpe Ratio estimator $\widehat{\text{SR}}$ around benchmark $\text{SR}_0$ is (Mertens 2002 / Bailey & López de Prado 2012):

$$
\hat{\sigma}(\widehat{\text{SR}}) = \sqrt{\frac{1 - \hat{\gamma}_3 \widehat{\text{SR}} + \frac{\hat{\gamma}_4 - 1}{4} \widehat{\text{SR}}^2}{T - 1}}
$$

*(Sanity check for Normal returns: $\hat{\gamma}_3 = 0$, $\hat{\gamma}_4 = 3 \implies \frac{\hat{\gamma}_4 - 1}{4} = \frac{1}{2}$, yielding the classic Lo 2002 IID variance $\frac{1 + \frac{1}{2}\text{SR}^2}{T - 1}$.)*

The **Probabilistic Sharpe Ratio** is the probability that the true Sharpe Ratio exceeds benchmark $\text{SR}_0$:

$$
\widehat{\text{PSR}}(\text{SR}_0) = \Phi\left(\frac{\left(\widehat{\text{SR}} - \text{SR}_0\right)\sqrt{T - 1}}{\sqrt{1 - \hat{\gamma}_3 \widehat{\text{SR}} + \frac{\hat{\gamma}_4 - 1}{4}\widehat{\text{SR}}^2}}\right)
$$

where $\Phi(\cdot)$ is the standard Normal CDF.

### 3. Expected Maximum Sharpe Ratio Across $N$ Trials ($\widehat{\text{SR}}^*$)

Suppose $N \ge 1$ strategy variants/trials were tested, with cross-trial Sharpe Ratio variance $V = \operatorname{Var}\left(\{\widehat{\text{SR}}_n\}_{n=1}^N\right)$ (in periodic units!). Using the False Strategy Theorem / Extreme Value Theory for Gaussian maxima (Bailey & López de Prado 2014):

$$
\widehat{\text{SR}}^* = \sqrt{V} \cdot \left[ (1 - \gamma)\, \Phi^{-1}\left(1 - \frac{1}{N}\right) + \gamma\, \Phi^{-1}\left(1 - \frac{1}{N \cdot e}\right) \right]
$$

where:
- $\gamma \approx 0.5772156649015329$ is the **Euler-Mascheroni constant**,
- $e = \exp(1) \approx 2.718281828459045$,
- $\Phi^{-1}(\cdot)$ is the standard Normal inverse CDF (`scipy.stats.norm.ppf`),
- $N$ is the number of independent trials (or effective number of independent clusters $N_{\text{eff}}$ when trials are correlated).

#### Special Cases for $N$ and Variance $V$

1. **When $N = 1$**: No multiple-testing penalty applies; $\widehat{\text{SR}}^* = 0$ (or user-specified $\text{SR}_0 = 0$), and $\text{DSR}$ reduces directly to $\widehat{\text{PSR}}(0)$. Note that plugging $N = 1$ directly into $\Phi^{-1}(1 - 1/N) = \Phi^{-1}(0) = -\infty$ is invalid—must branch explicitly for $N = 1$!
2. **When trial Sharpe array $\{\widehat{\text{SR}}_n\}$ is available ($N \ge 2$)**: Compute empirical cross-trial variance $V = \operatorname{Var}(\{\widehat{\text{SR}}_n\})$ directly (using `ddof=1`).
3. **When only scalar $N$ is known (null reference bound)**: Under the zero-skill null hypothesis $H_0: \text{SR} = 0$, the sampling variance of a periodic Sharpe Ratio over $T$ bars is:
   $$
   V_{\text{null}} = \frac{1}{T - 1}
   $$
   (Or with explicit user-supplied `sr_trials_std` when known.) Providing both empirical $V$ (from parameter sweep trials) and null fallback $V_{\text{null}} = 1/(T-1)$ handles both full-sweep and single-report inputs cleanly.

### 4. Deflated Sharpe Ratio (DSR, Bailey & López de Prado 2014)

Substituting $\text{SR}_0 = \widehat{\text{SR}}^*$ into PSR yields the **Deflated Sharpe Ratio**:

$$
\widehat{\text{DSR}} \equiv \widehat{\text{PSR}}\left(\widehat{\text{SR}}^*\right) = \Phi\left(\frac{\left(\widehat{\text{SR}} - \widehat{\text{SR}}^*\right)\sqrt{T - 1}}{\sqrt{1 - \hat{\gamma}_3 \widehat{\text{SR}} + \frac{\hat{\gamma}_4 - 1}{4}\widehat{\text{SR}}^2}}\right)
$$

Interpretation:
- $\widehat{\text{DSR}} \in (0, 1)$ is a **confidence level** (equivalent to $1 - p_{\text{DSR}}$ under the multiple-testing null).
- Standard institutional threshold: $\widehat{\text{DSR}} \ge 0.95$ (corresponding to $5\%$ false discovery probability) to reject the null of pure data-mining luck.

## Key Edge Cases & Failure Modes

| Edge Case | Failure Mode | Required Guard |
| --- | --- | --- |
| **Excess vs Pearson kurtosis** | Using `kurtosis(r)` (`fisher=True`, Normal $= 0$) makes $\frac{\hat{\gamma}_4 - 1}{4} = -0.25$, understating variance and sometimes turning the radical negative! | Always use **Pearson kurtosis** (`fisher=False`) so $\hat{\gamma}_4 \ge 1$ mathematically (since $\hat{\gamma}_4 \ge \hat{\gamma}_3^2 + 1$). |
| **Negative radical inside denominator** | Extreme $\hat{\gamma}_3 \widehat{\text{SR}}$ could theoretically challenge numerical stability if moments are mismatched or truncated | Recall Pearson's inequality $\gamma_4 - \gamma_3^2 - 1 \ge 0$ guarantees $1 - \gamma_3 \text{SR} + \frac{\gamma_4 - 1}{4}\text{SR}^2 \ge \left(1 - \frac{\gamma_3}{2}\text{SR}\right)^2 \ge 0$ when $\gamma_3, \gamma_4$ are computed consistently on the same sample! Guard with `max(denom_sq, 1e-12)`. |
| **Unit mismatch (annualized vs periodic)** | Plugging annualized $\widehat{\text{SR}} = 2.0$ into $1 - \hat{\gamma}_3 \widehat{\text{SR}} + \dots$ or comparing against periodic $\widehat{\text{SR}}^*$ corrupts DSR completely | Always convert all Sharpe inputs to **periodic** units (`SR_periodic = SR_ann / sqrt(A)`) inside the DSR formula! |
| **$N = 1$ singularity** | $\Phi^{-1}(1 - 1/1) = \Phi^{-1}(0) = -\infty$ | Explicitly handle $N \le 1 \implies \widehat{\text{SR}}^* = 0.0$. |
| **$T \le 2$** | Division by $T - 1$ or undefined kurtosis | Require $T \ge 4$ (prefer $T \ge 30$); return `null` / validation error below minimum $T$. |
| **Correlated trials overstating $N$** | 1,000 grid points of SMA $(n_1, n_2)$ are highly correlated ($N_{\text{eff}} \ll 1{,}000$) | Optionally estimate effective independent trials $N_{\text{eff}}$ via Optimal Number of Clusters (ONC) or eigenvalue participation ratio $N_{\text{eff}} = \frac{(\sum \lambda_i)^2}{\sum \lambda_i^2}$ of the trial return correlation matrix. |

## Implementation Implications for QuantCheck

- **Periodic Calculation Core**: Expose `probabilistic_sharpe_ratio(returns, benchmark_sr=0.0)` and `deflated_sharpe_ratio(returns, n_trials, trial_sharpes=None, annualization_factor=252)` operating strictly in periodic space, returning both periodic and annualized $\widehat{\text{SR}}^*$, $\text{PSR}$, $\text{DSR}$, `z_score`, `skewness`, `pearson_kurtosis`, and `verdict` (`PASS` $\ge 0.95$, `BORDERLINE` $[0.80, 0.95)$, `FAIL` $< 0.80$).
- **Audit Integration**: Automatically feed $N_{\text{trials}}$ from WFO/grid sweeps into DSR so users cannot hide 500 backtest runs behind a single reported Sharpe Ratio.

## Related
- [[performance-and-risk-metrics]]
- [[walk-forward-and-purged-validation]]
- [[monte-carlo-permutation-testing]]
- [[survivorship-and-selection-bias]]
