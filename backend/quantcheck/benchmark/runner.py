"""Automated 18-strategy adversarial benchmark runner and CLI entrypoint."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from quantcheck.config import get_settings
from quantcheck.data.loader import load_dataset
from quantcheck.data.schemas import AssetClass, DatasetBundle
from quantcheck.db.seed import load_strategy_manifest_entries
from quantcheck.redteam.report import run_full_audit
from quantcheck.benchmark.report_builder import write_benchmark_outputs


def _load_builtin_datasets(resources_dir: Path) -> dict[str, DatasetBundle]:
    datasets: dict[str, DatasetBundle] = {}
    specs = {
        "equities_pit_sample": (
            AssetClass.EQUITIES,
            resources_dir / "datasets" / "equities_pit_sample" / "ohlcv.csv",
            resources_dir / "datasets" / "equities_pit_sample" / "universe.csv",
        ),
        "crypto_24x7_sample": (
            AssetClass.CRYPTO,
            resources_dir / "datasets" / "crypto_24x7_sample" / "ohlcv.csv",
            resources_dir / "datasets" / "crypto_24x7_sample" / "universe.csv",
        ),
    }
    for name, (ac, ohlcv_p, uni_p) in specs.items():
        if ohlcv_p.exists():
            datasets[name] = load_dataset(
                ohlcv_source=ohlcv_p,
                universe_source=uni_p if uni_p.exists() else None,
                asset_class=ac,
                name=name,
            )
    return datasets


def _audit_one_strategy(
    entry: dict[str, Any],
    dataset: DatasetBundle,
    seed: int,
    n_permutations: int,
    run_wfo: bool,
    run_causal_prefix: bool,
    use_sandbox: bool,
    timeout_s: float,
) -> dict[str, Any]:
    name = entry["name"]
    group = entry["group"] or (
        "clean"
        if entry["strategy_type"] == "builtin_clean"
        else "leaky"
        if entry["strategy_type"] == "builtin_leaky"
        else "flawed"
    )
    init_capital = 1_000_000.0 if name == "flaw_illiquid_altcoin" else 100_000.0

    report, _, findings = run_full_audit(
        strategy_code=entry["code"],
        dataset=dataset,
        strategy_id=name,
        strategy_name=name,
        dataset_id=dataset.name,
        seed=int(seed),
        cost_preset="auto",
        cost_multiplier=1.0,
        initial_capital=init_capital,
        n_permutations=int(n_permutations),
        n_trials=int(entry["n_trials"]),
        run_wfo=run_wfo,
        wfo_mode="rolling",
        run_causal_prefix=run_causal_prefix,
        strategy_params=entry["default_params"],
        param_grid=entry["param_grid"],
        order_type="market",
        risk_free_rate=0.0,
        use_sandbox=use_sandbox,
        timeout_s=timeout_s,
    )

    ast_crit_high = [
        f
        for f in findings
        if f["category"] == "AST" and f["severity"] in {"CRITICAL", "HIGH"}
    ]
    ast_rule_ids = sorted({str(f["rule_id"]) for f in ast_crit_high})
    causal_findings = [f for f in findings if f["category"] == "CAUSAL"]
    crit_or_high = [f for f in findings if f["severity"] in {"CRITICAL", "HIGH"}]
    all_rule_ids = sorted({str(f["rule_id"]) for f in findings})
    expected_ast_rules: list[str] = list(entry["expected_ast_rules"])

    is_detected = False
    is_false_positive = False

    if group == "clean":
        is_false_positive = len(ast_crit_high) > 0
    elif group == "leaky":
        if expected_ast_rules:
            is_detected = all(rule in ast_rule_ids for rule in expected_ast_rules)
        else:
            is_detected = len(ast_crit_high) > 0
    else:
        is_detected = (
            report["verdict"] in {"WARNING", "FAIL"}
            or any(f["severity"] in {"CRITICAL", "HIGH", "MEDIUM"} for f in findings)
        )

    nm = report["naive_metrics"]
    rm = report["realistic_metrics"]
    delta = report["delta_summary"]
    cost = report["cost_attribution"]
    surv = report["survivorship_summary"]
    wfo = report["wfo_summary"]
    mcpt = report["mcpt_summary"]
    dsr = report["dsr_summary"]

    return {
        "strategy_name": name,
        "strategy_type": entry["strategy_type"],
        "expected_group": group,
        "dataset_name": dataset.name,
        "verdict": report["verdict"],
        "naive_cagr": nm["cagr"],
        "realistic_cagr": rm["cagr"],
        "cagr_delta": delta["cagr_delta"],
        "naive_sharpe": nm["sharpe"],
        "realistic_sharpe": rm["sharpe"],
        "sharpe_delta": delta["sharpe_delta"],
        "realistic_sharpe_lo": rm["sharpe_lo"],
        "naive_max_drawdown": nm["max_drawdown"],
        "realistic_max_drawdown": rm["max_drawdown"],
        "realistic_turnover_annual": rm["turnover_one_way_annual"],
        "total_cost": cost["total_cost"],
        "gross_return": cost["gross_return"],
        "net_return": cost["net_return"],
        "capacity_ceiling_aum": report["capacity_ceiling_aum"],
        "forced_liquidations": surv["forced_liquidations"],
        "survivorship_cagr_inflation": surv["survivorship_cagr_inflation"],
        "wfo_wfe_ret": wfo["wfe_ret"] if wfo is not None else None,
        "wfo_pbo": wfo["pbo"] if wfo is not None else None,
        "mcpt_p_value": mcpt["p_value"],
        "dsr": dsr["dsr"],
        "dsr_verdict": dsr["verdict"],
        "ast_findings_count": len(ast_crit_high),
        "causal_findings_count": len(causal_findings),
        "critical_or_high_findings": len(crit_or_high),
        "total_findings_count": len(findings),
        "ast_rule_ids": ast_rule_ids,
        "all_rule_ids": all_rule_ids,
        "expected_ast_rules": expected_ast_rules,
        "detected": is_detected,
        "false_positive": is_false_positive,
    }


def run_benchmark_suite(
    seed: int = 42,
    n_permutations: int = 200,
    resources_dir: Path | None = None,
    *,
    use_sandbox: bool = False,
    run_wfo: bool = True,
    run_causal_prefix: bool = True,
    verbose: bool = False,
    max_workers: int = 1,
) -> dict[str, Any]:
    """Execute the full 18-strategy benchmark suite and compute TPR/FPR metrics."""
    res_root = Path(resources_dir) if resources_dir is not None else get_settings().resources_path
    entries = load_strategy_manifest_entries(res_root)
    if not entries:
        raise FileNotFoundError(f"No benchmark strategies found under {res_root / 'strategies'}")

    datasets = _load_builtin_datasets(res_root)
    if "equities_pit_sample" not in datasets:
        raise FileNotFoundError(f"equities_pit_sample dataset missing under {res_root / 'datasets'}")

    timeout_s = float(get_settings().SANDBOX_TIMEOUT_S)

    if max_workers > 1:
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            futures = [
                pool.submit(
                    _audit_one_strategy,
                    entry,
                    datasets.get(entry["recommended_dataset"]) or datasets["equities_pit_sample"],
                    seed,
                    n_permutations,
                    run_wfo,
                    run_causal_prefix,
                    use_sandbox,
                    timeout_s,
                )
                for entry in entries
            ]
            rows = [fut.result() for fut in futures]
    else:
        rows = []
        for idx, entry in enumerate(entries, start=1):
            ds = datasets.get(entry["recommended_dataset"]) or datasets["equities_pit_sample"]
            if verbose:
                print(f"[{idx}/{len(entries)}] Auditing {entry['name']} on {ds.name}...", flush=True)
            rows.append(
                _audit_one_strategy(
                    entry=entry,
                    dataset=ds,
                    seed=seed,
                    n_permutations=n_permutations,
                    run_wfo=run_wfo,
                    run_causal_prefix=run_causal_prefix,
                    use_sandbox=use_sandbox,
                    timeout_s=timeout_s,
                )
            )

    clean_count = sum(1 for r in rows if r["expected_group"] == "clean")
    leaky_count = sum(1 for r in rows if r["expected_group"] == "leaky")
    flawed_count = sum(1 for r in rows if r["expected_group"] not in {"clean", "leaky"})
    clean_false_positives = sum(
        1 for r in rows if r["expected_group"] == "clean" and r["false_positive"]
    )
    leaky_true_positives = sum(
        1 for r in rows if r["expected_group"] == "leaky" and r["detected"]
    )
    flawed_detected = sum(
        1 for r in rows if r["expected_group"] not in {"clean", "leaky"} and r["detected"]
    )

    tpr = (leaky_true_positives / leaky_count) if leaky_count > 0 else None
    fpr = (clean_false_positives / clean_count) if clean_count > 0 else None
    flawed_rate = (flawed_detected / flawed_count) if flawed_count > 0 else None

    return {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "seed": int(seed),
        "n_permutations": int(n_permutations),
        "total_strategies": len(rows),
        "clean_count": clean_count,
        "leaky_count": leaky_count,
        "flawed_count": flawed_count,
        "true_positive_rate": tpr,
        "false_positive_rate": fpr,
        "flawed_detection_rate": flawed_rate,
        "strategies": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the QuantCheck 18-strategy empirical benchmark suite."
    )
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed.")
    parser.add_argument(
        "--n-permutations",
        type=int,
        default=200,
        help="Number of Masters OHLCV MCPT permutations per strategy.",
    )
    parser.add_argument(
        "--output-md",
        type=Path,
        default=None,
        help="Output path for Markdown research report.",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Output path for JSON benchmark report.",
    )
    parser.add_argument(
        "--resources-dir",
        type=Path,
        default=None,
        help="Override QUANTCHECK_RESOURCES_DIR.",
    )
    parser.add_argument("--no-wfo", action="store_true", help="Skip Walk-Forward Optimization.")
    parser.add_argument(
        "--no-causal",
        action="store_true",
        help="Skip dynamic causal prefix perturbation check.",
    )
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Execute built-in benchmark strategies in isolated -I subprocesses.",
    )
    parser.add_argument("--workers", type=int, default=1, help="Parallel worker processes.")
    parser.add_argument("--quiet", action="store_true", help="Suppress per-strategy progress logs.")
    args = parser.parse_args(argv)

    result = run_benchmark_suite(
        seed=args.seed,
        n_permutations=args.n_permutations,
        resources_dir=args.resources_dir,
        use_sandbox=args.sandbox,
        run_wfo=not args.no_wfo,
        run_causal_prefix=not args.no_causal,
        verbose=not args.quiet,
        max_workers=max(1, int(args.workers)),
    )
    clean_json, _ = write_benchmark_outputs(
        result,
        output_md=args.output_md,
        output_json=args.output_json,
    )
    print(
        f"Benchmark complete: {clean_json['total_strategies']} strategies | "
        f"TPR={clean_json['true_positive_rate']} | FPR={clean_json['false_positive_rate']} | "
        f"Flawed={clean_json['flawed_detection_rate']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
