"""Leaky Strategy 5: Backward Fill (.bfill()) and Global Full-Series Z-Score."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Combines .bfill() with full-series mean/std normalization."""
    px = df["close"].where(df["volume"] > 0).bfill()
    z_global = (px - px.mean()) / px.std()
    signal = (z_global > 0.5).astype(float)
    return signal.fillna(0.0)
