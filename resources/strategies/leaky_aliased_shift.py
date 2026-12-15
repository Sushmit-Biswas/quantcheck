"""Leaky Strategy 2: Constant-Aliased Negative Shift Lookahead."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Aliased negative shift k = -1 propagated via taint tracking."""
    k = -1
    future_px = df["close"].shift(k)
    fwd_move = future_px / df["close"] - 1.0
    signal = (fwd_move > 0.002).astype(float)
    return signal.fillna(0.0)
