"""Performance and risk metrics with strict JSON-safe numerical guards."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


def _safe_float(val: float | None) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def compute_equity_and_drawdown(
    returns: np.ndarray | pd.Series,
    initial_capital: float = 100_000.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute equity curve E_t = E_0 * prod(1 + r_i) and underwater drawdown series D_t <= 0."""
    r = np.asarray(returns, dtype=np.float64)
    r = np.where(np.isfinite(r), r, 0.0)
    # Clamp returns below -1.0 to -1.0 (total equity ruin)
    r_clamped = np.maximum(r, -1.0)
    equity = float(initial_capital) * np.cumprod(1.0 + r_clamped)
    # Handle any numerical underflow after ruin
    ruin_idx = np.where(equity <= 0.0)[0]
    if len(ruin_idx) > 0:
        first_ruin = int(ruin_idx[0])
        equity[first_ruin:] = 0.0

    # High-water mark starts at max(initial_capital, equity[0]) so day-0 loss is reflected cleanly
    peaks = np.maximum.accumulate(np.maximum(float(initial_capital), equity))
    drawdown = np.where(peaks > 0.0, (equity - peaks) / peaks, 0.0)
    drawdown = np.minimum(drawdown, 0.0)
    return equity, drawdown


def _compute_max_drawdown_duration(
    equity: np.ndarray,
    initial_capital: float,
) -> tuple[int, bool]:
    """Compute longest underwater duration in bars and whether final drawdown is unrecovered."""
    if len(equity) == 0:
        return 0, False

    hwm = float(initial_capital)
    current_duration = 0
    max_duration = 0
    in_drawdown = False

    for val in equity:
        if val > hwm:
            hwm = float(val)
            current_duration = 0
            in_drawdown = False
        elif val < hwm:
            in_drawdown = True
            current_duration += 1
            if current_duration > max_duration:
                max_duration = current_duration
        else:
            # Exactly equals previous HWM -> recovered
            current_duration = 0
            in_drawdown = False

    return int(max_duration), bool(in_drawdown)


def compute_lo_sharpe(
    excess_returns: np.ndarray,
    annualization_factor: int,
    naive_sharpe: float | None,
) -> tuple[float | None, bool]:
    """Compute Lo (2002) autocorrelation-adjusted Sharpe ratio with Newey-West/Bartlett weights.

    SPEC.md §2.2 line 194:
        L = min(q - 1, floor(2 * T^(1/3)), T - 2)
        radicand = max(1 + 2 * sum_{k=1}^L (1 - k/(L+1)) * rho_k, 1e-12)
        eta(q, L) = sqrt(q / radicand)
        SR_Lo = eta(q, L) * SR_period
    """
    t_len = len(excess_returns)
    if t_len < 10 or naive_sharpe is None:
        return None, False

    std_d = float(np.std(excess_returns, ddof=1))
    if std_d <= 0.0 or not math.isfinite(std_d):
        return None, False

    mean_d = float(np.mean(excess_returns))
    sr_period = mean_d / std_d

    q = int(annualization_factor)
    lag_limit = min(q - 1, int(math.floor(2.0 * (t_len ** (1.0 / 3.0)))), t_len - 2)

    if lag_limit < 1:
        sr_lo = float(math.sqrt(q) * sr_period)
    else:
        weighted_rho_sum = 0.0
        for k in range(1, lag_limit + 1):
            x = excess_returns[k:]
            y = excess_returns[:-k]
            sx = float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
            sy = float(np.std(y, ddof=1)) if len(y) > 1 else 0.0
            if sx <= 1e-15 or sy <= 1e-15:
                rho_k = 0.0
            else:
                corr = float(np.corrcoef(x, y)[0, 1])
                rho_k = corr if math.isfinite(corr) else 0.0
            weight = 1.0 - (k / (lag_limit + 1.0))
            weighted_rho_sum += weight * rho_k

        radicand = max(1.0 + 2.0 * weighted_rho_sum, 1e-12)
        eta = math.sqrt(q / radicand)
        sr_lo = float(eta * sr_period)

    sr_lo_safe = _safe_float(sr_lo)
    if sr_lo_safe is None:
        return None, False

    rel_diff = abs(naive_sharpe - sr_lo_safe) / max(abs(naive_sharpe), 1e-9)
    inflated = bool(rel_diff > 0.15)
    return sr_lo_safe, inflated


