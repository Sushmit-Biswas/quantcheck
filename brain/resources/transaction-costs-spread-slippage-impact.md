---
title: Transaction Costs, Bid-Ask Spread, Slippage, and Market Impact
type: research
author: Sushmit
created: 2026-12-14
tags: [research, transaction-costs, slippage, market-impact, almgren-chriss, r2]
status: refined
sources:
  - citation: "Almgren, R., & Chriss, N. (2001). Optimal Execution of Portfolio Transactions. Journal of Risk, 3(2), 5-40."
    accessed: 2026-12-14
  - citation: "Kyle, A. S. (1985). Continuous Auctions and Insider Trading. Econometrica, 53(6), 1315-1335."
    accessed: 2026-12-14
  - citation: "Tóth, B., Lempérière, Y., Deremble, C., de Lataillade, J., Kockelkoren, J., & Bouchaud, J.-P. (2011). Anomalous Price Impact and the Critical Nature of Liquidity in Financial Markets. Physical Review X, 1(2), 021006."
    accessed: 2026-12-14
  - citation: "Frazzini, A., Israel, R., & Moskowitz, T. J. (2018). Trading Costs. Working Paper / SSRN 3229719."
    accessed: 2026-12-14
requirements: [R2-COSTS, R2-IMPACT]
---

# Transaction Costs, Bid-Ask Spread, Slippage, and Market Impact

## Summary

Frictionless backtests systematically overstate the profitability of high-turnover, mean-reversion, and small-cap/illiquid strategies. Total implementation shortfall decomposes into **explicit fees** (commissions, exchange maker/taker fees, regulatory/stamp taxes), **bid-ask spread crossing costs**, **volatility-scaled execution slippage**, and **endogenous market impact** (temporary and permanent price displacement proportional to $\sqrt{Q / \text{ADV}}$). Modeling all four components—and enforcing participation-rate capacity bounds—bridges QuantCheck's historical stress testing with realistic order execution (and later PaperTrade Arena simulation).

## Mathematical Formulation

Let trade $k$ execute signed quantity $q_k$ (notional $Q_k = |q_k| \cdot P_{\text{ref}}$) against reference mid/arrival price $P_{\text{ref}}$, daily volatility $\sigma$, quoted bid-ask spread $S$ (in price units, or fractional spread $s = S / P_{\text{ref}}$), and Average Daily Volume $\text{ADV}$ (in matching units—either shares/coins for $|q_k|$ or dollar/quote volume for $Q_k$).

### 1. Explicit Commission & Maker/Taker Fee Model

$$
C_{\text{fee}}(Q_k) = \max\left(f_{\min},\; Q_k \cdot \phi_{\text{type}}\right) + f_{\text{fixed}}
$$

where $\phi_{\text{type}} \in \{\phi_{\text{maker}}, \phi_{\text{taker}}\}$ (e.g., crypto CEX spot/perp tiers: maker $0\text{–}10\text{ bps}$, taker $4\text{–}10\text{ bps}$; US equities: $\$0\text{–}\$0.005/\text{share}$ plus SEC/FINRA regulatory sell fees). Marketable orders always pay $\phi_{\text{taker}}$; limit orders only receive $\phi_{\text{maker}}$ if resting fill conditions are met (price crosses strictly through limit or queue-position model clears).

### 2. Bid-Ask Spread Crossing Cost

Crossing the spread on a marketable order pays the **half-spread** relative to arrival mid-price $P_{\text{mid}}$:

$$
C_{\text{spread}}(Q_k) = \frac{1}{2} \cdot s \cdot Q_k = \frac{P_{\text{ask}} - P_{\text{bid}}}{2 P_{\text{mid}}} \cdot Q_k
$$

If quoted spread is unavailable in OHLCV data, the **Corwin-Schultz (2012) high-low estimator** or a regime-parameterized floor $s_{\min}$ (e.g., $1\text{–}5\text{ bps}$ liquid large-cap, $10\text{–}50\text{ bps}$ small-cap/altcoin) can approximate effective spread, with explicit widening during volatility spikes.

### 3. Volatility-Scaled Slippage

Between signal generation and order arrival/execution over latency $\tau$ (or intra-bar uncertainty), adverse price drift scales with local volatility $\sigma_{\text{bar}}$:

$$
\text{Slip}_{\text{bps}} = \alpha_{\text{slip}} \cdot \sigma_{\text{bar}} \cdot 10^4 + \beta_{\text{fixed}}
$$

Alternatively, a conservative bar-range slippage model penalizes fills toward the adverse fraction of `(high - low)` during the execution bar.

### 4. Almgren-Chriss Market Impact & Square-Root Law

In **Almgren & Chriss (2001)**, total market impact splits into:
- **Temporary impact** $h(v)$ (affecting only the current execution slice as order rate $v = q / T_{\text{exec}}$ consumes local book depth): linear form $h(v) = \epsilon \operatorname{sgn}(v) + \eta v$.
- **Permanent impact** $g(v)$ (information leakage shifting future equilibrium mid-price): linear form $g(v) = \gamma v$.

Empirically across equities, futures, and crypto (Tóth et al. 2011; Frazzini, Israel & Moskowitz 2018), meta-order execution cost obeys the concave **Square-Root Market Impact Law**:

$$
I(Q, \sigma, \text{ADV}) = Y \cdot \sigma \cdot \sqrt{\frac{Q}{\text{ADV}}}
$$

