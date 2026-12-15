"""Independent black-box acceptance tests for QuantCheck M1 (data & engine).

Verified strictly against ORIGINAL_REQUEST.md and SPEC.md without relying
on implementation internals.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from quantcheck.data import (
    AssetClass,
    DataValidationError,
    DatasetBundle,
    annualization_for_asset_class,
    generate_crypto_24x7_sample,
    generate_equities_pit_sample,
    load_dataset,
    load_ohlcv,
)
from quantcheck.engine import (
    COST_PRESETS,
    DEFAULT_AUM_TIERS,
    DEFAULT_STRESS_MULTIPLIERS,
    compare_naive_vs_realistic,
    compute_bar_volatility,
    compute_metrics,
    compute_trade_cost,
    resolve_preset,
    run_aum_capacity_curve,
    run_backtest,
    run_cost_stress_sweep,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RESOURCES_DATASETS_DIR = REPO_ROOT / "resources" / "datasets"


def _assert_json_safe(obj: Any, path: str = "root") -> None:
    """Recursively verify that no NaN, Inf, or -Inf values appear in outputs."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            _assert_json_safe(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            _assert_json_safe(item, f"{path}[{idx}]")
    elif isinstance(obj, (float, np.floating)):
        assert math.isfinite(float(obj)), f"Non-finite float at {path}: {obj!r}"


def _reference_cagr(returns: np.ndarray, annualization: int) -> tuple[float, bool]:
    equity_end = float(np.prod(1.0 + returns))
    if equity_end <= 0.0:
        return -1.0, True
    t_len = len(returns)
    return float(equity_end ** (annualization / t_len) - 1.0), False


def _reference_lo_sharpe(
    excess: np.ndarray,
    annualization: int,
) -> tuple[float | None, float | None, bool]:
    t_len = len(excess)
    if t_len < 2:
        return None, None, False
    std = float(np.std(excess, ddof=1))
    mean = float(np.mean(excess))
    if std == 0.0:
        sharpe = 0.0 if mean == 0.0 else None
        return sharpe, None, False
    sr_period = mean / std
    sharpe = float(math.sqrt(annualization) * sr_period)
    if t_len < 10:
        return sharpe, None, False
    q = annualization
    max_lag = min(q - 1, int(math.floor(2.0 * (t_len ** (1.0 / 3.0)))), t_len - 2)
    weighted_acf = 0.0
    for lag in range(1, max_lag + 1):
        x1 = excess[lag:]
        x0 = excess[:-lag]
        v1 = float(np.var(x1))
        v0 = float(np.var(x0))
        if v1 == 0.0 or v0 == 0.0:
            rho_k = 0.0
        else:
            rho_k = float(np.corrcoef(x1, x0)[0, 1])
        weight = 1.0 - (lag / (max_lag + 1.0))
        weighted_acf += weight * rho_k
    radicand = max(1.0 + 2.0 * weighted_acf, 1e-12)
    eta = math.sqrt(q / radicand)
    sharpe_lo = float(eta * sr_period)
    inflation = abs(sharpe - sharpe_lo) / max(abs(sharpe), 1e-9) > 0.15
    return sharpe, sharpe_lo, inflation


# ---------------------------------------------------------------------------
# 1. Dataset Integrity Acceptance Tests
# ---------------------------------------------------------------------------


