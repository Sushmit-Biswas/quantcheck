"""Unified AuditReport v1.0.0 builder (JSON-safe payload + formatted Markdown)."""

from __future__ import annotations

import hashlib
import math
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import numpy as np
import pandas as pd

from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import compare_naive_vs_realistic, run_backtest
from quantcheck.engine.cost_impact import resolve_preset
from quantcheck.engine.metrics import compute_metrics
from quantcheck.redteam.ast_analyzer import analyze_strategy_ast
from quantcheck.redteam.causal import run_causal_prefix_check
from quantcheck.redteam.dsr import deflated_sharpe_ratio
from quantcheck.redteam.mcpt import run_mcpt
from quantcheck.redteam.survivorship import run_survivorship_audit
from quantcheck.redteam.wfo import run_walk_forward_optimization
from quantcheck.sandbox.runner import compile_strategy_module, execute_batch_in_sandbox


def sanitize_json(obj: Any) -> Any:
    """Recursively replace NaN/Inf with None and convert numpy scalars to Python primitives."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return bool(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return {str(k): sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [sanitize_json(v) for v in obj.tolist()]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


def _normalize_findings(raw_findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int | None, int | None, str]] = set()
    for item in raw_findings:
        cat = str(item.get("category", "AST"))
        rid = str(item.get("rule_id", "UNKNOWN"))
        sev = str(item.get("severity", "INFO"))
        line = item.get("line")
        col = item.get("col")
        msg = str(item.get("message", ""))
        key = (cat, rid, line, col, msg)
        if key in seen:
            continue
        seen.add(key)
        normalized.append(
            {
                "id": str(item.get("id") or uuid.uuid4()),
                "category": cat,
                "rule_id": rid,
                "severity": sev,
                "line": int(line) if line is not None else None,
                "col": int(col) if col is not None else None,
                "snippet": item.get("snippet"),
                "message": msg,
                "remediation": str(item.get("remediation", "")),
            }
        )
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    normalized.sort(key=lambda f: (severity_order.get(f["severity"], 9), f["category"], f["rule_id"]))
    return normalized


def _compute_overall_verdict(
    findings: list[dict[str, Any]],
    realistic_metrics: dict[str, Any],
    dsr_summary: dict[str, Any],
) -> Literal["PASS", "WARNING", "FAIL"]:
    if realistic_metrics.get("ruin", False):
        return "FAIL"
    severities = [f["severity"] for f in findings]
    if "CRITICAL" in severities:
        return "FAIL"
    high_count = severities.count("HIGH")
    if high_count >= 2:
        return "FAIL"
    if high_count == 1 or "MEDIUM" in severities:
        return "WARNING"
    if dsr_summary.get("verdict") == "BORDERLINE":
        return "WARNING"
    if realistic_metrics.get("autocorrelation_inflation_flag", False):
        return "WARNING"
    return "PASS"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.2f}%"


def _fmt_num(val: float | None, digits: int = 3) -> str:
    if val is None:
        return "N/A"
    return f"{val:.{digits}f}"


def render_audit_markdown(report: dict[str, Any]) -> str:
    """Render a deterministic, human-readable Markdown report from AuditReport JSON."""
    meta = report["metadata"]
    nm = report["naive_metrics"]
    rm = report["realistic_metrics"]
    delta = report["delta_summary"]
    cost = report["cost_attribution"]
    surv = report["survivorship_summary"]
    wfo = report["wfo_summary"]
    mcpt = report["mcpt_summary"]
    dsr = report["dsr_summary"]
    findings = report["findings"]

    lines: list[str] = [
        f"# QuantCheck Adversarial Audit Report — {meta['strategy_name']}",
        "",
        f"- **Verdict**: **{report['verdict']}**",
        f"- **Schema Version**: `{report['schema_version']}`",
        f"- **Audit ID**: `{meta['audit_id']}`",
        f"- **Strategy**: `{meta['strategy_name']}` (`sha256:{meta['strategy_hash'][:12]}`)",
        f"- **Dataset**: `{meta['dataset_name']}` ({meta['asset_class']}, A={meta['annualization_factor']}, `sha256:{meta['dataset_checksum'][:12]}`)",
        f"- **Cost Model**: `{meta['cost_preset']}` (multiplier={meta['cost_multiplier']}x, capital=${meta['initial_capital']:,.0f})",
        f"- **Seed**: `{meta['seed']}` | **Generated**: `{meta['generated_at']}`",
        "",
        "## 1. Naive vs. Realistic Performance Comparison",
        "",
        "| Metric | Naive (Same-Bar / Zero-Cost) | Realistic (Next-Open / PIT / 4-Part Costs) | Delta (Naive - Realistic) |",
        "| --- | ---: | ---: | ---: |",
        f"| Total Return | {_fmt_pct(nm['total_return'])} | {_fmt_pct(rm['total_return'])} | {_fmt_pct(delta['total_return_delta'])} |",
        f"| CAGR | {_fmt_pct(nm['cagr'])} | {_fmt_pct(rm['cagr'])} | {_fmt_pct(delta['cagr_delta'])} |",
        f"| Sharpe Ratio | {_fmt_num(nm['sharpe'])} | {_fmt_num(rm['sharpe'])} | {_fmt_num(delta['sharpe_delta'])} |",
        f"| Lo (2002) Sharpe | {_fmt_num(nm['sharpe_lo'])} | {_fmt_num(rm['sharpe_lo'])} | — |",
        f"| Sortino Ratio | {_fmt_num(nm['sortino'])} | {_fmt_num(rm['sortino'])} | — |",
        f"| Max Drawdown | {_fmt_pct(nm['max_drawdown'])} | {_fmt_pct(rm['max_drawdown'])} | {_fmt_pct(delta['max_drawdown_delta'])} |",
        f"| Calmar Ratio | {_fmt_num(nm['calmar'])} | {_fmt_num(rm['calmar'])} | — |",
        f"| Annualized Turnover | {_fmt_num(nm['turnover_one_way_annual'], 2)}x | {_fmt_num(rm['turnover_one_way_annual'], 2)}x | — |",
        "",
        "## 2. Transaction Cost & Capacity Attribution",
        "",
        f"- **Total Cost Drag**: ${cost['total_cost']:,.2f} (Fees: ${cost['total_fees']:,.2f}, Spread: ${cost['total_spread']:,.2f}, Slippage: ${cost['total_slippage']:,.2f}, Market Impact: ${cost['total_impact']:,.2f})",
        f"- **Gross vs. Net Return**: {_fmt_pct(cost['gross_return'])} -> {_fmt_pct(cost['net_return'])}",
        f"- **Liquidity Events**: Unfillable={cost['unfillable_events']}, Participation-Capped={cost['participation_capped_events']}",
        f"- **Capacity Ceiling (Sharpe < 0.5)**: {'$' + format(report['capacity_ceiling_aum'], ',.0f') if report['capacity_ceiling_aum'] is not None else 'Not breached up to $100M'}",
        "",
        "## 3. Survivorship & Point-in-Time Audit",
        "",
        f"- **Delisted Assets in Dataset**: {surv['delisted_assets_in_dataset']}",
        f"- **Forced Delisting Liquidations**: {surv['forced_liquidations']}",
        f"- **Survivor-Only CAGR vs. PIT CAGR**: {_fmt_pct(surv['survivor_only_cagr'])} vs. {_fmt_pct(surv['pit_cagr'])} (Inflation: {_fmt_pct(surv['survivorship_cagr_inflation'])})",
        "",
        "## 4. Walk-Forward Optimization & Overfitting (WFO / PBO)",
        "",
    ]

    if wfo is None:
        lines.append("- Walk-Forward Optimization was skipped (`run_wfo=False`).")
    else:
        lines.extend(
            [
                f"- **Mode**: `{wfo['mode']}` ({wfo['n_folds']} folds)",
                f"- **IS Avg CAGR / OOS CAGR**: {_fmt_pct(wfo['is_avg_cagr'])} / {_fmt_pct(wfo['oos_cagr'])} (**WFE**: {_fmt_num(wfo['wfe_ret'])})",
                f"- **IS Avg Sharpe / OOS Sharpe**: {_fmt_num(wfo['is_avg_sharpe'])} / {_fmt_num(wfo['oos_sharpe'])} (**Degradation**: {_fmt_num(wfo['sharpe_degradation'])})",
                f"- **CPCV PBO**: {_fmt_pct(wfo['pbo'])}",
            ]
        )

    lines.extend(
        [
            "",
            "## 5. Statistical Significance (Timothy Masters' MCPT & Deflated Sharpe Ratio)",
            "",
            f"- **MCPT**: Observed={_fmt_num(mcpt['observed_stat'])}, p-value={mcpt['p_value']:.4f} ({mcpt['exceedances']}/{mcpt['n_permutations']} exceedances), Null Mean={_fmt_num(mcpt['null_mean'])}, z={_fmt_num(mcpt['z_score'])}",
            f"- **DSR**: Periodic SR={_fmt_num(dsr['sr_periodic'], 4)}, Annualized SR={_fmt_num(dsr['sr_annualized'])}, PSR(0)={_fmt_num(dsr['psr_zero'], 4)}, SR*={_fmt_num(dsr['sr_star_annualized'])}, **DSR={_fmt_num(dsr['dsr'], 4)}** (N={dsr['n_trials']}, Verdict: **{dsr['verdict']}**)",
            "",
            f"## 6. Red-Team Findings ({len(findings)})",
            "",
        ]
    )

    if not findings:
        lines.append("No red-team issues detected.")
    else:
        lines.extend(
            [
                "| Severity | Category | Rule ID | Line | Message |",
                "| --- | --- | --- | ---: | --- |",
            ]
        )
        for f in findings:
            ln = str(f["line"]) if f["line"] is not None else "—"
            msg_clean = str(f["message"]).replace("|", "\\|")
            lines.append(
                f"| **{f['severity']}** | `{f['category']}` | `{f['rule_id']}` | {ln} | {msg_clean} |"
            )

    return "\n".join(lines) + "\n"


def _build_zero_audit_fallback(
    metadata: dict[str, Any],
    dataset: DatasetBundle,
    findings: list[dict[str, Any]],
    n_permutations: int,
    n_trials: int,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    zero_rets = np.zeros(dataset.n_bars, dtype=np.float64)
    zero_metrics = compute_metrics(
        zero_rets,
        annualization_factor=dataset.annualization_factor,
        initial_capital=float(metadata["initial_capital"]),
    )
    init_cap = float(metadata["initial_capital"])
    eq_curve = [
        {
            "timestamp": ts.isoformat(),
            "naive_equity": init_cap,
            "realistic_equity": init_cap,
            "naive_drawdown": 0.0,
            "realistic_drawdown": 0.0,
        }
        for ts in dataset.timestamps
    ]
    norm_findings = _normalize_findings(findings)
    report = sanitize_json(
        {
            "schema_version": "1.0.0",
            "metadata": metadata,
            "naive_metrics": zero_metrics,
            "realistic_metrics": zero_metrics,
            "delta_summary": {
                "cagr_delta": 0.0,
                "sharpe_delta": None,
                "max_drawdown_delta": 0.0,
                "total_return_delta": 0.0,
            },
            "cost_attribution": {
                "total_fees": 0.0,
                "total_spread": 0.0,
                "total_slippage": 0.0,
                "total_impact": 0.0,
                "total_cost": 0.0,
                "gross_return": 0.0,
                "net_return": 0.0,
                "unfillable_events": 0,
                "participation_capped_events": 0,
            },
            "cost_stress_sweep": [],
            "aum_capacity_curve": [],
            "capacity_ceiling_aum": None,
            "survivorship_summary": {
                "delisted_assets_in_dataset": int(dataset.delisted_count),
                "forced_liquidations": 0,
                "survivor_only_cagr": None,
                "pit_cagr": None,
                "survivorship_cagr_inflation": None,
                "warning_triggered": False,
            },
            "wfo_summary": None,
            "mcpt_summary": {
                "observed_stat": 0.0,
                "p_value": 1.0,
                "exceedances": int(n_permutations),
                "n_permutations": int(n_permutations),
                "null_mean": 0.0,
                "null_std": 0.0,
                "z_score": None,
                "quantiles": {"p5": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0},
                "histogram": {"bin_edges": [-0.5, 0.5], "counts": [int(n_permutations)]},
            },
            "dsr_summary": {
                "sr_periodic": None,
                "sr_annualized": None,
                "psr_zero": None,
                "sr_star_periodic": None,
                "sr_star_annualized": None,
                "dsr": None,
                "n_trials": max(1, int(n_trials)),
                "n_eff": None,
                "skewness": None,
                "pearson_kurtosis": None,
                "verdict": "INSUFFICIENT_DATA",
            },
            "equity_curve": eq_curve,
            "findings": norm_findings,
            "verdict": "FAIL",
        }
    )
    md = render_audit_markdown(report)
    return report, md, norm_findings


def run_full_audit(
    strategy_code: str,
    dataset: DatasetBundle,
    *,
    audit_id: str | None = None,
    strategy_id: str = "custom",
    strategy_name: str = "Custom Strategy",
    dataset_id: str = "custom",
    seed: int = 42,
    cost_preset: str = "auto",
    cost_multiplier: float = 1.0,
    initial_capital: float = 100_000.0,
    n_permutations: int = 200,
    n_trials: int = 1,
    run_wfo: bool = True,
    wfo_mode: Literal["rolling", "anchored"] = "rolling",
    run_causal_prefix: bool = True,
    strategy_params: dict[str, Any] | None = None,
    param_grid: dict[str, list[Any]] | list[dict[str, Any]] | None = None,
    order_type: Literal["market", "limit"] = "market",
    risk_free_rate: float = 0.0,
    use_sandbox: bool = True,
    timeout_s: float = 30.0,
    strategy_fn: Any = None,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    """Run the complete adversarial QuantCheck audit and return (report_json, report_markdown, findings)."""
    resolved_preset = resolve_preset(dataset.asset_class, cost_preset)
    strategy_hash = hashlib.sha256(strategy_code.encode("utf-8")).hexdigest()
    gen_at = datetime.now(UTC).isoformat()

    metadata = {
        "audit_id": str(audit_id or uuid.uuid4()),
        "strategy_id": str(strategy_id),
        "strategy_name": str(strategy_name),
        "strategy_hash": strategy_hash,
        "dataset_id": str(dataset_id),
        "dataset_name": str(dataset.name),
        "dataset_checksum": str(dataset.checksum),
        "asset_class": dataset.asset_class.value,
        "annualization_factor": int(dataset.annualization_factor),
        "seed": int(seed),
        "cost_preset": resolved_preset.name,
        "cost_multiplier": float(cost_multiplier),
        "initial_capital": float(initial_capital),
        "generated_at": gen_at,
    }

    # 1. Static AST + def-use taint analysis
    ast_res = analyze_strategy_ast(strategy_code)
    all_findings: list[dict[str, Any]] = list(ast_res.findings)

    if not ast_res.is_safe_for_sandbox:
        return _build_zero_audit_fallback(
            metadata=metadata,
            dataset=dataset,
            findings=all_findings,
            n_permutations=n_permutations,
            n_trials=n_trials,
        )

    # 2. Execute strategy (sandboxed subprocess for untrusted code, or direct/compiled if trusted)
    precomp_real: pd.DataFrame | None = None
    precomp_surv: pd.DataFrame | None = None
    if strategy_fn is None:
        if use_sandbox:
            batch_out = execute_batch_in_sandbox(
                strategy_code,
                tasks=[
                    {"dataset": dataset, "params": strategy_params, "survivor_only": False},
                    {"dataset": dataset, "params": strategy_params, "survivor_only": True},
                ],
                timeout_s=timeout_s,
            )
            precomp_real, precomp_surv = batch_out[0], batch_out[1]
            exec_target: Any = strategy_code
        else:
            strategy_fn = compile_strategy_module(strategy_code)
            exec_target = strategy_fn
    else:
        exec_target = strategy_fn

    # 3. Naive vs Realistic backtest + cost stress sweep + AUM capacity curve
    if precomp_real is not None:
        naive_res = run_backtest(
            strategy_fn=None,
            dataset=dataset,
            params=strategy_params,
            mode="naive",
            execution_delay=0,
            survivor_only=True,
            cost_preset=resolved_preset,
            cost_multiplier=0.0,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            apply_delisting_returns=False,
            precomputed_weights=precomp_surv,
        )
        comp = compare_naive_vs_realistic(
            strategy_fn=None,
            dataset=dataset,
            params=strategy_params,
            cost_preset=resolved_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            naive_survivor_only=True,
            include_sweeps=True,
            precomputed_weights=precomp_real,
        )
        # Replace naive metrics/equity with true survivor-only naive run
        comp["naive_result"] = naive_res
        comp["naive_metrics"] = naive_res.metrics
        n_m = naive_res.metrics
        r_m = comp["realistic_metrics"]
        comp["delta_summary"] = {
            "cagr_delta": float(n_m["cagr"] - r_m["cagr"]),
            "sharpe_delta": (
                float(n_m["sharpe"] - r_m["sharpe"])
                if n_m["sharpe"] is not None and r_m["sharpe"] is not None
                else None
            ),
            "max_drawdown_delta": float(n_m["max_drawdown"] - r_m["max_drawdown"]),
            "total_return_delta": float(n_m["total_return"] - r_m["total_return"]),
        }
        comp["equity_curve"] = [
            {
                "timestamp": ts.isoformat(),
                "naive_equity": float(naive_res.equity.iloc[idx]),
                "realistic_equity": float(comp["realistic_result"].equity.iloc[idx]),
                "naive_drawdown": float(naive_res.drawdown.iloc[idx]),
                "realistic_drawdown": float(comp["realistic_result"].drawdown.iloc[idx]),
            }
            for idx, ts in enumerate(dataset.timestamps)
        ]
    else:
        comp = compare_naive_vs_realistic(
            strategy_fn=exec_target,
            dataset=dataset,
            params=strategy_params,
            cost_preset=resolved_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            naive_survivor_only=True,
            include_sweeps=True,
        )

    realistic_res = comp["realistic_result"]
    naive_metrics = comp["naive_metrics"]
    realistic_metrics = comp["realistic_metrics"]
    cost_attr = comp["cost_attribution"]
    cap_ceiling = comp["capacity_ceiling_aum"]

    # Liquidity & autocorrelation findings
    unfillable = int(cost_attr["unfillable_events"])
    capped = int(cost_attr["participation_capped_events"])
    if unfillable > 0 or capped > 0:
        sev = "HIGH" if (unfillable > 0 or capped >= 10) else "MEDIUM"
        all_findings.append(
            {
                "category": "LIQUIDITY",
                "rule_id": "LIQUIDITY_CONSTRAINTS_TRIGGERED",
                "severity": sev,
                "line": None,
                "col": None,
                "snippet": f"unfillable={unfillable}, capped={capped}",
                "message": (
                    f"Execution encountered {unfillable} zero-liquidity unfillable bar(s) and "
                    f"{capped} ADV participation-capped rebalance(s)."
                ),
                "remediation": "Throttle order sizes to <= 5% ADV, avoid halted bars, and reduce turnover on illiquid pairs.",
            }
        )

    if cap_ceiling is not None and cap_ceiling <= max(100_000.0, initial_capital):
        all_findings.append(
            {
                "category": "LIQUIDITY",
                "rule_id": "LOW_AUM_CAPACITY_CEILING",
                "severity": "HIGH" if cap_ceiling <= 100_000.0 else "MEDIUM",
                "line": None,
                "col": None,
                "snippet": f"capacity_ceiling_aum=${cap_ceiling:,.0f}",
                "message": (
                    f"Net Sharpe drops below 0.50 at AUM=${cap_ceiling:,.0f} due to spread, "
                    "slippage, and square-root market impact."
                ),
                "remediation": "Lower portfolio turnover or restrict allocation to deeper liquidity tiers.",
            }
        )

    if naive_metrics["cagr"] > 0.01 and realistic_metrics["cagr"] < 0.0 and cost_attr["total_cost"] > 0.0:
        all_findings.append(
            {
                "category": "LIQUIDITY",
                "rule_id": "COST_DRAG_ERASES_ALPHA",
                "severity": "HIGH",
                "line": None,
                "col": None,
                "snippet": f"naive_cagr={naive_metrics['cagr']:.4f}, realistic_cagr={realistic_metrics['cagr']:.4f}",
                "message": (
                    f"Strategy shows positive naive CAGR ({naive_metrics['cagr']*100:.2f}%) but turns "
                    f"negative ({realistic_metrics['cagr']*100:.2f}%) after next-open delay and 4-component costs."
                ),
                "remediation": "Reduce rebalance frequency/turnover or use passive limit execution.",
            }
        )

    if realistic_metrics.get("autocorrelation_inflation_flag", False):
        sr_raw = realistic_metrics.get("sharpe")
        sr_lo = realistic_metrics.get("sharpe_lo")
        rel_diff = (
            abs(sr_raw - sr_lo) / max(abs(sr_raw), 1e-9)
            if sr_raw is not None and sr_lo is not None
            else 0.0
        )
        all_findings.append(
            {
                "category": "OVERFITTING",
                "rule_id": "LO_AUTOCORRELATION_INFLATION",
                "severity": "HIGH" if rel_diff > 0.25 else "MEDIUM",
                "line": None,
                "col": None,
                "snippet": f"sharpe={sr_raw}, sharpe_lo={sr_lo}",
                "message": (
                    f"Positive serial autocorrelation inflates annualized Sharpe ({_fmt_num(sr_raw)}) "
                    f"relative to Lo (2002) adjusted Sharpe ({_fmt_num(sr_lo)}) by {rel_diff:.1%}."
                ),
                "remediation": "Evaluate non-overlapping holding horizons and use Lo (2002) autocorrelation-adjusted Sharpe.",
            }
        )

    # 4. Dynamic causal prefix invariance check
    if run_causal_prefix:
        causal_res = run_causal_prefix_check(
            strategy=exec_target,
            dataset=dataset,
            params=strategy_params,
            seed=seed,
            baseline_weights=realistic_res.weights,
            use_sandbox=use_sandbox and isinstance(exec_target, str),
            timeout_s=timeout_s,
        )
        all_findings.extend(causal_res["findings"])

    # 5. Survivorship audit
    surv_res = run_survivorship_audit(
        strategy_fn=exec_target,
        dataset=dataset,
        params=strategy_params,
        cost_preset=resolved_preset,
        cost_multiplier=cost_multiplier,
        initial_capital=initial_capital,
        order_type=order_type,
        risk_free_rate=risk_free_rate,
        realistic_result=realistic_res,
        survivor_weights=precomp_surv,
    )
    all_findings.extend(surv_res["findings"])

    # 6. Walk-Forward Optimization & PBO
    wfo_summary: dict[str, Any] | None = None
    trial_sharpes: list[float] | None = None
    trial_returns_matrix: np.ndarray | None = None
    effective_n_trials = max(1, int(n_trials))

    if run_wfo:
        wfo_res = run_walk_forward_optimization(
            strategy_fn=exec_target,
            dataset=dataset,
            param_grid=param_grid,
            mode=wfo_mode,
            objective="sharpe",
            cost_preset=resolved_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            base_params=strategy_params,
            use_sandbox=use_sandbox and isinstance(exec_target, str),
            timeout_s=timeout_s,
        )
        wfo_summary = wfo_res["wfo_summary"]
        all_findings.extend(wfo_res["findings"])
        if wfo_res["trial_sharpes"]:
            trial_sharpes = wfo_res["trial_sharpes"]
            effective_n_trials = max(effective_n_trials, len(trial_sharpes))
        if wfo_res["trial_returns_matrix"] is not None:
            trial_returns_matrix = wfo_res["trial_returns_matrix"]

    # 7. Timothy Masters' OHLCV MCPT
    mcpt_res = run_mcpt(
        strategy_fn=exec_target,
        dataset=dataset,
        params=strategy_params,
        n_permutations=n_permutations,
        seed=seed,
        stat="sharpe",
        cost_preset=resolved_preset,
        cost_multiplier=cost_multiplier,
        initial_capital=initial_capital,
        order_type=order_type,
        risk_free_rate=risk_free_rate,
        observed_result=realistic_res,
        use_sandbox=use_sandbox and isinstance(exec_target, str),
        timeout_s=timeout_s,
    )
    all_findings.extend(mcpt_res["findings"])

    # 8. Deflated Sharpe Ratio (DSR)
    dsr_res = deflated_sharpe_ratio(
        returns=realistic_res.returns,
        n_trials=effective_n_trials,
        trial_sharpes=trial_sharpes,
        trial_returns=trial_returns_matrix,
        annualization_factor=dataset.annualization_factor,
        risk_free_rate=risk_free_rate,
        trial_sharpes_are_annualized=False,
    )
    all_findings.extend(dsr_res["findings"])

    norm_findings = _normalize_findings(all_findings)
    verdict = _compute_overall_verdict(
        findings=norm_findings,
        realistic_metrics=realistic_metrics,
        dsr_summary=dsr_res["dsr_summary"],
    )

    report = sanitize_json(
        {
            "schema_version": "1.0.0",
            "metadata": metadata,
            "naive_metrics": naive_metrics,
            "realistic_metrics": realistic_metrics,
            "delta_summary": comp["delta_summary"],
            "cost_attribution": cost_attr,
            "cost_stress_sweep": comp["cost_stress_sweep"],
            "aum_capacity_curve": comp["aum_capacity_curve"],
            "capacity_ceiling_aum": cap_ceiling,
            "survivorship_summary": surv_res["survivorship_summary"],
            "wfo_summary": wfo_summary,
            "mcpt_summary": mcpt_res["mcpt_summary"],
            "dsr_summary": dsr_res["dsr_summary"],
            "equity_curve": comp["equity_curve"],
            "findings": norm_findings,
            "verdict": verdict,
        }
    )
    report_md = render_audit_markdown(report)
    return report, report_md, norm_findings
