---
title: Survivorship and Selection Bias in Backtesting
type: research
author: Sushmit
created: 2026-12-14
tags: [research, survivorship-bias, selection-bias, delisting, point-in-time, r1]
status: refined
sources:
  - citation: "Brown, S. J., Goetzmann, W., Ibbotson, R. G., & Ross, S. A. (1992). Survivorship Bias in Performance Studies. Review of Financial Studies, 5(4), 553-580."
    accessed: 2026-12-14
  - citation: "Elton, E. J., Gruber, M. J., & Blake, C. R. (1996). Survivorship Bias and Mutual Fund Performance. Review of Financial Studies, 9(4), 1097-1120."
    accessed: 2026-12-14
  - citation: "Shumway, T. (1997). The Delisting Bias in CRSP Data. Journal of Finance, 52(1), 327-340."
    accessed: 2026-12-14
  - citation: "Harvey, C. R., Liu, Y., & Zhu, H. (2016). ... and the Cross-Section of Expected Returns. Review of Financial Studies, 29(1), 5-68."
    accessed: 2026-12-14
requirements: [R1-SURVIVORSHIP]
---

# Survivorship and Selection Bias in Backtesting

## Summary

**Survivorship bias** arises when historical backtests evaluate a strategy over an asset universe composed solely of securities that survived to the end of the sample period (e.g., today's S&P 500 constituents or currently active crypto listings), silently omitting delisted, bankrupt, acquired, or rugged assets. **Selection bias** generalizes this to conditioning universe inclusion, strategy choice, or data filtering on post-hoc outcomes. Empirical studies show survivorship bias inflates annualized equity strategy/fund returns by **0.9% to 4.0%+ per year** (Elton, Gruber & Blake 1996; Brown et al. 1992), and **even more in small-cap equities and crypto** where terminal tail losses approach $-100\%$.

## Mathematical Formulation

### 1. Conditional Expectation Distortion

Let $U_t$ be the true **point-in-time (PIT)** investable universe at time $t$, and let $S_T \subseteq \bigcup_{t=1}^T U_t$ be the set of survivors still listed at terminal date $T$. A survivor-only backtest evaluates expected return conditioned on survival event $\mathcal{E}_T = \{i \in S_T\}$:

$$
\mathbb{E}\left[R_{i, t} \mid i \in S_T\right] \neq \mathbb{E}\left[R_{i, t} \mid i \in U_t\right]
$$

By the law of total expectation, partitioning $U_t$ into survivors $S_T$ and non-survivors $D_T = U_t \setminus S_T$ with delisting fraction $p_D(t) = \frac{|D_T|}{|U_t|}$:

$$
\mathbb{E}[R_t \mid U_t] = (1 - p_D) \mathbb{E}[R_t \mid S_T] + p_D \mathbb{E}[R_t \mid D_T]
$$

Therefore, the **survivorship bias inflation** $\Delta_{\text{surv}}$ is:

$$
\Delta_{\text{surv}} = \mathbb{E}[R_t \mid S_T] - \mathbb{E}[R_t \mid U_t] = p_D \left(\mathbb{E}[R_t \mid S_T] - \mathbb{E}[R_t \mid D_T]\right)
$$

Because delisted/distressed firms experience severe negative returns ($\mathbb{E}[R_t \mid D_T] \ll \mathbb{E}[R_t \mid S_T]$), $\Delta_{\text{surv}} > 0$ systematically overstates mean return and understates volatility and maximum drawdown.

### 2. Terminal Delisting Return (Shumway 1997)

When an asset $i$ is held at weight $w_{i, t-1}$ and ceases trading at $t_{\text{delist}}$ without a clean closing price in the vendor feed, truncating the series at the last quoted price implicitly assumes $R_{i, t_{\text{delist}}} = 0\%$ (a phantom lossless exit). The true realized portfolio return on delisting must apply a terminal recovery/delisting return $r_{\text{delist}, i} \in [-1, \infty)$:

$$
R_{p, t_{\text{delist}}} = \sum_{j \neq i} w_{j, t-1} r_{j, t} + w_{i, t-1} \cdot r_{\text{delist}, i}
$$

- **Bankruptcy / exchange delisting / crypto rug-pull**: $r_{\text{delist}} = -1.0$ ($-100\%$, or exchange-observed final recovery fraction $\rho_{\text{rec}} - 1$ where $\rho_{\text{rec}} \in [0, 1]$).
- **Cash acquisition / merger**: $r_{\text{delist}} = \frac{P_{\text{deal}}}{P_{t_{\text{delist}}-1}} - 1$.
- **Shumway (1997) empirical baseline**: For NYSE/AMEX performance-related delistings lacking final CRSP prints, Shumway estimated average missing delisting returns around $-30\%$ (and $-55\%+$ on Nasdaq OTC delistings).

### 3. Point-in-Time Membership Mask

Let $M_{i, t} \in \{0, 1\}$ indicate whether asset $i$ is an eligible constituent of the target universe at the start of bar $t$ (known at $t-1$):

$$
w_{i, t}^{\text{valid}} = M_{i, t} \cdot w_{i, t}, \qquad M_{i, t} = \mathbb{I}\left(t_{\text{list}, i} \le t < t_{\text{delist}, i} \text{ and } i \in \text{Index}_t\right)
$$

Any backtest where $\exists (i, t) : w_{i, t} \neq 0 \land M_{i, t} = 0$ exhibits **retroactive inclusion** (investing before IPO/listing or after delisting).

## Domain Regimes: Equities vs. Crypto

| Dimension | Equities (e.g., S&P 500, Russell 2000) | Crypto (CEX Spot / Perps / DEX) |
| --- | --- | --- |
| **Primary attrition cause** | Bankruptcy, M&A buyouts, index reconstitution drops, exchange tier demotion | Exchange delistings, stablecoin de-pegs, smart-contract exploits, rug-pulls, dead liquidity |
| **Typical delisting rate** | ~2–5% of index constituents per year; higher in small caps | 15–40%+ of mid/low-cap tokens over multi-year horizons |
| **Terminal return assumption** | Merger cash/stock value if acquired; $-30\%$ to $-100\%$ if bankruptcy/distressed | $-100\%$ for rug-pulls/insolvency; last recoverable CEX print minus wide liquidation slippage for orderly delistings |
| **Data pitfall** | Backfilling index constituents using today's ticker list (`Yahoo Finance` current index constituents) | Querying `exchange.fetch_markets()` (active symbols only) without historical delisted pairs |

## Key Edge Cases & Failure Modes

1. **Ticker reuse / symbol recycling**: Tickers like `C`, `GM`, or crypto tickers (`LUNA` vs `LUNA2` / `LUNC`) are reused across distinct economic entities. Using symbol strings without unique `(entity_id, valid_from, valid_to)` intervals conflates pre-bankruptcy and post-relisting histories.
2. **Truncated price series with silent drop**: If an asset's last row is on `2022-05-09` and the portfolio still holds weight $w_{i} > 0$, a naive backtester that skips missing NaNs silently freezes or drops the position with $0\%$ loss instead of realizing forced liquidation.
3. **Mean-reversion / Value / Small-cap amplification**: Strategies that buy sharp drawdowns ("buy the dip", deep value, low price-to-book, oversold RSI) are disproportionately vulnerable to survivorship bias because *every* bankrupt company looked "cheap and oversold" right before delisting.
4. **Lookback-window survivorship**: Filtering a universe at $t$ by requiring "at least 5 years of complete data through $T$" implicitly filters out every asset that died before $T$.

## Implementation Implications for QuantCheck

- **PIT Universe Schema**: Represent universe membership as interval records `(asset_id, symbol, valid_from, valid_to, listing_status, delisting_reason, terminal_return)`. Never key solely on `symbol`.
- **Survivorship Audit Engine**:
  1. Check whether the dataset contains *any* delisted/inactive assets over the tested span; if `delisted_count == 0` over $\ge 2$ years on a multi-asset equity/crypto universe, emit a **High-Severity Survivorship Warning** (`SURVIVORSHIP_NO_DELISTINGS`).
  2. Check for **truncated open positions**: if an asset's price history ends before $T_{\text{end}}$ while position $w_{i, t} \neq 0$, enforce forced liquidation using `terminal_return` (configurable default `-1.0` for distressed/unknown delisting or explicit merger/recovery value) rather than silent zero-return drop.
  3. Compute **Survivorship-Adjusted vs Survivor-Only Delta** when both PIT and survivor-only masks are available, reporting $\Delta \text{CAGR}$, $\Delta \text{Sharpe}$, and $\Delta \text{MaxDD}$.
  4. Verify no trades occur outside `[valid_from, valid_to)` (`RETROACTIVE_INCLUSION`).

## Related
- [[lookahead-bias-and-data-leakage]]
- [[transaction-costs-spread-slippage-impact]]
- [[performance-and-risk-metrics]]
- [[walk-forward-and-purged-validation]]