def test_equities_pit_sample_integrity_and_determinism() -> None:
    ds_a = generate_equities_pit_sample(seed=42)
    ds_b = generate_equities_pit_sample(seed=42)
    disk_dir = RESOURCES_DATASETS_DIR / "equities_pit_sample"
    ds_disk = load_dataset(
        disk_dir / "ohlcv.csv",
        disk_dir / "universe.csv",
        asset_class="equities",
        name="equities_pit_sample",
    )

    assert ds_a.asset_class == AssetClass.EQUITIES
    assert ds_a.annualization_factor == 252
    assert annualization_for_asset_class("equities") == 252
    assert ds_a.checksum == ds_b.checksum == ds_disk.checksum
    pd.testing.assert_frame_equal(ds_a.ohlcv, ds_b.ohlcv)

    # 10 total assets: 7 surviving + 3 delisted with pinned delisting returns
    univ = ds_a.universe.set_index("asset_id")
    assert len(univ) == 10
    assert int(univ["is_delisted"].sum()) == 3
    assert int((~univ["is_delisted"]).sum()) == 7
    assert univ.loc["EQ_FAIL_BANKRUPT", "delisting_return"] == pytest.approx(-1.0)
    assert univ.loc["EQ_DISTRESSED", "delisting_return"] == pytest.approx(-0.45)
    assert univ.loc["EQ_MERGER", "delisting_return"] == pytest.approx(0.15)

    # Ticker reuse across two distinct asset_ids without overlapping PIT activity
    reused = ds_a.universe[ds_a.universe["symbol"] == "SYM_REUSE"]
    assert len(reused) == 2
    reuse_ids = list(reused["asset_id"])
    assert len(set(reuse_ids)) == 2
    concurrent_active = ds_a.pit_mask[reuse_ids].all(axis=1)
    assert not bool(concurrent_active.any())

    # Zero-ADV halt bars exist (>= 2)
    zero_adv_bars = ds_a.ohlcv[ds_a.ohlcv["adv"] <= 0.0]
    assert len(zero_adv_bars) >= 2

    # OHLCV invariants & UTC strictly ascending timestamps per asset
    ohlcv = ds_a.ohlcv
    assert isinstance(ohlcv["timestamp"].dtype, pd.DatetimeTZDtype)
    assert str(ohlcv["timestamp"].dt.tz) == "UTC"
    assert (ohlcv[["open", "high", "low", "close"]] > 0.0).all().all()
    assert (ohlcv["low"] <= np.minimum(ohlcv["open"], ohlcv["close"]) + 1e-12).all()
    assert (np.maximum(ohlcv["open"], ohlcv["close"]) <= ohlcv["high"] + 1e-12).all()
    for _, grp in ohlcv.groupby("asset_id"):
        assert grp["timestamp"].is_monotonic_increasing
        assert grp["timestamp"].is_unique


def test_crypto_24x7_sample_integrity_and_weekend_contraction() -> None:
    ds_a = generate_crypto_24x7_sample(seed=1337)
    ds_b = generate_crypto_24x7_sample(seed=1337)
    disk_dir = RESOURCES_DATASETS_DIR / "crypto_24x7_sample"
    ds_disk = load_dataset(
        disk_dir / "ohlcv.csv",
        disk_dir / "universe.csv",
        asset_class="crypto",
        name="crypto_24x7_sample",
    )

    assert ds_a.asset_class == AssetClass.CRYPTO
    assert ds_a.annualization_factor == 365
    assert annualization_for_asset_class("crypto") == 365
    assert ds_a.checksum == ds_b.checksum == ds_disk.checksum

    univ = ds_a.universe.set_index("asset_id")
    assert len(univ) == 8
    assert {"BTC_USDT", "ETH_USDT", "SOL_USDT", "LUNA_OLD", "ALT_ILLIQ"}.issubset(univ.index)
    assert univ.loc["LUNA_OLD", "delisting_return"] == pytest.approx(-1.0)
    assert univ.loc["ALT_ILLIQ", "delisting_return"] == pytest.approx(-0.85)

    # Zero-volume bars present
    assert int((ds_a.ohlcv["volume"] <= 0.0).sum()) >= 1

    # 24/7 calendar & weekend liquidity contraction (lower volume, wider spread on Sat/Sun)
    ohlcv = ds_a.ohlcv.copy()
    btc = ohlcv[ohlcv["asset_id"] == "BTC_USDT"]
    assert len(btc) == 730
    is_weekend = ohlcv["timestamp"].dt.day_of_week >= 5
    active_non_zero = ohlcv["volume"] > 0.0
    wknd_vol = float(ohlcv.loc[is_weekend & active_non_zero, "volume"].mean())
    wkdy_vol = float(ohlcv.loc[(~is_weekend) & active_non_zero, "volume"].mean())
    wknd_spread = float(ohlcv.loc[is_weekend, "spread_bps"].mean())
    wkdy_spread = float(ohlcv.loc[~is_weekend, "spread_bps"].mean())
    assert wknd_vol < 0.75 * wkdy_vol
    assert wknd_spread > 1.8 * wkdy_spread

    # OHLC geometry and UTC ascending timestamps
    assert isinstance(ohlcv["timestamp"].dtype, pd.DatetimeTZDtype)
    assert str(ohlcv["timestamp"].dt.tz) == "UTC"
    assert (ohlcv["low"] <= np.minimum(ohlcv["open"], ohlcv["close"]) + 1e-12).all()
    assert (np.maximum(ohlcv["open"], ohlcv["close"]) <= ohlcv["high"] + 1e-12).all()


