# Agent Workflow: `red-team-audit`

Adversarially audit a QuantCheck engine module, statistical validator, or backtest report against every known leakage, bias, and numerical failure mode documented in `brain/resources/`.

## Audit Checklist

1. **Lookahead & Leakage (`brain/resources/lookahead-bias-and-data-leakage.md`)**:
   - Does static AST + taint analysis catch negative `.shift(-k)`, aliased variables (`k = -1`), `.rolling(..., center=True)`, `.bfill()`, full-series `.mean()/.std()/.rank()`, and pre-split `fit_transform()`?
   - Does causal prefix perturbation ($X^{(1)}_{1:t} = X^{(2)}_{1:t}$) verify bit-identical signals/weights up to $t$?
2. **Survivorship & Selection (`brain/resources/survivorship-and-selection-bias.md`)**:
   - Are universe constituents enforced via point-in-time `[valid_from, valid_to)` intervals?
   - Are delisted open positions forced-liquidated with `terminal_return` (e.g., `-1.0`) rather than silently dropped?
3. **Costs, Slippage & Market Impact (`brain/resources/transaction-costs-spread-slippage-impact.md`)**:
   - Are explicit maker/taker fees, half-spread, volatility slippage, and square-root impact $I = Y \cdot \sigma \cdot \sqrt{Q / \text{ADV}}$ all active and unit-consistent?
   - Are zero-ADV / halted bars handled without division by zero or phantom fills?
4. **Metrics & Numerical Stability (`brain/resources/performance-and-risk-metrics.md`)**:
   - Are `252` (equities) vs. `365` (crypto) calendars respected?
   - Are zero-variance, zero-drawdown, ruin ($E_T \le 0$), and $T \le 1$ guarded cleanly without emitting `NaN`/`Inf` in JSON?
   - Is Lo (2002) autocorrelation adjustment checked alongside naive Sharpe?
5. **Walk-Forward, Purging & Multiple Testing (`brain/resources/walk-forward-and-purged-validation.md`, `brain/resources/deflated-sharpe-ratio.md`)**:
   - Are scalers/models fitted strictly inside each training fold after purging overlapping label intervals and applying post-test embargo?
   - Does DSR convert Sharpe to periodic units, use Pearson kurtosis (`fisher=False`), and handle $N=1$ cleanly?
6. **MCPT (`brain/resources/monte-carlo-permutation-testing.md`)**:
   - Are log-returns permuted symmetrically across assets (`SeedSequence`-seeded), keeping OHLC candle geometry valid and computing $p = (k+1)/(M+1)$?

## Output
Emit a severity-ranked finding list (`CRITICAL` / `HIGH` / `MEDIUM` / `LOW`) with file/line references, failing synthetic counterexample inputs, and concrete remediation steps.
