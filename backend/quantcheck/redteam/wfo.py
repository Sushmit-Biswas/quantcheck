"""Walk-Forward Optimization (anchored/rolling), PurgedKFold, Embargo, and CPCV splitters."""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from quantcheck.data.loader import build_asset_panel
from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import run_backtest
from quantcheck.engine.cost_impact import CostPreset
from quantcheck.engine.metrics import compute_metrics


@dataclass(frozen=True)
class PurgedFoldDiagnostics:
    """Index split and purging/embargo diagnostics for a single CV fold."""

    fold_index: int
    train_indices: np.ndarray
    test_indices: np.ndarray
    train_size: int
    test_size: int
    purged_count: int
    embargoed_count: int


def _to_numeric_intervals(
    n_samples: int,
    t_start: np.ndarray | pd.Series | pd.DatetimeIndex | None,
    t_end: np.ndarray | pd.Series | pd.DatetimeIndex | None,
    horizon: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Normalize (t_start, t_end) label intervals to comparable int64 arrays."""
    if t_start is None:
        starts = np.arange(n_samples, dtype=np.int64)
        if t_end is None:
            ends = np.minimum(n_samples - 1, starts + max(0, int(horizon)))
        else:
            ends = np.asarray(t_end, dtype=np.int64)
        return starts, ends

    if isinstance(t_start, pd.DatetimeIndex):
        starts = t_start.asi8.astype(np.int64)
    elif isinstance(t_start, pd.Series) and isinstance(t_start.dtype, pd.DatetimeTZDtype):
        starts = pd.DatetimeIndex(t_start).asi8.astype(np.int64)
    else:
        starts = np.asarray(t_start)
        if np.issubdtype(starts.dtype, np.datetime64):
            starts = starts.astype("datetime64[ns]").astype(np.int64)
        else:
            starts = starts.astype(np.int64)

    if t_end is None:
        ends = np.minimum(n_samples - 1, np.arange(n_samples, dtype=np.int64) + max(0, int(horizon)))
        if t_start is not None and not np.array_equal(starts, np.arange(n_samples, dtype=np.int64)):
            # Map bar-shifted ends using starts array
            idx_end = np.minimum(n_samples - 1, np.arange(n_samples, dtype=np.int64) + max(0, int(horizon)))
            ends = starts[idx_end]
    elif isinstance(t_end, pd.DatetimeIndex):
        ends = t_end.asi8.astype(np.int64)
    elif isinstance(t_end, pd.Series) and isinstance(t_end.dtype, pd.DatetimeTZDtype):
        ends = pd.DatetimeIndex(t_end).asi8.astype(np.int64)
    else:
        ends = np.asarray(t_end)
        if np.issubdtype(ends.dtype, np.datetime64):
            ends = ends.astype("datetime64[ns]").astype(np.int64)
        else:
            ends = ends.astype(np.int64)

    return starts, ends


def _purge_and_embargo_indices(
    n_samples: int,
    test_indices: np.ndarray,
    starts: np.ndarray,
    ends: np.ndarray,
    embargo_pct: float,
) -> tuple[np.ndarray, int, int]:
    """Apply label-overlap purging and post-test embargo to candidate train indices."""
    all_idx = np.arange(n_samples, dtype=np.int64)
    is_test = np.zeros(n_samples, dtype=bool)
    is_test[test_indices] = True

    cand_train = all_idx[~is_test]
    if len(cand_train) == 0 or len(test_indices) == 0:
        return cand_train, 0, 0

    test_t0 = starts[test_indices]
    test_t1 = ends[test_indices]

    # Overlap condition: max(t_{i,0}, t_{j,0}) <= min(t_{i,1}, t_{j,1}) for any j in Test
    tr_t0 = starts[cand_train][:, None]
    tr_t1 = ends[cand_train][:, None]
    overlap = (np.maximum(tr_t0, test_t0[None, :]) <= np.minimum(tr_t1, test_t1[None, :])).any(axis=1)
    purged_count = int(np.sum(overlap))

    # Identify contiguous test blocks to apply post-test embargo delta_emb = ceil(embargo_pct * T)
    # strictly after t_test_end = max(t_end[blk]) per SPEC.md §2.3: (t_test_end, t_test_end + delta_emb].
    delta_emb = int(math.ceil(float(embargo_pct) * n_samples)) if embargo_pct > 0.0 else 0
    embargo_mask = np.zeros(len(cand_train), dtype=bool)
    if delta_emb > 0:
        is_ns_timestamps = int(np.max(np.abs(starts))) > 10**12
        sorted_test = np.sort(test_indices)
        breaks = np.where(np.diff(sorted_test) > 1)[0] + 1
        blocks = np.split(sorted_test, breaks)
        for blk in blocks:
            t_test_end = int(np.max(ends[blk]))
            if is_ns_timestamps:
                # For nanosecond timestamps, embargo the first delta_emb observations strictly after t_test_end
                post_mask = (cand_train > int(blk[-1])) & (starts[cand_train] > t_test_end)
                post_positions = np.where(post_mask)[0][:delta_emb]
                if len(post_positions) > 0:
                    embargo_mask[post_positions] = True
            else:
                # For integer bar intervals, embargo (t_test_end, t_test_end + delta_emb]
                cand_starts = starts[cand_train]
                in_emb = (cand_starts > t_test_end) & (cand_starts <= t_test_end + delta_emb)
                embargo_mask |= in_emb

    # Avoid double-counting indices that were already purged
    embargo_only = embargo_mask & (~overlap)
    embargoed_count = int(np.sum(embargo_only))

    keep = ~(overlap | embargo_mask)
    return cand_train[keep], purged_count, embargoed_count


class PurgedKFold:
    """Time-series K-Fold CV with label-interval purging and post-test embargoing (López de Prado 2018)."""

    def __init__(
        self,
        n_splits: int = 5,
        embargo_pct: float = 0.01,
        horizon: int = 1,
    ) -> None:
        if n_splits < 2:
            raise ValueError("PurgedKFold requires n_splits >= 2.")
        if not (0.0 <= embargo_pct < 0.5):
            raise ValueError("embargo_pct must be in [0.0, 0.5).")
        self.n_splits = int(n_splits)
        self.embargo_pct = float(embargo_pct)
        self.horizon = int(horizon)

    def split_with_diagnostics(
        self,
        X: Any,
        y: Any = None,
        t_start: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
        t_end: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
    ) -> list[PurgedFoldDiagnostics]:
        n_samples = len(X)
        if n_samples < self.n_splits:
            raise ValueError(f"Cannot split {n_samples} samples into {self.n_splits} folds.")

        starts, ends = _to_numeric_intervals(n_samples, t_start, t_end, self.horizon)
        test_folds = np.array_split(np.arange(n_samples, dtype=np.int64), self.n_splits)

        results: list[PurgedFoldDiagnostics] = []
        for fold_idx, test_idx in enumerate(test_folds):
            train_idx, purged_cnt, embargo_cnt = _purge_and_embargo_indices(
                n_samples=n_samples,
                test_indices=test_idx,
                starts=starts,
                ends=ends,
                embargo_pct=self.embargo_pct,
            )
            results.append(
                PurgedFoldDiagnostics(
                    fold_index=fold_idx,
                    train_indices=train_idx,
                    test_indices=test_idx,
                    train_size=int(len(train_idx)),
                    test_size=int(len(test_idx)),
                    purged_count=purged_cnt,
                    embargoed_count=embargo_cnt,
                )
            )
        return results

    def split(
        self,
        X: Any,
        y: Any = None,
        t_start: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
        t_end: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
    ) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        for diag in self.split_with_diagnostics(X, y=y, t_start=t_start, t_end=t_end):
            yield diag.train_indices, diag.test_indices


class CPCVSplitter:
    """Combinatorial Purged Cross-Validation (CPCV) splitter producing C(N, k) splits."""

    def __init__(
        self,
        n_blocks: int = 6,
        n_test_blocks: int = 2,
        embargo_pct: float = 0.01,
        horizon: int = 1,
    ) -> None:
        if n_blocks < 4:
            raise ValueError("CPCVSplitter requires n_blocks >= 4.")
        if not (1 <= n_test_blocks < n_blocks):
            raise ValueError("n_test_blocks must be in [1, n_blocks - 1].")
        self.n_blocks = int(n_blocks)
        self.n_test_blocks = int(n_test_blocks)
        self.embargo_pct = float(embargo_pct)
        self.horizon = int(horizon)

    def split_with_diagnostics(
        self,
        X: Any,
        t_start: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
        t_end: np.ndarray | pd.Series | pd.DatetimeIndex | None = None,
    ) -> list[PurgedFoldDiagnostics]:
        n_samples = len(X)
        if n_samples < self.n_blocks:
            raise ValueError(f"Cannot partition {n_samples} samples into {self.n_blocks} blocks.")

        starts, ends = _to_numeric_intervals(n_samples, t_start, t_end, self.horizon)
        blocks = np.array_split(np.arange(n_samples, dtype=np.int64), self.n_blocks)

        results: list[PurgedFoldDiagnostics] = []
        for split_idx, comb in enumerate(itertools.combinations(range(self.n_blocks), self.n_test_blocks)):
            test_idx = np.concatenate([blocks[b] for b in comb])
            train_idx, purged_cnt, embargo_cnt = _purge_and_embargo_indices(
                n_samples=n_samples,
                test_indices=test_idx,
                starts=starts,
                ends=ends,
                embargo_pct=self.embargo_pct,
            )
            results.append(
                PurgedFoldDiagnostics(
                    fold_index=split_idx,
                    train_indices=train_idx,
                    test_indices=test_idx,
                    train_size=int(len(train_idx)),
                    test_size=int(len(test_idx)),
                    purged_count=purged_cnt,
                    embargoed_count=embargo_cnt,
                )
            )
        return results


def _slice_dataset_bundle(dataset: DatasetBundle, start_idx: int, end_idx_excl: int) -> DatasetBundle:
    """Slice a DatasetBundle cleanly to timestamp slice [start_idx, end_idx_excl)."""
    ts_slice = dataset.timestamps[start_idx:end_idx_excl]
    ts_set = set(ts_slice)
    ohlcv = dataset.ohlcv[dataset.ohlcv["timestamp"].isin(ts_set)].copy().reset_index(drop=True)
    pit_mask = dataset.pit_mask.iloc[start_idx:end_idx_excl].copy()
    panel = build_asset_panel(ohlcv)
    return DatasetBundle(
        name=f"{dataset.name}_{start_idx}_{end_idx_excl}",
        asset_class=dataset.asset_class,
        ohlcv=ohlcv,
        universe=dataset.universe.copy(),
        pit_mask=pit_mask,
        panel=panel,
        annualization_factor=dataset.annualization_factor,
        checksum="",
        metadata=dict(dataset.metadata),
    )


def _expand_param_grid(
    param_grid: dict[str, list[Any]] | list[dict[str, Any]] | None,
    base_params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if param_grid is None:
        return [dict(base_params)] if base_params else [{}]
    if isinstance(param_grid, list):
        return [dict(p) for p in param_grid] if param_grid else [{}]
    if not param_grid:
        return [{}]
    keys = list(param_grid.keys())
    vals = [list(v) for v in param_grid.values()]
    combos = [dict(zip(keys, prod, strict=True)) for prod in itertools.product(*vals)]
    return combos or [{}]


def _score_objective(metrics: dict[str, Any], objective: str) -> float:
    val = metrics.get(objective)
    if val is None or not math.isfinite(float(val)):
        cagr = metrics.get("cagr")
        if cagr is not None and math.isfinite(float(cagr)):
            return float(cagr) - 1e6
        return -1e9
    return float(val)


def run_walk_forward_optimization(
    strategy_fn: Any,
    dataset: DatasetBundle,
    param_grid: dict[str, list[Any]] | list[dict[str, Any]] | None = None,
    mode: Literal["rolling", "anchored"] = "rolling",
    objective: Literal["sharpe", "sortino", "calmar"] = "sharpe",
    is_length: int | None = None,
    oos_length: int | None = None,
    step_size: int | None = None,
    cost_preset: CostPreset | str = "auto",
    cost_multiplier: float = 1.0,
    initial_capital: float = 100_000.0,
    order_type: str = "market",
    risk_free_rate: float = 0.0,
    base_params: dict[str, Any] | None = None,
    use_sandbox: bool = False,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """Run Anchored or Rolling Walk-Forward Optimization and compute WFE + trial matrix."""
    from quantcheck.redteam.overfitting import compute_pbo

    if mode not in {"rolling", "anchored"}:
        raise ValueError(f"Unsupported WFO mode '{mode}'; expected 'rolling' or 'anchored'.")

    resolved_fn = strategy_fn
    if isinstance(strategy_fn, str) and not use_sandbox:
        from quantcheck.sandbox.runner import compile_strategy_module

        resolved_fn = compile_strategy_module(strategy_fn)

    timestamps = dataset.timestamps
    t_len = len(timestamps)
    candidates = _expand_param_grid(param_grid, base_params=base_params)

    if t_len < 60:
        return {
            "wfo_summary": {
                "mode": mode,
                "n_folds": 0,
                "is_avg_cagr": None,
                "oos_cagr": None,
                "wfe_ret": None,
                "is_avg_sharpe": None,
                "oos_sharpe": None,
                "sharpe_degradation": None,
                "pbo": None,
                "folds": [],
            },
            "oos_returns": pd.Series(dtype=np.float64),
            "trial_returns_matrix": None,
            "trial_sharpes": [],
            "findings": [],
        }

    is_len = is_length if is_length is not None else max(60, int(0.40 * t_len))
    is_len = min(is_len, t_len - 20)
    oos_len = oos_length if oos_length is not None else max(20, (t_len - is_len) // 5)
    step = step_size if step_size is not None else oos_len

    fold_specs: list[tuple[int, int, int]] = []  # (is_start, split_idx, oos_end)
    split_idx = is_len
    while split_idx + 10 <= t_len:
        oos_end = min(t_len, split_idx + oos_len)
        is_start = 0 if mode == "anchored" else max(0, split_idx - is_len)
        fold_specs.append((is_start, split_idx, oos_end))
        if oos_end >= t_len:
            break
        split_idx += step

    if not fold_specs:
        return {
            "wfo_summary": {
                "mode": mode,
                "n_folds": 0,
                "is_avg_cagr": None,
                "oos_cagr": None,
                "wfe_ret": None,
                "is_avg_sharpe": None,
                "oos_sharpe": None,
                "sharpe_degradation": None,
                "pbo": None,
                "folds": [],
            },
            "oos_returns": pd.Series(dtype=np.float64),
            "trial_returns_matrix": None,
            "trial_sharpes": [],
            "findings": [],
        }

    is_bundles = [_slice_dataset_bundle(dataset, s, sp) for s, sp, _ in fold_specs]
    prefix_bundles = [_slice_dataset_bundle(dataset, s, oe) for s, _, oe in fold_specs]

    # Pre-evaluate weights in one sandboxed batch if untrusted string strategy + use_sandbox
    sandbox_is_weights: dict[tuple[int, int], pd.DataFrame] = {}
    sandbox_prefix_weights: dict[tuple[int, int], pd.DataFrame] = {}
    if isinstance(strategy_fn, str) and use_sandbox:
        from quantcheck.sandbox.runner import execute_batch_in_sandbox

        tasks: list[dict[str, Any]] = []
        keys: list[tuple[str, int, int]] = []
        for f_idx in range(len(fold_specs)):
            for m_idx, cand_params in enumerate(candidates):
                tasks.append({"dataset": is_bundles[f_idx], "params": cand_params})
                keys.append(("is", f_idx, m_idx))
                tasks.append({"dataset": prefix_bundles[f_idx], "params": cand_params})
                keys.append(("px", f_idx, m_idx))
        chunk_size = 50
        all_weights: list[pd.DataFrame] = []
        for start in range(0, len(tasks), chunk_size):
            all_weights.extend(
                execute_batch_in_sandbox(strategy_fn, tasks[start : start + chunk_size], timeout_s=timeout_s)
            )
        for (kind, f_idx, m_idx), w_df in zip(keys, all_weights, strict=True):
            if kind == "is":
                sandbox_is_weights[(f_idx, m_idx)] = w_df
            else:
                sandbox_prefix_weights[(f_idx, m_idx)] = w_df

    # Pre-evaluate candidate full-dataset backtests strictly per fold prefix to prevent lookahead
    folds_out: list[dict[str, Any]] = []
    stitched_oos_parts: list[pd.Series] = []
    is_cagrs: list[float] = []
    is_sharpes: list[float] = []

    # Collect per-candidate OOS return segments for PBO when M >= 2
    candidate_oos_segments: list[list[pd.Series]] = [[] for _ in candidates]

    for f_idx, (is_start, sp_idx, oos_end) in enumerate(fold_specs):
        is_bundle = is_bundles[f_idx]
        prefix_bundle = prefix_bundles[f_idx]
        local_split = sp_idx - is_start

        best_score = -1e18
        best_idx = 0
        best_is_metrics: dict[str, Any] | None = None

        for m_idx, cand_params in enumerate(candidates):
            is_pre_w = sandbox_is_weights.get((f_idx, m_idx))
            is_res = run_backtest(
                strategy_fn=None if is_pre_w is not None else resolved_fn,
                dataset=is_bundle,
                params=cand_params,
                mode="realistic",
                cost_preset=cost_preset,
                cost_multiplier=cost_multiplier,
                initial_capital=initial_capital,
                order_type=order_type,  # type: ignore[arg-type]
                risk_free_rate=risk_free_rate,
                precomputed_weights=is_pre_w,
            )
            score = _score_objective(is_res.metrics, objective)
            if score > best_score:
                best_score = score
                best_idx = m_idx
                best_is_metrics = is_res.metrics

            if len(candidates) >= 2:
                px_pre_w = sandbox_prefix_weights.get((f_idx, m_idx))
                full_fold_res = run_backtest(
                    strategy_fn=None if px_pre_w is not None else resolved_fn,
                    dataset=prefix_bundle,
                    params=cand_params,
                    mode="realistic",
                    cost_preset=cost_preset,
                    cost_multiplier=cost_multiplier,
                    initial_capital=initial_capital,
                    order_type=order_type,  # type: ignore[arg-type]
                    risk_free_rate=risk_free_rate,
                    precomputed_weights=px_pre_w,
                )
                candidate_oos_segments[m_idx].append(full_fold_res.returns.iloc[local_split:])

        best_params = candidates[best_idx]
        if len(candidates) >= 2:
            oos_ser = candidate_oos_segments[best_idx][-1]
        else:
            px_pre_w = sandbox_prefix_weights.get((f_idx, best_idx))
            full_fold_res = run_backtest(
                strategy_fn=None if px_pre_w is not None else resolved_fn,
                dataset=prefix_bundle,
                params=best_params,
                mode="realistic",
                cost_preset=cost_preset,
                cost_multiplier=cost_multiplier,
                initial_capital=initial_capital,
                order_type=order_type,  # type: ignore[arg-type]
                risk_free_rate=risk_free_rate,
                precomputed_weights=px_pre_w,
            )
            oos_ser = full_fold_res.returns.iloc[local_split:]

        stitched_oos_parts.append(oos_ser)
        oos_fold_metrics = compute_metrics(
            oos_ser,
            annualization_factor=dataset.annualization_factor,
            risk_free_rate=risk_free_rate,
            initial_capital=initial_capital,
        )

        assert best_is_metrics is not None
        is_cagr = float(best_is_metrics["cagr"])
        is_cagrs.append(is_cagr)
        if best_is_metrics["sharpe"] is not None:
            is_sharpes.append(float(best_is_metrics["sharpe"]))

        folds_out.append(
            {
                "fold_index": int(f_idx),
                "is_start": timestamps[is_start].isoformat(),
                "is_end": timestamps[sp_idx - 1].isoformat(),
                "oos_start": timestamps[sp_idx].isoformat(),
                "oos_end": timestamps[oos_end - 1].isoformat(),
                "best_params": best_params,
                "is_sharpe": best_is_metrics["sharpe"],
                "oos_sharpe": oos_fold_metrics["sharpe"],
            }
        )

    stitched_oos = pd.concat(stitched_oos_parts)
    oos_all_metrics = compute_metrics(
        stitched_oos,
        annualization_factor=dataset.annualization_factor,
        risk_free_rate=risk_free_rate,
        initial_capital=initial_capital,
    )

    is_avg_cagr = float(np.mean(is_cagrs)) if is_cagrs else None
    oos_cagr = float(oos_all_metrics["cagr"]) if math.isfinite(oos_all_metrics["cagr"]) else None
    if is_avg_cagr is not None and oos_cagr is not None and abs(is_avg_cagr) > 1e-9:
        wfe_ret: float | None = float(oos_cagr / is_avg_cagr)
    else:
        wfe_ret = None

    is_avg_sharpe = float(np.mean(is_sharpes)) if is_sharpes else None
    oos_sharpe = oos_all_metrics["sharpe"]
    if is_avg_sharpe is not None and oos_sharpe is not None and abs(is_avg_sharpe) > 1e-9:
        sharpe_deg: float | None = float(oos_sharpe / is_avg_sharpe)
    else:
        sharpe_deg = None

    # Compute PBO via CPCV when >= 2 candidate configurations exist
    pbo_val: float | None = None
    trial_matrix: np.ndarray | None = None
    trial_sharpes_periodic: list[float] = []
    if len(candidates) >= 2:
        cols = [pd.concat(segs).to_numpy(dtype=np.float64) for segs in candidate_oos_segments]
        trial_matrix = np.column_stack(cols)
        for j in range(trial_matrix.shape[1]):
            col_r = trial_matrix[:, j]
            sd = float(np.std(col_r, ddof=1)) if len(col_r) > 1 else 0.0
            trial_sharpes_periodic.append(float(np.mean(col_r) / sd) if sd > 1e-15 else 0.0)
        if trial_matrix.shape[0] >= 24:
            pbo_res = compute_pbo(trial_matrix, n_blocks=6, n_test_blocks=2)
            pbo_val = pbo_res["pbo"]

    findings: list[dict[str, Any]] = []
    if wfe_ret is not None and is_avg_cagr is not None and is_avg_cagr > 0.0:
        if wfe_ret < 0.50:
            findings.append(
                {
                    "category": "OVERFITTING",
                    "rule_id": "WFO_LOW_EFFICIENCY",
                    "severity": "HIGH",
                    "line": None,
                    "col": None,
                    "snippet": f"wfe_ret={wfe_ret:.3f}, is_cagr={is_avg_cagr:.4f}, oos_cagr={oos_cagr:.4f}",
                    "message": (
                        f"Walk-Forward Efficiency ({wfe_ret:.2f}) is below 0.50, indicating heavy "
                        "in-sample parameter overfitting that degrades out-of-sample."
                    ),
                    "remediation": "Simplify parameter rules, reduce grid size, or add regularization/structural priors.",
                }
            )
        elif wfe_ret > 1.20:
            findings.append(
                {
                    "category": "OVERFITTING",
                    "rule_id": "WFO_HIGH_EFFICIENCY_ANOMALY",
                    "severity": "MEDIUM",
                    "line": None,
                    "col": None,
                    "snippet": f"wfe_ret={wfe_ret:.3f}",
                    "message": (
                        f"Walk-Forward Efficiency ({wfe_ret:.2f}) exceeds 1.20, suggesting lucky "
                        "OOS regime drift or subtle non-stationarity/leakage."
                    ),
                    "remediation": "Verify regime stability across longer histories and check for implicit leakage.",
                }
            )

    if pbo_val is not None and pbo_val > 0.50:
        findings.append(
            {
                "category": "OVERFITTING",
                "rule_id": "CPCV_HIGH_PBO",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"pbo={pbo_val:.3f}",
                "message": (
                    f"Probability of Backtest Overfitting (PBO = {pbo_val:.1%}) exceeds 50%; "
                    "IS-optimal configurations underperform median OOS."
                ),
                "remediation": "Prune parameter search space and validate with out-of-sample purged folds.",
            }
        )

    return {
        "wfo_summary": {
            "mode": mode,
            "n_folds": len(folds_out),
            "is_avg_cagr": is_avg_cagr,
            "oos_cagr": oos_cagr,
            "wfe_ret": wfe_ret,
            "is_avg_sharpe": is_avg_sharpe,
            "oos_sharpe": oos_sharpe,
            "sharpe_degradation": sharpe_deg,
            "pbo": pbo_val,
            "folds": folds_out,
        },
        "oos_returns": stitched_oos,
        "trial_returns_matrix": trial_matrix,
        "trial_sharpes": trial_sharpes_periodic,
        "findings": findings,
    }
