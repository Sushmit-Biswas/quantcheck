"""M1 tests for 4-part cost/impact model and JSON-safe performance/risk metrics."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from quantcheck.data import AssetClass
from quantcheck.engine import (
    COST_PRESETS,
    compute_bar_volatility,
    compute_metrics,
    compute_trade_cost,
    resolve_preset,
)


def test_cost_presets_and_resolver() -> None:
    assert set(COST_PRESETS.keys()) == {
        "equities_large_cap",
        "equities_small_cap",
        "crypto_cex_spot",
        "crypto_cex_perp",
    }
    assert resolve_preset(AssetClass.EQUITIES, "auto").name == "equities_large_cap"
    assert resolve_preset(AssetClass.CRYPTO, "auto").name == "crypto_cex_spot"
    assert resolve_preset("equities", "equities_small_cap").rho_max == pytest.approx(0.03)
    with pytest.raises(ValueError, match="Unknown cost preset"):
        resolve_preset("equities", "unknown_preset")


def test_compute_trade_cost_exact_four_components() -> None:
    preset = resolve_preset("crypto", "crypto_cex_spot")
    # Q=10_000, ADV=1_000_000 (1% participation <= 5% cap), spread=10 bps, sigma=0.02
    bd = compute_trade_cost(
        trade_notional=10_000.0,
        adv=1_000_000.0,
        spread_bps=10.0,
        sigma_bar=0.02,
        volume=50_000.0,
        preset=preset,
        cost_multiplier=1.0,
        order_type="market",
    )
    assert bd.warning is None
    assert bd.executed_notional == pytest.approx(10_000.0)
    assert bd.fill_ratio == pytest.approx(1.0)
    # Taker fee = 8 bps = 0.0008 * 10_000 = 8.0
    assert bd.fee_cost == pytest.approx(8.0)
    # Half-spread = 0.5 * 10e-4 * 10_000 = 5.0
    assert bd.spread_cost == pytest.approx(5.0)
    # Slippage = (0.08 * 0.02) * 10_000 = 16.0
    assert bd.slippage_cost == pytest.approx(16.0)
    # Impact = 10_000 * 0.60 * 0.02 * sqrt(10_000 / 1_000_000) = 10_000 * 0.012 * 0.1 = 12.0
    assert bd.impact_cost == pytest.approx(12.0)
    assert bd.total_cost == pytest.approx(41.0)

    # Multiplier 2.0 scales total_cost by 2x
    bd2 = compute_trade_cost(
        trade_notional=10_000.0,
        adv=1_000_000.0,
        spread_bps=10.0,
        sigma_bar=0.02,
        volume=50_000.0,
        preset=preset,
        cost_multiplier=2.0,
        order_type="market",
    )
    assert bd2.total_cost == pytest.approx(82.0)

    # Limit order uses maker fee (2 bps -> 2.0)
    bd_lim = compute_trade_cost(
        trade_notional=10_000.0,
        adv=1_000_000.0,
        spread_bps=10.0,
        sigma_bar=0.02,
        volume=50_000.0,
        preset=preset,
        cost_multiplier=1.0,
        order_type="limit",
    )
    assert bd_lim.fee_cost == pytest.approx(2.0)


def test_zero_liquidity_and_participation_cap_guards() -> None:
    preset = resolve_preset("equities", "equities_large_cap")

    # Zero ADV -> unfillable, no ZeroDivisionError
    bd_zero_adv = compute_trade_cost(
        trade_notional=50_000.0,
        adv=0.0,
        spread_bps=5.0,
        sigma_bar=0.02,
        volume=1000.0,
        preset=preset,
    )
    assert bd_zero_adv.warning == "UNFILLABLE_ZERO_LIQUIDITY"
    assert bd_zero_adv.executed_notional == 0.0
    assert bd_zero_adv.fill_ratio == 0.0
    assert bd_zero_adv.total_cost == 0.0

    # Zero volume -> unfillable
    bd_zero_vol = compute_trade_cost(
        trade_notional=50_000.0,
        adv=1_000_000.0,
        spread_bps=5.0,
        sigma_bar=0.02,
        volume=0.0,
        preset=preset,
    )
    assert bd_zero_vol.warning == "UNFILLABLE_ZERO_LIQUIDITY"
    assert bd_zero_vol.executed_notional == 0.0

    # Participation cap: rho_max = 0.05 * 100_000 = 5_000
    bd_cap = compute_trade_cost(
        trade_notional=25_000.0,
        adv=100_000.0,
        spread_bps=2.0,
        sigma_bar=0.015,
        volume=2000.0,
        preset=preset,
    )
    assert bd_cap.warning == "PARTICIPATION_CAPPED"
    assert bd_cap.executed_notional == pytest.approx(5_000.0)
    assert bd_cap.fill_ratio == pytest.approx(0.2)
    assert math.isfinite(bd_cap.total_cost) and bd_cap.total_cost > 0.0


def test_bar_volatility_warmup_and_causality() -> None:
    rets = np.array([0.01, -0.02, 0.03, -0.01, 0.02, 0.005] + [0.01] * 25, dtype=np.float64)
    vols = compute_bar_volatility(rets, window=20, sigma_floor=1e-4)

    # t=0 and t=1 have fewer than 2 prior returns -> sigma_floor
    assert vols[0] == pytest.approx(1e-4)
    assert vols[1] == pytest.approx(1e-4)
    # t=2 uses prior 2 returns [0.01, -0.02]
    assert vols[2] == pytest.approx(np.std([0.01, -0.02], ddof=1))
    # t=3 uses prior 3 returns [0.01, -0.02, 0.03]
    assert vols[3] == pytest.approx(np.std([0.01, -0.02, 0.03], ddof=1))

    # Strict causality: modifying rets[10:] does not affect vols[:11]
    rets_perturbed = rets.copy()
    rets_perturbed[10:] = -0.50
    vols_perturbed = compute_bar_volatility(rets_perturbed, window=20, sigma_floor=1e-4)
    assert np.allclose(vols[:11], vols_perturbed[:11])


def test_metrics_formulas_and_lo_autocorrelation() -> None:
    # 1. Exact Sortino full-T check & hand-verified moments
    r = np.array([0.02, 0.01, -0.02, 0.03, 0.01], dtype=np.float64)
    m = compute_metrics(r, annualization_factor=252, turnover_series=np.full(5, 0.1))
    expected_down = math.sqrt((0.0**2 + 0.0**2 + (-0.02) ** 2 + 0.0**2 + 0.0**2) / 5.0)
    expected_sortino = math.sqrt(252) * np.mean(r) / expected_down
    assert m["sortino"] == pytest.approx(expected_sortino)
    assert m["low_sample_size"] is True
    assert m["turnover_one_way_daily"] == pytest.approx(0.1)
    assert m["turnover_one_way_annual"] == pytest.approx(25.2)
    assert m["sharpe_lo"] is None  # T < 10

    # 2. Positively autocorrelated smoothed series with positive drift -> sharpe_lo < sharpe & inflation flag
    rng = np.random.default_rng(7)
    eps = rng.normal(0.0015, 0.003, size=400)
    ar_r = np.empty(400, dtype=np.float64)
    ar_r[0] = eps[0]
    for t in range(1, 400):
        ar_r[t] = 0.75 * ar_r[t - 1] + eps[t]
    m_ar = compute_metrics(ar_r, annualization_factor=252)
    assert m_ar["sharpe"] is not None and m_ar["sharpe"] > 0.0
    assert m_ar["sharpe_lo"] is not None
    assert m_ar["sharpe_lo"] < m_ar["sharpe"]
    assert m_ar["autocorrelation_inflation_flag"] is True
    # Strict JSON-safe check (no NaN/Inf)
    json.dumps(m_ar, allow_nan=False)


def test_metrics_edge_cases_json_safe() -> None:
    # Flat zero-return cash series
    m_flat = compute_metrics(np.zeros(50), annualization_factor=252)
    assert m_flat["sharpe"] == 0.0
    assert m_flat["zero_volatility"] is True
    assert m_flat["sortino"] is None
    assert m_flat["no_downside_observations"] is True
    assert m_flat["calmar"] is None
    assert m_flat["zero_drawdown"] is True
    json.dumps(m_flat, allow_nan=False)

    # Winning-only positive returns
    m_win = compute_metrics(np.full(40, 0.005), annualization_factor=252)
    assert m_win["zero_volatility"] is True
    assert m_win["sharpe"] is None
    assert m_win["sortino"] is None
    assert m_win["calmar"] is None
    json.dumps(m_win, allow_nan=False)

    # Ruin (-100% return)
    r_ruin = np.array([0.01, 0.02, -1.0, 0.0, 0.0])
    m_ruin = compute_metrics(r_ruin, annualization_factor=252)
    assert m_ruin["ruin"] is True
    assert m_ruin["cagr"] == -1.0
    assert m_ruin["total_return"] == -1.0
    assert m_ruin["drawdown_unrecovered"] is True
    json.dumps(m_ruin, allow_nan=False)

    # Single bar T=1
    m_one = compute_metrics(np.array([0.01]), annualization_factor=252)
    assert m_one["sharpe"] is None
    assert m_one["skewness"] is None
    assert m_one["pearson_kurtosis"] is None
    json.dumps(m_one, allow_nan=False)
