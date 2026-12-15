"""Leaky Strategy 4: Centered Rolling Window (center=True)."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Centered rolling window reads [t+1..t+k] future bars."""
    cfg = params or {}
    window = int(cfg.get("window", 21))
    use_center = True
    centered_ma = df["close"].rolling(window=window, min_periods=1, center=use_center).mean()
    signal = (df["close"] < centered_ma).astype(float)
    return signal.fillna(0.0)