@pytest.mark.parametrize(
    "bad_override",
    [
        {"low": 150.0},  # low > high/open/close
        {"close": -1.0},  # non-positive price
        {"volume": -5.0},  # negative volume
    ],
)
def test_load_ohlcv_rejects_invalid_bars(bad_override: dict[str, float]) -> None:
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2024-01-01", periods=3, freq="D", tz="UTC"),
            "asset_id": ["A", "A", "A"],
            "symbol": ["A", "A", "A"],
            "open": [100.0, 101.0, 102.0],
            "high": [105.0, 106.0, 107.0],
            "low": [95.0, 96.0, 97.0],
            "close": [102.0, 103.0, 104.0],
            "volume": [1000.0, 1000.0, 1000.0],
            "adv": [100000.0, 100000.0, 100000.0],
            "spread_bps": [5.0, 5.0, 5.0],
        }
    )
    for col, val in bad_override.items():
        df.loc[1, col] = val
    with pytest.raises(DataValidationError):
        load_ohlcv(df, asset_class="equities")


# ---------------------------------------------------------------------------
# 2. Cost & Square-Root Market Impact Hand-Computed Verification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("preset_key", "expected"),
    [
        ("equities_large_cap", (0.0, 1.0, 2.0, 0.05, 0.50, 0.05, 252)),
        ("equities_small_cap", (0.0, 2.0, 15.0, 0.10, 0.70, 0.03, 252)),
        ("crypto_cex_spot", (2.0, 8.0, 5.0, 0.08, 0.60, 0.05, 365)),
        ("crypto_cex_perp", (2.0, 5.0, 4.0, 0.08, 0.55, 0.05, 365)),
    ],
)
def test_cost_presets_match_spec(
    preset_key: str,
    expected: tuple[float, float, float, float, float, float, int],
) -> None:
    preset = COST_PRESETS[preset_key]
    maker, taker, spread, alpha, y_coeff, rho_max, ann = expected
    assert preset.maker_fee_bps == pytest.approx(maker)
    assert preset.taker_fee_bps == pytest.approx(taker)
    assert preset.spread_bps == pytest.approx(spread)
    assert preset.alpha_slip == pytest.approx(alpha)
    assert preset.Y == pytest.approx(y_coeff)
    assert preset.rho_max == pytest.approx(rho_max)
    assert preset.annualization == ann
    assert resolve_preset(preset.asset_class, "auto").asset_class == preset.asset_class


