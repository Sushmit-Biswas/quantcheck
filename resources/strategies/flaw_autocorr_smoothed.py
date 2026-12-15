"""Flawed Strategy 6: Smoothed Slow-Rebalance Carry/Trend (autocorrelation & multi-bar lag sensitivity)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Applies heavy exponential smoothing to trend/vol signals, creating persistent serial exposure."""
    cfg = params or {}
    span = int(cfg.get("span", 45))
    vol_span = int(cfg.get("vol_span", 30))

    r1 = df["close"].pct_change(1).fillna(0.0)
    smoothed_mom = r1.ewm(span=span, adjust=False).mean()
    smoothed_vol = r1.abs().ewm(span=vol_span, adjust=False).mean().clip(lower=1e-4)
    ratio = (smoothed_mom / smoothed_vol).ewm(span=15, adjust=False).mean()

    sig = np.clip(ratio * 4.0, -0.5, 1.0)
    return pd.Series(sig, index=df.index, dtype=float).fillna(0.0)
