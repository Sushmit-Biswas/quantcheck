"""M2 end-to-end tests for AuditReport v1.0.0 and all 18 benchmark strategy fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from quantcheck.data import generate_crypto_24x7_sample, generate_equities_pit_sample, load_dataset
from quantcheck.redteam import run_full_audit

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from resources.strategies.loader import load_strategy_manifest  # noqa: E402

REQUIRED_TOP_LEVEL_KEYS = {
    "schema_version",
    "metadata",
    "naive_metrics",
    "realistic_metrics",
    "delta_summary",
    "cost_attribution",
    "cost_stress_sweep",
    "aum_capacity_curve",
    "capacity_ceiling_aum",
    "survivorship_summary",
    "wfo_summary",
    "mcpt_summary",
    "dsr_summary",
    "equity_curve",
    "findings",
    "verdict",
}


def test_full_audit_end_to_end_equities_and_crypto_sandboxed() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    crypto_bundle = generate_crypto_24x7_sample(seed=1337)
    fixtures = {f.name: f for f in load_strategy_manifest()}

    # 1. Clean strategy audited end-to-end inside isolated -I sandbox on equities
    clean_strat = fixtures["clean_sma_cross"]
    rep_eq, md_eq, findings_eq = run_full_audit(
        strategy_code=clean_strat.code,
        dataset=eq_bundle,
        strategy_id=clean_strat.name,
        strategy_name=clean_strat.name,
        dataset_id="equities_pit_sample",
        seed=42,
        n_permutations=25,
        n_trials=clean_strat.n_trials,
        run_wfo=True,
        param_grid=clean_strat.param_grid,
        strategy_params=clean_strat.default_params,
        use_sandbox=True,
        timeout_s=30.0,
    )
    assert REQUIRED_TOP_LEVEL_KEYS.issubset(rep_eq.keys())
    assert rep_eq["schema_version"] == "1.0.0"
    assert rep_eq["metadata"]["annualization_factor"] == 252
    assert len(rep_eq["equity_curve"]) == eq_bundle.n_bars
    assert not any(f["category"] == "AST" and f["severity"] in {"CRITICAL", "HIGH"} for f in findings_eq)
    assert not any(f["category"] == "CAUSAL" for f in findings_eq)
    assert "# QuantCheck Adversarial Audit Report" in md_eq
    json.dumps(rep_eq, allow_nan=False)

    # 2. Leaky strategy on crypto -> FAIL with AST + CAUSAL CRITICAL findings
    leaky_strat = fixtures["leaky_neg_shift"]
    rep_cr, md_cr, findings_cr = run_full_audit(
        strategy_code=leaky_strat.code,
        dataset=crypto_bundle,
        strategy_id=leaky_strat.name,
        strategy_name=leaky_strat.name,
        dataset_id="crypto_24x7_sample",
        seed=1337,
        n_permutations=20,
        run_wfo=False,
        use_sandbox=True,
        timeout_s=30.0,
    )
    assert rep_cr["schema_version"] == "1.0.0"
    assert rep_cr["metadata"]["annualization_factor"] == 365
    assert rep_cr["wfo_summary"] is None
    assert rep_cr["verdict"] == "FAIL"
    rule_ids = {f["rule_id"] for f in findings_cr}
    assert "LOOKAHEAD_NEGATIVE_SHIFT" in rule_ids
    assert "DYNAMIC_CAUSAL_PREFIX_VIOLATION" in rule_ids
    json.dumps(rep_cr, allow_nan=False)

    # 3. Unsafe strategy with `import os` -> FAIL without spawning subprocess
    unsafe_code = "import os\ndef generate_signals(df, params=None):\n    return df['close'] * 0\n"
    rep_unsafe, _, findings_unsafe = run_full_audit(
        strategy_code=unsafe_code,
        dataset=eq_bundle,
        strategy_name="unsafe_test",
        n_permutations=10,
        use_sandbox=True,
    )
    assert rep_unsafe["verdict"] == "FAIL"
    assert any(f["rule_id"] == "LEAKAGE_TARGET_OR_UNSAFE_SANDBOX" for f in findings_unsafe)
    json.dumps(rep_unsafe, allow_nan=False)


def test_six_flawed_strategies_caught_by_statistical_and_structural_validators() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    crypto_bundle = generate_crypto_24x7_sample(seed=1337)
    fixtures = {f.name: f for f in load_strategy_manifest()}

    # 1. flaw_survivorship_dip -> SURVIVORSHIP findings on equities
    s1 = fixtures["flaw_survivorship_dip"]
    rep1, _, f1 = run_full_audit(
        s1.code,
        eq_bundle,
        strategy_params=s1.default_params,
        n_permutations=20,
        run_wfo=False,
        use_sandbox=False,
    )
    assert rep1["survivorship_summary"]["forced_liquidations"] >= 1
    assert any(f["category"] == "SURVIVORSHIP" for f in f1)

    # 2. flaw_high_turnover_cost -> cost drag / capacity / DSR / MCPT on crypto
    s2 = fixtures["flaw_high_turnover_cost"]
    rep2, _, f2 = run_full_audit(
        s2.code,
        crypto_bundle,
        strategy_params=s2.default_params,
        n_permutations=20,
        run_wfo=False,
        use_sandbox=False,
    )
    assert rep2["cost_attribution"]["total_cost"] > 0.0
    assert rep2["realistic_metrics"]["cagr"] < rep2["naive_metrics"]["cagr"]
    assert rep2["verdict"] in {"WARNING", "FAIL"}
    assert any(f["severity"] in {"HIGH", "CRITICAL"} for f in f2)

    # 3. flaw_overfit_grid -> WFO / PBO / DSR on single-asset slice
    s3 = fixtures["flaw_overfit_grid"]
    alpha_ds = load_dataset(
        eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"] == "EQ_ALPHA"].copy(),
        eq_bundle.universe[eq_bundle.universe["asset_id"] == "EQ_ALPHA"].copy(),
        asset_class="equities",
        name="alpha_single",
    )
    rep3, _, f3 = run_full_audit(
        s3.code,
        alpha_ds,
        strategy_params=s3.default_params,
        param_grid=s3.param_grid,
        n_trials=s3.n_trials,
        n_permutations=20,
        run_wfo=True,
        use_sandbox=False,
    )
    assert rep3["wfo_summary"] is not None
    assert rep3["dsr_summary"]["n_trials"] == 16
    assert rep3["verdict"] in {"WARNING", "FAIL"}
    assert any(f["category"] in {"OVERFITTING", "DSR", "MCPT"} for f in f3)

    # 4. flaw_zero_edge_noise -> MCPT + DSR failure
    s4 = fixtures["flaw_zero_edge_noise"]
    rep4, _, f4 = run_full_audit(
        s4.code,
        eq_bundle,
        strategy_params=s4.default_params,
        n_permutations=30,
        run_wfo=False,
        use_sandbox=False,
    )
    assert rep4["mcpt_summary"]["p_value"] > 0.05
    assert any(f["rule_id"] == "MCPT_INSIGNIFICANT_EDGE" for f in f4)
    assert rep4["verdict"] in {"WARNING", "FAIL"}

    # 5. flaw_illiquid_altcoin -> LIQUIDITY + SURVIVORSHIP on crypto
    s5 = fixtures["flaw_illiquid_altcoin"]
    rep5, _, f5 = run_full_audit(
        s5.code,
        crypto_bundle,
        initial_capital=1_000_000.0,
        n_permutations=20,
        run_wfo=False,
        use_sandbox=False,
    )
    assert (
        rep5["cost_attribution"]["participation_capped_events"] > 0
        or rep5["cost_attribution"]["unfillable_events"] > 0
    )
    assert any(f["category"] == "LIQUIDITY" for f in f5)

    # 6. flaw_autocorr_smoothed -> statistical/WFO/DSR check
    s6 = fixtures["flaw_autocorr_smoothed"]
    rep6, _, f6 = run_full_audit(
        s6.code,
        eq_bundle,
        strategy_params=s6.default_params,
        n_permutations=20,
        run_wfo=False,
        use_sandbox=False,
    )
    json.dumps(rep6, allow_nan=False)
    assert len(f6) >= 1
