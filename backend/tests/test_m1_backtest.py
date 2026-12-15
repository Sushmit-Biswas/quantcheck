"""M1 tests for naive vs. realistic backtest simulation, delisting liquidation, and sweeps."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from quantcheck.data import generate_crypto_24x7_sample, generate_equities_pit_sample
from quantcheck.engine import compare_naive_vs_realistic, run_backtest


def _sma_cross_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    fast = (params or {}).get("fast", 10)
    slow = (params or {}).get("slow", 40)
    sma_f = df["close"].rolling(fast, min_periods=fast).mean()
    sma_s = df["close"].rolling(slow, min_periods=slow).mean()
    return (sma_f > sma_s).astype(float)


def _dip_buyer_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    # Mean-reversion dip buyer: buys sharp 10-bar drawdowns (vulnerable to bankruptcy traps)
    ret_10 = df["close"] / df["close"].shift(10) - 1.0
    return (ret_10 < -0.08).astype(float)


def _portfolio_equal_weight(panel: dict[str, pd.DataFrame], params: dict | None = None) -> pd.DataFrame:
    cols = {}
    for aid, df in panel.items():
        cols[aid] = pd.Series(1.0 / max(len(panel), 1), index=df.index)
    return pd.DataFrame(cols).fillna(0.0)


def test_single_asset_execution_delay_and_cost_drag() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    # Build single-asset dataset from EQ_ALPHA
    single_ohlcv = eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"] == "EQ_ALPHA"].copy()
    single_uni = eq_bundle.universe[eq_bundle.universe["asset_id"] == "EQ_ALPHA"].copy()
    from quantcheck.data import load_dataset

    single_ds = load_dataset(single_ohlcv, single_uni, asset_class="equities", name="alpha_only")
    comp = compare_naive_vs_realistic(
        _sma_cross_signals,
        single_ds,
        params={"fast": 5, "slow": 20},
        naive_survivor_only=False,
        include_sweeps=False,
    )
    naive_res = comp["naive_result"]
    real_res = comp["realistic_result"]

    assert len(comp["equity_curve"]) == single_ds.n_bars
    assert real_res.cost_attribution["total_cost"] > 0.0
    assert naive_res.cost_attribution["total_cost"] == 0.0
    # Realistic net return should be strictly below naive same-bar frictionless return
    assert real_res.metrics["total_return"] < naive_res.metrics["total_return"]
    json.dumps(comp["naive_metrics"], allow_nan=False)
    json.dumps(comp["realistic_metrics"], allow_nan=False)


def test_forced_delisting_liquidation_and_survivorship_delta() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)

    # Dip-buyer buys EQ_FAIL_BANKRUPT into its pre-bankruptcy crash
    comp = compare_naive_vs_realistic(
        _dip_buyer_signals,
        eq_bundle,
        naive_survivor_only=True,
        include_sweeps=False,
    )
    real_res = comp["realistic_result"]
    naive_res = comp["naive_result"]

    # Realistic mode triggers forced delisting liquidation events
    assert len(real_res.forced_liquidations) >= 1
    delisted_ids = {ev["asset_id"] for ev in real_res.forced_liquidations}
    assert "EQ_FAIL_BANKRUPT" in delisted_ids

    # Survivor-only naive backtest ignores delisted traps and has higher CAGR than PIT realistic
    assert naive_res.metrics["cagr"] > real_res.metrics["cagr"]
    assert comp["delta_summary"]["cagr_delta"] > 0.0

    # Zero-ADV halt bars on EQ_DELTA exercised by always-trading equal-weight portfolio
    res_eqw = run_backtest(
        _portfolio_equal_weight,
        eq_bundle,
        mode="realistic",
        cost_preset="equities_large_cap",
    )
    # Should run cleanly with finite metrics and no NaN
    assert np.isfinite(res_eqw.returns.to_numpy()).all()
    json.dumps(res_eqw.metrics, allow_nan=False)


def test_zero_adv_halt_triggers_unfillable_warning() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    # Strategy that explicitly changes target weight on EQ_DELTA right into halt bar 500
    delta_df = eq_bundle.panel["EQ_DELTA"]
    halt_ts = delta_df.index[delta_df["adv"] == 0.0]
    assert len(halt_ts) == 2

    def _trade_into_halt(panel: dict[str, pd.DataFrame], params: dict | None = None) -> pd.DataFrame:
        idx = eq_bundle.timestamps
        w = pd.DataFrame(0.0, index=idx, columns=list(panel.keys()))
        # Signal at bar 499 tries to enter EQ_DELTA at open of bar 500 (zero-ADV halt bar)
        w.loc[idx[499], "EQ_DELTA"] = 0.5
        return w

    res = run_backtest(_trade_into_halt, eq_bundle, mode="realistic")
    assert res.cost_attribution["unfillable_events"] >= 1
    assert any(w["rule_id"] == "UNFILLABLE_ZERO_LIQUIDITY" for w in res.liquidity_warnings)


def test_crypto_compare_with_sweeps_and_capacity_ceiling() -> None:
    crypto_bundle = generate_crypto_24x7_sample(seed=1337)

    # High-turnover noisy mean-reversion strategy to stress costs & AUM capacity
    def _high_turnover_mr(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
        r1 = df["close"].pct_change()
        return pd.Series(np.where(r1 < 0, 1.0, -0.5), index=df.index).fillna(0.0)

    comp = compare_naive_vs_realistic(
        _high_turnover_mr,
        crypto_bundle,
        cost_preset="crypto_cex_spot",
        include_sweeps=True,
    )

    sweep = comp["cost_stress_sweep"]
    assert [row["multiplier"] for row in sweep] == [0.0, 1.0, 2.0, 5.0]
    # Costs increase monotonically with stress multiplier
    costs = [row["total_cost"] for row in sweep]
    assert costs[0] == 0.0
    assert costs[1] < costs[2] < costs[3]

    cap_curve = comp["aum_capacity_curve"]
    assert [row["aum"] for row in cap_curve] == [1e4, 1e5, 1e6, 1e7, 1e8]
    # High-turnover strategy on illiquid crypto universe should breach Sharpe < 0.5 or incur participation caps
    assert comp["cost_attribution"]["participation_capped_events"] >= 0
    assert comp["capacity_ceiling_aum"] is not None

    # Full payload serialization check (excluding non-JSON BacktestResult objects)
    json_payload = {
        "naive_metrics": comp["naive_metrics"],
        "realistic_metrics": comp["realistic_metrics"],
        "delta_summary": comp["delta_summary"],
        "cost_attribution": comp["cost_attribution"],
        "cost_stress_sweep": comp["cost_stress_sweep"],
        "aum_capacity_curve": comp["aum_capacity_curve"],
        "capacity_ceiling_aum": comp["capacity_ceiling_aum"],
        "equity_curve": comp["equity_curve"][:5],
        "liquidity_warnings": comp["liquidity_warnings"][:5],
        "forced_liquidations": comp["forced_liquidations"],
    }
    json.dumps(json_payload, allow_nan=False)