@pytest.mark.parametrize("order_type", ["market", "limit"])
@pytest.mark.parametrize("multiplier", [0.0, 1.0, 2.5])
def test_compute_trade_cost_exact_hand_calculation(
    order_type: str,
    multiplier: float,
) -> None:
    preset = COST_PRESETS["crypto_cex_spot"]
    q_req = 20_000.0
    adv = 2_000_000.0  # q_req / adv = 0.01 <= rho_max (0.05) -> uncapped
    spread_bps = 12.0  # above floor 5.0 bps
    sigma_bar = 0.035
    volume = 1_500.0

    tb = compute_trade_cost(
        trade_notional=q_req,
        adv=adv,
        spread_bps=spread_bps,
        sigma_bar=sigma_bar,
        volume=volume,
        preset=preset,
        cost_multiplier=multiplier,
        order_type=order_type,
    )

    fee_bps = preset.taker_fee_bps if order_type == "market" else preset.maker_fee_bps
    expected_fee = multiplier * max(preset.f_min, q_req * fee_bps * 1e-4)
    if multiplier > 0.0:
        expected_fee += multiplier * preset.f_fixed
    expected_spread = multiplier * 0.5 * (spread_bps * 1e-4) * q_req
    expected_slip = multiplier * (preset.alpha_slip * sigma_bar + preset.beta_fixed_bps * 1e-4) * q_req
    expected_impact = (
        q_req * multiplier * preset.Y * sigma_bar * math.sqrt(q_req / adv)
    )
    expected_total = expected_fee + expected_spread + expected_slip + expected_impact

    assert tb.requested_notional == pytest.approx(q_req)
    assert tb.executed_notional == pytest.approx(q_req)
    assert tb.fill_ratio == pytest.approx(1.0)
    assert tb.warning is None
    assert tb.fee_cost == pytest.approx(expected_fee, rel=1e-12)
    assert tb.spread_cost == pytest.approx(expected_spread, rel=1e-12)
    assert tb.slippage_cost == pytest.approx(expected_slip, rel=1e-12)
    assert tb.impact_cost == pytest.approx(expected_impact, rel=1e-12)
    assert tb.total_cost == pytest.approx(expected_total, rel=1e-12)


def test_participation_cap_and_sqrt_impact_scaling() -> None:
    preset = COST_PRESETS["equities_large_cap"]  # rho_max = 0.05, Y = 0.50
    adv = 1_000_000.0
    q_req = 400_000.0  # 40% of ADV -> capped at 5% = 50,000
    sigma_bar = 0.02

    tb = compute_trade_cost(
        trade_notional=q_req,
        adv=adv,
        spread_bps=1.0,  # below preset spread floor 2.0 -> floor applies
        sigma_bar=sigma_bar,
        volume=50_000.0,
        preset=preset,
        cost_multiplier=1.0,
        order_type="market",
    )

    q_exec_expected = preset.rho_max * adv  # 50,000.0
    assert tb.executed_notional == pytest.approx(q_exec_expected)
    assert tb.fill_ratio == pytest.approx(q_exec_expected / q_req)
    assert tb.warning == "PARTICIPATION_CAPPED"
    # Spread uses preset floor of 2.0 bps
    assert tb.spread_cost == pytest.approx(0.5 * (2.0 * 1e-4) * q_exec_expected)
    # Sqrt impact uses Q_exec
    expected_impact = q_exec_expected * preset.Y * sigma_bar * math.sqrt(q_exec_expected / adv)
    assert tb.impact_cost == pytest.approx(expected_impact, rel=1e-12)


@pytest.mark.parametrize(
    ("adv", "volume"),
    [(0.0, 1000.0), (100_000.0, 0.0), (0.0, 0.0), (-10.0, 500.0)],
)
def test_zero_liquidity_unfillable_guard_has_no_nan(adv: float, volume: float) -> None:
    preset = COST_PRESETS["equities_small_cap"]
    tb = compute_trade_cost(
        trade_notional=25_000.0,
        adv=adv,
        spread_bps=15.0,
        sigma_bar=0.03,
        volume=volume,
        preset=preset,
        cost_multiplier=1.0,
    )
    assert tb.executed_notional == 0.0
    assert tb.fill_ratio == 0.0
    assert tb.fee_cost == 0.0
    assert tb.spread_cost == 0.0
    assert tb.slippage_cost == 0.0
    assert tb.impact_cost == 0.0
    assert tb.total_cost == 0.0
    assert tb.warning == "UNFILLABLE_ZERO_LIQUIDITY"
    _assert_json_safe(
        {
            "exec": tb.executed_notional,
            "fill": tb.fill_ratio,
            "total": tb.total_cost,
        }
    )


