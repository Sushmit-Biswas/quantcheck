"""Leaky Strategy 3: Future .iloc[i + 1] Indexing Inside Bar Loop."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Direct future subscript df['close'].iloc[i + 1] inside bar loop."""
    n = len(df)
    sig = np.zeros(n, dtype=float)
    closes = df["close"]
    for i in range(n - 1):
        if closes.iloc[i + 1] > closes.iloc[i]:
            sig[i] = 1.0
    return pd.Series(sig, index=df.index, dtype=float)
