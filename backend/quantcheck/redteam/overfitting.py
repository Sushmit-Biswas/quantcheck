"""CSCV / CPCV Probability of Backtest Overfitting (PBO) estimator (Bailey et al. 2017)."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy import stats

from quantcheck.redteam.wfo import CPCVSplitter


def _compute_segment_scores(
    mat: np.ndarray,
    indices: np.ndarray,
    metric: Literal["sharpe", "mean"],
) -> np.ndarray:
    sub = mat[indices, :]
    means = np.mean(sub, axis=0)
    if metric == "mean":
        return means
    if sub.shape[0] < 2:
        return means
    stds = np.std(sub, axis=0, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sr = np.where(stds > 1e-12, means / stds, np.where(np.abs(means) <= 1e-12, 0.0, np.sign(means) * -1e6))
    return np.where(np.isfinite(sr), sr, 0.0)


def compute_pbo(
    trial_returns: np.ndarray | pd.DataFrame,
    n_blocks: int = 6,
    n_test_blocks: int = 2,
    embargo_pct: float = 0.0,
    horizon: int = 0,
    metric: Literal["sharpe", "mean"] = "sharpe",
    eps: float = 1e-6,
) -> dict[str, Any]:
    """Compute Probability of Backtest Overfitting (PBO) across M trial return series.

    Partitions T observations into N contiguous blocks and evaluates all C(N, k)
    CPCV splits (default N=6, k=2 => 15 splits).
    """
    mat = np.asarray(trial_returns, dtype=np.float64)
    if mat.ndim != 2:
        raise ValueError("trial_returns must be a 2D array of shape (T, M).")
    t_len, n_trials = mat.shape
    if n_trials < 2:
        raise ValueError("compute_pbo requires at least M >= 2 trial return series.")
    if t_len < n_blocks * 2:
        raise ValueError(f"Insufficient observations T={t_len} for n_blocks={n_blocks}.")

    mat = np.where(np.isfinite(mat), mat, 0.0)
    splitter = CPCVSplitter(
        n_blocks=n_blocks,
        n_test_blocks=n_test_blocks,
        embargo_pct=embargo_pct,
        horizon=horizon,
    )
    splits = splitter.split_with_diagnostics(mat)

    logits: list[float] = []
    omegas: list[float] = []
    rank_corrs: list[float] = []

    for sp in splits:
        if len(sp.train_indices) < 2 or len(sp.test_indices) < 2:
            continue
        is_scores = _compute_segment_scores(mat, sp.train_indices, metric=metric)
        oos_scores = _compute_segment_scores(mat, sp.test_indices, metric=metric)

        best_is_idx = int(np.argmax(is_scores))
        oos_ranks = stats.rankdata(oos_scores, method="average")
        omega_raw = float(oos_ranks[best_is_idx]) / float(n_trials + 1)
        omega = min(1.0 - eps, max(eps, omega_raw))
        lam = float(math.log(omega / (1.0 - omega)))

        omegas.append(omega)
        logits.append(lam)

        if np.std(is_scores) > 1e-12 and np.std(oos_scores) > 1e-12:
            corr, _ = stats.spearmanr(is_scores, oos_scores)
            if math.isfinite(float(corr)):
                rank_corrs.append(float(corr))

    if not logits:
        return {
            "pbo": None,
            "n_splits": 0,
            "n_trials": int(n_trials),
            "logits": [],
            "omegas": [],
            "is_oos_rank_corr": None,
            "findings": [],
        }

    pbo = float(np.mean([1.0 if lam < 0.0 else 0.0 for lam in logits]))
    mean_corr = float(np.mean(rank_corrs)) if rank_corrs else None

    findings: list[dict[str, Any]] = []
    if pbo > 0.50:
        findings.append(
            {
                "category": "OVERFITTING",
                "rule_id": "CPCV_HIGH_PBO",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"pbo={pbo:.3f}, n_splits={len(logits)}, n_trials={n_trials}",
                "message": (
                    f"Probability of Backtest Overfitting is {pbo:.1%} (> 50% threshold across "
                    f"{len(logits)} CPCV splits), indicating IS-selected trial underperforms OOS."
                ),
                "remediation": "Reduce parameter grid dimensionality and enforce out-of-sample stability constraints.",
            }
        )

    return {
        "pbo": pbo,
        "n_splits": len(logits),
        "n_trials": int(n_trials),
        "logits": logits,
        "omegas": omegas,
        "is_oos_rank_corr": mean_corr,
        "findings": findings,
    }
