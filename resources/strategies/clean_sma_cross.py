"""Clean Strategy 1: Causal Dual SMA Crossover."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Long (+1) when fast trailing SMA exceeds slow trailing SMA, else flat (0)."""
    cfg = params or {}
    fast = int(cfg.get("fast", 10))
    slow = int(cfg.get("slow", 40))

    sma_fast = df["close"].rolling(window=fast, min_periods=fast).mean()
    sma_slow = df["close"].rolling(window=slow, min_periods=slow).mean()
    signal = (sma_fast > sma_slow).astype(float)
    return signal.fillna(0.0)
