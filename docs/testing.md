# QuantCheck Testing & Verification Plan

> **Status:** Stub (Stage 1 R1 setup). Full test inventory and automated suites will be populated in Stage 2+.

## 1. Test Policy

- **Offline & deterministic**: Every automated test runs without live market APIs or secrets, using synthetic/pinned datasets in `resources/datasets/` and explicit RNG seeds.
- **Mathematical & adversarial parity**: Every bias detector and statistical formula in `brain/resources/` must have both positive tests (known theoretical analytic results) and red-team counterexample tests (synthetic leaky strategies, delisted assets, non-normal skewed returns, zero-ADV bars).
- **Vault & ADR gate**: `python scripts/validate_brain.py` runs locally and in CI to guarantee zero broken links, valid YAML frontmatter, and ADR-to-brain traceability.

## 2. Planned Verification Matrix

| Module | Reference Research Note | Planned Test Focus |
| --- | --- | --- |
| Lookahead AST + Dynamic Taint | [lookahead-bias-and-data-leakage.md](../brain/resources/lookahead-bias-and-data-leakage.md) | `.shift(-k)`, aliased shifts, `center=True`, `bfill`, pre-split scalers, causal prefix perturbation |
| Survivorship & PIT Engine | [survivorship-and-selection-bias.md](../brain/resources/survivorship-and-selection-bias.md) | Terminal delisting `-100%`, symbol reuse intervals, survivor-only vs PIT delta |
| Cost & Market Impact | [transaction-costs-spread-slippage-impact.md](../brain/resources/transaction-costs-spread-slippage-impact.md) | Maker/taker, half-spread, $\sqrt{Q/\text{ADV}}$, zero-ADV guard, capacity curve |
| Performance & Risk Metrics | [performance-and-risk-metrics.md](../brain/resources/performance-and-risk-metrics.md) | `252` vs `365`, Lo (2002) autocorrelation Sharpe, Sortino MAR, MDD, JSON-safe NaN guards |
| Walk-Forward & Purged CV | [walk-forward-and-purged-validation.md](../brain/resources/walk-forward-and-purged-validation.md) | Anchored/rolling WFO, label-overlap purging, post-test embargo, CPCV/PBO |
| Monte Carlo Permutation | [monte-carlo-permutation-testing.md](../brain/resources/monte-carlo-permutation-testing.md) | Masters' OHLC log-return permutation, multi-asset sync, $(k+1)/(M+1)$ $p$-value, seeded reproducibility |
| Deflated Sharpe Ratio | [deflated-sharpe-ratio.md](../brain/resources/deflated-sharpe-ratio.md) | Bailey & López de Prado (2014) exact benchmarks, Pearson kurtosis, $N=1$ branch, periodic units |