def compute_metrics(
    returns: pd.Series | np.ndarray,
    annualization_factor: int = 252,
    risk_free_rate: float = 0.0,
    turnover_series: pd.Series | np.ndarray | None = None,
    initial_capital: float = 100_000.0,
    mar: float = 0.0,
) -> dict[str, Any]:
    """Compute JSON-safe MetricsSummary matching SPEC.md §2.3."""
    r = np.asarray(returns, dtype=np.float64)
    r = np.where(np.isfinite(r), r, 0.0)
    t_len = int(len(r))
    ann = int(annualization_factor)
    low_sample_size = bool(t_len < 30)

    if t_len == 0:
        return {
            "total_return": 0.0,
            "cagr": 0.0,
            "sharpe": None,
            "sharpe_lo": None,
            "sortino": None,
            "max_drawdown": 0.0,
            "max_drawdown_abs": 0.0,
            "max_drawdown_duration_bars": 0,
            "drawdown_unrecovered": False,
            "ulcer_index": 0.0,
            "calmar": None,
            "turnover_one_way_daily": 0.0,
            "turnover_one_way_annual": 0.0,
            "skewness": None,
            "pearson_kurtosis": None,
            "n_bars": 0,
            "ruin": False,
            "zero_volatility": True,
            "no_downside_observations": True,
            "zero_drawdown": True,
            "low_sample_size": True,
            "autocorrelation_inflation_flag": False,
        }

    equity, drawdown = compute_equity_and_drawdown(r, initial_capital=initial_capital)
    end_equity = float(equity[-1])
    e0 = float(initial_capital)

    ruin = bool(end_equity <= 0.0)
    if ruin:
        total_return = -1.0
        cagr = -1.0
    else:
        total_return = float((end_equity / e0) - 1.0)
        tau_years = t_len / float(ann)
        if tau_years > 0.0:
            cagr_raw = (end_equity / e0) ** (1.0 / tau_years) - 1.0
            cagr = float(cagr_raw) if math.isfinite(cagr_raw) else 0.0
        else:
            cagr = 0.0

    # Periodic risk-free rate r_f = (1 + R_f)^(1/A) - 1
    rf_periodic = float((1.0 + float(risk_free_rate)) ** (1.0 / float(ann)) - 1.0)
    excess = r - rf_periodic

    # Annualized Sharpe (ddof=1)
    zero_volatility = False
    if t_len < 2:
        sharpe: float | None = None
        zero_volatility = True
    else:
        mean_d = float(np.mean(excess))
        std_d = float(np.std(excess, ddof=1))
        if std_d <= 1e-15 or not math.isfinite(std_d):
            zero_volatility = True
            sharpe = 0.0 if abs(mean_d) <= 1e-15 else None
        else:
            sharpe = _safe_float(math.sqrt(ann) * (mean_d / std_d))

    # Lo (2002) autocorrelation-adjusted Sharpe
    sharpe_lo, autocorr_flag = compute_lo_sharpe(excess, ann, sharpe)

    # Sortino with full-T downside deviation below MAR
    mar_periodic = float(mar)
    downside_diff = np.minimum(0.0, r - mar_periodic)
    sigma_down = float(math.sqrt(np.mean(downside_diff**2)))
    if sigma_down <= 1e-15 or not math.isfinite(sigma_down):
        sortino: float | None = None
        no_downside_observations = True
    else:
        no_downside_observations = False
        mean_excess_mar = float(np.mean(r) - mar_periodic)
        sortino = _safe_float(math.sqrt(ann) * (mean_excess_mar / sigma_down))

    # Drawdowns & Ulcer Index
    max_drawdown = float(np.min(drawdown))
    max_drawdown = min(0.0, max_drawdown)
    max_drawdown_abs = float(abs(max_drawdown))
    zero_drawdown = bool(max_drawdown_abs <= 1e-15)
    mdd_duration, dd_unrecovered = _compute_max_drawdown_duration(equity, initial_capital=e0)
    ulcer_index = float(math.sqrt(np.mean(drawdown**2)))

    # Calmar ratio
    if zero_drawdown:
        calmar: float | None = None
    else:
        calmar = _safe_float(cagr / max_drawdown_abs)

    # Turnover (one-way)
    if turnover_series is None:
        turnover_daily = 0.0
    else:
        t_arr = np.asarray(turnover_series, dtype=np.float64)
        t_arr = np.where(np.isfinite(t_arr), t_arr, 0.0)
        turnover_daily = float(np.mean(t_arr)) if len(t_arr) > 0 else 0.0
    turnover_annual = float(turnover_daily * ann)

    # Higher moments: sample skewness & Pearson kurtosis (fisher=False)
    if t_len < 3 or zero_volatility or float(np.std(r, ddof=1)) <= 1e-15:
        skewness: float | None = None
        pearson_kurtosis: float | None = None
    else:
        skew_val = float(stats.skew(r, bias=False))
        skewness = _safe_float(skew_val)
        if t_len >= 4:
            kurt_val = float(stats.kurtosis(r, fisher=False, bias=False))
        else:
            kurt_val = float(stats.kurtosis(r, fisher=False, bias=True))
        pearson_kurtosis = _safe_float(kurt_val)

    return {
        "total_return": float(total_return),
        "cagr": float(cagr),
        "sharpe": sharpe,
        "sharpe_lo": sharpe_lo,
        "sortino": sortino,
        "max_drawdown": float(max_drawdown),
        "max_drawdown_abs": float(max_drawdown_abs),
        "max_drawdown_duration_bars": int(mdd_duration),
        "drawdown_unrecovered": bool(dd_unrecovered),
        "ulcer_index": float(ulcer_index),
        "calmar": calmar,
        "turnover_one_way_daily": float(turnover_daily),
        "turnover_one_way_annual": float(turnover_annual),
        "skewness": skewness,
        "pearson_kurtosis": pearson_kurtosis,
        "n_bars": int(t_len),
        "ruin": bool(ruin),
        "zero_volatility": bool(zero_volatility),
        "no_downside_observations": bool(no_downside_observations),
        "zero_drawdown": bool(zero_drawdown),
        "low_sample_size": bool(low_sample_size),
        "autocorrelation_inflation_flag": bool(autocorr_flag),
    }