def test_compute_bar_volatility_is_causal_and_floored() -> None:
    rng = np.random.default_rng(7)
    rets = rng.normal(0.0, 0.015, size=30)
    sigma_floor = 1e-4
    vols = compute_bar_volatility(rets, window=20, sigma_floor=sigma_floor)
    assert len(vols) == len(rets)
    assert vols[0] == pytest.approx(sigma_floor)
    assert vols[1] == pytest.approx(sigma_floor)
    assert np.all(vols >= sigma_floor)
    # Bar 25 uses only returns prior to bar 25 ([5:25])
    assert vols[25] == pytest.approx(float(np.std(rets[5:25], ddof=1)), rel=1e-12)
    # Perturbing future bar 26 must not alter bar 25 volatility
    rets_perturbed = rets.copy()
    rets_perturbed[26:] = 0.25
    vols_perturbed = compute_bar_volatility(rets_perturbed, window=20, sigma_floor=sigma_floor)
    assert np.allclose(vols[:26], vols_perturbed[:26], atol=1e-15)


# ---------------------------------------------------------------------------
# 3. Performance & Risk Metrics Independent Verification
# ---------------------------------------------------------------------------


def test_compute_metrics_matches_hand_calculated_reference() -> None:
    rng = np.random.default_rng(2026)
    returns = rng.normal(0.0012, 0.014, size=60)
    # Force an explicit drawdown sequence in the middle
    returns[15:20] = np.array([-0.03, -0.025, -0.01, 0.015, 0.02])
    turnover = np.full(60, 0.12)
    ann = 252
    rf_annual = 0.04
    mar = 0.0002

    m = compute_metrics(
        returns,
        annualization_factor=ann,
        risk_free_rate=rf_annual,
        turnover_series=turnover,
        initial_capital=100_000.0,
        mar=mar,
    )
    _assert_json_safe(m)
    json.dumps(m, allow_nan=False)

    # Independent hand calculations
    rf_periodic = (1.0 + rf_annual) ** (1.0 / ann) - 1.0
    excess = returns - rf_periodic
    expected_total_ret = float(np.prod(1.0 + returns) - 1.0)
    expected_cagr, expected_ruin = _reference_cagr(returns, ann)
    expected_sharpe, expected_sharpe_lo, expected_infl = _reference_lo_sharpe(excess, ann)

    # Full-T Sortino downside deviation
    downside = np.minimum(0.0, returns - mar)
    sigma_down = float(math.sqrt(np.mean(downside**2)))
    expected_sortino = float(math.sqrt(ann) * (np.mean(returns) - mar) / sigma_down)

    # Equity curve & drawdown
    equity = 100_000.0 * np.cumprod(1.0 + returns)
    running_max = np.maximum.accumulate(np.insert(equity, 0, 100_000.0))[1:]
    drawdown = (equity - running_max) / running_max
    expected_mdd = float(np.min(drawdown))
    expected_ulcer = float(math.sqrt(np.mean((drawdown * 100.0) ** 2)))
    expected_calmar = expected_cagr / abs(expected_mdd)

    expected_skew = float(stats.skew(returns, bias=False))
    expected_kurt_pearson = float(stats.kurtosis(returns, fisher=False, bias=False))

    assert m["n_bars"] == 60
    assert m["ruin"] is expected_ruin
    assert m["total_return"] == pytest.approx(expected_total_ret, rel=1e-12)
    assert m["cagr"] == pytest.approx(expected_cagr, rel=1e-12)
    assert m["sharpe"] == pytest.approx(expected_sharpe, rel=1e-12)
    assert m["sharpe_lo"] == pytest.approx(expected_sharpe_lo, rel=1e-10)
    assert m["autocorrelation_inflation_flag"] is expected_infl
    assert m["sortino"] == pytest.approx(expected_sortino, rel=1e-12)
    assert m["max_drawdown"] == pytest.approx(expected_mdd, rel=1e-12)
    assert m["max_drawdown_abs"] == pytest.approx(abs(expected_mdd), rel=1e-12)
    assert m["max_drawdown_duration_bars"] >= 5
    assert m["ulcer_index"] == pytest.approx(expected_ulcer, rel=1e-6) or m[
        "ulcer_index"
    ] == pytest.approx(float(math.sqrt(np.mean(drawdown**2))), rel=1e-6)
    assert m["calmar"] == pytest.approx(expected_calmar, rel=1e-12)
    assert m["turnover_one_way_daily"] == pytest.approx(0.12, rel=1e-12)
    assert m["turnover_one_way_annual"] == pytest.approx(0.12 * ann, rel=1e-12)
    assert m["skewness"] == pytest.approx(expected_skew, rel=1e-9)
    assert m["pearson_kurtosis"] == pytest.approx(expected_kurt_pearson, rel=1e-9)
    assert m["pearson_kurtosis"] > 1.0
    assert m["low_sample_size"] is False


