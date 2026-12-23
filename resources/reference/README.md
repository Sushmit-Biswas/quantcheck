# Synthetic `PASS` Reference Fixture (`resources/reference/`)

This directory holds a **standalone synthetic `PASS` reference strategy and dataset** kept strictly separate from the 18-strategy benchmark (`resources/strategies/manifest.json` and `resources/datasets/`), so the published 18-strategy empirical matrix stays intact.

- **`pass_regime_dataset/`** (`generate.py`, `ohlcv.csv`, `universe.csv`):
  Deterministic 3-year (756 UTC daily bars) large-cap equities universe with 6 assets (`ADV` `$70M–$150M`, `2–3 bps` spreads): 5 surviving Markov regime-switching trend assets and 1 delisted asset (`EQ_DLST`, `delisting_return = -0.30`) whose bear regime begins well ahead of delisting.
- **`pass_regime_trend.py`**:
  Strictly causal dual-SMA trend filter (`fast=10`, `slow=40`) verified end-to-end inside the isolated `python -I` sandbox (`backend/tests/test_pass_reference.py`) to earn **`verdict: PASS`** under `AuditReport v1.0.0`.
- **Sample export**:
  `resources/reports/sample_pass_audit_report.{json,md}` (contrasting with the `FAIL` sample `resources/reports/sample_audit_report.{json,md}` for `leaky_neg_shift`).
