"""Flawed Strategy 5: Illiquid Small-Cap / Altcoin Concentrator (triggers liquidity & capacity failures)."""

from __future__ import annotations

import pandas as pd


def generate_portfolio_weights(
    panel: dict[str, pd.DataFrame],
    params: dict | None = None,
) -> pd.DataFrame:
    """Allocates aggressively into the lowest-ADV assets at every bar (triggers participation caps & halts)."""
    adv_df = pd.DataFrame({aid: df["adv"] for aid, df in panel.items()}).sort_index()
    close_df = pd.DataFrame({aid: df["close"] for aid, df in panel.items()}).sort_index()

    # Rank inversely by ADV at same bar t (axis=1): lowest ADV receives highest weight
    inv_adv_rank = (-adv_df).rank(axis=1, pct=True)
    raw_alloc = (inv_adv_rank >= 0.70).astype(float)

    # Toggle exposure slightly on short 2-bar reversal to force repeated illiquid rebalancing
    rev_2 = close_df.pct_change(2).fillna(0.0)
    sign_mod = rev_2.apply(lambda col: col.map(lambda x: 1.0 if x <= 0.0 else 0.4))
    weighted = raw_alloc * sign_mod

    row_sums = weighted.sum(axis=1).replace(0.0, 1.0)
    weights = weighted.div(row_sums, axis=0)
    return weights.fillna(0.0).clip(-1.0, 1.0)
