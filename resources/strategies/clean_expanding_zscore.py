"""Clean Strategy 4: Causal Expanding Z-Score Trend Filter."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Compute strictly causal expanding-window z-score of log price."""
    cfg = params or {}
    min_periods = int(cfg.get("min_periods", 30))
    threshold = float(cfg.get("threshold", 0.25))

    close = df["close"]
    exp_mean = close.expanding(min_periods=min_periods).mean()
    exp_std = close.expanding(min_periods=min_periods).std().clip(lower=1e-8)
    z = (close - exp_mean) / exp_std

    signal = (z > threshold).astype(float)
    return signal.fillna(0.0)
