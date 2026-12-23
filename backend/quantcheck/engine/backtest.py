"""Backtest simulator (Naive vs. Realistic PIT + 4-part cost/impact + forced delisting)."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import pandas as pd

from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.cost_impact import (
    DEFAULT_AUM_TIERS,
    DEFAULT_STRESS_MULTIPLIERS,
    CostPreset,
    compute_bar_volatility,
    compute_trade_cost,
    resolve_preset,
    run_aum_capacity_curve,
    run_cost_stress_sweep,
)
from quantcheck.engine.metrics import compute_equity_and_drawdown, compute_metrics


@dataclass
class BacktestResult:
    """Structured output of a single backtest run."""

    mode: str
    returns: pd.Series
    equity: pd.Series
    drawdown: pd.Series
    turnover: pd.Series
    weights: pd.DataFrame
    metrics: dict[str, Any]
    cost_attribution: dict[str, Any]
    liquidity_warnings: list[dict[str, Any]] = field(default_factory=list)
    forced_liquidations: list[dict[str, Any]] = field(default_factory=list)


def _is_portfolio_callable(strategy_fn: Any) -> bool:
    """Determine whether strategy_fn expects a multi-asset panel dict vs single-asset DataFrame."""
    if hasattr(strategy_fn, "generate_portfolio_weights"):
        return True
    if hasattr(strategy_fn, "generate_signals"):
        return False
    if callable(strategy_fn):
        name = getattr(strategy_fn, "__name__", "")
        if name == "generate_portfolio_weights":
            return True
        if name == "generate_signals":
            return False
        try:
            sig = inspect.signature(strategy_fn)
            first_param = next(iter(sig.parameters.values()), None)
            if first_param is not None and first_param.name in {"panel", "universe_panel", "panels"}:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _coerce_signal_series(raw: Any, index: pd.DatetimeIndex) -> pd.Series:
    if isinstance(raw, pd.DataFrame):
        if raw.empty:
            return pd.Series(0.0, index=index, dtype=np.float64)
        col = "weight" if "weight" in raw.columns else ("signal" if "signal" in raw.columns else raw.columns[0])
        ser = raw[col]
    elif isinstance(raw, pd.Series):
        ser = raw
    else:
        arr = np.asarray(raw, dtype=np.float64)
        if len(arr) != len(index):
            raise ValueError(
                f"Strategy returned array of length {len(arr)}, expected {len(index)}."
            )
        ser = pd.Series(arr, index=index, dtype=np.float64)

    aligned = ser.reindex(index).astype(np.float64).fillna(0.0)
    vals = aligned.to_numpy(dtype=np.float64, copy=True)
    vals = np.where(np.isfinite(vals), vals, 0.0)
    vals = np.clip(vals, -1.0, 1.0)
    return pd.Series(vals, index=index, dtype=np.float64)


def evaluate_strategy_weights(
    strategy_fn: Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    survivor_only: bool = False,
    weight_normalization: Literal["auto", "eligible_count", "gross_cap", "none"] = "auto",
) -> pd.DataFrame:
    """Invoke a single-asset or multi-asset strategy and return aligned PIT target weights."""
    timestamps = dataset.timestamps
    assets = list(dataset.pit_mask.columns)

    eligible_mask = dataset.pit_mask.copy()
    if survivor_only:
        delisted = set(dataset.delisted_assets())
        for aid in delisted:
            if aid in eligible_mask.columns:
                eligible_mask[aid] = False

    panel = dataset.get_asset_panel(survivor_only=survivor_only)
    is_portfolio = _is_portfolio_callable(strategy_fn)

    if is_portfolio:
        fn = (
            strategy_fn.generate_portfolio_weights
            if hasattr(strategy_fn, "generate_portfolio_weights")
            else strategy_fn
        )
        raw_df = fn(panel, params) if _accepts_params(fn) else fn(panel)
        if not isinstance(raw_df, pd.DataFrame):
            raise TypeError(
                "generate_portfolio_weights must return a pandas.DataFrame of target weights."
            )
        weights_df = pd.DataFrame(0.0, index=timestamps, columns=assets, dtype=np.float64)
        for col in raw_df.columns:
            col_str = str(col)
            if col_str in weights_df.columns:
                s = pd.to_numeric(raw_df[col], errors="coerce").reindex(timestamps).fillna(0.0)
                arr = np.where(np.isfinite(s.to_numpy(dtype=np.float64)), s.to_numpy(dtype=np.float64), 0.0)
                weights_df[col_str] = np.clip(arr, -1.0, 1.0)

        norm_mode = "none" if weight_normalization == "auto" else weight_normalization
    else:
        fn = (
            strategy_fn.generate_signals
            if hasattr(strategy_fn, "generate_signals")
            else strategy_fn
        )
        weights_df = pd.DataFrame(0.0, index=timestamps, columns=assets, dtype=np.float64)
        for aid, df_asset in panel.items():
            sig_raw = fn(df_asset, params) if _accepts_params(fn) else fn(df_asset)
            sig_ser = _coerce_signal_series(sig_raw, pd.DatetimeIndex(df_asset.index))
            weights_df.loc[sig_ser.index, aid] = sig_ser.to_numpy(dtype=np.float64)

        norm_mode = "eligible_count" if weight_normalization == "auto" else weight_normalization

    weights_df = weights_df.where(eligible_mask, 0.0)

    if norm_mode == "eligible_count" and len(assets) > 1:
        elig_counts = eligible_mask.sum(axis=1).clip(lower=1).to_numpy(dtype=np.float64)[:, None]
        weights_df = pd.DataFrame(
            weights_df.to_numpy(dtype=np.float64) / elig_counts,
            index=timestamps,
            columns=assets,
            dtype=np.float64,
        )
    elif norm_mode == "gross_cap":
        gross = weights_df.abs().sum(axis=1).to_numpy(dtype=np.float64)
        scale = np.where(gross > 1.0, gross, 1.0)[:, None]
        weights_df = pd.DataFrame(
            weights_df.to_numpy(dtype=np.float64) / scale,
            index=timestamps,
            columns=assets,
            dtype=np.float64,
        )

    return weights_df


def _accepts_params(fn: Callable[..., Any]) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return True
    params = list(sig.parameters.values())
    if len(params) >= 2:
        return True
    return any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)


def _prepare_market_matrices(
    dataset: DatasetBundle,
    sigma_floor: float,
) -> dict[str, Any]:
    """Align OHLCV arrays, causal sigma_bar, and delisting metadata onto uniform grid."""
    timestamps = dataset.timestamps
    assets = list(dataset.pit_mask.columns)
    t_len = len(timestamps)
    n_assets = len(assets)
    ts_to_idx = {ts: idx for idx, ts in enumerate(timestamps)}

    open_arr = np.full((t_len, n_assets), np.nan, dtype=np.float64)
    close_arr = np.full((t_len, n_assets), np.nan, dtype=np.float64)
    volume_arr = np.full((t_len, n_assets), 0.0, dtype=np.float64)
    adv_arr = np.full((t_len, n_assets), 0.0, dtype=np.float64)
    spread_arr = np.full((t_len, n_assets), 0.0, dtype=np.float64)
    maker_arr = np.full((t_len, n_assets), 0.0, dtype=np.float64)
    taker_arr = np.full((t_len, n_assets), 0.0, dtype=np.float64)
    sigma_arr = np.full((t_len, n_assets), sigma_floor, dtype=np.float64)
    valid_bar = np.zeros((t_len, n_assets), dtype=bool)
    last_bar_idx = np.full(n_assets, -1, dtype=int)

    for j, aid in enumerate(assets):
        df_a = dataset.panel.get(aid)
        if df_a is None or df_a.empty:
            continue
        idxs = np.array([ts_to_idx[ts] for ts in df_a.index], dtype=int)
        valid_bar[idxs, j] = True
        last_bar_idx[j] = int(idxs[-1])

        open_arr[idxs, j] = df_a["open"].to_numpy(dtype=np.float64)
        close_arr[idxs, j] = df_a["close"].to_numpy(dtype=np.float64)
        volume_arr[idxs, j] = df_a["volume"].to_numpy(dtype=np.float64)
        adv_arr[idxs, j] = df_a["adv"].to_numpy(dtype=np.float64)
        spread_arr[idxs, j] = df_a["spread_bps"].to_numpy(dtype=np.float64)
        maker_arr[idxs, j] = df_a["maker_fee_bps"].to_numpy(dtype=np.float64)
        taker_arr[idxs, j] = df_a["taker_fee_bps"].to_numpy(dtype=np.float64)

        closes_a = close_arr[idxs, j]
        rets_a = np.zeros(len(closes_a), dtype=np.float64)
        if len(closes_a) > 1:
            rets_a[1:] = closes_a[1:] / closes_a[:-1] - 1.0
        sigma_arr[idxs, j] = compute_bar_volatility(rets_a, window=20, sigma_floor=sigma_floor)

    # Map delisting events
    delist_bar_idx = np.full(n_assets, -1, dtype=int)
    delist_return = np.zeros(n_assets, dtype=np.float64)
    delist_reason: list[str] = ["active"] * n_assets

    uni_map = dataset.universe.set_index("asset_id")
    for j, aid in enumerate(assets):
        if aid not in uni_map.index:
            continue
        row = uni_map.loc[aid]
        is_del = bool(row["is_delisted"])
        if not is_del:
            continue
        r_del = float(row["delisting_return"]) if pd.notna(row["delisting_return"]) else -1.0
        delist_return[j] = max(-1.0, r_del)
        delist_reason[j] = str(row["delisting_reason"]) if pd.notna(row["delisting_reason"]) else "delisted"

        del_dt = row["delisting_date"]
        if pd.notna(del_dt):
            del_ts = pd.Timestamp(del_dt)
            if del_ts.tzinfo is None:
                del_ts = del_ts.tz_localize("UTC")
            else:
                del_ts = del_ts.tz_convert("UTC")
            pos = int(np.searchsorted(timestamps.asi8, del_ts.value, side="left"))
            delist_bar_idx[j] = min(pos, t_len - 1) if t_len > 0 else -1
        elif last_bar_idx[j] >= 0:
            delist_bar_idx[j] = last_bar_idx[j]

    return {
        "timestamps": timestamps,
        "assets": assets,
        "open": open_arr,
        "close": close_arr,
        "volume": volume_arr,
        "adv": adv_arr,
        "spread": spread_arr,
        "maker_fee": maker_arr,
        "taker_fee": taker_arr,
        "sigma": sigma_arr,
        "valid_bar": valid_bar,
        "delist_bar_idx": delist_bar_idx,
        "delist_return": delist_return,
        "delist_reason": delist_reason,
    }


def run_backtest(
    strategy_fn: Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    mode: Literal["naive", "realistic"] = "realistic",
    execution_delay: int | None = None,
    survivor_only: bool | None = None,
    cost_preset: CostPreset | str = "auto",
    cost_multiplier: float | None = None,
    initial_capital: float = 100_000.0,
    order_type: Literal["market", "limit"] = "market",
    risk_free_rate: float = 0.0,
    apply_delisting_returns: bool | None = None,
    precomputed_weights: pd.DataFrame | None = None,
) -> BacktestResult:
    """Run deterministic portfolio backtest in 'naive' or 'realistic' PIT mode."""
    if mode not in {"naive", "realistic"}:
        raise ValueError(f"Unsupported backtest mode '{mode}'; expected 'naive' or 'realistic'.")

    if execution_delay is None:
        execution_delay = 0 if mode == "naive" else 1
    if survivor_only is None:
        survivor_only = mode == "naive"
    if cost_multiplier is None:
        cost_multiplier = 0.0 if mode == "naive" else 1.0
    if apply_delisting_returns is None:
        apply_delisting_returns = mode == "realistic"

    preset = (
        resolve_preset(dataset.asset_class, cost_preset)
        if isinstance(cost_preset, str)
        else cost_preset
    )

    if precomputed_weights is not None:
        weights_df = (
            precomputed_weights.reindex(index=dataset.timestamps, columns=list(dataset.pit_mask.columns))
            .fillna(0.0)
            .astype(np.float64)
        )
        eligible_mask = dataset.pit_mask.copy()
        if survivor_only:
            for aid in dataset.delisted_assets():
                if aid in eligible_mask.columns:
                    eligible_mask[aid] = False
        weights_df = weights_df.where(eligible_mask, 0.0)
    else:
        weights_df = evaluate_strategy_weights(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            survivor_only=survivor_only,
        )

    mkt = _prepare_market_matrices(dataset, sigma_floor=preset.sigma_floor)
    timestamps: pd.DatetimeIndex = mkt["timestamps"]
    assets: list[str] = mkt["assets"]
    t_len = len(timestamps)
    n_assets = len(assets)

    target_arr = weights_df.to_numpy(dtype=np.float64)
    open_arr: np.ndarray = mkt["open"]
    close_arr: np.ndarray = mkt["close"]
    volume_arr: np.ndarray = mkt["volume"]
    adv_arr: np.ndarray = mkt["adv"]
    spread_arr: np.ndarray = mkt["spread"]
    maker_arr: np.ndarray = mkt["maker_fee"]
    taker_arr: np.ndarray = mkt["taker_fee"]
    sigma_arr: np.ndarray = mkt["sigma"]
    valid_bar: np.ndarray = mkt["valid_bar"]
    delist_bar_idx: np.ndarray = mkt["delist_bar_idx"]
    delist_return: np.ndarray = mkt["delist_return"]
    delist_reason: list[str] = mkt["delist_reason"]

    net_returns = np.zeros(t_len, dtype=np.float64)
    turnover_arr = np.zeros(t_len, dtype=np.float64)

    nav = float(initial_capital)
    gross_nav = float(initial_capital)
    w_held = np.zeros(n_assets, dtype=np.float64)
    prev_close = np.full(n_assets, np.nan, dtype=np.float64)
    delisted_done = np.zeros(n_assets, dtype=bool)

    total_fees = 0.0
    total_spread = 0.0
    total_slippage = 0.0
    total_impact = 0.0
    unfillable_events = 0
    participation_capped_events = 0
    liquidity_warnings: list[dict[str, Any]] = []
    forced_liquidations: list[dict[str, Any]] = []

    enforce_liq = mode == "realistic"

    for t in range(t_len):
        ts_iso = timestamps[t].isoformat()

        if nav <= 0.0:
            net_returns[t] = 0.0
            turnover_arr[t] = 0.0
            continue

        if execution_delay == 0:
            # Naive mode: same-bar target weight applied to close-to-close return, frictionless by default
            desired_w = target_arr[t].copy()
            delist_ret_contrib = 0.0
            if apply_delisting_returns:
                for j in range(n_assets):
                    if delist_bar_idx[j] == t:
                        delisted_done[j] = True
                        desired_w[j] = 0.0
                        if abs(w_held[j]) > 1e-12:
                            delist_ret_contrib += w_held[j] * delist_return[j]
                            forced_liquidations.append(
                                {
                                    "timestamp": ts_iso,
                                    "asset_id": assets[j],
                                    "weight_before": float(w_held[j]),
                                    "delisting_return": float(delist_return[j]),
                                    "reason": delist_reason[j],
                                    "rule_id": "FORCED_DELISTING_LIQUIDATION",
                                }
                            )
                            w_held[j] = 0.0
            desired_w[delisted_done] = 0.0

            turnover_arr[t] = 0.5 * float(np.sum(np.abs(desired_w - w_held)))

            r_cc = np.zeros(n_assets, dtype=np.float64)
            for j in range(n_assets):
                if delisted_done[j]:
                    continue
                if valid_bar[t, j]:
                    if np.isfinite(prev_close[j]) and prev_close[j] > 0.0:
                        r_cc[j] = close_arr[t, j] / prev_close[j] - 1.0
                    else:
                        r_cc[j] = close_arr[t, j] / open_arr[t, j] - 1.0
                else:
                    desired_w[j] = 0.0

            bar_cost = 0.0
            if cost_multiplier > 0.0:
                for j in range(n_assets):
                    dw = abs(desired_w[j] - w_held[j])
                    if dw <= 1e-12 or not valid_bar[t, j]:
                        continue
                    q_req = dw * nav
                    bar_fee = maker_arr[t, j] if order_type == "limit" else taker_arr[t, j]
                    bd = compute_trade_cost(
                        trade_notional=q_req,
                        adv=adv_arr[t, j],
                        spread_bps=spread_arr[t, j],
                        sigma_bar=sigma_arr[t, j],
                        volume=volume_arr[t, j],
                        preset=preset,
                        cost_multiplier=cost_multiplier,
                        order_type=order_type,
                        bar_fee_bps=float(bar_fee),
                        enforce_liquidity_constraints=False,
                    )
                    total_fees += bd.fee_cost
                    total_spread += bd.spread_cost
                    total_slippage += bd.slippage_cost
                    total_impact += bd.impact_cost
                    bar_cost += bd.total_cost

            gross_ret = float(np.sum(desired_w * r_cc)) + delist_ret_contrib
            gross_nav = max(0.0, gross_nav * (1.0 + gross_ret))
            net_nav_end = max(0.0, nav * (1.0 + gross_ret) - bar_cost)
            net_returns[t] = max(-1.0, (net_nav_end / nav) - 1.0)
            nav = net_nav_end

            if nav > 0.0 and (1.0 + float(np.sum(desired_w * r_cc))) > 1e-12:
                w_held = desired_w * (1.0 + r_cc) / (1.0 + float(np.sum(desired_w * r_cc)))
            else:
                w_held = np.zeros(n_assets, dtype=np.float64)

            for j in range(n_assets):
                if valid_bar[t, j]:
                    prev_close[j] = close_arr[t, j]
            continue

        # Realistic execution_delay >= 1: signal at t - execution_delay executes at open[t]
        src_t = t - execution_delay
        desired_w = target_arr[src_t].copy() if src_t >= 0 else np.zeros(n_assets, dtype=np.float64)

        # Step A: Forced delisting liquidation on delisting bar
        delist_ret_contrib = 0.0
        for j in range(n_assets):
            if delist_bar_idx[j] == t and apply_delisting_returns:
                delisted_done[j] = True
                desired_w[j] = 0.0
                if abs(w_held[j]) > 1e-12:
                    delist_ret_contrib += w_held[j] * delist_return[j]
                    event = {
                        "timestamp": ts_iso,
                        "asset_id": assets[j],
                        "weight_before": float(w_held[j]),
                        "delisting_return": float(delist_return[j]),
                        "reason": delist_reason[j],
                        "rule_id": "FORCED_DELISTING_LIQUIDATION",
                    }
                    forced_liquidations.append(event)
                    liquidity_warnings.append(event)
                    w_held[j] = 0.0
        desired_w[delisted_done] = 0.0

        # Step B: Arrival / overnight gap (close[t-1] -> open[t]) on active held weights
        r_gap = np.zeros(n_assets, dtype=np.float64)
        for j in range(n_assets):
            if delisted_done[j]:
                continue
            if valid_bar[t, j] and np.isfinite(prev_close[j]) and prev_close[j] > 0.0:
                r_gap[j] = open_arr[t, j] / prev_close[j] - 1.0

        port_gap_ret = float(np.sum(w_held * r_gap)) + delist_ret_contrib
        nav_open = max(0.0, nav * (1.0 + port_gap_ret))
        gross_nav_open = max(0.0, gross_nav * (1.0 + port_gap_ret))

        if nav_open <= 0.0 or (1.0 + port_gap_ret) <= 1e-12:
            net_returns[t] = -1.0
            nav = 0.0
            gross_nav = max(0.0, gross_nav_open)
            w_held = np.zeros(n_assets, dtype=np.float64)
            for j in range(n_assets):
                if valid_bar[t, j]:
                    prev_close[j] = close_arr[t, j]
            continue

        w_pre_trade = w_held * (1.0 + r_gap) / (1.0 + port_gap_ret)

        # Step C: Rebalance at open[t] with 4-component cost/impact model
        w_post_trade = w_pre_trade.copy()
        bar_cost = 0.0

        for j in range(n_assets):
            if delisted_done[j]:
                w_post_trade[j] = 0.0
                continue
            delta_w = desired_w[j] - w_pre_trade[j]
            if abs(delta_w) <= 1e-12:
                w_post_trade[j] = desired_w[j]
                continue

            if not valid_bar[t, j]:
                # No trading bar at t -> cannot execute change
                w_post_trade[j] = w_pre_trade[j]
                continue

            q_req = abs(delta_w) * nav_open
            bar_fee = maker_arr[t, j] if order_type == "limit" else taker_arr[t, j]
            bd = compute_trade_cost(
                trade_notional=q_req,
                adv=adv_arr[t, j],
                spread_bps=spread_arr[t, j],
                sigma_bar=sigma_arr[t, j],
                volume=volume_arr[t, j],
                preset=preset,
                cost_multiplier=cost_multiplier,
                order_type=order_type,
                bar_fee_bps=float(bar_fee),
                enforce_liquidity_constraints=enforce_liq,
            )

            if bd.warning == "UNFILLABLE_ZERO_LIQUIDITY":
                unfillable_events += 1
                liquidity_warnings.append(
                    {
                        "timestamp": ts_iso,
                        "asset_id": assets[j],
                        "rule_id": "UNFILLABLE_ZERO_LIQUIDITY",
                        "requested_notional": float(q_req),
                        "adv": float(adv_arr[t, j]),
                        "volume": float(volume_arr[t, j]),
                    }
                )
                w_post_trade[j] = w_pre_trade[j]
                continue

            if bd.warning == "PARTICIPATION_CAPPED":
                participation_capped_events += 1
                liquidity_warnings.append(
                    {
                        "timestamp": ts_iso,
                        "asset_id": assets[j],
                        "rule_id": "PARTICIPATION_CAPPED",
                        "requested_notional": float(q_req),
                        "executed_notional": float(bd.executed_notional),
                        "fill_ratio": float(bd.fill_ratio),
                        "adv": float(adv_arr[t, j]),
                    }
                )

            w_post_trade[j] = w_pre_trade[j] + delta_w * bd.fill_ratio
            total_fees += bd.fee_cost
            total_spread += bd.spread_cost
            total_slippage += bd.slippage_cost
            total_impact += bd.impact_cost
            bar_cost += bd.total_cost

        turnover_arr[t] = 0.5 * float(np.sum(np.abs(w_post_trade - w_pre_trade)))

        # Step D: Intraday return (open[t] -> close[t]) & cost deduction
        r_intra = np.zeros(n_assets, dtype=np.float64)
        for j in range(n_assets):
            if delisted_done[j]:
                continue
            if valid_bar[t, j]:
                r_intra[j] = close_arr[t, j] / open_arr[t, j] - 1.0

        port_intra_ret = float(np.sum(w_post_trade * r_intra))
        gross_nav = max(0.0, gross_nav_open * (1.0 + port_intra_ret))
        net_nav_end = max(0.0, nav_open * (1.0 + port_intra_ret) - bar_cost)
        net_returns[t] = max(-1.0, (net_nav_end / nav) - 1.0)
        nav = net_nav_end

        if nav > 0.0 and (1.0 + port_intra_ret) > 1e-12:
            w_held = w_post_trade * (1.0 + r_intra) / (1.0 + port_intra_ret)
        else:
            w_held = np.zeros(n_assets, dtype=np.float64)

        for j in range(n_assets):
            if valid_bar[t, j]:
                prev_close[j] = close_arr[t, j]

    eq_arr, dd_arr = compute_equity_and_drawdown(net_returns, initial_capital=initial_capital)
    returns_ser = pd.Series(net_returns, index=timestamps, name="return")
    equity_ser = pd.Series(eq_arr, index=timestamps, name="equity")
    drawdown_ser = pd.Series(dd_arr, index=timestamps, name="drawdown")
    turnover_ser = pd.Series(turnover_arr, index=timestamps, name="turnover")

    metrics = compute_metrics(
        returns=returns_ser,
        annualization_factor=dataset.annualization_factor,
        risk_free_rate=risk_free_rate,
        turnover_series=turnover_ser,
        initial_capital=initial_capital,
    )

    total_cost = total_fees + total_spread + total_slippage + total_impact
    gross_return = (gross_nav / float(initial_capital)) - 1.0 if initial_capital > 0.0 else 0.0
    net_return = metrics["total_return"]

    cost_attribution = {
        "total_fees": float(total_fees),
        "total_spread": float(total_spread),
        "total_slippage": float(total_slippage),
        "total_impact": float(total_impact),
        "total_cost": float(total_cost),
        "gross_return": float(gross_return),
        "net_return": float(net_return),
        "unfillable_events": int(unfillable_events),
        "participation_capped_events": int(participation_capped_events),
    }

    return BacktestResult(
        mode=mode,
        returns=returns_ser,
        equity=equity_ser,
        drawdown=drawdown_ser,
        turnover=turnover_ser,
        weights=weights_df,
        metrics=metrics,
        cost_attribution=cost_attribution,
        liquidity_warnings=liquidity_warnings,
        forced_liquidations=forced_liquidations,
    )


def compare_naive_vs_realistic(
    strategy_fn: Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    cost_preset: CostPreset | str = "auto",
    cost_multiplier: float = 1.0,
    initial_capital: float = 100_000.0,
    order_type: Literal["market", "limit"] = "market",
    risk_free_rate: float = 0.0,
    naive_survivor_only: bool = True,
    include_sweeps: bool = True,
    precomputed_weights: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Run Naive vs. Realistic backtests and compute deltas, sweeps, and aligned equity curve."""
    resolved_preset = (
        resolve_preset(dataset.asset_class, cost_preset)
        if isinstance(cost_preset, str)
        else cost_preset
    )

    naive_res = run_backtest(
        strategy_fn=strategy_fn,
        dataset=dataset,
        params=params,
        mode="naive",
        execution_delay=0,
        survivor_only=naive_survivor_only,
        cost_preset=resolved_preset,
        cost_multiplier=0.0,
        initial_capital=initial_capital,
        order_type=order_type,
        risk_free_rate=risk_free_rate,
        apply_delisting_returns=False,
        precomputed_weights=precomputed_weights,
    )

    realistic_weights = (
        precomputed_weights
        if precomputed_weights is not None
        else evaluate_strategy_weights(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            survivor_only=False,
        )
    )

    realistic_res = run_backtest(
        strategy_fn=strategy_fn,
        dataset=dataset,
        params=params,
        mode="realistic",
        execution_delay=1,
        survivor_only=False,
        cost_preset=resolved_preset,
        cost_multiplier=cost_multiplier,
        initial_capital=initial_capital,
        order_type=order_type,
        risk_free_rate=risk_free_rate,
        apply_delisting_returns=True,
        precomputed_weights=realistic_weights,
    )

    n_m = naive_res.metrics
    r_m = realistic_res.metrics
    sharpe_delta = (
        float(n_m["sharpe"] - r_m["sharpe"])
        if n_m["sharpe"] is not None and r_m["sharpe"] is not None
        else None
    )
    delta_summary = {
        "cagr_delta": float(n_m["cagr"] - r_m["cagr"]),
        "sharpe_delta": sharpe_delta,
        "max_drawdown_delta": float(n_m["max_drawdown"] - r_m["max_drawdown"]),
        "total_return_delta": float(n_m["total_return"] - r_m["total_return"]),
    }

    if include_sweeps:
        cost_stress_sweep = run_cost_stress_sweep(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            preset=resolved_preset,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            multipliers=DEFAULT_STRESS_MULTIPLIERS,
            precomputed_weights=realistic_weights,
        )
        cap_out = run_aum_capacity_curve(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            preset=resolved_preset,
            cost_multiplier=cost_multiplier,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            aum_tiers=DEFAULT_AUM_TIERS,
            precomputed_weights=realistic_weights,
        )
        aum_capacity_curve = cap_out["aum_capacity_curve"]
        capacity_ceiling_aum = cap_out["capacity_ceiling_aum"]
    else:
        cost_stress_sweep = []
        aum_capacity_curve = []
        capacity_ceiling_aum = None

    timestamps = dataset.timestamps
    equity_curve = [
        {
            "timestamp": ts.isoformat(),
            "naive_equity": float(naive_res.equity.iloc[idx]),
            "realistic_equity": float(realistic_res.equity.iloc[idx]),
            "naive_drawdown": float(naive_res.drawdown.iloc[idx]),
            "realistic_drawdown": float(realistic_res.drawdown.iloc[idx]),
        }
        for idx, ts in enumerate(timestamps)
    ]

    return {
        "naive_result": naive_res,
        "realistic_result": realistic_res,
        "naive_metrics": n_m,
        "realistic_metrics": r_m,
        "delta_summary": delta_summary,
        "cost_attribution": realistic_res.cost_attribution,
        "cost_stress_sweep": cost_stress_sweep,
        "aum_capacity_curve": aum_capacity_curve,
        "capacity_ceiling_aum": capacity_ceiling_aum,
        "equity_curve": equity_curve,
        "liquidity_warnings": realistic_res.liquidity_warnings,
        "forced_liquidations": realistic_res.forced_liquidations,
    }
