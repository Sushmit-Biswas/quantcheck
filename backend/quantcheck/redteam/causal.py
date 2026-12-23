"""Dynamic causal prefix perturbation invariance test."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from quantcheck.data.loader import build_asset_panel
from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import evaluate_strategy_weights
from quantcheck.sandbox.runner import execute_batch_in_sandbox


def build_future_perturbed_dataset(
    dataset: DatasetBundle,
    cutpoint_idx: int,
    seed: int = 42,
) -> DatasetBundle:
    """Clone dataset with identical prefix [0..cutpoint_idx] and adversarially shocked future [cutpoint_idx+1..T-1]."""
    timestamps = dataset.timestamps
    t_len = len(timestamps)
    if cutpoint_idx < 0 or cutpoint_idx >= t_len - 1:
        return dataset

    cutoff_ts = timestamps[cutpoint_idx]
    rng = np.random.default_rng(seed)

    ohlcv = dataset.ohlcv.copy()
    future_mask = ohlcv["timestamp"] > cutoff_ts
    n_fut = int(future_mask.sum())
    if n_fut == 0:
        return dataset

    # Apply large deterministic shocks to future bars while preserving valid OHLC geometry
    shocks = np.exp(rng.normal(loc=0.0, scale=0.12, size=n_fut))
    vol_shocks = np.exp(rng.normal(loc=0.0, scale=0.50, size=n_fut))

    for col in ("open", "high", "low", "close"):
        vals = ohlcv.loc[future_mask, col].to_numpy(dtype=np.float64)
        ohlcv.loc[future_mask, col] = np.maximum(1e-6, vals * shocks)

    # Re-enforce L <= min(O, C) <= max(O, C) <= H on perturbed rows
    o_f = ohlcv.loc[future_mask, "open"].to_numpy(dtype=np.float64)
    c_f = ohlcv.loc[future_mask, "close"].to_numpy(dtype=np.float64)
    h_f = ohlcv.loc[future_mask, "high"].to_numpy(dtype=np.float64)
    l_f = ohlcv.loc[future_mask, "low"].to_numpy(dtype=np.float64)
    ohlcv.loc[future_mask, "high"] = np.maximum(h_f, np.maximum(o_f, c_f))
    ohlcv.loc[future_mask, "low"] = np.minimum(l_f, np.minimum(o_f, c_f))

    vols = ohlcv.loc[future_mask, "volume"].to_numpy(dtype=np.float64)
    ohlcv.loc[future_mask, "volume"] = np.maximum(0.0, vols * vol_shocks)
    advs = ohlcv.loc[future_mask, "adv"].to_numpy(dtype=np.float64)
    ohlcv.loc[future_mask, "adv"] = np.maximum(0.0, advs * vol_shocks)

    panel = build_asset_panel(ohlcv)
    return DatasetBundle(
        name=f"{dataset.name}_perturbed_{cutpoint_idx}",
        asset_class=dataset.asset_class,
        ohlcv=ohlcv,
        universe=dataset.universe.copy(),
        pit_mask=dataset.pit_mask.copy(),
        panel=panel,
        annualization_factor=dataset.annualization_factor,
        checksum="",
        metadata=dict(dataset.metadata),
    )


def run_causal_prefix_check(
    strategy: str | Callable[..., Any] | Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    seed: int = 42,
    cutpoint_fractions: tuple[float, ...] = (0.25, 0.50, 0.75),
    tolerance: float = 1e-10,
    baseline_weights: pd.DataFrame | None = None,
    use_sandbox: bool = True,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Verify causal prefix invariance: w_t(X) == w_t(X_tilde) for all t <= t_0."""
    timestamps = dataset.timestamps
    t_len = len(timestamps)
    if t_len < 8:
        return {
            "passed": True,
            "cutpoints_tested": [],
            "max_prefix_diff": 0.0,
            "violations": [],
            "findings": [],
        }

    cutpoints = sorted(
        {
            max(1, min(t_len - 2, int(np.floor(frac * t_len))))
            for frac in cutpoint_fractions
        }
    )

    ss = np.random.SeedSequence(seed)
    child_seeds = [int(s.generate_state(1)[0]) for s in ss.spawn(len(cutpoints))]

    perturbed_bundles = [
        build_future_perturbed_dataset(dataset, cut_idx, seed=c_seed)
        for cut_idx, c_seed in zip(cutpoints, child_seeds, strict=True)
    ]

    if isinstance(strategy, str) and use_sandbox:
        tasks: list[dict[str, Any]] = []
        if baseline_weights is None:
            tasks.append({"dataset": dataset, "params": params})
        for pb in perturbed_bundles:
            tasks.append({"dataset": pb, "params": params})
        results = execute_batch_in_sandbox(strategy, tasks, timeout_s=timeout_s)
        if baseline_weights is None:
            base_w = results[0]
            pert_weights_list = results[1:]
        else:
            base_w = baseline_weights
            pert_weights_list = results
    else:
        if isinstance(strategy, str):
            from quantcheck.sandbox.runner import compile_strategy_module

            strat_obj = compile_strategy_module(strategy)
        else:
            strat_obj = strategy
        base_w = (
            baseline_weights
            if baseline_weights is not None
            else evaluate_strategy_weights(strat_obj, dataset, params=params)
        )
        pert_weights_list = [
            evaluate_strategy_weights(strat_obj, pb, params=params)
            for pb in perturbed_bundles
        ]

    base_arr = base_w.to_numpy(dtype=np.float64)
    violations: list[dict[str, Any]] = []
    max_overall_diff = 0.0

    for cut_idx, pert_w in zip(cutpoints, pert_weights_list, strict=True):
        pert_arr = pert_w.reindex(index=base_w.index, columns=base_w.columns).fillna(0.0).to_numpy(dtype=np.float64)
        diff_prefix = np.abs(base_arr[: cut_idx + 1] - pert_arr[: cut_idx + 1])
        max_diff = float(np.max(diff_prefix)) if diff_prefix.size > 0 else 0.0
        if max_diff > max_overall_diff:
            max_overall_diff = max_diff

        if max_diff > tolerance:
            row_max = np.max(diff_prefix, axis=1)
            div_indices = np.where(row_max > tolerance)[0]
            first_bar = int(div_indices[0])
            first_ts = timestamps[first_bar].isoformat()
            violations.append(
                {
                    "cutpoint_idx": int(cut_idx),
                    "cutpoint_timestamp": timestamps[cut_idx].isoformat(),
                    "first_diverging_idx": first_bar,
                    "first_diverging_timestamp": first_ts,
                    "max_diff": max_diff,
                }
            )

    findings: list[dict[str, Any]] = []
    if violations:
        first_v = violations[0]
        findings.append(
            {
                "category": "CAUSAL",
                "rule_id": "DYNAMIC_CAUSAL_PREFIX_VIOLATION",
                "severity": "CRITICAL",
                "line": None,
                "col": None,
                "snippet": f"cutpoint={first_v['cutpoint_idx']} first_diff_bar={first_v['first_diverging_idx']}",
                "message": (
                    f"Dynamic causal prefix invariance violated: perturbing bars after index "
                    f"{first_v['cutpoint_idx']} ({first_v['cutpoint_timestamp']}) altered weights at "
                    f"earlier bar {first_v['first_diverging_idx']} ({first_v['first_diverging_timestamp']}) "
                    f"by max |Δw| = {first_v['max_diff']:.3e} (> {tolerance:.1e})."
                ),
                "remediation": (
                    "Eliminate future-bar dependence (negative shifts, centered windows, full-series "
                    "normalization, or pre-split fits) so weights at bar t depend strictly on <= t."
                ),
            }
        )

    return {
        "passed": len(violations) == 0,
        "cutpoints_tested": cutpoints,
        "max_prefix_diff": float(max_overall_diff),
        "violations": violations,
        "findings": findings,
    }
