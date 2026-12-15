"""Flawed Strategy 3: Overfit Short-Window Grid Oscillator (degrades OOS in WFO/CPCV)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Hyper-sensitive short-horizon oscillator tuned across a large parameter grid."""
    cfg = params or {}
    fast = int(cfg.get("fast", 3))
    slow = int(cfg.get("slow", 7))
    band = float(cfg.get("band", 0.004))

    ema_f = df["close"].ewm(span=fast, adjust=False).mean()
    ema_s = df["close"].ewm(span=slow, adjust=False).mean()
    spread = (ema_f / ema_s.replace(0.0, np.nan)) - 1.0

    sig = np.where(spread > band, 1.0, np.where(spread < -band, -1.0, 0.0))
    return pd.Series(sig, index=df.index, dtype=float).fillna(0.0)