def test_lo_sharpe_shrinks_under_positive_autocorrelation() -> None:
    rng = np.random.default_rng(99)
    t_len = 250
    eps = rng.normal(0.0005, 0.005, size=t_len)
    ar1 = np.empty(t_len, dtype=float)
    ar1[0] = eps[0]
    phi = 0.75
    for i in range(1, t_len):
        ar1[i] = 0.001 + phi * ar1[i - 1] + eps[i]

    m = compute_metrics(ar1, annualization_factor=252)
    assert m["sharpe"] is not None and m["sharpe"] > 0.0
    assert m["sharpe_lo"] is not None
    assert m["sharpe_lo"] < m["sharpe"]
    assert m["autocorrelation_inflation_flag"] is True


def test_metrics_edge_case_json_safe_none_guards() -> None:
    # 1. Constant positive returns -> zero_volatility, no_downside_observations, zero_drawdown
    const_pos = np.full(20, 0.002)
    m_pos = compute_metrics(const_pos, annualization_factor=252)
    _assert_json_safe(m_pos)
    assert m_pos["sharpe"] is None
    assert m_pos["sharpe_lo"] is None
    assert m_pos["zero_volatility"] is True
    assert m_pos["sortino"] is None
    assert m_pos["no_downside_observations"] is True
    assert m_pos["max_drawdown"] == 0.0
    assert m_pos["zero_drawdown"] is True
    assert m_pos["calmar"] is None
    assert m_pos["low_sample_size"] is True

    # 2. All-zero excess returns -> sharpe == 0.0 when d_bar == 0 and T >= 2
    zeros = np.zeros(15)
    m_zero = compute_metrics(zeros, annualization_factor=252, risk_free_rate=0.0)
    _assert_json_safe(m_zero)
    assert m_zero["sharpe"] == 0.0
    assert m_zero["zero_volatility"] is True
    assert m_zero["calmar"] is None

    # 3. Ruin (equity hits zero) -> cagr == -1.0, ruin == True
    ruin_rets = np.array([0.02, -0.01, 0.01, -1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    m_ruin = compute_metrics(ruin_rets, annualization_factor=252)
    _assert_json_safe(m_ruin)
    assert m_ruin["cagr"] == pytest.approx(-1.0)
    assert m_ruin["ruin"] is True

    # 4. T < 10 -> sharpe_lo is None; T == 1 -> sharpe is None
    m_short = compute_metrics(np.array([0.01, -0.005, 0.008, -0.002, 0.004]), annualization_factor=252)
    _assert_json_safe(m_short)
    assert m_short["sharpe"] is not None
    assert m_short["sharpe_lo"] is None
    assert m_short["low_sample_size"] is True

    m_one = compute_metrics(np.array([0.01]), annualization_factor=252)
    _assert_json_safe(m_one)
    assert m_one["sharpe"] is None
    assert m_one["sharpe_lo"] is None


# ---------------------------------------------------------------------------
# 4. Naive vs Realistic Divergence, Delisting Liquidation, Sweeps & Capacity
# ---------------------------------------------------------------------------


def _momentum_strategy(df: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
    """Causal 20-bar trend strategy with active turnover and positive naive return."""
    ret_20 = df["close"].pct_change(20)
    sig = pd.Series(0.0, index=df.index, dtype=float)
    sig[ret_20 > 0.0] = 1.0
    return sig


def _equal_weight_all(df: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
    return pd.Series(1.0, index=df.index, dtype=float)


def test_equities_naive_vs_realistic_delisting_and_survivorship_bias() -> None:
    eq: DatasetBundle = generate_equities_pit_sample(seed=42)
    cmp = compare_naive_vs_realistic(
        _momentum_strategy,
        eq,
        cost_preset="equities_large_cap",
        cost_multiplier=1.0,
        initial_capital=100_000.0,
        naive_survivor_only=True,
        include_sweeps=False,
    )
    _assert_json_safe(
        {
            "naive_metrics": cmp["naive_metrics"],
            "realistic_metrics": cmp["realistic_metrics"],
            "delta_summary": cmp["delta_summary"],
            "cost_attribution": cmp["cost_attribution"],
        }
    )

    naive_m = cmp["naive_metrics"]
    real_m = cmp["realistic_metrics"]
    cost_attr = cmp["cost_attribution"]

    # Realistic friction & execution lag reduce performance vs naive survivor-only
    assert naive_m["cagr"] > 0.0
    assert naive_m["cagr"] > real_m["cagr"]
    assert cmp["delta_summary"]["cagr_delta"] == pytest.approx(naive_m["cagr"] - real_m["cagr"])
    assert cost_attr["total_cost"] > 0.0
    assert cost_attr["total_cost"] == pytest.approx(
        cost_attr["total_fees"]
        + cost_attr["total_spread"]
        + cost_attr["total_slippage"]
        + cost_attr["total_impact"],
        rel=1e-9,
    )
    assert cost_attr["gross_return"] > cost_attr["net_return"]

    # Forced delisting liquidation on equal-weight portfolio holding delisted equities
    real_ew = run_backtest(
        _equal_weight_all,
        eq,
        mode="realistic",
        cost_preset="equities_large_cap",
        cost_multiplier=1.0,
    )
    assert len(real_ew.forced_liquidations) >= 2
    delisted_ids = {ev["asset_id"] for ev in real_ew.forced_liquidations}
    assert "EQ_FAIL_BANKRUPT" in delisted_ids
    for ev in real_ew.forced_liquidations:
        assert ev["rule_id"] == "FORCED_DELISTING_LIQUIDATION"
        delist_ts = pd.Timestamp(ev["timestamp"])
        # Weight forced to 0 on and after delisting timestamp
        post_weights = real_ew.weights.loc[real_ew.weights.index >= delist_ts, ev["asset_id"]]
        assert (post_weights == 0.0).all()

    # Pure survivorship-only inflation check (holding all costs/delay constant)
    surv_only = run_backtest(
        _equal_weight_all,
        eq,
        mode="naive",
        survivor_only=True,
        cost_multiplier=0.0,
    )
    pit_naive = run_backtest(
        _equal_weight_all,
        eq,
        mode="naive",
        survivor_only=False,
        apply_delisting_returns=True,
        cost_multiplier=0.0,
    )
    assert surv_only.metrics["cagr"] > pit_naive.metrics["cagr"]


def test_crypto_naive_vs_realistic_and_zero_liquidity_warnings() -> None:
    cr: DatasetBundle = generate_crypto_24x7_sample(seed=1337)
    cmp = compare_naive_vs_realistic(
        _momentum_strategy,
        cr,
        cost_preset="crypto_cex_spot",
        cost_multiplier=1.0,
        initial_capital=100_000.0,
        naive_survivor_only=True,
        include_sweeps=False,
    )
    assert cmp["naive_metrics"]["total_return"] > 0.0
    assert cmp["naive_metrics"]["total_return"] > cmp["realistic_metrics"]["total_return"]
    assert cmp["cost_attribution"]["total_cost"] > 0.0
    assert cmp["cost_attribution"]["unfillable_events"] >= 1
    assert any(
        w["rule_id"] == "UNFILLABLE_ZERO_LIQUIDITY" for w in cmp["liquidity_warnings"]
    )
    _assert_json_safe(cmp["realistic_metrics"])

    # Holding delisted tokens through delisting triggers forced delisting liquidation
    real_cr_ew = run_backtest(
        _equal_weight_all,
        cr,
        mode="realistic",
        cost_preset="crypto_cex_spot",
        cost_multiplier=1.0,
    )
    assert any(
        ev["asset_id"] in {"LUNA_OLD", "ALT_ILLIQ"}
        and ev["rule_id"] == "FORCED_DELISTING_LIQUIDATION"
        for ev in real_cr_ew.forced_liquidations
    )


def test_cost_stress_sweep_monotonicity() -> None:
    eq = generate_equities_pit_sample(seed=42)
    sweep = run_cost_stress_sweep(
        _momentum_strategy,
        eq,
        preset="equities_small_cap",
        initial_capital=250_000.0,
        multipliers=DEFAULT_STRESS_MULTIPLIERS,
    )
    assert [row["multiplier"] for row in sweep] == list(DEFAULT_STRESS_MULTIPLIERS)
    _assert_json_safe(sweep)

    assert sweep[0]["total_cost"] == pytest.approx(0.0)
    costs = [row["total_cost"] for row in sweep]
    cagrs = [row["net_cagr"] for row in sweep]
    for i in range(len(sweep) - 1):
        assert costs[i + 1] > costs[i]
        assert cagrs[i + 1] <= cagrs[i]
    assert cagrs[-1] < cagrs[0]


def test_aum_capacity_curve_monotonicity_and_ceiling() -> None:
    # 1. Verify on synthetic positive-drift high-ADV dataset (uncapped regime across all 5 tiers)
    rng = np.random.default_rng(123)
    dates = pd.date_range("2023-01-01", periods=150, freq="B", tz="UTC")
    rows = []
    for aid in ("A1", "A2"):
        rets = rng.normal(0.0005, 0.006, size=len(dates))
        closes = 100.0 * np.cumprod(1.0 + rets)
        for dt, c in zip(dates, closes, strict=True):
            rows.append(
                {
                    "timestamp": dt,
                    "asset_id": aid,
                    "symbol": aid,
                    "open": c * 0.999,
                    "high": c * 1.005,
                    "low": c * 0.995,
                    "close": c,
                    "volume": 2e7,
                    "adv": 2e9,
                    "spread_bps": 2.0,
                }
            )
    ds_hi = load_dataset(pd.DataFrame(rows), asset_class="equities", name="high_adv_cap")

    def _oscillating_weights(df: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
        idx = np.arange(len(df))
        return pd.Series(np.where(idx % 2 == 0, 0.6, 0.2), index=df.index)

    cap = run_aum_capacity_curve(
        _oscillating_weights,
        ds_hi,
        preset="equities_large_cap",
        cost_multiplier=1.0,
        aum_tiers=DEFAULT_AUM_TIERS,
        sharpe_threshold=0.5,
    )
    _assert_json_safe(cap)
    curve = cap["aum_capacity_curve"]
    assert [row["aum"] for row in curve] == list(DEFAULT_AUM_TIERS)

    cost_pcts = [row["total_cost_pct"] for row in curve]
    cagrs = [row["net_cagr"] for row in curve]
    sharpes = [row["net_sharpe"] for row in curve]
    for i in range(len(curve) - 1):
        assert cost_pcts[i + 1] > cost_pcts[i]
        assert cagrs[i + 1] < cagrs[i]
        assert sharpes[i + 1] is not None and sharpes[i] is not None
        assert sharpes[i + 1] < sharpes[i]

    ceiling = cap["capacity_ceiling_aum"]
    below = [row["aum"] for row in curve if row["net_sharpe"] is not None and row["net_sharpe"] < 0.5]
    if below:
        assert ceiling == below[0]
    else:
        assert ceiling is None

    # 2. Also verify on equities_pit_sample pre-cap tiers & JSON safety
    eq = generate_equities_pit_sample(seed=42)
    cap_eq = run_aum_capacity_curve(
        _momentum_strategy,
        eq,
        preset="equities_large_cap",
        cost_multiplier=1.0,
        aum_tiers=DEFAULT_AUM_TIERS,
        sharpe_threshold=0.5,
    )
    _assert_json_safe(cap_eq)
    assert [r["aum"] for r in cap_eq["aum_capacity_curve"]] == list(DEFAULT_AUM_TIERS)
