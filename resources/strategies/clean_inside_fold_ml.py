"""Clean Strategy 6: Supervised Ridge Model Fitted Strictly Inside Walk-Forward Folds."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """Predict next-bar direction using strictly expanding inside-fold StandardScaler + Ridge."""
    cfg = params or {}
    min_train = int(cfg.get("min_train", 80))
    refit_step = int(cfg.get("refit_step", 40))

    ret_1 = df["close"].pct_change(1).fillna(0.0)
    ret_5 = df["close"].pct_change(5).fillna(0.0)
    ret_20 = df["close"].pct_change(20).fillna(0.0)
    vol_10 = ret_1.rolling(10, min_periods=2).std().fillna(0.0)

    X = pd.DataFrame(
        {
            "ret_1": ret_1,
            "ret_5": ret_5,
            "ret_20": ret_20,
            "vol_10": vol_10,
        },
        index=df.index,
    )

    # Label-only forward return (never enters X or signal directly)
    y = df["close"].pct_change(1).shift(-1).fillna(0.0)

    n = len(df)
    preds = np.zeros(n, dtype=np.float64)
    if n <= min_train + 5:
        return pd.Series(preds, index=df.index, dtype=float)

    scaler = StandardScaler()
    model = Ridge(alpha=10.0)

    for split_idx in range(min_train, n, refit_step):
        # Strictly exclude the last training bar (split_idx - 1) whose label y[split_idx - 1]
        # depends on close[split_idx], ensuring zero label-horizon overlap with test [split_idx:].
        train_end = split_idx - 1
        X_train = X.iloc[:train_end]
        y_train = y.iloc[:train_end]
        if len(X_train) < 10:
            continue

        X_tr_scaled = scaler.fit_transform(X_train)
        model.fit(X_tr_scaled, y_train)

        test_end = min(n, split_idx + refit_step)
        X_test = X.iloc[split_idx:test_end]
        X_te_scaled = scaler.transform(X_test)
        y_hat = model.predict(X_te_scaled)
        preds[split_idx:test_end] = np.where(y_hat > 0.0, 1.0, 0.0)

    return pd.Series(preds, index=df.index, dtype=float).fillna(0.0)
