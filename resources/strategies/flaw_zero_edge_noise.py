"""Flawed Strategy 4: Zero-Edge Deterministic Noise Oscillator (fails MCPT & DSR)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Emits deterministic pseudo-random oscillating weights with zero predictive alpha."""
    cfg = params or {}
    freq = float(cfg.get("freq", 1.73))
    idx = np.arange(len(df), dtype=np.float64)
    raw = np.sin(idx * freq + 0.37)
    sig = np.where(raw > 0.2, 1.0, np.where(raw < -0.2, -0.5, 0.0))
    return pd.Series(sig, index=df.index, dtype=float)
