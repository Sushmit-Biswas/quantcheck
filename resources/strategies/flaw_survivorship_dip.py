"""Flawed Strategy 1: Survivorship-Sensitive Dip Buyer (buys pre-bankruptcy crashes)."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Buys sharp 10-bar drawdowns; looks profitable on survivors, crashes on delistings."""
    cfg = params or {}
    lookback = int(cfg.get("lookback", 10))
    drop_thresh = float(cfg.get("drop_thresh", -0.08))

    ret_lb = df["close"] / df["close"].shift(lookback) - 1.0
    signal = (ret_lb < drop_thresh).astype(float)
    return signal.fillna(0.0)
