"""Leaky Strategy 1: Direct Negative Shift Lookahead (.shift(-1))."""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Peeks at next bar close via .shift(-1)."""
    future_close = df["close"].shift(-1)
    signal = (future_close > df["close"]).astype(float)
    return signal.fillna(0.0)
