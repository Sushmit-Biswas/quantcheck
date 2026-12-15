"""Survivorship bias and Point-in-Time (PIT) delisting audit."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import BacktestResult, run_backtest
from quantcheck.engine.cost_impact import CostPreset


def run_survivorship_audit(
    strategy_fn: Any,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    cost_preset: CostPreset | str = "auto",
    cost_multiplier: float = 1.0,
    initial_capital: float = 100_000.0,
    order_type: str = "market",
    risk_free_rate: float = 0.0,
    realistic_result: BacktestResult | None = None,
    survivor_weights: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Compare survivor-only vs PIT backtests and emit survivorship findings."""
    delisted_count = int(dataset.delisted_count)

    pit_res = realistic_result or run_backtest(
        strategy_fn=strategy_fn,
        dataset=dataset,
        params=params,
        mode="realistic",
        execution_delay=1,
        survivor_only=False,
        cost_preset=cost_preset,
        cost_multiplier=cost_multiplier,
        initial_capital=initial_capital,
        order_type=order_type,
        risk_free_rate=risk_free_rate,
        apply_delisting_returns=True,
    )
    pit_cagr = float(pit_res.metrics["cagr"]) if math.isfinite(pit_res.metrics["cagr"]) else None
    forced_liqs = list(pit_res.forced_liquidations)
    n_forced = len(forced_liqs)

    survivors = dataset.survivor_assets()
    if delisted_count == 0:
        survivor_only_cagr = pit_cagr
    elif not survivors:
        survivor_only_cagr = 0.0
    else:
        surv_res = run_backtest(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            mode="realistic",
            execution_delay=1,
            survivor_only=True,
            cost_preset=cost_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            apply_delisting_returns=False,
            precomputed_weights=survivor_weights,
        )
        raw_cagr = surv_res.metrics["cagr"]
        survivor_only_cagr = float(raw_cagr) if math.isfinite(raw_cagr) else None

    if survivor_only_cagr is not None and pit_cagr is not None:
        inflation: float | None = float(survivor_only_cagr - pit_cagr)
    else:
        inflation = None

    findings: list[dict[str, Any]] = []
    warning_triggered = False

    # 1. Multi-asset multi-year dataset with zero delistings -> survivorship warning
    if (
        delisted_count == 0
        and dataset.n_assets > 1
        and dataset.n_bars >= dataset.annualization_factor * 2
    ):
        warning_triggered = True
        findings.append(
            {
                "category": "SURVIVORSHIP",
                "rule_id": "SURVIVORSHIP_NO_DELISTINGS",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"n_assets={dataset.n_assets}, delisted_count=0, n_bars={dataset.n_bars}",
                "message": (
                    f"Multi-asset dataset spans {dataset.n_bars} bars (~{dataset.n_bars / dataset.annualization_factor:.1f} yrs) "
                    "with 0 delisted assets; results likely suffer from survivor-only universe selection."
                ),
                "remediation": "Include delisted/bankrupt/merged assets with Point-in-Time valid_from/valid_to intervals and delisting returns.",
            }
        )

    # 2. Forced delisting liquidations occurred during backtest
    if n_forced > 0:
        has_adverse_delist = any(float(ev.get("delisting_return", 0.0)) < 0.0 for ev in forced_liqs)
        if has_adverse_delist:
            warning_triggered = True
        affected = sorted({str(ev["asset_id"]) for ev in forced_liqs})
        findings.append(
            {
                "category": "SURVIVORSHIP",
                "rule_id": "FORCED_DELISTING_LIQUIDATION",
                "severity": "HIGH" if has_adverse_delist else "INFO",
                "line": None,
                "col": None,
                "snippet": ", ".join(affected),
                "message": (
                    f"Strategy held positions into {n_forced} delisting event(s) ({', '.join(affected)}), "
                    "triggering forced terminal liquidation under Point-in-Time simulation."
                ),
                "remediation": (
                    "Avoid holding distressed/oversold traps into delisting or add liquidity/solvency filters."
                ),
            }
        )

    # 3. Material CAGR inflation from omitting delisted assets
    if inflation is not None and inflation > 0.005:
        warning_triggered = True
        severity = "HIGH" if inflation >= 0.015 else "MEDIUM"
        findings.append(
            {
                "category": "SURVIVORSHIP",
                "rule_id": "SURVIVORSHIP_BIAS_INFLATION",
                "severity": severity,
                "line": None,
                "col": None,
                "snippet": f"survivor_cagr={survivor_only_cagr:.4f}, pit_cagr={pit_cagr:.4f}",
                "message": (
                    f"Survivor-only backtest overstates CAGR by {inflation * 100:.2f}%/yr "
                    f"({survivor_only_cagr * 100:.2f}% vs PIT {pit_cagr * 100:.2f}%)."
                ),
                "remediation": "Always evaluate on a Point-in-Time universe containing historical delistings and terminal returns.",
            }
        )

    return {
        "survivorship_summary": {
            "delisted_assets_in_dataset": delisted_count,
            "forced_liquidations": n_forced,
            "survivor_only_cagr": survivor_only_cagr,
            "pit_cagr": pit_cagr,
            "survivorship_cagr_inflation": inflation,
            "warning_triggered": bool(warning_triggered),
        },
        "findings": findings,
    }