where:
- $I$ is the fractional price impact (multiply by $Q$ for currency cost: $C_{\text{impact}} = Q \cdot I$),
- $\sigma$ is daily return volatility (dimensionless, e.g. $0.02$ for $2\%$),
- $Q / \text{ADV}$ is the **participation ratio** (dimensionless, same currency/share units for $Q$ and $\text{ADV}$),
- $Y$ is a dimensionless market-impact constant typically in $[0.1, 1.0]$ (empirical equity meta-orders cluster around $Y \approx 0.5\text{–}0.7$).

Notice the **3/2 power law** in total dollar impact cost:

$$
C_{\text{impact}}(Q) = Q \cdot Y \cdot \sigma \cdot \left(\frac{Q}{\text{ADV}}\right)^{1/2} = \frac{Y \cdot \sigma}{\sqrt{\text{ADV}}} \cdot Q^{3/2}
$$

### 5. Total Execution Price & Net Return

For a buy ($\operatorname{sgn}(q) = +1$) or sell ($\operatorname{sgn}(q) = -1$), the effective execution price $P_{\text{exec}}$ (excluding explicit commission deducted from cash) is:

$$
P_{\text{exec}} = P_{\text{ref}} \cdot \left[1 + \operatorname{sgn}(q) \cdot \left(\frac{s}{2} + \text{slip} + Y \cdot \sigma \cdot \sqrt{\frac{Q}{\text{ADV}}}\right)\right]
$$

Total round-trip/single-leg drag in currency is:

$$
\text{Cost}_{\text{total}} = C_{\text{fee}}(Q) + Q \cdot \left(\frac{s}{2} + \text{slip} + Y \cdot \sigma \cdot \sqrt{\frac{Q}{\text{ADV}}}\right)
$$

## Participation Rate Limits & Capacity Analysis

- **Hard participation cap**: A single bar/day order should rarely exceed $\rho_{\max} \in [0.01, 0.10]$ ($1\%\text{–}10\%$) of bar/daily volume without multi-bar slicing (TWAP/VWAP) or explicit partial-fill rejection.
- **Strategy Capacity ($A_{\max}$)**: Solving for the AUM $A$ where net Sharpe drops below a minimum threshold $\text{SR}_{\min}$ yields the strategy's **capacity ceiling**. High-turnover strategies with gross Sharpe $2.5$ frequently hit capacity ceilings at surprisingly small AUM due to $Q^{3/2}$ scaling.

## Market Microstructure Regimes: Crypto 24/7 vs. Equities Regular Session

| Feature | Equities (NYSE / NASDAQ) | Crypto (24/7 Spot & Perps) |
| --- | --- | --- |
| **Session structure** | 6.5 hr RTH (`09:30–16:00 ET`), overnight gaps, opening/closing auctions | Continuous 24/7/365; weekend & Asia/US overlap liquidity cycles |
| **Volume profile** | U-shaped intraday volume (high open/close); auction liquidity at close | Weekend liquidity drops 30–60%, causing wider spreads $s$ and higher $\sigma$ |
| **Fee schedule** | Per-share or zero-commission retail; exchange rebates/fees | Tiered notional bps (`maker` vs `taker`); funding rates on perpetual futures |
| **Borrow / shorting** | Hard-to-borrow locate fees (`HTB` rate), uptick/SSR constraints | Perp funding rate or margin borrow APR; short-squeeze liquidation cascades |

## Key Edge Cases & Failure Modes

1. **$\text{ADV} = 0$ or zero-volume bars**: Halted equities or illiquid crypto minutes have $V_t = 0$ or $\text{ADV}_t = 0$. Dividing by zero yields `inf`/`NaN`. **Guard**: If $\text{ADV} \le 0$ or bar volume $= 0$, either block order execution (`UNFILLABLE_ZERO_LIQUIDITY`) or cap participation with explicit failure penalty—never silently fill at zero impact!
2. **Unit mismatch ($Q$ in dollars vs $\text{ADV}$ in shares)**: Mixing dollar notional $Q_\$$ with share volume $\text{ADV}_{\text{shares}}$ corrupts $Q/\text{ADV}$ by factor $P$. Always normalize both to **quote currency notional** ($P \times \text{volume}$) or both to **base units**.
3. **Volatility $\sigma = 0$ on flat/halted series**: Gives zero impact/slippage when liquidity is actually frozen. Enforce $\sigma_{\text{eff}} = \max(\sigma, \sigma_{\text{floor}})$ and spread floor $s_{\text{floor}}$.
4. **Assuming passive maker fills at bar touch**: Filling a limit buy whenever `low[t] <= limit_price` ignores queue priority and adverse selection (informed flow picks off stale resting quotes while non-touch bounces miss fills). Require strict price-through (`low[t] < limit_price`) or conservative fill-probability discount.

## Implementation Implications for QuantCheck

- **Cost Stress-Test Sweep**: Sweep strategy performance across cost multipliers ($0\times$ frictionless, $1\times$ baseline, $2\times$ stressed, $5\times$ crisis) and AUM tiers ($10\text{k}, 100\text{k}, 1\text{M}, 10\text{M}, 100\text{M}$) to identify the **break-even cost & capacity curve**.
- **Decomposed Cost Attribution**: Report gross return vs net return broken down cleanly into `fees`, `half_spread`, `slippage`, and `market_impact` so users see *which* friction kills alpha.
- **Asset-Class Presets**: Provide validated default presets (`equities_large_cap`, `equities_small_cap`, `crypto_cex_spot`, `crypto_cex_perp`) with documented parameters $(f_{\text{maker}}, f_{\text{taker}}, s_{\text{bps}}, Y, \rho_{\max})$.

## Related
- [[survivorship-and-selection-bias]]
- [[performance-and-risk-metrics]]
- [[lookahead-bias-and-data-leakage]]
- [[walk-forward-and-purged-validation]]
