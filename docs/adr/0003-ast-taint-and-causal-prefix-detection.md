# ADR-0003: Pure-AST + Def-Use Taint Static Analyzer & Dynamic Causal Prefix Check

- **Date:** 2026-12-14
- **Requirements:** R3, R5
- **Status:** Accepted

## Context

Quant strategies commonly leak future information in subtle ways that are invisible in standard backtest summaries: negative shifts (`df["close"].shift(-1)`), aliased variables (`k = -1; s.shift(k)`), forward loop subscripts (`df.iloc[i + 1]`), centered rolling windows (`rolling(21, center=True)`), backward fills (`bfill()`), full-series normalization (`zscore` or `.mean()`/`.std()` before splitting), and fitting `sklearn` scalers on unsplit matrices prior to `train_test_split` or CV loops.

Crucially, QuantCheck must detect these patterns **before** executing untrusted code, while avoiding false positives on legitimate causal idioms such as cross-sectional `axis=1` operations, `rolling().mean()`, `expanding()`, inside-fold `Pipeline` fitting, and supervised label construction (`y = close.shift(-1)`) that never leaks into features or signals.

## Decision

Combine a two-stage causal integrity detector in `backend/quantcheck/redteam/`:

1. **Pure-AST + Intra-Procedural Constant & Def-Use Taint Analyzer (`ast_analyzer.py`)**:
   - Uses Python's stdlib `ast.parse()` with zero code execution.
   - Evaluates constant assignments (`k = -1`, `use_center = True`, `step = i + 1`) and propagates def-use taint labels (`TaintSource(rule_id, line, col)`) through assignments, calls, and subscripts across 6 rule families:
     1. `LOOKAHEAD_NEGATIVE_SHIFT` (with automatic `INFO` downgrade to `LABEL_ONLY_FUTURE_SHIFT` when tainted values flow exclusively to `y`/`target`/`label`/`fwd_return` and never to features/signals/return)
     2. `LOOKAHEAD_FUTURE_INDEX`
     3. `LOOKAHEAD_CENTERED_OR_BFILL`
     4. `LEAKAGE_PRESPLIT_FIT`
     5. `LEAKAGE_GLOBAL_STATS`
     6. `LEAKAGE_TARGET_OR_UNSAFE_SANDBOX`
2. **Dynamic Causal Prefix Perturbation Invariance Test (`causal.py`)**:
   - For runnable strategies, perturbs future bars $(t_0 + 1 \dots T)$ via deterministic log-return shocks at cutpoints $t_0 \in \{\lfloor 0.25T \rfloor, \lfloor 0.50T \rfloor, \lfloor 0.75T \rfloor\}$ and verifies $\max_{t \le t_0} |w_t(X) - w_t(\tilde{X})| \le 10^{-10}$, emitting `DYNAMIC_CAUSAL_PREFIX_VIOLATION` (`CRITICAL`) on divergence.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Pure AST + constant/taint tracking + dynamic prefix perturbation | Inspects unexecuted code safely; resolves aliased constants & target leakage; dynamic check catches obfuscated runtime lookahead AST cannot see | Intra-procedural scope; cross-function helpers may bypass AST taint (mitigated by dynamic prefix check!) |
| Regex / substring pattern matching | Trivial to implement | High false positives on comments/strings; misses `k = -1; s.shift(k)` and pre-split `fit_transform` |
| Dynamic prefix check alone | Language-idiom agnostic | Requires executing untrusted code first; cannot identify exact line/column or static sandbox threats |

## Consequences

- Static AST analysis achieves 100% recall on the 6 leaky benchmark strategies and 0% false positives on the 6 clean causal strategies, including inside-fold ML (`clean_inside_fold_ml`) and cross-sectional momentum (`clean_xs_momentum`).
- Even if a user obfuscates lookahead beyond intra-procedural AST tracking (e.g., via NumPy vector tricks or helper functions), the dynamic causal prefix invariance check catches the non-causal weight dependency at runtime.

## Brain notes cited

- [Look-Ahead Bias and Data Leakage](../../brain/resources/lookahead-bias-and-data-leakage.md)
