"""Probabilistic Sharpe Ratio (PSR) and Deflated Sharpe Ratio (DSR) (Bailey & López de Prado 2012, 2014)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

EULER_MASCHERONI = 0.5772156649015329


def _safe_float(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def compute_effective_trials(trial_returns: np.ndarray | pd.DataFrame) -> float | None:
    """Compute effective number of independent trials N_eff = (sum lambda_i)^2 / sum(lambda_i^2)."""
    mat = np.asarray(trial_returns, dtype=np.float64)
    if mat.ndim != 2 or mat.shape[1] < 2 or mat.shape[0] < 3:
        return None
    mat = np.where(np.isfinite(mat), mat, 0.0)
    stds = np.std(mat, axis=0, ddof=1)
    active = stds > 1e-12
    n_active = int(np.sum(active))
    if n_active < 2:
        return float(max(1, n_active))

    sub = mat[:, active]
    corr = np.corrcoef(sub, rowvar=False)
    corr = np.where(np.isfinite(corr), corr, 0.0)
    np.fill_diagonal(corr, 1.0)
    eigvals = np.linalg.eigvalsh(corr)
    eigvals = np.maximum(eigvals, 0.0)
    sum_l = float(np.sum(eigvals))
    sum_l2 = float(np.sum(eigvals**2))
    if sum_l2 <= 1e-15 or sum_l <= 0.0:
        return float(n_active)
    n_eff = (sum_l**2) / sum_l2
    return float(min(float(mat.shape[1]), max(1.0, n_eff)))


def expected_max_sharpe(
    n_trials: float,
    trial_variance: float,
) -> float:
    """Compute EVT expected maximum periodic Sharpe ratio SR* across N trials."""
    if n_trials <= 1.0 or trial_variance <= 0.0 or not math.isfinite(trial_variance):
        return 0.0
    n_eff = float(n_trials)
    z1 = float(stats.norm.ppf(1.0 - 1.0 / n_eff))
    z2 = float(stats.norm.ppf(1.0 - 1.0 / (n_eff * math.e)))
    sr_star = math.sqrt(trial_variance) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)
    return float(sr_star) if math.isfinite(sr_star) else 0.0


def probabilistic_sharpe_ratio(
    returns: pd.Series | np.ndarray,
    benchmark_sr: float = 0.0,
    risk_free_rate: float = 0.0,
    annualization_factor: int = 252,
    benchmark_is_annualized: bool = False,
) -> dict[str, Any]:
    """Compute Probabilistic Sharpe Ratio (PSR) strictly in periodic Sharpe units."""
    r = np.asarray(returns, dtype=np.float64)
    r = r[np.isfinite(r)]
    t_len = int(len(r))
    ann = int(annualization_factor)

    if t_len < 4:
        return {
            "psr": None,
            "z_score": None,
            "sr_periodic": None,
            "sr_annualized": None,
            "skewness": None,
            "pearson_kurtosis": None,
            "n_bars": t_len,
        }

    rf_periodic = float((1.0 + float(risk_free_rate)) ** (1.0 / float(ann)) - 1.0)
    excess = r - rf_periodic
    std_d = float(np.std(excess, ddof=1))
    if std_d <= 1e-15 or not math.isfinite(std_d):
        return {
            "psr": None,
            "z_score": None,
            "sr_periodic": None,
            "sr_annualized": None,
            "skewness": None,
            "pearson_kurtosis": None,
            "n_bars": t_len,
        }

    mean_d = float(np.mean(excess))
    sr_periodic = float(mean_d / std_d)
    sr_ann = float(sr_periodic * math.sqrt(ann))

    gamma3 = float(stats.skew(excess, bias=False))
    gamma4 = float(stats.kurtosis(excess, fisher=False, bias=False))
    if not math.isfinite(gamma3):
        gamma3 = 0.0
    if not math.isfinite(gamma4) or gamma4 < 1.0:
        gamma4 = max(1.0, float(stats.kurtosis(excess, fisher=False, bias=True)))

    sr0_periodic = (
        float(benchmark_sr) / math.sqrt(ann) if benchmark_is_annualized else float(benchmark_sr)
    )
    denom_sq = max(
        1.0 - gamma3 * sr_periodic + ((gamma4 - 1.0) / 4.0) * (sr_periodic**2),
        1e-12,
    )
    denom = math.sqrt(denom_sq)
    z_score = float(((sr_periodic - sr0_periodic) * math.sqrt(t_len - 1)) / denom)
    psr = float(stats.norm.cdf(z_score))

    return {
        "psr": _safe_float(psr),
        "z_score": _safe_float(z_score),
        "sr_periodic": _safe_float(sr_periodic),
        "sr_annualized": _safe_float(sr_ann),
        "skewness": _safe_float(gamma3),
        "pearson_kurtosis": _safe_float(gamma4),
        "n_bars": t_len,
    }


def deflated_sharpe_ratio(
    returns: pd.Series | np.ndarray,
    n_trials: int = 1,
    trial_sharpes: list[float] | np.ndarray | None = None,
    trial_returns: np.ndarray | pd.DataFrame | None = None,
    annualization_factor: int = 252,
    risk_free_rate: float = 0.0,
    trial_sharpes_are_annualized: bool = False,
    use_effective_trials: bool = False,
) -> dict[str, Any]:
    """Compute Deflated Sharpe Ratio (DSR) and return dsr_summary + findings."""
    ann = int(annualization_factor)
    n_trials_int = max(1, int(n_trials))
    psr0 = probabilistic_sharpe_ratio(
        returns=returns,
        benchmark_sr=0.0,
        risk_free_rate=risk_free_rate,
        annualization_factor=ann,
    )

    n_eff = compute_effective_trials(trial_returns) if trial_returns is not None else None

    if psr0["sr_periodic"] is None or psr0["n_bars"] < 4:
        return {
            "dsr_summary": {
                "sr_periodic": None,
                "sr_annualized": None,
                "psr_zero": None,
                "sr_star_periodic": None,
                "sr_star_annualized": None,
                "dsr": None,
                "n_trials": n_trials_int,
                "n_eff": n_eff,
                "skewness": None,
                "pearson_kurtosis": None,
                "verdict": "INSUFFICIENT_DATA",
            },
            "findings": [
                {
                    "category": "DSR",
                    "rule_id": "DSR_INSUFFICIENT_DATA",
                    "severity": "MEDIUM",
                    "line": None,
                    "col": None,
                    "snippet": f"n_bars={psr0['n_bars']}",
                    "message": "Insufficient return observations or zero volatility to compute Deflated Sharpe Ratio.",
                    "remediation": "Provide at least 30 non-degenerate return observations.",
                }
            ],
        }

    t_len = int(psr0["n_bars"])
    sr_periodic = float(psr0["sr_periodic"])
    gamma3 = float(psr0["skewness"])
    gamma4 = float(psr0["pearson_kurtosis"])

    eff_n_for_evt: float = float(n_trials_int)
    if use_effective_trials and n_eff is not None and n_eff >= 1.0:
        eff_n_for_evt = n_eff

    if eff_n_for_evt <= 1.0:
        sr_star_periodic = 0.0
    else:
        v_trials: float | None = None
        if trial_sharpes is not None and len(trial_sharpes) >= 2:
            ts_arr = np.asarray(trial_sharpes, dtype=np.float64)
            ts_arr = ts_arr[np.isfinite(ts_arr)]
            if trial_sharpes_are_annualized:
                ts_arr = ts_arr / math.sqrt(ann)
            if len(ts_arr) >= 2:
                v_cand = float(np.var(ts_arr, ddof=1))
                if v_cand > 1e-15 and math.isfinite(v_cand):
                    v_trials = v_cand
        if v_trials is None:
            v_trials = 1.0 / float(t_len - 1)
        sr_star_periodic = expected_max_sharpe(eff_n_for_evt, v_trials)

    denom_sq = max(
        1.0 - gamma3 * sr_periodic + ((gamma4 - 1.0) / 4.0) * (sr_periodic**2),
        1e-12,
    )
    denom = math.sqrt(denom_sq)
    z_dsr = ((sr_periodic - sr_star_periodic) * math.sqrt(t_len - 1)) / denom
    dsr_val = float(stats.norm.cdf(z_dsr))
    dsr_safe = _safe_float(dsr_val)
    sr_star_ann = float(sr_star_periodic * math.sqrt(ann))

    if dsr_safe is None:
        verdict = "INSUFFICIENT_DATA"
    elif dsr_safe >= 0.95:
        verdict = "PASS"
    elif dsr_safe >= 0.80:
        verdict = "BORDERLINE"
    else:
        verdict = "FAIL"

    findings: list[dict[str, Any]] = []
    if verdict == "FAIL":
        findings.append(
            {
                "category": "DSR",
                "rule_id": "DSR_FAILED",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"dsr={dsr_safe:.4f}, n_trials={n_trials_int}, sr_ann={psr0['sr_annualized']:.3f}",
                "message": (
                    f"Deflated Sharpe Ratio ({dsr_safe:.3f} < 0.80) fails multiple-testing and "
                    f"non-normality adjustment across N={n_trials_int} trial(s)."
                ),
                "remediation": "Reduce trial multiplicity, lengthen history, or improve out-of-sample risk-adjusted alpha.",
            }
        )
    elif verdict == "BORDERLINE":
        findings.append(
            {
                "category": "DSR",
                "rule_id": "DSR_BORDERLINE",
                "severity": "MEDIUM",
                "line": None,
                "col": None,
                "snippet": f"dsr={dsr_safe:.4f}, n_trials={n_trials_int}",
                "message": (
                    f"Deflated Sharpe Ratio ({dsr_safe:.3f}) is borderline [0.80, 0.95) and below "
                    "the 0.95 institutional false-discovery threshold."
                ),
                "remediation": "Validate on additional out-of-sample regimes before live allocation.",
            }
        )

    return {
        "dsr_summary": {
            "sr_periodic": psr0["sr_periodic"],
            "sr_annualized": psr0["sr_annualized"],
            "psr_zero": psr0["psr"],
            "sr_star_periodic": _safe_float(sr_star_periodic),
            "sr_star_annualized": _safe_float(sr_star_ann),
            "dsr": dsr_safe,
            "n_trials": n_trials_int,
            "n_eff": _safe_float(n_eff),
            "skewness": psr0["skewness"],
            "pearson_kurtosis": psr0["pearson_kurtosis"],
            "verdict": verdict,
        },
        "findings": findings,
    }
