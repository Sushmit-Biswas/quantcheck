"""Leaky Strategy 6: Pre-Split StandardScaler Fit Leakage."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler


def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    """INTENTIONAL BUG: Fits StandardScaler on entire dataset X prior to train_test_split."""
    ret_1 = df["close"].pct_change(1).fillna(0.0)
    ret_5 = df["close"].pct_change(5).fillna(0.0)
    ret_10 = df["close"].pct_change(10).fillna(0.0)
    X = pd.DataFrame({"r1": ret_1, "r5": ret_5, "r10": ret_10}, index=df.index)
    y = (df["close"].pct_change(1).shift(-1).fillna(0.0) > 0.0).astype(int)

    # BUG: Pre-split scaler fit leaks future test mean & variance into train and test features
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    X_train, X_test, y_train, y_test = train_test_split(
        X_scaled, y, test_size=0.3, shuffle=False
    )
    clf = LogisticRegression(max_iter=200)
    clf.fit(X_train, y_train)
    probs = clf.predict_proba(X_scaled)[:, 1]
    sig = np.where(probs > 0.52, 1.0, 0.0)
    return pd.Series(sig, index=df.index, dtype=float)
