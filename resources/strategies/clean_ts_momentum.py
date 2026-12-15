"""Clean Strategy 2: Causal Time-Series Momentum."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Sign of trailing lookback return, modulated by trailing volatility filter."""
    cfg = params or {}
    lookback = int(cfg.get("lookback", 60))
    vol_window = int(cfg.get("vol_window", 20))

    trailing_ret = df["close"].pct_change(periods=lookback)
    trailing_vol = df["close"].pct_change().rolling(window=vol_window, min_periods=vol_window).std()

    raw_sig = np.where(
        (trailing_ret > 0.0) & (trailing_vol > 0.0),
        1.0,
        np.where((trailing_ret < -0.02) & (trailing_vol > 0.0), -0.5, 0.0),
    )
    return pd.Series(raw_sig, index=df.index, dtype=float).fillna(0.0)
