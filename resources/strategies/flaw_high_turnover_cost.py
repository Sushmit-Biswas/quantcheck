"""Flawed Strategy 2: High-Turnover Noise Chaser (erased by execution delay & 4-part costs)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Flips between +1.0 and -1.0 on 1-bar return noise; collapses under realistic delay & costs."""
    r1 = df["close"].pct_change(1)
    sig = np.where(r1 > 0.0, 1.0, np.where(r1 < 0.0, -1.0, 0.0))
    return pd.Series(sig, index=df.index, dtype=float).fillna(0.0)
