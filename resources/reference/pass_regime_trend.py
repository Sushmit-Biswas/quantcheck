"""Reference PASS Strategy: Causal Regime-Following Dual-SMA Trend Filter.

Goes long (1.0) only when the fast causal simple moving average exceeds the slow
causal simple moving average, otherwise holds cash (0.0). Designed as a clean,
low-turnover, survivorship-safe reference strategy audited against
`resources/reference/pass_regime_dataset`.
"""

from __future__ import annotations

import pandas as pd


def generate_signals(df: pd.DataFrame, params: dict[str, int] | None = None) -> pd.Series:
    """Emit strictly causal binary trend signals (1.0 long, 0.0 cash)."""
    cfg = params or {}
    fast = int(cfg.get("fast", 10))
    slow = int(cfg.get("slow", 40))

    close = df["close"]
    sma_fast = close.rolling(window=fast, min_periods=fast).mean()
    sma_slow = close.rolling(window=slow, min_periods=slow).mean()

    signal = (sma_fast > sma_slow).astype(float)
    return signal.fillna(0.0)
