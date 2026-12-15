---
title: Second Brain Index — QuantCheck
type: index
author: Sushmit
created: 2026-12-14
tags: [index, quantcheck]
---

# Second Brain: QuantCheck

Knowledge vault for **QuantCheck** (quantitative strategy auditing, bias detection, and statistical validation). Open `brain/` directly in Obsidian. Vault conventions: [[second-brain-method]]. Change history: [[log]].

## Projects (active, with deadlines)
_No active project notes yet (Stage 2 SRS/architecture notes will be added here)._

## Areas (ongoing)
- [[2026-12-15-quantcheck-build]]: End-to-end M1–M5 build log, 18-strategy empirical benchmark summary, and verification notes

## Resources (distilled domain research)
- [[second-brain-method]]: PARA layout, solo agent workflows, frontmatter schema, and ADR traceability
- [[lookahead-bias-and-data-leakage]]: Temporal causality filtration, Pandas/Sklearn leakage catalog, Python AST + def-use taint tracking, and dynamic prefix invariance
- [[survivorship-and-selection-bias]]: Point-in-time constituent intervals, terminal delisting returns (Shumway 1997), equity vs. crypto attrition regimes
- [[transaction-costs-spread-slippage-impact]]: Maker/taker fees, half-spread, volatility slippage, Almgren-Chriss & Square-Root Market Impact Law, capacity limits
- [[performance-and-risk-metrics]]: CAGR, Sharpe & Lo (2002) autocorrelation correction, Sortino MAR downside deviation, Drawdown/Calmar, Turnover, numerical guards
- [[walk-forward-and-purged-validation]]: Anchored/rolling WFO, Walk-Forward Efficiency, Purging & Embargoing, Combinatorial Purged CV (CPCV), and PBO
- [[monte-carlo-permutation-testing]]: Timothy Masters' MCPT log-return permutation, OHLC path reconstruction, synchronized multi-asset null, and $(k+1)/(M+1)$ $p$-values
- [[deflated-sharpe-ratio]]: Bailey & López de Prado (2012, 2014) PSR, Expected Max Sharpe $\widehat{\text{SR}}^*$, non-normal skewness/Pearson kurtosis adjustment, and DSR

## Inbox (unsorted captures)
_Empty — all R1 domain notes refined into `resources/`._

## Archive
_Empty._

## Outside the vault
- [AGENTS.md](../AGENTS.md) · [Docs overview](../docs/README.md) · [ADR template](../docs/adr/0000-template.md) · [Testing plan](../docs/testing.md)
- Agent workflows: [brain-ingest](../agents/brain-ingest.md) · [brain-refine](../agents/brain-refine.md) · [brain-query](../agents/brain-query.md) · [red-team-audit](../agents/red-team-audit.md) · [local-check](../agents/local-check.md)
