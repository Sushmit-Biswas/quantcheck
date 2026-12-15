"""Clean Strategy 3: Volatility-Scaled EMA Trend Following."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Causal EMA trend direction scaled inversely by trailing realized volatility."""
    cfg = params or {}
    fast_span = int(cfg.get("fast_span", 12))
    slow_span = int(cfg.get("slow_span", 48))
    vol_window = int(cfg.get("vol_window", 20))
    target_daily_vol = float(cfg.get("target_daily_vol", 0.01))

    ema_fast = df["close"].ewm(span=fast_span, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow_span, adjust=False).mean()
    trend_dir = np.where(ema_fast > ema_slow, 1.0, 0.0)

    daily_ret = df["close"].pct_change()
    realized_vol = daily_ret.rolling(window=vol_window, min_periods=vol_window).std().clip(lower=1e-4)
    vol_scale = (target_daily_vol / realized_vol).clip(lower=0.0, upper=1.0)

    weights = pd.Series(trend_dir, index=df.index, dtype=float) * vol_scale
    return weights.fillna(0.0).clip(-1.0, 1.0)
