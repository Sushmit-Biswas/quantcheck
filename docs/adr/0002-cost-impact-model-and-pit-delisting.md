# ADR-0002: 4-Component Cost/Market-Impact Model & Point-in-Time Delisting Liquidation

- **Date:** 2026-12-14
- **Requirements:** R2, R3, R5
- **Status:** Accepted

## Context

Naive backtests typically evaluate signals at the same-bar `close[t]`, omit transaction costs or assume flat basis-point commissions, and test only surviving tickers (`is_delisted == False`). This systematically fabricates alpha on high-turnover mean-reversion strategies, illiquid altcoins, and distressed "buy-the-dip" equity strategies that would suffer catastrophic losses upon bankruptcy or exchange delisting.

## Decision

Implement dual-regime simulation (`naive` vs. `realistic`) in `backend/quantcheck/engine/backtest.py` and `cost_impact.py`:

1. **Execution Delay & Arrival Timing**:
   - `naive`: `execution_delay = 0` (same-bar close), `cost_multiplier = 0.0`, `survivor_only = True`.
   - `realistic`: `execution_delay = 1` (bar-$t$ weight applies to bar $t+1$ return; execution occurs at `open[t+1]`), full PIT constituent mask $M_{i,t}$, and full cost deduction.
2. **4-Component Cost & Square-Root Market Impact**:
   Given trade notional $Q = |\Delta w_{i,t}| \cdot \text{NAV}_t$, trailing bar volatility $\sigma_{\text{bar}} = \max(\hat{\sigma}_{20, t-1}, 10^{-4})$ (using prior-bar expanding std during warm-up), fractional spread $s$, and quote $\text{ADV}$:
   - Explicit maker/taker fee: $C_{\text{fee}} = m \cdot (\max(f_{\min}, Q \cdot \phi_{\text{type}}) + f_{\text{fixed}})$
   - Half-spread crossing: $C_{\text{spread}} = m \cdot \frac{1}{2} \cdot s \cdot Q$
   - Volatility slippage: $C_{\text{slip}} = m \cdot (\alpha_{\text{slip}} \cdot \sigma_{\text{bar}} + \beta_{\text{fixed}}) \cdot Q$
   - Square-root market impact: $C_{\text{impact}} = Q_{\text{exec}} \cdot m \cdot Y \cdot \sigma_{\text{bar}} \cdot \sqrt{Q_{\text{exec}} / \text{ADV}}$, bounded by participation cap $Q_{\text{exec}} = \min(Q, \rho_{\max} \cdot \text{ADV})$ ($\rho_{\max} = 0.05$).
   - Zero-liquidity guard: if $\text{ADV} \le 0$ or `volume[t] <= 0`, block the fill ($Q_{\text{exec}} = 0$) and emit `UNFILLABLE_ZERO_LIQUIDITY`.
3. **Forced Delisting Liquidation & Asset-Class Presets**:
   - Support pinned presets (`equities_large_cap`, `equities_small_cap`, `crypto_cex_spot`, `crypto_cex_perp`) with `252` vs. `365` annualization.
   - When a held asset reaches its `delisting_date` (or final valid bar while `is_delisted == True`), realize `delisting_return` (default `-1.0`) and force zero weight thereafter (`FORCED_DELISTING_LIQUIDATION`).
4. **Sweeps & Metrics Guards**:
   - Compute $m \in \{0, 1, 2, 5\}$ cost stress sweeps and $\text{AUM} \in \{10^4..10^8\}$ capacity curves.
   - Compute Lo (2002) autocorrelation-adjusted Sharpe (`sharpe_lo`) and return `None` with explicit diagnostic flags whenever $\sigma = 0$, $\text{MDD} = 0$, or $T < 2$.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| 4-part cost + $\sqrt{Q/\text{ADV}}$ impact + PIT delisting | Separates fee, spread, vol slippage, and size impact; exposes AUM capacity ceilings and bankruptcy traps | Requires `adv` and `spread_bps` columns (mitigated by causal fallback estimators) |
| Flat bps commission only | Simple single parameter | Completely misses illiquidity, weekend crypto spread widening, and AUM scaling decay |
| Full L2 limit-order-book replay | Microsecond queue realism | Requires tick/L2 data unavailable in daily OHLCV backtests (deferred to PaperTrade Arena) |

## Consequences

- Every audit produces decomposed dollar drag (`total_fees`, `total_spread`, `total_slippage`, `total_impact`) and an explicit `capacity_ceiling_aum`.
- Survivorship-biased dip buyers and illiquid altcoin strategies are cleanly exposed even when they contain zero AST lookahead bugs.
- Numerical guards prevent `NaN`/`Inf` propagation across halted bars and zero-volatility flatlines.

## Brain notes cited

- [Transaction Costs, Spread, Slippage, and Market Impact](../../brain/resources/transaction-costs-spread-slippage-impact.md)
- [Survivorship and Selection Bias](../../brain/resources/survivorship-and-selection-bias.md)
- [Performance and Risk Metrics](../../brain/resources/performance-and-risk-metrics.md)
