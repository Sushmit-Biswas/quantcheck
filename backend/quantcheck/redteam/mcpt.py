"""Timothy Masters' Monte Carlo Permutation Testing (MCPT) for OHLCV strategies."""

from __future__ import annotations

import math
from typing import Any, Callable, Literal

import numpy as np
import pandas as pd

from quantcheck.data.loader import OHLCV_OUTPUT_COLUMNS
from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import BacktestResult, run_backtest
from quantcheck.engine.cost_impact import CostPreset


def decompose_ohlcv_log_returns(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Decompose OHLCV bars into anchor bar 0 + (g_t, delta_H_t, delta_L_t, delta_C_t, V_t)."""
    opens = df["open"].to_numpy(dtype=np.float64)
    highs = df["high"].to_numpy(dtype=np.float64)
    lows = df["low"].to_numpy(dtype=np.float64)
    closes = df["close"].to_numpy(dtype=np.float64)
    volumes = df["volume"].to_numpy(dtype=np.float64)

    if len(opens) == 0:
        raise ValueError("Cannot decompose empty OHLCV series.")
    if (opens <= 0.0).any() or (highs <= 0.0).any() or (lows <= 0.0).any() or (closes <= 0.0).any():
        raise ValueError("OHLC prices must be strictly positive (> 0) for log-return MCPT.")

    if len(opens) == 1:
        return {
            "open0": float(opens[0]),
            "high0": float(highs[0]),
            "low0": float(lows[0]),
            "close0": float(closes[0]),
            "volume0": float(volumes[0]),
            "g": np.empty(0, dtype=np.float64),
            "delta_h": np.empty(0, dtype=np.float64),
            "delta_l": np.empty(0, dtype=np.float64),
            "delta_c": np.empty(0, dtype=np.float64),
            "volume": np.empty(0, dtype=np.float64),
        }

    g = np.log(opens[1:] / closes[:-1])
    delta_h = np.maximum(0.0, np.log(highs[1:] / opens[1:]))
    delta_l = np.minimum(0.0, np.log(lows[1:] / opens[1:]))
    delta_c = np.log(closes[1:] / opens[1:])

    # Ensure delta_h >= max(0, delta_c) and delta_l <= min(0, delta_c)
    delta_h = np.maximum(delta_h, np.maximum(0.0, delta_c))
    delta_l = np.minimum(delta_l, np.minimum(0.0, delta_c))

    return {
        "open0": float(opens[0]),
        "high0": float(highs[0]),
        "low0": float(lows[0]),
        "close0": float(closes[0]),
        "volume0": float(volumes[0]),
        "g": g,
        "delta_h": delta_h,
        "delta_l": delta_l,
        "delta_c": delta_c,
        "volume": volumes[1:].copy(),
    }


def reconstruct_ohlcv_from_permutation(
    decomp: dict[str, Any],
    perm_g: np.ndarray,
    perm_b: np.ndarray,
) -> dict[str, np.ndarray]:
    """Reconstruct synthetic OHLCV series preserving candle geometry and total log drift."""
    g = decomp["g"]
    n_trans = len(g)
    n_total = n_trans + 1

    opens = np.empty(n_total, dtype=np.float64)
    highs = np.empty(n_total, dtype=np.float64)
    lows = np.empty(n_total, dtype=np.float64)
    closes = np.empty(n_total, dtype=np.float64)
    volumes = np.empty(n_total, dtype=np.float64)

    opens[0] = decomp["open0"]
    highs[0] = decomp["high0"]
    lows[0] = decomp["low0"]
    closes[0] = decomp["close0"]
    volumes[0] = decomp["volume0"]

    if n_trans == 0:
        return {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
        }

    g_perm = g[perm_g]
    dh_perm = decomp["delta_h"][perm_b]
    dl_perm = decomp["delta_l"][perm_b]
    dc_perm = decomp["delta_c"][perm_b]
    v_perm = decomp["volume"][perm_b]

    # Cumulative log-price path: C_t = C_0 * exp(sum_{s=1}^t (g_s + dc_s))
    cum_log = np.cumsum(g_perm + dc_perm)
    c_prev = np.empty(n_trans, dtype=np.float64)
    c_prev[0] = closes[0]
    if n_trans > 1:
        c_prev[1:] = closes[0] * np.exp(cum_log[:-1])

    o_arr = c_prev * np.exp(g_perm)
    c_arr = o_arr * np.exp(dc_perm)
    h_arr = o_arr * np.exp(dh_perm)
    l_arr = o_arr * np.exp(dl_perm)

    # Guard numerical precision so L <= min(O, C) <= max(O, C) <= H strictly holds
    h_arr = np.maximum(h_arr, np.maximum(o_arr, c_arr))
    l_arr = np.minimum(l_arr, np.minimum(o_arr, c_arr))

    opens[1:] = o_arr
    highs[1:] = h_arr
    lows[1:] = l_arr
    closes[1:] = c_arr
    volumes[1:] = v_perm

    return {
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    }


def _fast_trailing_adv(dollar_vol: np.ndarray, adv0: float, window: int = 20) -> np.ndarray:
    """Compute strictly causal trailing 20-bar mean of dollar_vol in pure NumPy."""
    n = len(dollar_vol)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    out[0] = adv0
    if n == 1:
        return out
    prior = dollar_vol[:-1]
    csum = np.empty(len(prior) + 1, dtype=np.float64)
    csum[0] = 0.0
    np.cumsum(prior, out=csum[1:])
    idx = np.arange(1, n)
    lo = np.maximum(0, idx - window)
    out[1:] = (csum[idx] - csum[lo]) / (idx - lo)
    return out


def permute_dataset_bundle(
    dataset: DatasetBundle,
    rng: np.random.Generator,
    precomputed_decomps: dict[str, tuple[np.ndarray, dict[str, Any], pd.DataFrame]] | None = None,
    build_ohlcv: bool = True,
) -> DatasetBundle:
    """Generate a single synchronous multi-asset Masters' OHLCV permutation of `dataset`."""
    timestamps = dataset.timestamps
    t_len = len(timestamps)
    ts_to_idx = {ts: idx for idx, ts in enumerate(timestamps)}

    # Synchronous random order keys across all assets on the uniform timestamp grid
    keys_g = rng.random(t_len)
    keys_b = rng.random(t_len)

    if precomputed_decomps is None:
        precomputed_decomps = {}
        for aid, df_a in dataset.panel.items():
            idxs = np.array([ts_to_idx[ts] for ts in df_a.index], dtype=int)
            precomputed_decomps[aid] = (idxs, decompose_ohlcv_log_returns(df_a), df_a)

    panel_perm: dict[str, pd.DataFrame] = {}
    frames: list[pd.DataFrame] = []
    for aid, (idxs, decomp, orig_df) in precomputed_decomps.items():
        n_trans = len(decomp["g"])
        if n_trans > 0:
            trans_global_idx = idxs[1:]
            perm_g = np.argsort(keys_g[trans_global_idx], kind="mergesort")
            perm_b = np.argsort(keys_b[trans_global_idx], kind="mergesort")
        else:
            perm_g = np.empty(0, dtype=int)
            perm_b = np.empty(0, dtype=int)

        rec = reconstruct_ohlcv_from_permutation(decomp, perm_g=perm_g, perm_b=perm_b)

        # Recompute strictly causal trailing 20-bar ADV on reconstructed bars (preserving bar 0 & zero-ADV halts)
        dollar_vol = rec["close"] * rec["volume"]
        adv_arr = _fast_trailing_adv(dollar_vol, float(orig_df["adv"].iloc[0]), window=20)
        adv_arr = np.where(rec["volume"] <= 0.0, 0.0, adv_arr)

        # Permute spread_bps coupled with intra-bar tuple for t >= 1
        spread_orig = orig_df["spread_bps"].to_numpy(dtype=np.float64)
        spread_new = np.empty(len(spread_orig), dtype=np.float64)
        spread_new[0] = spread_orig[0]
        if n_trans > 0:
            spread_new[1:] = spread_orig[1:][perm_b]

        df_panel = pd.DataFrame(
            {
                "symbol": orig_df["symbol"].to_numpy(),
                "open": rec["open"],
                "high": rec["high"],
                "low": rec["low"],
                "close": rec["close"],
                "volume": rec["volume"],
                "adv": adv_arr,
                "spread_bps": spread_new,
                "maker_fee_bps": orig_df["maker_fee_bps"].to_numpy(dtype=np.float64),
                "taker_fee_bps": orig_df["taker_fee_bps"].to_numpy(dtype=np.float64),
            },
            index=orig_df.index,
        )
        df_panel.index.name = "timestamp"
        panel_perm[aid] = df_panel

        if build_ohlcv:
            df_flat = df_panel.copy()
            df_flat.insert(0, "asset_id", aid)
            df_flat.insert(0, "timestamp", orig_df.index)
            frames.append(df_flat.reset_index(drop=True)[OHLCV_OUTPUT_COLUMNS])

    if build_ohlcv:
        ohlcv_perm = (
            pd.concat(frames, ignore_index=True)
            .sort_values(["asset_id", "timestamp"], kind="mergesort")
            .reset_index(drop=True)
        )
    else:
        ohlcv_perm = dataset.ohlcv

    return DatasetBundle(
        name=f"{dataset.name}_mcpt",
        asset_class=dataset.asset_class,
        ohlcv=ohlcv_perm,
        universe=dataset.universe,
        pit_mask=dataset.pit_mask,
        panel=panel_perm,
        annualization_factor=dataset.annualization_factor,
        checksum="",
        metadata=dict(dataset.metadata),
    )


def _extract_test_stat(res: BacktestResult, stat: str) -> float:
    val = res.metrics.get(stat)
    if val is not None and math.isfinite(float(val)):
        return float(val)
    cagr = res.metrics.get("cagr")
    if cagr is not None and math.isfinite(float(cagr)):
        return float(cagr)
    return 0.0


def run_mcpt(
    strategy_fn: Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    n_permutations: int = 200,
    seed: int = 42,
    stat: Literal["sharpe", "cagr", "total_return"] = "sharpe",
    cost_preset: CostPreset | str = "auto",
    cost_multiplier: float = 1.0,
    initial_capital: float = 100_000.0,
    order_type: str = "market",
    risk_free_rate: float = 0.0,
    observed_result: BacktestResult | None = None,
    n_bins: int = 20,
    use_sandbox: bool = False,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Run Timothy Masters' OHLCV Monte Carlo Permutation Test with Phipson-Smyth p-value."""
    if n_permutations < 1:
        raise ValueError("n_permutations must be >= 1.")

    resolved_fn = strategy_fn
    if isinstance(strategy_fn, str) and not use_sandbox:
        from quantcheck.sandbox.runner import compile_strategy_module

        resolved_fn = compile_strategy_module(strategy_fn)

    if observed_result is not None:
        obs_res = observed_result
    elif isinstance(strategy_fn, str) and use_sandbox:
        from quantcheck.sandbox.runner import load_and_execute_strategy

        obs_w = load_and_execute_strategy(strategy_fn, dataset, params=params, timeout_s=timeout_s)
        obs_res = run_backtest(
            strategy_fn=None,
            dataset=dataset,
            params=params,
            mode="realistic",
            cost_preset=cost_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,  # type: ignore[arg-type]
            risk_free_rate=risk_free_rate,
            precomputed_weights=obs_w,
        )
    else:
        obs_res = run_backtest(
            strategy_fn=resolved_fn,
            dataset=dataset,
            params=params,
            mode="realistic",
            cost_preset=cost_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,  # type: ignore[arg-type]
            risk_free_rate=risk_free_rate,
        )

    obs_stat = _extract_test_stat(obs_res, stat)
    use_stat = stat if obs_res.metrics.get(stat) is not None else "cagr"

    timestamps = dataset.timestamps
    ts_to_idx = {ts: idx for idx, ts in enumerate(timestamps)}
    precomputed_decomps: dict[str, tuple[np.ndarray, dict[str, Any], pd.DataFrame]] = {}
    for aid, df_a in dataset.panel.items():
        idxs = np.array([ts_to_idx[ts] for ts in df_a.index], dtype=int)
        precomputed_decomps[aid] = (idxs, decompose_ohlcv_log_returns(df_a), df_a)

    ss = np.random.SeedSequence(seed)
    child_seeds = ss.spawn(int(n_permutations))

    null_stats = np.empty(int(n_permutations), dtype=np.float64)
    if isinstance(strategy_fn, str) and use_sandbox:
        from quantcheck.sandbox.runner import execute_batch_in_sandbox

        perm_bundles = [
            permute_dataset_bundle(
                dataset,
                rng=np.random.default_rng(cs),
                precomputed_decomps=precomputed_decomps,
                build_ohlcv=True,
            )
            for cs in child_seeds
        ]
        chunk_size = 50
        perm_weights: list[pd.DataFrame] = []
        for start in range(0, len(perm_bundles), chunk_size):
            chunk = perm_bundles[start : start + chunk_size]
            tasks = [{"dataset": pb, "params": params} for pb in chunk]
            perm_weights.extend(execute_batch_in_sandbox(strategy_fn, tasks, timeout_s=timeout_s))

        for m, (perm_bundle, pw) in enumerate(zip(perm_bundles, perm_weights, strict=True)):
            perm_res = run_backtest(
                strategy_fn=None,
                dataset=perm_bundle,
                params=params,
                mode="realistic",
                cost_preset=cost_preset,
                cost_multiplier=cost_multiplier,
                initial_capital=initial_capital,
                order_type=order_type,  # type: ignore[arg-type]
                risk_free_rate=risk_free_rate,
                precomputed_weights=pw,
            )
            null_stats[m] = _extract_test_stat(perm_res, use_stat)
    else:
        for m, cs in enumerate(child_seeds):
            perm_bundle = permute_dataset_bundle(
                dataset,
                rng=np.random.default_rng(cs),
                precomputed_decomps=precomputed_decomps,
                build_ohlcv=False,
            )
            perm_res = run_backtest(
                strategy_fn=resolved_fn,
                dataset=perm_bundle,
                params=params,
                mode="realistic",
                cost_preset=cost_preset,
                cost_multiplier=cost_multiplier,
                initial_capital=initial_capital,
                order_type=order_type,  # type: ignore[arg-type]
                risk_free_rate=risk_free_rate,
            )
            null_stats[m] = _extract_test_stat(perm_res, use_stat)

    exceedances = int(np.sum(null_stats >= obs_stat))
    p_value = float((exceedances + 1) / (n_permutations + 1))

    null_mean = float(np.mean(null_stats))
    null_std = float(np.std(null_stats, ddof=1)) if n_permutations > 1 else 0.0
    if null_std > 1e-12 and math.isfinite(null_std):
        z_score: float | None = float((obs_stat - null_mean) / null_std)
    else:
        z_score = None

    q5, q50, q95, q99 = [float(x) for x in np.percentile(null_stats, [5.0, 50.0, 95.0, 99.0])]

    if float(np.max(null_stats) - np.min(null_stats)) <= 1e-12:
        center = float(null_stats[0])
        bin_edges = [center - 0.5, center + 0.5]
        counts = [int(n_permutations)]
    else:
        counts_arr, edges_arr = np.histogram(null_stats, bins=n_bins)
        bin_edges = [float(x) for x in edges_arr]
        counts = [int(c) for c in counts_arr]

    findings: list[dict[str, Any]] = []
    if p_value > 0.05:
        findings.append(
            {
                "category": "MCPT",
                "rule_id": "MCPT_INSIGNIFICANT_EDGE",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"p_value={p_value:.4f}, exceedances={exceedances}/{n_permutations}",
                "message": (
                    f"Masters' OHLCV MCPT p-value is {p_value:.4f} (> 0.05, {exceedances}/{n_permutations} "
                    f"permutations beat observed {use_stat}={obs_stat:.3f}); cannot reject pure luck null."
                ),
                "remediation": "Re-examine alpha source; observed performance is indistinguishable from randomized market bars.",
            }
        )

    return {
        "mcpt_summary": {
            "observed_stat": float(obs_stat),
            "p_value": p_value,
            "exceedances": exceedances,
            "n_permutations": int(n_permutations),
            "null_mean": null_mean,
            "null_std": null_std,
            "z_score": z_score,
            "quantiles": {
                "p5": q5,
                "p50": q50,
                "p95": q95,
                "p99": q99,
            },
            "histogram": {
                "bin_edges": bin_edges,
                "counts": counts,
            },
        },
        "null_distribution": null_stats.tolist(),
        "findings": findings,
    }
