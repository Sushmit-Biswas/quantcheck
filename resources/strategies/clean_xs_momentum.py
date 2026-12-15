"""Clean Strategy 5: Cross-Sectional Momentum (Same-Bar axis=1 Ranking)."""

from __future__ import annotations

import pandas as pd


def generate_portfolio_weights(
    panel: dict[str, pd.DataFrame],
    params: dict | None = None,
) -> pd.DataFrame:
    """Long top cross-sectional momentum quantile at each bar t (axis=1 causal ranking)."""
    cfg = params or {}
    lookback = int(cfg.get("lookback", 20))
    top_pct = float(cfg.get("top_pct", 0.70))

    closes = pd.DataFrame({aid: df["close"] for aid, df in panel.items()}).sort_index()
    trailing_rets = closes.pct_change(periods=lookback)

    # Cross-sectional rank across assets at the exact same bar t (axis=1)
    cs_ranks = trailing_rets.rank(axis=1, pct=True)
    longs = (cs_ranks >= top_pct).astype(float)

    # Cross-sectional demeaned scaling (axis=1)
    row_sums = longs.sum(axis=1).replace(0.0, 1.0)
    weights = longs.div(row_sums, axis=0)
    return weights.fillna(0.0).clip(-1.0, 1.0)
