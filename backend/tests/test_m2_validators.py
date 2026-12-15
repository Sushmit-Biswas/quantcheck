"""M2 tests for survivorship audit, WFO, PurgedKFold, CPCV/PBO, Masters' MCPT, and DSR."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quantcheck.data import generate_crypto_24x7_sample, generate_equities_pit_sample, load_dataset
from quantcheck.redteam import (
    PurgedKFold,
    compute_pbo,
    decompose_ohlcv_log_returns,
    deflated_sharpe_ratio,
    permute_dataset_bundle,
    probabilistic_sharpe_ratio,
    reconstruct_ohlcv_from_permutation,
    run_mcpt,
    run_survivorship_audit,
    run_walk_forward_optimization,
)
from quantcheck.sandbox import compile_strategy_module

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from resources.strategies.loader import load_strategy_manifest  # noqa: E402


def test_survivorship_audit_pit_vs_survivor_only_and_zero_delisting_warning() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    fixtures = {f.name: f for f in load_strategy_manifest()}
    dip_fn = compile_strategy_module(fixtures["flaw_survivorship_dip"].code)

    audit = run_survivorship_audit(
        strategy_fn=dip_fn,
        dataset=eq_bundle,
        params=fixtures["flaw_survivorship_dip"].default_params,
    )
    summary = audit["survivorship_summary"]
    assert summary["delisted_assets_in_dataset"] == 3
    assert summary["forced_liquidations"] >= 1
    assert summary["survivor_only_cagr"] > summary["pit_cagr"]
    assert summary["survivorship_cagr_inflation"] > 0.0
    assert summary["warning_triggered"] is True
    rule_ids = {f["rule_id"] for f in audit["findings"]}
    assert "FORCED_DELISTING_LIQUIDATION" in rule_ids

    # Multi-asset 5-year survivor-only dataset with 0 delistings -> SURVIVORSHIP_NO_DELISTINGS
    surv_ids = set(eq_bundle.survivor_assets())
    surv_ohlcv = eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"].isin(surv_ids)].copy()
    surv_uni = eq_bundle.universe[eq_bundle.universe["asset_id"].isin(surv_ids)].copy()
    surv_ds = load_dataset(surv_ohlcv, surv_uni, asset_class="equities", name="survivor_only_ds")

    audit_no_del = run_survivorship_audit(strategy_fn=dip_fn, dataset=surv_ds)
    assert audit_no_del["survivorship_summary"]["delisted_assets_in_dataset"] == 0
    assert audit_no_del["survivorship_summary"]["warning_triggered"] is True
    assert any(f["rule_id"] == "SURVIVORSHIP_NO_DELISTINGS" for f in audit_no_del["findings"])


def test_purged_kfold_interval_purging_and_embargo() -> None:
    n = 100
    X = np.zeros((n, 2))
    # 5-bar label horizon [t, t + 4]
    t_start = np.arange(n)
    t_end = np.minimum(n - 1, np.arange(n) + 4)

    pkf = PurgedKFold(n_splits=5, embargo_pct=0.05, horizon=4)
    diags = pkf.split_with_diagnostics(X, t_start=t_start, t_end=t_end)
    assert len(diags) == 5

    # Delta embargo = ceil(0.05 * 100) = 5; horizon=4 overlaps 4 pre-test & 4 post-test samples
    for d in diags:
        assert d.test_size == 20
        assert d.train_size + d.test_size + d.purged_count + d.embargoed_count == n

        # Verify zero label-interval overlap between kept train indices and any test index
        test_set = d.test_indices
        for i in d.train_indices:
            overlaps = np.maximum(t_start[i], t_start[test_set]) <= np.minimum(t_end[i], t_end[test_set])
            assert not overlaps.any(), f"Fold {d.fold_index}: train {i} overlaps test"

        # Middle folds have 4 pre-test + 4 post-test purged (8 total) and 5 embargoed bars in (t_test_end, t_test_end + 5]
        if 0 < d.fold_index < 4:
            assert d.purged_count == 8
            assert d.embargoed_count == 5

    # Regression check: horizon >= embargo_len (horizon=10, delta_emb=6) must still embargo post-t_test_end bars
    n_reg = 120
    t_s2 = np.arange(n_reg)
    t_e2 = np.minimum(n_reg - 1, t_s2 + 10)
    pkf_long = PurgedKFold(n_splits=5, embargo_pct=0.05, horizon=10)
    diags_long = pkf_long.split_with_diagnostics(np.zeros((n_reg, 2)), t_start=t_s2, t_end=t_e2)
    for d in diags_long:
        t_test_end = int(np.max(t_e2[d.test_indices]))
        for tr_i in d.train_indices:
            assert not (t_test_end < t_s2[tr_i] <= t_test_end + 6)
        if d.fold_index < 3:
            assert d.embargoed_count == 6


def test_wfo_and_cpcv_pbo_overfitting() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    single_ohlcv = eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"] == "EQ_ALPHA"].copy()
    single_uni = eq_bundle.universe[eq_bundle.universe["asset_id"] == "EQ_ALPHA"].copy()
    single_ds = load_dataset(single_ohlcv, single_uni, asset_class="equities", name="alpha_wfo")

    fixtures = {f.name: f for f in load_strategy_manifest()}
    sma_fn = compile_strategy_module(fixtures["clean_sma_cross"].code)

    wfo_roll = run_walk_forward_optimization(
        strategy_fn=sma_fn,
        dataset=single_ds,
        param_grid={"fast": [10, 20], "slow": [40, 60]},
        mode="rolling",
        is_length=400,
        oos_length=150,
    )
    summary = wfo_roll["wfo_summary"]
    assert summary["mode"] == "rolling"
    assert summary["n_folds"] >= 4
    assert len(summary["folds"]) == summary["n_folds"]
    for i in range(len(summary["folds"]) - 1):
        assert pd.Timestamp(summary["folds"][i]["oos_end"]) < pd.Timestamp(summary["folds"][i + 1]["oos_start"])
    assert summary["pbo"] is not None
    json.dumps(summary, allow_nan=False)

    wfo_anch = run_walk_forward_optimization(
        strategy_fn=sma_fn,
        dataset=single_ds,
        param_grid={"fast": [10, 20], "slow": [40, 60]},
        mode="anchored",
        is_length=400,
        oos_length=150,
    )
    assert wfo_anch["wfo_summary"]["mode"] == "anchored"
    # Anchored fold 1 starts at timestamp[0]
    assert wfo_anch["wfo_summary"]["folds"][1]["is_start"] == single_ds.timestamps[0].isoformat()

    # Synthetic PBO test: 6 trials each overfitted to 5 of 6 blocks and crashing on its 1 OOS block
    rng = np.random.default_rng(7)
    T_pbo = 300
    M_pbo = 6
    block_len = T_pbo // M_pbo
    noise = rng.normal(0.0, 0.005, size=(T_pbo, M_pbo))
    for m in range(M_pbo):
        noise[:, m] += 0.004
        s_idx = m * block_len
        e_idx = (m + 1) * block_len
        noise[s_idx:e_idx, m] = -0.025 + rng.normal(0.0, 0.003, size=block_len)
    pbo_out = compute_pbo(noise, n_blocks=6, n_test_blocks=2)
    assert pbo_out["n_splits"] == 15
    assert pbo_out["pbo"] is not None and pbo_out["pbo"] > 0.50
    assert any(f["rule_id"] == "CPCV_HIGH_PBO" for f in pbo_out["findings"])


def test_masters_mcpt_candle_geometry_drift_and_null_pvalue() -> None:
    crypto_ds = generate_crypto_24x7_sample(seed=1337)
    btc_df = crypto_ds.panel["BTC_USDT"]

    decomp = decompose_ohlcv_log_returns(btc_df)
    rng = np.random.default_rng(99)
    n_trans = len(decomp["g"])
    perm_g = rng.permutation(n_trans)
    perm_b = rng.permutation(n_trans)
    rec = reconstruct_ohlcv_from_permutation(decomp, perm_g=perm_g, perm_b=perm_b)

    # Candle geometry L <= min(O, C) <= max(O, C) <= H strictly preserved on every bar
    lo_oc = np.minimum(rec["open"], rec["close"])
    hi_oc = np.maximum(rec["open"], rec["close"])
    assert (rec["low"] <= lo_oc + 1e-12).all()
    assert (rec["high"] + 1e-12 >= hi_oc).all()
    assert (rec["open"] > 0.0).all()

    # Cumulative buy-and-hold log return C_T / C_0 identically preserved
    orig_ratio = float(btc_df["close"].iloc[-1] / btc_df["close"].iloc[0])
    perm_ratio = float(rec["close"][-1] / rec["close"][0])
    assert math.isclose(orig_ratio, perm_ratio, rel_tol=1e-9)

    # Synchronous multi-asset permutation preserves contemporaneous correlation
    perm_bundle = permute_dataset_bundle(crypto_ds, rng=np.random.default_rng(123))
    orig_ret_btc = crypto_ds.panel["BTC_USDT"]["close"].pct_change().dropna()
    orig_ret_eth = crypto_ds.panel["ETH_USDT"]["close"].pct_change().dropna()
    perm_ret_btc = perm_bundle.panel["BTC_USDT"]["close"].pct_change().dropna()
    perm_ret_eth = perm_bundle.panel["ETH_USDT"]["close"].pct_change().dropna()
    orig_corr = float(np.corrcoef(orig_ret_btc, orig_ret_eth)[0, 1])
    perm_corr = float(np.corrcoef(perm_ret_btc, perm_ret_eth)[0, 1])
    assert abs(orig_corr - perm_corr) < 0.15

    # Run MCPT on flaw_zero_edge_noise -> p_value > 0.05 and deterministic with SeedSequence
    fixtures = {f.name: f for f in load_strategy_manifest()}
    noise_fn = compile_strategy_module(fixtures["flaw_zero_edge_noise"].code)

    single_ohlcv = crypto_ds.ohlcv[crypto_ds.ohlcv["asset_id"] == "BTC_USDT"].copy()
    single_uni = crypto_ds.universe[crypto_ds.universe["asset_id"] == "BTC_USDT"].copy()
    btc_ds = load_dataset(single_ohlcv, single_uni, asset_class="crypto", name="btc_only")

    mcpt1 = run_mcpt(noise_fn, btc_ds, n_permutations=40, seed=42)
    mcpt2 = run_mcpt(noise_fn, btc_ds, n_permutations=40, seed=42)
    assert mcpt1["mcpt_summary"] == mcpt2["mcpt_summary"]
    s = mcpt1["mcpt_summary"]
    assert math.isclose(s["p_value"], (s["exceedances"] + 1) / (40 + 1), rel_tol=1e-12)
    assert s["p_value"] > 0.05
    assert any(f["rule_id"] == "MCPT_INSIGNIFICANT_EDGE" for f in mcpt1["findings"])


def test_dsr_exact_formula_pearson_kurtosis_and_edge_cases() -> None:
    rng = np.random.default_rng(42)
    # 1. Strong positive skill, N=1 -> SR* = 0.0, DSR == PSR(0) >= 0.95 -> PASS
    good_rets = rng.normal(loc=0.0025, scale=0.01, size=500)
    psr_res = probabilistic_sharpe_ratio(good_rets, benchmark_sr=0.0, annualization_factor=252)
    dsr_n1 = deflated_sharpe_ratio(good_rets, n_trials=1, annualization_factor=252)
    s1 = dsr_n1["dsr_summary"]
    assert s1["sr_star_periodic"] == 0.0
    assert math.isclose(s1["dsr"], psr_res["psr"], rel_tol=1e-12)
    assert s1["pearson_kurtosis"] is not None and s1["pearson_kurtosis"] >= 1.0
    assert s1["verdict"] == "PASS"

    # 2. Periodic vs annualization invariance check on PSR
    psr_252 = probabilistic_sharpe_ratio(good_rets, benchmark_sr=0.5, annualization_factor=252, benchmark_is_annualized=True)
    psr_per = probabilistic_sharpe_ratio(good_rets, benchmark_sr=0.5 / math.sqrt(252), annualization_factor=252, benchmark_is_annualized=False)
    assert math.isclose(psr_252["psr"], psr_per["psr"], rel_tol=1e-12)

    # 3. Multiple-testing inflation: mediocre Sharpe across N=200 trials -> FAIL
    mediocre = rng.normal(loc=0.0005, scale=0.01, size=252)
    trial_srs = rng.normal(loc=0.0, scale=1.0 / math.sqrt(251), size=200)
    dsr_n200 = deflated_sharpe_ratio(mediocre, n_trials=200, trial_sharpes=trial_srs, annualization_factor=252)
    s200 = dsr_n200["dsr_summary"]
    assert s200["sr_star_periodic"] > 0.0
    assert s200["verdict"] == "FAIL"
    assert any(f["rule_id"] == "DSR_FAILED" for f in dsr_n200["findings"])

    # 4. Zero-volatility / tiny sample -> INSUFFICIENT_DATA, JSON-safe
    zero_res = deflated_sharpe_ratio(np.zeros(50), n_trials=5, annualization_factor=252)
    assert zero_res["dsr_summary"]["verdict"] == "INSUFFICIENT_DATA"
    assert zero_res["dsr_summary"]["dsr"] is None
    json.dumps(zero_res["dsr_summary"], allow_nan=False)
