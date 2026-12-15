# Reference & Adversarial Strategies (`resources/strategies/`)

Contains clean baseline strategies and intentionally flawed adversarial strategy fixtures used to test QuantCheck's AST/taint detector and dynamic statistical validators.

Planned fixture families (Stage 2+):
- **Clean causal strategies**: SMA crossover (properly `.shift(1)`-lagged), cross-sectional momentum with PIT masks.
- **Leaky / biased strategies**: `.shift(-1)` lookahead, `rolling(center=True)`, full-series z-score normalization, pre-split `StandardScaler().fit_transform()`, `bfill()` leakage.
